"""Match two successive August views to the returning homepage and product rankings."""
import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import sqlite3

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.c1_demo_model import C1DemoModel, RELEASE
from scripts.evaluate_august_home_browse import load_study_inputs
from scripts.evaluate_august_returning_home import OUTPUT as HOME_REPORT, candidate_ranking, returning_visitors
from scripts.evaluate_august_returning_home_paired_slots import slotted
from scripts.evaluate_august_returning_home_slot import hit_rate_interval
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import CONTRACT, DB, ROOT, TOP_K, WINDOWS, digest_row
from scripts.evaluate_returning_home_rank10_promotion import (
    OUTPUT as PROMOTION_REPORT, PROMOTED, ROSTER, promote_rank_ten,
)
from scripts.fit_july_returning_home import JULY_CUTOFF_MS


OUTPUT = ROOT / "reports/mainline/recommendation_august_returning_home_product_journey_20261130.json"
BASE = "original_popularity"
SLOT = "co_browse_last_view_slot"
FRONT = "co_browse_rank_ten_promoted"


JOURNEY_MONTHS = {
    "june": ("train", 1433116800000, JULY_CUTOFF_MS),
    "july": ("train", JULY_CUTOFF_MS, WINDOWS["validation"][0]),
    "august": ("validation", *WINDOWS["validation"]),
}


def next_development_view(db, visitor, first, month):
    """Collect the next distinct view time and all its items, bounded to one development month."""
    role, start, end = JOURNEY_MONTHS[month]
    if not start <= first < end:
        raise ValueError("First view must fall in the selected development month")
    rows = db.execute("""
        SELECT t, i FROM qualified
        WHERE role=? AND v=? AND e='view' AND t>=? AND t<? AND t=(
            SELECT MIN(t) FROM qualified
            WHERE role=? AND v=? AND e='view' AND t>? AND t<?
        )
    """, (role, visitor, start, end, role, visitor, first, end))
    first_row = rows.fetchone()
    if first_row is None:
        return None
    return first_row[0], {first_row[1], *(row[1] for row in rows)}


def next_august_view(db, visitor, first):
    return next_development_view(db, visitor, first, "august")


def product_top_ten(model, seed):
    # The product page serves frozen C1 recommendations only for trained items.
    match = model.search(seed, limit=1)
    if not match or match[0]["item_id"] != seed:
        return ()
    rows = model.recommend(seed)["recommendations"]
    items = tuple(row["item_id"] for row in rows)
    if len(items) != TOP_K or len(set(items)) != TOP_K:
        raise ValueError("Expected ten distinct product-page recommendations")
    return items


def rate(numerator, denominator):
    return numerator / denominator if denominator else None


def paired_outcomes(pairs):
    both = pairs[True, True]
    gained = pairs[False, True]
    lost = pairs[True, False]
    return {"both": both, "candidate_only_gained": gained, "baseline_only_lost": lost,
            "neither": pairs[False, False], "net": gained - lost}


def score(visitors, popular, model, next_view, *, month="august", product_lookup=product_top_ten,
          product_audit=None):
    @lru_cache(maxsize=None)
    def home_lists(seed):
        _, shared, _ = candidate_ranking(seed, popular, model)
        shared_slot, _ = slotted(shared, seed)
        popular_slot, _ = slotted(popular, seed)
        return shared, shared_slot, promote_rank_ten(shared_slot, seed), promote_rank_ten(popular_slot, seed)

    @lru_cache(maxsize=None)
    def detail_ranking(seed):
        return product_lookup(model, seed)

    roster, original, promoted, two_view_roster = (hashlib.sha256() for _ in range(4))
    no_later_view = f"no_later_{month}_view"
    cohort = dict.fromkeys(("multiple_first_items", no_later_view,
                            "next_view_after_30_minutes", "eligible_two_view_visitors"), 0)
    homes = {arm: Counter() for arm in (BASE, SLOT, FRONT)}
    detail = dict.fromkeys(("with_top_ten", "outside_training_catalog", "hits_at_10",
                            "multiple_next_items", "next_items_contain_seed", "repeat_only_next_view",
                            "recommendation_list_contains_seed"), 0)
    joint_pairs, promotion_pairs, clusters = Counter(), Counter(), {}
    seen = set()
    for visitor, _, prior, first, targets in visitors:
        if visitor in seen or not targets:
            raise ValueError("Expected one nonempty first-view record per visitor")
        seen.add(visitor)
        shared, shared_slot, shared_front, popular_front = home_lists(prior)
        home_ranks = {BASE: first_hit(popular, targets), SLOT: first_hit(shared_slot, targets),
                      FRONT: first_hit(shared_front, targets)}
        record = [visitor, first, sorted(targets, key=int)]
        digest_row(roster, record)
        digest_row(original, [*record, home_ranks[BASE], first_hit(shared, targets)])
        digest_row(promoted, [*record, first_hit(popular_front, targets), home_ranks[FRONT]])
        for arm, rank in home_ranks.items():
            homes[arm]["all_first_view_hits_at_10"] += rank is not None
        if (home_ranks[SLOT] is None) != (home_ranks[FRONT] is None):
            raise ValueError("Rank-ten promotion changed top-ten membership")

        if len(targets) > 1:
            cohort["multiple_first_items"] += 1
            continue
        successor = next_view(visitor, first)
        if successor is None:
            cohort[no_later_view] += 1
            continue
        when, items = successor
        if when <= first or not items:
            raise ValueError("Expected a nonempty next view strictly after the first")
        if when - first > GAP_MS:
            cohort["next_view_after_30_minutes"] += 1
            continue
        cohort["eligible_two_view_visitors"] += 1
        seed, = targets
        digest_row(two_view_roster, [visitor, first, seed, when, sorted(items, key=int)])
        product_items = detail_ranking(seed)
        if product_audit is not None:
            product_audit(visitor, seed, items, home_ranks[FRONT], product_items)
        second_hit = first_hit(product_items, items) is not None
        detail["with_top_ten"] += bool(product_items)
        detail["outside_training_catalog"] += not product_items
        detail["hits_at_10"] += second_hit
        detail["multiple_next_items"] += len(items) > 1
        detail["next_items_contain_seed"] += seed in items
        detail["repeat_only_next_view"] += items == {seed}
        detail["recommendation_list_contains_seed"] += seed in product_items
        for arm, rank in home_ranks.items():
            homes[arm]["first_hits_at_10"] += rank is not None
            homes[arm]["first_hits_at_1"] += rank == 1
            homes[arm]["both_hits_at_10"] += rank is not None and second_hit
            homes[arm]["first_at_1_and_second_at_10"] += rank == 1 and second_hit
        baseline_hit = home_ranks[BASE] is not None and second_hit
        candidate_hit = home_ranks[FRONT] is not None and second_hit
        joint_pairs[baseline_hit, candidate_hit] += 1
        promotion_pairs[home_ranks[SLOT] == 1 and second_hit, home_ranks[FRONT] == 1 and second_hit] += 1
        clusters[visitor] = (1, int(candidate_hit) - int(baseline_hit))

    eligible = cohort["eligible_two_view_visitors"]
    steps = {}
    for arm, counts in homes.items():
        steps[arm] = {
            "all_first_view_hits_at_10": counts["all_first_view_hits_at_10"],
            "first_hits_at_10": counts["first_hits_at_10"],
            "first_hit_rate_at_10": rate(counts["first_hits_at_10"], eligible),
            "both_hits_at_10": counts["both_hits_at_10"],
            "both_hit_rate_at_10": rate(counts["both_hits_at_10"], eligible),
            "second_hit_rate_given_first_hit_at_10": rate(counts["both_hits_at_10"], counts["first_hits_at_10"]),
            "first_hits_at_1": counts["first_hits_at_1"],
            "first_at_1_and_second_at_10": counts["first_at_1_and_second_at_10"],
        }
    return {
        "returning_visitors": len(seen), "cohort_partition": cohort, "homepage_arms": steps,
        "product_page": {**detail, "hit_rate_over_eligible": rate(detail["hits_at_10"], eligible)},
        "joint_top_ten_candidate_vs_original_popularity": paired_outcomes(joint_pairs),
        "joint_top_ten_paired_interval": hit_rate_interval(clusters),
        "first_at_one_and_second_at_ten_promotion_vs_original_co_browse_slot": paired_outcomes(promotion_pairs),
        ROSTER: roster.hexdigest(), "unslotted_home_paired_best_ranks_sha256": original.hexdigest(),
        PROMOTED: promoted.hexdigest(), "eligible_two_view_roster_sha256": two_view_roster.hexdigest(),
    }


def study(*, score_journeys=score):
    ranking, scope, windows = load_study_inputs()
    popular = [item for item, _ in ranking]
    model = C1DemoModel.load(ROOT)
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        results = score_journeys(returning_visitors(db, windows), popular, model,
                                 lambda visitor, first: next_august_view(db, visitor, first))
    home = json.loads(HOME_REPORT.read_bytes())
    promotion = json.loads(PROMOTION_REPORT.read_bytes())["months"]["2015-08"]
    if (scope != home["utc_windows_start_inclusive_end_exclusive"] or
            results[ROSTER] != home[ROSTER] or results[ROSTER] != promotion[ROSTER] or
            results["unslotted_home_paired_best_ranks_sha256"] != home["paired_best_ranks_sha256"] or
            results[PROMOTED] != promotion[PROMOTED]):
        raise ValueError("Returning cohort or homepage rankings differ from the frozen August replay")
    return {
        "role": "2015-08 development backtest", "utc_windows_start_inclusive_end_exclusive": scope,
        "source_receipt": RELEASE, "contract": CONTRACT,
        "homepage_reports": [path.relative_to(ROOT).as_posix() for path in (HOME_REPORT, PROMOTION_REPORT)],
        "rules": {
            "roster": "Each observed returning visitor with an August view once; use the pre-August seed from the frozen returning-home roster.",
            "partition_in_order": "Multiple distinct first-view items, no strictly later August view, next view over 30 minutes later, or eligible. Count equal first-time copies of one item as one product.",
            "second_target": "All distinct items at the next qualified view timestamp in August; at most 30 minutes after the first, inclusive. Repeated items count. No later substitutes.",
            "homepages": "Original training popularity versus frozen co-browse with popular fill, last-view slot, then move the seed from tenth to first only when it is tenth. Also retain the co-browse order before promotion.",
            "product": "Both strategies use the same product-page C1 and popularity-fill top ten for the observed first item. An item outside the frozen training catalog yields no list and stays in the eligible denominator.",
            "metrics": "Among eligible visitors, both hits requires both observed steps to match. Conditional second-step rate divides both hits by first-step hits for that arm. Separately compare homepage rank one with the same product top ten.",
        },
        **results,
        "limits": "Offline overlap of two observed views. No page exposures, referrals, clicks on recommendations, or conversion effects observed. Public demo cards are illustrative; this backtest runs the underlying frozen model.",
        "homepage_default": "original browse popularity", "formal_acceptance": "pending independent roster",
        "new_model_fits": 0, "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="recompute and compare the published aggregate")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Two-step counts differ from the published August report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{result['returning_visitors']:,} returners, "
          f"{result['cohort_partition']['eligible_two_view_visitors']:,} eligible journeys; "
          f"joint top-ten net {result['joint_top_ten_candidate_vs_original_popularity']['net']:+,}")


if __name__ == "__main__":
    main()
