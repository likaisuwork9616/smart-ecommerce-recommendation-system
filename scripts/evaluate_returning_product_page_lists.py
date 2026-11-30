"""Compare popularity and C1 on the same product page after a fixed returning homepage."""
import argparse
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import json

from scripts.evaluate_august_returning_home_product_journey import (
    FRONT, OUTPUT as AUGUST_REPORT, paired_outcomes, rate, score, study as august_study,
)
from scripts.evaluate_august_returning_home_slot import hit_rate_interval
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import ROOT, TOP_K
from scripts.evaluate_july_returning_home_product_journey import OUTPUT as JULY_REPORT, study as july_study
from scripts.evaluate_returning_home_rank10_promotion import PROMOTED, ROSTER


OUTPUT = ROOT / "reports/mainline/recommendation_returning_product_page_lists_20261130.json"
SCOPES = {"product_only": None, "homepage_top_ten_and_product": TOP_K, "homepage_first_and_product": 1}


@dataclass(frozen=True)
class ProductVisit:
    visitor: str
    home_rank: int | None
    popular_hit: bool
    other_popular_hit: bool
    candidate_hit_source: str | None


def visit(visitor, seed, targets, home_rank, candidate, popularity, shared_items):
    # An unsupported first view cannot open either product list. It still counts.
    if not candidate:
        return ProductVisit(visitor, home_rank, False, False, None)
    baseline = popularity[:TOP_K]
    other_items = [item for item in popularity if item != seed][:TOP_K]
    rank = first_hit(candidate, targets)
    source = None
    if rank is not None:
        item = candidate[rank - 1]
        if item in shared_items(seed):
            source = "co_browse"
        elif item in baseline:
            source = "popularity_fill"
        else:
            raise ValueError("Candidate hit has neither a training pair nor a popularity-fill source")
    return ProductVisit(visitor, home_rank, first_hit(baseline, targets) is not None,
                        first_hit(other_items, targets) is not None, source)


def summarize(visits, home_cutoff):
    pairs, sensitivity, gains_by_source = Counter(), Counter(), Counter()
    clusters = {}
    reached = 0
    for row in visits:
        at_home = home_cutoff is None or (row.home_rank is not None and row.home_rank <= home_cutoff)
        reached += at_home
        popular_hit = at_home and row.popular_hit
        candidate_hit = at_home and row.candidate_hit_source is not None
        pairs[popular_hit, candidate_hit] += 1
        sensitivity[at_home and row.other_popular_hit, candidate_hit] += 1
        if candidate_hit and not popular_hit:
            gains_by_source[row.candidate_hit_source] += 1
        clusters[row.visitor] = (1, int(candidate_hit) - int(popular_hit))
    n = len(visits)
    if len(clusters) != n:
        raise ValueError("Expected one eligible journey per visitor")
    changes = paired_outcomes(pairs)
    popular = changes["both"] + changes["baseline_only_lost"]
    candidate = changes["both"] + changes["candidate_only_gained"]
    other_popular = sensitivity[True, True] + sensitivity[True, False]
    return {
        "eligible_visitors": n, "visitors_meeting_homepage_condition": reached,
        "popular_hits": popular, "co_browse_hits": candidate, "paired_changes": changes,
        "all_eligible_hit_rates": {"popular": rate(popular, n), "co_browse": rate(candidate, n),
                                   "delta": rate(candidate - popular, n)},
        "conditional_product_hit_rates": {"denominator": reached, "popular": rate(popular, reached),
                                          "co_browse": rate(candidate, reached)},
        "all_eligible_paired_interval": hit_rate_interval(clusters),
        "candidate_only_first_matching_seat_source": {
            k: gains_by_source[k] for k in ("co_browse", "popularity_fill")
        },
        "popularity_excluding_current_item": {
            "popular_hits": other_popular, "co_browse_hits": candidate, "paired_changes": paired_outcomes(sensitivity),
        },
    }


def compare_month(month, replay, archive_path):
    archive = json.loads(archive_path.read_bytes())
    visits = []
    self_in_popular = 0

    def score_products(visitors, popular, model, next_view, **kwargs):
        # Retain the eleventh item to fill the sensitivity baseline after removing
        # a current product that was in the original ten.
        if month == "2015-07":
            popularity = list(model.fallback[:TOP_K + 1])
        else:
            popularity = [row["item_id"] for row in model.search(limit=TOP_K + 1)]
        if (popularity[:TOP_K] != list(popular) or len(popularity) != TOP_K + 1
                or len(set(popularity)) != len(popularity)):
            raise ValueError("Product popularity differs from the verified monthly top ten")

        @lru_cache(maxsize=None)
        def shared_items(seed):
            return {row["item_id"] for row in model.recommend(seed)["recommendations"]
                    if row["source"] == "cooccurrence"}

        def audit(visitor, seed, targets, home_rank, candidate):
            nonlocal self_in_popular
            self_in_popular += bool(candidate) and seed in popular
            visits.append(visit(visitor, seed, targets, home_rank, candidate, popularity, shared_items))

        return score(visitors, popular, model, next_view, **kwargs, product_audit=audit)

    if replay(score_journeys=score_products) != archive:
        raise ValueError(f"{month} source journey counts, ranks or roster changed")
    scopes = {name: summarize(visits, cutoff) for name, cutoff in SCOPES.items()}
    home = archive["homepage_arms"][FRONT]
    eligible = archive["cohort_partition"]["eligible_two_view_visitors"]
    expected = {
        "product_only": (eligible, archive["product_page"]["hits_at_10"]),
        "homepage_top_ten_and_product": (home["first_hits_at_10"], home["both_hits_at_10"]),
        "homepage_first_and_product": (home["first_hits_at_1"], home["first_at_1_and_second_at_10"]),
    }
    for name, (reached, hits) in expected.items():
        group = scopes[name]
        if (group["eligible_visitors"], group["visitors_meeting_homepage_condition"],
                group["co_browse_hits"]) != (eligible, reached, hits):
            raise ValueError(f"{month}/{name} product-page cohort or C1 hits differ from the prior replay")
    return {
        "journey_reference": archive_path.relative_to(ROOT).as_posix(),
        "utc_windows_start_inclusive_end_exclusive": archive["utc_windows_start_inclusive_end_exclusive"],
        "returning_visitors": archive["returning_visitors"], "eligible_visitors": eligible,
        "both_product_lists_available": archive["product_page"]["with_top_ten"],
        "outside_training_catalog": archive["product_page"]["outside_training_catalog"],
        "repeat_only_next_view": archive["product_page"]["repeat_only_next_view"],
        "popular_lists_containing_current_item": self_in_popular,
        "candidate_lists_containing_current_item": archive["product_page"]["recommendation_list_contains_seed"],
        ROSTER: archive[ROSTER], PROMOTED: archive[PROMOTED],
        "eligible_two_view_roster_sha256": archive["eligible_two_view_roster_sha256"], "comparisons": scopes,
    }


def study():
    return {
        "role": "July and August 2015 returning-visitor development backtests",
        "rules": {
            "cohort": "One eligible two-view journey per visitor from the frozen monthly replay. Includes repeats and out-of-catalog seeds. No ranking is served for an unknown first product in either arm.",
            "homepage": "Hold co-browse with popular fill and the last-view slot fixed, moving the last-view item to first only when it was tenth.",
            "product_lists": "Baseline is the unmodified monthly training popularity top ten. Candidate is the frozen single-item product page with positive training co-browse pairs first, then popularity fill. Both use the same observed first-view product.",
            "sensitivity": "Remove the current item from popularity and take the next item in the same order to keep ten; keep the candidate unchanged.",
            "gain_source": "For candidate-only hits, classify the first matching candidate seat by its actual training pair or popularity-fill source. A visitor counts once even with multiple target items.",
            "denominators": "Joint hit rates and paired visitor bootstrap intervals include every eligible journey, with zeros for homepage misses. Conditional rates divide by those meeting the fixed homepage condition, including product catalog misses.",
        },
        "months": {"2015-07": compare_month("2015-07", july_study, JULY_REPORT),
                   "2015-08": compare_month("2015-08", august_study, AUGUST_REPORT)},
        "limits": "Offline match to successive views without recommendation exposure or referral. July was used to train the August model.",
        "homepage_default": "original browse popularity", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="recompute both months and compare the public aggregate")
    args = parser.parse_args()
    results = study()
    if args.check:
        if results != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Fixed-home product-page comparison differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, row in results["months"].items():
        print(month, {name: arm["paired_changes"]["net"] for name, arm in row["comparisons"].items()})


if __name__ == "__main__":
    main()
