"""Explain missed product-page predictions on the July and August two-view rosters."""
import argparse
from collections import Counter
from functools import lru_cache
import json

from scripts.c1_demo_model import order_single_item_pairs
from scripts.evaluate_august_returning_home_product_journey import (
    OUTPUT as AUGUST_REPORT, rate, score, study as august_study,
)
from scripts.evaluate_cart_recommendations import ROOT, TOP_K
from scripts.evaluate_july_returning_home_product_journey import OUTPUT as JULY_REPORT, study as july_study
from scripts.evaluate_returning_product_page_lists import OUTPUT as PRODUCT_REPORT


OUTPUT = ROOT / "reports/mainline/recommendation_returning_product_page_misses_20261130.json"
REPEAT = "repeat_only"
NO_LIST = "different_target_seed_outside_catalog"
NO_PAIR = "different_targets_without_pair_for_supported_seed"
BELOW_TEN = "best_paired_target_below_top_ten"
CAUSES = (REPEAT, NO_LIST, NO_PAIR, BELOW_TEN)


def classify_miss(seed, targets, candidate, pair_ranks, in_catalog):
    """For a missed next timestamp return one cause, target coverage or best pair rank."""
    others = targets - {seed}
    if not others:
        return REPEAT, None, None
    if not candidate:
        return NO_LIST, None, None

    ranks = pair_ranks(seed)
    # All available paired seats must precede any popularity-fill seats.
    for rank, item in enumerate(candidate[:min(TOP_K, len(ranks))], 1):
        if ranks.get(item) != rank:
            raise ValueError("Full training-pair ranking disagrees with the frozen product list")
    best = min((ranks[item] for item in others if item in ranks), default=None)
    if best is not None:
        if best <= TOP_K:
            raise ValueError("A missed target appears in the first ten training pairs")
        return BELOW_TEN, None, best
    coverage = "at_least_one_target_in_catalog" if any(map(in_catalog, others)) else "all_targets_outside_catalog"
    return NO_PAIR, coverage, None


def compare_month(month, replay, archive_path, reference):
    causes = Counter()
    target_coverage = Counter()
    ranks = Counter()
    counts = Counter()

    def audit_score(visitors, popular, model, next_view, **kwargs):
        @lru_cache(maxsize=None)
        def pair_ranks(seed):
            if month == "2015-07":
                pairs = order_single_item_pairs(model.neighbors.get(seed, ()), model.p0)
            else:
                pairs = model.ranked_pairs(seed)
            return {item: rank for rank, (item, _) in enumerate(pairs, 1)}

        @lru_cache(maxsize=None)
        def in_catalog(item):
            if month == "2015-07":
                return item in model.model.support
            match = model.search(item, limit=1)
            return bool(match and match[0]["item_id"] == item)

        def record(visitor, seed, targets, home_rank, candidate):
            counts["eligible"] += 1
            if not targets or bool(candidate) != in_catalog(seed):
                raise ValueError("Inconsistent two-view target set or product-page coverage")
            if not targets.isdisjoint(candidate):
                counts["hits"] += 1
                return
            cause, coverage, best = classify_miss(seed, targets, candidate, pair_ranks, in_catalog)
            causes[cause] += 1
            if coverage:
                target_coverage[coverage] += 1
            if best is not None:
                ranks[best] += 1
            counts["repeat_only_with_unknown_seed"] += cause == REPEAT and not candidate
            counts["multiple_target_items"] += len(targets) > 1
            counts["seed_and_other_targets"] += seed in targets and len(targets) > 1

        return score(visitors, popular, model, next_view, **kwargs, product_audit=record)

    actual = replay(score_journeys=audit_score)
    if actual != json.loads(archive_path.read_bytes()):
        raise ValueError(f"{month} source journey differs from its published report")
    roster_key = "eligible_two_view_roster_sha256"
    misses = causes.total()
    unsupported = causes[NO_LIST] + counts["repeat_only_with_unknown_seed"]
    if (actual[roster_key] != reference[roster_key] or counts["eligible"] != reference["eligible_visitors"]
            or counts["hits"] != reference["comparisons"]["product_only"]["co_browse_hits"]
            or counts["hits"] + misses != counts["eligible"] or unsupported != reference["outside_training_catalog"]
            or target_coverage.total() != causes[NO_PAIR] or ranks.total() != causes[BELOW_TEN]):
        raise ValueError(f"{month} miss categories do not reconcile with the fixed product-page comparison")
    unpaired = causes[NO_LIST] + causes[NO_PAIR]
    return {
        "journey_reference": archive_path.relative_to(ROOT).as_posix(), roster_key: actual[roster_key],
        "utc_windows_start_inclusive_end_exclusive": actual["utc_windows_start_inclusive_end_exclusive"],
        "eligible_visitors": counts["eligible"], "co_browse_hits": counts["hits"], "misses": misses,
        "miss_causes": {key: {"visitors": causes[key], "share_of_misses": rate(causes[key], misses)} for key in CAUSES},
        "different_target_no_observed_pair_including_unknown_seed": {
            "visitors": unpaired, "share_of_misses": rate(unpaired, misses),
        },
        "no_pair_for_supported_seed": {key: target_coverage[key] for key in
                                       ("at_least_one_target_in_catalog", "all_targets_outside_catalog")},
        "best_paired_target_ranks": {
            "11_to_20": sum(n for rank, n in ranks.items() if rank <= 20),
            "21_to_50": sum(n for rank, n in ranks.items() if 20 < rank <= 50),
            "over_50": sum(n for rank, n in ranks.items() if rank > 50),
            "minimum": min(ranks, default=None), "maximum": max(ranks, default=None),
        },
        "overlapping_miss_counts": {
            "outside_catalog_seed": unsupported,
            "repeat_only_with_unknown_seed": counts["repeat_only_with_unknown_seed"],
            "multiple_target_items": counts["multiple_target_items"],
            "seed_and_other_targets": counts["seed_and_other_targets"],
        },
    }


def study():
    reference = json.loads(PRODUCT_REPORT.read_bytes())
    return {
        "role": "July and August 2015 returning-visitor development backtests",
        "product_reference": PRODUCT_REPORT.relative_to(ROOT).as_posix(),
        "rules": {
            "denominator": "One missed C1 product-page prediction per eligible returning visitor, regardless of the homepage rank.",
            "target": "All distinct items at the first strictly later view within 30 minutes in the same month. Any top-ten match is a hit.",
            "priority": "Repeat only; otherwise unsupported seed with no list; otherwise any paired different target below ten; otherwise no training pair to any different target.",
            "pair_rank": "Full positive training-neighbor list for the seed: shared training sessions descending, training views descending, then numeric item ID ascending. Use the earliest rank among all different targets.",
        },
        "months": {
            "2015-07": compare_month("2015-07", july_study, JULY_REPORT, reference["months"]["2015-07"]),
            "2015-08": compare_month("2015-08", august_study, AUGUST_REPORT, reference["months"]["2015-08"]),
        },
        "limits": "Offline next-view matches. July contributes to August training. No exposure or referral attribution.",
        "homepage_default": "original browse popularity", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="recompute and verify the published breakdown")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Recomputed miss breakdown differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, row in result["months"].items():
        print(month, row["misses"], {key: value["visitors"] for key, value in row["miss_causes"].items()})


if __name__ == "__main__":
    main()
