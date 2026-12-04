"""Generate frozen K1 and C1-with-recency rankings for an approved independent browse roster."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path

from api import rebuilt_index
from scripts.rebuild_browse_acceptance_inputs import load, training_evidence
from scripts.score_recommendation_acceptance import (
    FREEZE, ROOT, SCHEMA as PAIRED_SCHEMA, SESSION_GAP_MS, natural, packet_rows, packet_scope, paired_rows,
    read_catalog, require, score, window_ms,
)
from scripts.verify_rebuilt_browse_august import load_rankers


SCHEMA = "recommendation_default_browse_roster_v1"


def frozen_rankers(catalog_extension, root=ROOT):
    path, receipt = load(root)
    with rebuilt_index.connect_readonly(path) as db:
        training = training_evidence(db)
        require(training == receipt["training"], "Rebuilt K1 identity differs from the data receipt")
        rankers = load_rankers(db, training["fit_id"], root, catalog_extension=catalog_extension)
    return rankers, training


def scoped_context(row, history, first_seen, window, locked):
    require(isinstance(row, dict) and isinstance(history, dict), "Roster and history lengths differ")
    key, history_key = row.get("key"), history.get("key")
    require(isinstance(key, list) and isinstance(history_key, list) and len(key) == 3
            and all(map(natural, key)) and all(map(natural, history_key)) and key == history_key,
            "Browse history and roster keys differ")
    _, session, when = key
    through = row.get("through_ms")
    require(row.get("query_ms") == when and type(row.get("query_ms")) is int and natural(through)
            and session <= when and window[0] <= when < through < window[1]
            and through <= when + SESSION_GAP_MS <= window[1], "Browse query or target is outside its mature window")
    targets = row.get("targets")
    require(isinstance(targets, list) and targets and all(map(natural, targets)) and len(targets) == len(set(targets)),
            "Browse roster requires a distinct nonempty target set")
    baskets = history.get("baskets")
    require(isinstance(baskets, list) and baskets, "Expected the complete observed session prefix")
    previous = None
    context = set()
    recent = None
    for basket in baskets:
        require(isinstance(basket, list) and len(basket) == 2, "Invalid observed browse basket")
        clock, items = basket
        require(natural(clock) and session <= clock <= when and not locked[0] <= clock < locked[1],
                "Browse history uses a clock outside the observed prefix or inside the locked period")
        require(clock == session if previous is None else 0 < clock - previous <= SESSION_GAP_MS,
                "Browse history has a missing session start, repeated time or session gap")
        require(isinstance(items, list) and items and all(map(natural, items)) and len(items) == len(set(items)),
                "Expected distinct nonnegative item keys in a browse basket")
        require(all(item in first_seen and first_seen[item] <= clock for item in items),
                "Browse history contains an item without a first-view receipt at that time")
        earlier = min((item for item in items if first_seen[item] < when), default=None)
        if earlier is not None:
            recent = earlier
        context.update(items)
        previous = clock
    require(previous == when, "Browse history is missing the current query basket")
    return sorted(context), recent


def ranked_rows(roster, histories, rankers, window, locked):
    for row, history in zip_longest(roster, histories):
        context, recent = scoped_context(row, history, rankers.first_seen, window, locked)
        visitor, session, when = row["key"]
        candidate, baseline = rankers.rank(visitor, session, when, context, recent)
        ranked = {"key": row["key"], "candidate": candidate, "baseline": baseline}
        yield from paired_rows([row], [ranked], rankers.first_seen, "browse", window, locked)


def evaluate_roster(manifest_path, policy, *, approval_ref=None, load_training=frozen_rankers):
    manifest_path = manifest_path.resolve()
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw)
    require(isinstance(manifest, dict) and manifest.get("schema") == SCHEMA, "Unknown browse roster schema")
    require(manifest.get("scenario") == "browse", "This entry point accepts browse rosters")
    window = packet_scope({**manifest, "schema": PAIRED_SCHEMA}, policy, approval_ref)
    if manifest["role"] == "retained":
        for field in ("item_mapping_ref", "history_export_ref", "first_view_export_ref"):
            value = manifest.get(field)
            require(isinstance(value, str) and value.strip(), f"Retained roster requires its {field}")
    locked = window_ms(policy["reserved_test"]["window_utc_start_inclusive_end_exclusive"])
    with packet_rows(manifest_path, manifest["catalog_extension"]) as rows:
        catalog_extension = read_catalog(rows, "browse", policy, window[1])
    require(all(when >= locked[1] for when in catalog_extension.values()), "Catalog extension must follow the locked period")
    rankers, training = load_training(catalog_extension)
    require(training["fit_id"] == policy["scenarios"]["browse"]["training_fingerprint"]["k1_fit_id"],
            "Frozen K1 fit differs")
    with (packet_rows(manifest_path, manifest["roster"]) as roster,
          packet_rows(manifest_path, manifest["history"]) as histories):
        result = score(ranked_rows(roster, histories, rankers, window, locked), "browse", policy,
                       (manifest["coverage_queries"], manifest["scorable_queries"]))
    return {"schema": SCHEMA, "role": manifest["role"], "scenario": "browse", "window_utc_ms": window,
            "manifest_sha256": sha256(raw).hexdigest(), "frozen_training_commit": policy["frozen_git_commit"],
            "k1_fit_id": training["fit_id"], "reserved_test": "locked", **result,
            "adoption_gates_met": result["all_gates_pass"] if manifest["role"] == "retained" else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--approval-ref", help="Recorded scoped approval for the independent roster")
    args = parser.parse_args()
    try:
        result = evaluate_roster(args.manifest, json.loads(FREEZE.read_bytes()), approval_ref=args.approval_ref)
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(2, f"Scoring refused: {error}\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
