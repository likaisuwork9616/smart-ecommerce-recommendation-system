"""Reproduce the August cart and purchase evidence from the official Retailrocket archive."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
from itertools import groupby
import json
import sqlite3
from zipfile import ZipFile

from api.rebuilt_index import ARCHIVE, EVENT_HEADER, descriptor, read_json, training_source
from scripts.evaluate_cart_recommendations import (
    ROOT, TOP_K, WINDOWS, activity_rows, digest_row, session_baskets,
)
from scripts.retailrocket_builder import decode_event, stream_member
from scripts.score_recommendation_acceptance import FREEZE, require, window_ms
from scripts.score_recommendation_basket_roster import frozen_training, score_roster_rows


PUBLISHED = "reports/mainline/recommendation_default_paired_august_20261123.json"


def august_events(archive):
    start, end = WINDOWS["validation"]
    with ZipFile(archive) as package:
        for number, row in stream_member(package, "events.csv", EVENT_HEADER):
            timestamp, visitor, event, item, transaction = row
            clock = int(timestamp)
            if start <= clock < end:
                reason = decode_event(row)
                require(not reason, f"Invalid August event in source row {number}: {reason}")
                yield visitor, clock, event, item, transaction, "validation"


def load_august(db, archive):
    db.execute("""CREATE TABLE qualified(
                    v TEXT, t INTEGER, e TEXT, i TEXT, x TEXT, role TEXT CHECK(role='validation'),
                    PRIMARY KEY(v,t,e,i,x)) WITHOUT ROWID""")
    db.executemany("INSERT INTO qualified VALUES (?,?,?,?,?,?) ON CONFLICT(v,t,e,i,x) DO NOTHING",
                   august_events(archive))
    return db.execute("SELECT COUNT(*) FROM qualified").fetchone()[0]


def cart_queries(events):
    activity = dict.fromkeys(("view_events", "addtocart_events", "cart_timestamps", "multi_item_cart_timestamps"), 0)
    for visitor, visitor_events in groupby(events, key=lambda row: row[0]):
        for baskets in session_baskets(visitor_events, activity):
            for index, (when, items) in enumerate(baskets):
                later, targets = baskets[index + 1] if index + 1 < len(baskets) else (when, set())
                for seed in sorted(items, key=int):
                    yield {"key": [int(visitor), when, int(seed)], "query_ms": when, "through_ms": later,
                           "targets": sorted(map(int, targets - {seed})) or None}


def purchase_queries(events):
    for (visitor, transaction), rows in groupby(events, key=lambda row: row[:2]):
        group = list(rows)
        items = {int(row[2]) for row in group}
        start, end = min(row[3] for row in group), max(row[3] for row in group)
        for seed in sorted(items):
            yield {"key": [int(visitor), int(transaction), seed], "query_ms": start, "through_ms": end,
                   "targets": sorted(items - {seed}) or None}


def august_rosters(db):
    purchases = db.execute("SELECT v,x,i,t FROM qualified WHERE e='transaction' ORDER BY v,x,i,t")
    return {"cart": cart_queries(activity_rows(db, "validation", *WINDOWS["validation"])),
            "purchase": purchase_queries(purchases)}


def original_lists(state, scenario, item):
    if scenario == "cart":
        neighbors, popular = state["cart_neighbors"], state["cart_popular_prefix"]
    else:
        neighbors, popular = state["purchase_neighbors"], state["popular_purchases"][:TOP_K + 1]
    return neighbors.get(item, ()), [candidate for candidate in popular if candidate != item][:TOP_K]


def verify_fingerprints(records, scenario, training, expected):
    """Compare the complete original query/target/related/popular ledger signature."""
    state = training.model.serving_state()
    all_rows, scorable = sha256(), sha256()
    for row in records:
        visitor, anchor, seed = row["key"]
        item = str(seed)
        related, popular = original_lists(state, scenario, item)
        saved = [str(visitor), anchor if scenario == "cart" else str(anchor), item,
                 list(map(str, row["targets"] or [])), related, popular]
        digest_row(all_rows, saved)
        if row["targets"] is not None:
            digest_row(scorable, saved)
        yield row
    require(all_rows.hexdigest() == expected["all_queries_targets_and_rankings_sha256"],
            f"August {scenario} query/target/ranking signature differs")
    if "scorable_queries_targets_and_rankings_sha256" in expected:
        require(scorable.hexdigest() == expected["scorable_queries_targets_and_rankings_sha256"],
                f"August {scenario} scorable signature differs")


@contextmanager
def validated_august(root):
    archive = root / ARCHIVE
    source = training_source(root)
    expected = {name: source[name] for name in ("bytes", "sha256")}
    require(descriptor(archive) == expected, "Retailrocket ZIP differs from the published source")
    with closing(sqlite3.connect(":memory:")) as db:
        yield db, load_august(db, archive)
    require(descriptor(archive) == expected, "Retailrocket ZIP changed during verification")


def verify(root=ROOT):
    policy = read_json(root / FREEZE.relative_to(ROOT))
    reference = read_json(root / PUBLISHED)
    start, end = WINDOWS["validation"]
    require(tuple(reference["window_utc_ms"]) == (start, end) == window_ms(
        policy["development_window_utc_start_inclusive_end_exclusive"]), "Published August validation window differs")
    training = frozen_training(root)
    with validated_august(root) as (db, count):
        comparisons = {}
        for scenario, rows in august_rosters(db).items():
            roster = policy["scenarios"][scenario]["development_roster"]
            checked = verify_fingerprints(rows, scenario, training, roster)
            result = score_roster_rows(checked, training, scenario, policy, (start, end),
                                       (roster["coverage_queries"], roster["scorable_queries"]))
            require(result == reference["scenarios"][scenario], f"August {scenario} comparison differs from the published report")
            comparisons[scenario] = result
    return {
        "role": reference["role"], "window_utc_ms": [start, end], "canonical_august_events": count,
        "scenarios": comparisons, "published_results_match": True, "published_query_signatures_match": True,
        "formal_scored_queries": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def summarize_verification(report):
    """Reduce output only after the full comparison with the published report."""
    summary = {key: report[key] for key in (
        "role", "window_utc_ms", "published_results_match", "published_query_signatures_match",
        "formal_scored_queries", "reserved_test", "reserved_test_ranked_queries",
        "canonical_august_events", "frozen_training_commit",
    ) if key in report}
    scenarios = report["scenarios"] if "scenarios" in report else {report["scenario"]: report}
    summary["scenarios"] = {}
    for name, result in scenarios.items():
        candidate = result["arms"]["candidate"]["hit_queries"]
        baseline = result["arms"]["baseline"]["hit_queries"]
        summary["scenarios"][name] = {
            "coverage_queries": result["coverage_queries"], "scorable_queries": result["scorable_queries"],
            "candidate_hits": candidate, "baseline_hits": baseline, "net_hits": candidate - baseline,
            "gained_hits": result["paired_first_hit_changes"]["gain"],
            "lost_hits": result["paired_first_hit_changes"]["loss"],
            "all_gates_pass": result["all_gates_pass"],
        }
    return summary


def verification_cli(description, run, argv):
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    parser.add_argument("--summary", action="store_true",
                        help="Run the complete August development verification and print only key counts and scope")
    args = parser.parse_args(argv)
    report = run()
    print(json.dumps(summarize_verification(report) if args.summary else report, indent=2, allow_nan=False))


def main(argv=None):
    verification_cli(__doc__, verify, argv)


if __name__ == "__main__":
    main()
