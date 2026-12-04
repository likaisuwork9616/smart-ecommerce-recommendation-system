"""Restore the published August browse comparisons and first examples in query order."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from api import rebuilt_index, rebuilt_visitors
from scripts.c1_demo_replay import CASES, K1_REPORT, RECENCY_REPORT, ReplayLibrary, utc_time
from scripts.evaluate_recency_slot import reserve_slot
from scripts.rebuild_browse_acceptance_inputs import AUGUST, ROOT, load, training_evidence
from scripts.score_recommendation_acceptance import require
from scripts.verify_rebuilt_browse_august import development_queries, load_rankers, progress_log


DIRECTORY = Path(".runtime/browse-replay-v1")
REPLAY = "cases.json"
RECEIPT = "manifest.json"
REPORTS = (K1_REPORT, RECENCY_REPORT)
# Published in the README's August browse replay comparison.
EXPECTED_BASE = {"c1_only": 29_718, "p0_only": 344, "neither": 136_481, "both": 354}
K1_CASES = {(False, False): "neither", (False, True): "c1_only", (True, False): "k1_only", (True, True): "both"}


def ranked(items, target):
    return {"items": items, "hit_ranks": [index for index, item in enumerate(items, 1) if item in target]}


def recency_time(db, first_seen, visitor, session, when, recent):
    rows = db.execute("SELECT t,items FROM history WHERE v=? AND t>=? AND t<=? ORDER BY t DESC",
                      (str(visitor), session, when))
    for clock, raw in rows:
        candidate = min((int(item) for item in json.loads(raw) if first_seen[int(item)] < when), default=None)
        if candidate is not None:
            require(candidate == recent, "Rebuilt recency example differs from the observed history")
            return utc_time(clock)
    raise ValueError("Cannot recover the earlier clock of a changed recency slot")


def replay_groups(rows, rankers, history, progress=lambda _count: None):
    first_seen = rankers.first_seen
    p0_items = sorted(rankers.neighbors.counts, key=lambda item: (-rankers.neighbors.counts[item], item))[:10]
    require(len(p0_items) == 10 and all(first_seen[item] < AUGUST[0] for item in p0_items),
            "Frozen P0 items must be available throughout August")
    popular = list(map(str, p0_items))
    base, with_recency, knn = (Counter() for _ in range(3))
    base_examples, recency_examples, knn_examples = {}, {}, {}
    for number, (visitor, session, when, context, targets, recent) in enumerate(development_queries(rows, first_seen), 1):
        target_list = list(map(str, targets))
        truth = set(target_list)
        k1, c1 = rankers.predict(visitor, session, when, context)
        changed = reserve_slot(c1["ids"], str(recent) if recent is not None else None)
        outputs = {"p0": popular, "c1": c1["ids"], "recency": changed, "k1": k1["ids"]}
        for items in outputs.values():
            require(len(items) == len(set(items)) == 10 and all(first_seen[int(item)] < when for item in items),
                    "Rebuilt replay list has ineligible or duplicate items")
        p0_hit, c1_hit, recency_hit, k1_hit = (not truth.isdisjoint(items) for items in outputs.values())
        base_case = CASES[p0_hit, c1_hit]
        k1_case = K1_CASES[k1_hit, c1_hit]
        base[base_case] += 1
        knn[k1_case] += 1
        with_recency["c1_hits"] += c1_hit
        with_recency["recency_hits"] += recency_hit
        brief = {"query_time": utc_time(when), "history": list(map(str, context)), "targets": target_list}
        if base_case not in base_examples:
            base_examples[base_case] = {
                **brief, "id": base_case, "p0": ranked(popular, truth),
                "c1": {**ranked(c1["ids"], truth), "zero_fill_slots": c1["zero_fill_slots"]},
            }
        if k1_hit != c1_hit and k1_case not in knn_examples:
            knn_examples[k1_case] = {
                **brief, "id": k1_case, "k1": {**ranked(k1["ids"], truth), "zero_fill_slots": k1["zero_fill_slots"]},
                "c1": {**ranked(c1["ids"], truth), "zero_fill_slots": c1["zero_fill_slots"]},
            }
        if recency_hit != c1_hit:
            recency_case = "gained" if recency_hit else "lost"
            with_recency[recency_case] += 1
            if recency_case not in recency_examples:
                recency_examples[recency_case] = {
                    **brief, "id": recency_case, "recent_time": recency_time(history, first_seen, visitor, session, when, recent),
                    "c1": ranked(c1["ids"], truth), "recency": ranked(changed, truth),
                }
        progress(number)
    return base, with_recency, knn, base_examples, recency_examples, knn_examples


def checked_payload(root, groups):
    base, recency, knn, base_examples, recency_examples, knn_examples = groups
    k1 = rebuilt_index.read_json(root / K1_REPORT)["results"]["main"]
    recent = rebuilt_index.read_json(root / RECENCY_REPORT)["counts"]
    require(dict(base) == EXPECTED_BASE, "Rebuilt P0 and C1 replay counts differ from the published comparison")
    require(dict(knn) == k1["paired_hit_queries_K1_vs_C1"], "Rebuilt K1 and C1 replay counts differ from the published comparison")
    require(sum(base.values()) == sum(knn.values()) == recent["queries"] == k1["queries"]
            and all(value == recent[key] for key, value in recency.items()), "Rebuilt C1 recency replay counts differ")
    require(base_examples["c1_only"]["c1"]["hit_ranks"][0] == 5
            and base_examples["p0_only"]["p0"]["hit_ranks"][0] == 5
            and base_examples["both"]["p0"]["hit_ranks"][0] == 6
            and base_examples["both"]["c1"]["hit_ranks"][0] == 2
            and base_examples["neither"]["c1"]["zero_fill_slots"] == 10
            and knn_examples["k1_only"]["k1"]["hit_ranks"][0] == 3
            and knn_examples["c1_only"]["c1"]["hit_ranks"][0] == 5, "The first examples differ from the published ranks")
    payload = ReplayLibrary(base_examples, EXPECTED_BASE).payload()
    payload["recency"] = {
        "total_queries": recent["queries"], "net_additional_hits": recency["gained"] - recency["lost"],
        "cases": [{**recency_examples[name], "count": recency[name]} for name in ("gained", "lost")],
    }
    payload["k1"] = {
        "total_queries": k1["queries"], "net_additional_hits": knn["k1_only"] - knn["c1_only"],
        "cases": [{**knn_examples[name], "count": knn[name]} for name in ("k1_only", "c1_only")],
    }
    return payload


def report_fingerprints(path):
    raw = path.read_bytes()
    unix = raw.replace(b"\r\n", b"\n")
    windows = unix.replace(b"\n", b"\r\n")
    return tuple({"bytes": len(data), "sha256": sha256(data).hexdigest()} for data in (unix, windows))


def input_provenance(inputs):
    return {"input_db": inputs["database"], "window_utc_ms": list(AUGUST), "reserved_test": "locked"}


def provenance(root, inputs):
    return {**input_provenance(inputs), "reports": {path: report_fingerprints(root / path)[0] for path in REPORTS}}


def load_replays(root=ROOT):
    folder = root / DIRECTORY
    manifest = rebuilt_index.read_json(folder / RECEIPT)
    _, inputs = load(root)
    saved = manifest["provenance"].copy()
    reports = saved.pop("reports")
    # Earlier manifests recorded the checkout's raw line endings.
    require(set(reports) == set(REPORTS)
            and all(reports[path] in report_fingerprints(root / path) for path in REPORTS), "Private browse replay source report differs")
    require(manifest["version"] == 1 and saved == input_provenance(inputs)
            and manifest["output"] == rebuilt_index.descriptor(folder / REPLAY), "Private browse replay receipt differs")
    return rebuilt_index.read_json(folder / REPLAY)


def build(root=ROOT):
    destination = root / DIRECTORY
    if destination.exists():
        return load_replays(root)
    database, inputs = load(root)
    history = rebuilt_visitors.load(root)
    source = provenance(root, inputs)
    with rebuilt_index.connect_readonly(database) as db, rebuilt_index.connect_readonly(history) as original:
        training = training_evidence(db)
        require(training == inputs["training"], "Rebuilt K1 identity differs")
        rankers = load_rankers(db, training["fit_id"], root)
        queries = db.execute("""SELECT visitor,session_ms,query_ms,through_ms,history,targets,recent_item
                                FROM august_queries ORDER BY ordinal""")
        payload = checked_payload(root, replay_groups(queries, rankers, original, progress_log))
    require(provenance(root, load(root)[1]) == source, "Browse evidence changed during the reconstruction")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".browse-replays-", dir=destination.parent) as temporary:
        staged = Path(temporary) / destination.name
        staged.mkdir()
        (staged / REPLAY).write_bytes(rebuilt_index.canonical(payload))
        receipt = {"version": 1, "provenance": source, "output": rebuilt_index.descriptor(staged / REPLAY)}
        (staged / RECEIPT).write_bytes(rebuilt_index.canonical(receipt))
        staged.rename(destination)
    return payload


if __name__ == "__main__":
    result = build()
    print(json.dumps({"p0_vs_c1": len(result["cases"]), "c1_recency": len(result["recency"]["cases"]),
                      "k1_vs_c1": len(result["k1"]["cases"]), "queries": result["total_queries"]}, indent=2))
