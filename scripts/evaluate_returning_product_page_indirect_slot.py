"""Backtest replacing only the tenth product-page seat with a two-hop neighbor."""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json

from scripts.c1_demo_model import POPULARITY, read_counts
from scripts.evaluate_august_returning_home_product_journey import (
    OUTPUT as AUGUST_REPORT, paired_outcomes, score, study as august_study,
)
from scripts.evaluate_cart_popular_fill import first_hit, summarize
from scripts.evaluate_cart_recommendations import ROOT, TOP_K, digest_row
from scripts.evaluate_july_returning_home_product_journey import OUTPUT as JULY_REPORT, study as july_study
from scripts.evaluate_returning_product_page_indirect_pairs import OUTPUT as COVERAGE_REPORT


OUTPUT = ROOT / "reports/mainline/recommendation_returning_product_page_indirect_slot_20261130.json"
SOURCES = ("direct_co_browse", "popularity_fill")


def replace_tenth(seed, original, neighbors, views, *, inspect_fill_choice=None):
    """Choose using training data alone. Neighbors are sets of distinct positive-pair items."""
    if not original:
        return original
    if len(original) != TOP_K or len(set(original)) != TOP_K:
        raise ValueError("Expected a full distinct baseline top ten or an empty list")
    direct = neighbors(seed)
    bridges = Counter()
    for item in direct:
        bridges.update(neighbors(item))
    for excluded in direct.union(original, {seed}):
        bridges.pop(excluded, None)
    if not bridges:
        return original
    replacement = min(bridges, key=lambda item: (-bridges[item], -views[item], int(item)))
    if inspect_fill_choice is not None and original[-1] not in direct:
        inspect_fill_choice(seed, replacement, bridges, views)
    return (*original[:-1], replacement)


def compare_month(month, replay, journey_path, previous, *, observe_slots=None, inspect_fill_choice=None):
    baseline_ranks = []
    candidate_ranks = []
    pairs = Counter()
    actions = Counter()
    replaced = {source: Counter() for source in SOURCES}
    paired_slots = hashlib.sha256()

    def audit_score(visitors, popular, model, next_view, **kwargs):
        if month == "2015-07":
            views = model.p0
            lookup = lambda item: model.neighbors.get(item, ())
        else:
            # The August replay verifies the full training counts and edge file against release hashes.
            views = read_counts(ROOT / POPULARITY, "count")
            lookup = model.ranked_pairs

        @lru_cache(maxsize=None)
        def neighbors(item):
            return {other for other, count in lookup(item) if count > 0}

        @lru_cache(maxsize=None)
        def candidate(seed, original):
            return replace_tenth(seed, original, neighbors, views, inspect_fill_choice=inspect_fill_choice)

        def record(visitor, seed, targets, home_rank, original):
            ranking = candidate(seed, original)
            before = first_hit(original, targets)
            after = first_hit(ranking, targets)
            source = None
            if original:
                source = "direct_co_browse" if original[-1] in neighbors(seed) else "popularity_fill"
            if observe_slots is not None:
                observe_slots(visitor, seed, targets, source, original, ranking, before, after)
            paired = (before is not None, after is not None)
            pairs[paired] += 1
            baseline_ranks.append(before)
            candidate_ranks.append(after)
            if ranking != original:
                actions["changed"] += 1
                replaced[source][paired] += 1
            elif original:
                actions["no_eligible_indirect_candidate"] += 1
            else:
                actions["outside_training_catalog"] += 1
            if before != after and {before, after} != {None, TOP_K}:
                raise ValueError("A changed best rank must be a tenth-seat gain or loss")
            digest_row(paired_slots, [visitor, seed, original[-1] if original else None,
                                      ranking[-1] if ranking else None, before, after])

        return score(visitors, popular, model, next_view, product_audit=record, **kwargs)

    journey = replay(score_journeys=audit_score)
    baseline = summarize(baseline_ranks)
    candidate = summarize(candidate_ranks)
    comparison = paired_outcomes(pairs)
    roster_key = "eligible_two_view_roster_sha256"
    n = len(baseline_ranks)
    if (journey != json.loads(journey_path.read_bytes()) or journey[roster_key] != previous[roster_key]
            or n != previous["eligible_two_view_visitors"] or n != journey["cohort_partition"]["eligible_two_view_visitors"]
            or baseline["hit_queries"] != journey["product_page"]["hits_at_10"]
            or n - baseline["hit_queries"] != previous["original_product_page_misses"]
            or actions["outside_training_catalog"] != journey["product_page"]["outside_training_catalog"]
            or actions.total() != n or sum(c.total() for c in replaced.values()) != actions["changed"]
            or candidate["hit_queries"] - baseline["hit_queries"] != comparison["net"]):
        raise ValueError(f"{month} paired results do not reconcile with the original journey and coverage reports")
    return {
        "journey_reference": journey_path.relative_to(ROOT).as_posix(), roster_key: journey[roster_key],
        "utc_windows_start_inclusive_end_exclusive": journey["utc_windows_start_inclusive_end_exclusive"],
        "eligible_visitors": n, "paired_rank_ten_and_first_hits_sha256": paired_slots.hexdigest(),
        "slot_actions": {key: actions[key] for key in
                         ("changed", "no_eligible_indirect_candidate", "outside_training_catalog")},
        "baseline": baseline, "candidate": candidate, "paired": comparison,
        "hit_rate_at_10_delta": comparison["net"] / n,
        "mrr_at_10_delta": comparison["net"] / (TOP_K * n),
        "changed_by_displaced_source": {
            source: {"visitors": counts.total(), **paired_outcomes(counts)} for source, counts in replaced.items()
        },
    }


def study():
    previous = json.loads(COVERAGE_REPORT.read_bytes())
    return {
        "role": "July and August 2015 paired returning-visitor product-page development backtests",
        "coverage_reference": COVERAGE_REPORT.relative_to(ROOT).as_posix(),
        "rules": {
            "population": "One result for every eligible two-view returning visitor, regardless of homepage hit, original product-page hit, or previous reachability. The targets are all items at the next view time within 30 minutes.",
            "baseline": "Original single-seed product-page C1 with training popularity fill. An untrained first item yields no list in either arm.",
            "candidate": "Use the frozen positive undirected training pairs from before the scored month. Count distinct common neighbors per two-hop product, excluding the seed, all direct neighbors and the entire original top ten. Sort by count descending, training views descending and numeric item ID ascending. Replace only seat ten with the first candidate, keeping the original list if none exists.",
            "metrics": "Hit@10 and MRR@10 use all eligible visitors. Score the earliest rank of any actual target, or zero reciprocal rank for a miss. A change in best rank is exactly a tenth-seat gain or loss.",
            "paired_digest": "For each visitor in replay order hash [visitor, seed, original seat ten, new seat ten, original first hit, new first hit] as compact JSON lines. Missing values are null.",
        },
        "months": {
            "2015-07": compare_month("2015-07", july_study, JULY_REPORT, previous["months"]["2015-07"]),
            "2015-08": compare_month("2015-08", august_study, AUGUST_REPORT, previous["months"]["2015-08"]),
        },
        "limits": "Offline next-view matches. July contributes to August training; both months have been inspected.",
        "homepage_default": "original browse popularity", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="recompute and compare the published aggregate")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Recomputed paired product-page results differ from the published report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, row in result["months"].items():
        print(f"{month}: {row['eligible_visitors']} visitors, {row['slot_actions']['changed']} changed seats, "
              f"{row['baseline']['hit_queries']} -> {row['candidate']['hit_queries']} hits")


if __name__ == "__main__":
    main()
