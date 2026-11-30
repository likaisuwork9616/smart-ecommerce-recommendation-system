"""Measure two-hop reach among previously unexplained in-catalog July/August misses."""
import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
import json
import sqlite3
from statistics import median

from scripts.c1_demo_model import EDGES
from scripts.evaluate_august_returning_home_product_journey import (
    OUTPUT as AUGUST_REPORT, rate, score, study as august_study,
)
from scripts.evaluate_cart_recommendations import ROOT, TOP_K
from scripts.evaluate_july_returning_home_product_journey import OUTPUT as JULY_REPORT, study as july_study
from scripts.evaluate_returning_product_page_misses import OUTPUT as MISS_REPORT


OUTPUT = ROOT / "reports/mainline/recommendation_returning_product_page_indirect_pairs_20261130.json"


def scoped_targets(seed, targets, original_ten, neighbors, in_catalog):
    """Return observed in-catalog alternatives only for the frozen no-pair miss group."""
    if not original_ten or not targets.isdisjoint(original_ten):
        return set()
    others = targets - {seed}
    if not others or not others.isdisjoint(neighbors(seed)):
        return set()
    return {item for item in others if in_catalog(item)}


def indirect_candidate_count(seed, neighbors):
    """Size of the full two-hop pool available without knowing the observed outcome."""
    direct = neighbors(seed)
    pool = set()
    for bridge in direct:
        pool.update(neighbors(bridge))
    pool.difference_update(direct)
    pool.discard(seed)
    return len(pool)


def best_bridge_count(seed, targets, neighbors):
    direct = neighbors(seed)
    return max(len(direct.intersection(neighbors(target))) for target in targets)


def pool_summary(sizes):
    if not sizes:
        return {"visitors": 0, "median": None, "p90_nearest_rank": None, "at_most_ten": 0}
    ordered = sorted(sizes)
    return {"visitors": len(ordered), "median": median(ordered),
            "p90_nearest_rank": ordered[(9 * len(ordered) - 1) // 10],
            "at_most_ten": sum(size <= TOP_K for size in ordered)}


def compare_month(month, replay, journey_path, previous):
    bridge_counts = Counter()
    pool_sizes = []
    reachable_pool_sizes = []

    def audit(visitors, popular, model, next_view, neighbors, in_catalog, **kwargs):
        neighbors = lru_cache(maxsize=None)(neighbors)

        @lru_cache(maxsize=None)
        def candidate_count(seed):
            return indirect_candidate_count(seed, neighbors)

        def record(visitor, seed, targets, home_rank, original_ten):
            scoped = scoped_targets(seed, targets, original_ten, neighbors, in_catalog)
            if not scoped:
                return
            bridges = best_bridge_count(seed, scoped, neighbors)
            breadth = candidate_count(seed)
            bridge_counts[bridges] += 1
            pool_sizes.append(breadth)
            if bridges:
                if not breadth:
                    raise ValueError("A reachable target must belong to a nonempty indirect pool")
                reachable_pool_sizes.append(breadth)

        return score(visitors, popular, model, next_view, product_audit=record, **kwargs)

    def audit_score(visitors, popular, model, next_view, **kwargs):
        if month == "2015-07":
            def neighbors(item):
                return {other for other, count in model.neighbors.get(item, ()) if count > 0}

            return audit(visitors, popular, model, next_view, neighbors, model.model.support.__contains__, **kwargs)

        # The August replay already verifies this frozen database against its release hash.
        uri = (ROOT / EDGES).resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            def neighbors(item):
                return {row[0] for row in db.execute("""
                    SELECT b FROM edges WHERE a=? AND n>0
                    UNION ALL SELECT a FROM edges WHERE b=? AND n>0
                """, (item, item))}

            def in_catalog(item):
                match = model.search(item, limit=1)
                return bool(match and match[0]["item_id"] == item)

            return audit(visitors, popular, model, next_view, neighbors, in_catalog, **kwargs)

    journey = replay(score_journeys=audit_score)
    roster_key = "eligible_two_view_roster_sha256"
    eligible = journey["cohort_partition"]["eligible_two_view_visitors"]
    misses = eligible - journey["product_page"]["hits_at_10"]
    scoped = len(pool_sizes)
    if (journey != json.loads(journey_path.read_bytes()) or journey[roster_key] != previous[roster_key]
            or eligible != previous["eligible_visitors"] or misses != previous["misses"]
            or scoped != previous["no_pair_for_supported_seed"]["at_least_one_target_in_catalog"]
            or scoped - bridge_counts[0] != len(reachable_pool_sizes)):
        raise ValueError(f"{month} indirect-pair population differs from its archived source")
    reachable = len(reachable_pool_sizes)
    return {
        "journey_reference": journey_path.relative_to(ROOT).as_posix(), roster_key: journey[roster_key],
        "utc_windows_start_inclusive_end_exclusive": journey["utc_windows_start_inclusive_end_exclusive"],
        "eligible_two_view_visitors": eligible, "original_product_page_misses": misses,
        "scoped_visitors": scoped, "reachable": reachable, "unreachable": bridge_counts[0],
        "reachable_share_of_scoped": rate(reachable, scoped),
        "reachable_share_of_original_misses": rate(reachable, misses),
        "reachable_share_of_eligible": rate(reachable, eligible),
        "distinct_bridges_to_best_actual_target": {
            "zero": bridge_counts[0], "one": bridge_counts[1],
            "two_to_four": sum(bridge_counts[i] for i in range(2, 5)),
            "five_or_more": sum(n for count, n in bridge_counts.items() if count >= 5),
        },
        "indirect_candidate_count": {
            "all_scoped_visitors": pool_summary(pool_sizes),
            "reachable_visitors": pool_summary(reachable_pool_sizes),
        },
    }


def study():
    reference = json.loads(MISS_REPORT.read_bytes())
    return {
        "role": "July and August 2015 returning-visitor development coverage diagnostic",
        "miss_reference": MISS_REPORT.relative_to(ROOT).as_posix(),
        "rules": {
            "population": "One observation per monthly returning visitor from the prior product-page top-ten misses. Require an in-catalog seed, at least one different in-catalog target and no direct pair to any different target at the observed next timestamp.",
            "graph": "All positive undirected single-seed C1 co-session pairs from training strictly before the scored month. The two edges may come from different sessions.",
            "reachable": "At least one distinct third product is a direct neighbor of both the seed and an actual in-catalog target. For tied next-view items, count distinct bridges to the best-supported single target.",
            "candidate_count": "Count distinct products reachable through any neighbor, excluding the seed and all direct neighbors. Ignore the observed target when generating this pool. No popularity fill or ten-item truncation. Weight each visitor once; use the usual median and the nearest-rank 90th percentile.",
        },
        "months": {
            "2015-07": compare_month("2015-07", july_study, JULY_REPORT, reference["months"]["2015-07"]),
            "2015-08": compare_month("2015-08", august_study, AUGUST_REPORT, reference["months"]["2015-08"]),
        },
        "limits": "Retrospective reachability in selected misses. This is not a ranking or an observed top-ten gain. July contributes to August training.",
        "homepage_default": "original browse popularity", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="recompute and verify the published aggregate")
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Recomputed two-hop coverage differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, row in report["months"].items():
        print(f"{month}: {row['reachable']}/{row['scoped_visitors']} reachable through a shared neighbor")


if __name__ == "__main__":
    main()
