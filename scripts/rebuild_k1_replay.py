"""Restore the two published K1 recency cases from the rebuilt August browse inputs."""
from __future__ import annotations

from hashlib import sha256
import json

from api import rebuilt_index
from scripts.cart_replay_examples import encode, restore_verified_examples
from scripts.c1_demo_replay import utc_time
from scripts.evaluate_recency_slot import reserve_slot
from scripts.k1_recency_replay import EXAMPLES, RECEIPT, REPORT, load_k1_recency_replay
from scripts.rebuild_browse_acceptance_inputs import AUGUST, ROOT, load
from scripts.score_recommendation_acceptance import require
from scripts.verify_rebuilt_browse_august import load_rankers


def replay_case(row, evidence, neighbors):
    require(row is not None, "Missing checked August replay position")
    visitor, session, when, history, targets, recent = row
    require(AUGUST[0] <= when < AUGUST[1], "The replay query lies outside August development")
    known = list(map(str, json.loads(history)))
    expected = list(map(str, json.loads(targets)))
    require(len(expected) == evidence["target_count"], "Replay target count differs")
    original = neighbors.predict(when, known, (str(visitor), session))["ids"]
    revised = reserve_slot(original, str(recent) if recent is not None else None)
    before = [position for position, item in enumerate(original, start=1) if item in expected]
    after = [position for position, item in enumerate(revised, start=1) if item in expected]
    require(before == evidence["hit_ranks_before"] and after == evidence["hit_ranks_after"],
            "Rebuilt replay hit ranks differ from the published examples")
    return {"id": evidence["id"], "cohort_position": evidence["cohort_position"], "query_time": utc_time(when),
            "targets": expected, "k1": {"items": original, "hit_ranks": before},
            "k1_recency": {"items": revised, "hit_ranks": after}, "count": evidence["count"]}


def restore(root=ROOT):
    path = root / EXAMPLES
    if path.exists():
        load_k1_recency_replay(root)
        return path
    published = rebuilt_index.read_json(root / RECEIPT)
    report_bytes = (root / REPORT).read_bytes()
    require(sha256(report_bytes).hexdigest() == published["validation_report_sha256"], "Replay report SHA-256 differs")
    report = json.loads(report_bytes)
    database, source = load(root)
    require(source["august_validation"]["ordered_query_keys_sha256"] == published["ordered_query_keys_sha256"],
            "Replay query order differs from the published case positions")
    with rebuilt_index.connect_readonly(database) as db:
        neighbors = load_rankers(db, source["training"]["fit_id"], root).neighbors
        cases = []
        for evidence in published["cases"]:
            row = db.execute("""SELECT visitor,session_ms,query_ms,history,targets,recent_item
                                FROM august_queries WHERE ordinal=?""", (evidence["cohort_position"],)).fetchone()
            cases.append(replay_case(row, evidence, neighbors))
    data = encode({"total_queries": published["total_queries"],
                   "net_additional_hits": report["net_extra_hit_queries"], "cases": cases})
    require(sha256(data).hexdigest() == published["local_examples_sha256"], "Rebuilt replay bytes differ")
    return restore_verified_examples(root, RECEIPT, EXAMPLES, data, published)


if __name__ == "__main__":
    print(restore())
