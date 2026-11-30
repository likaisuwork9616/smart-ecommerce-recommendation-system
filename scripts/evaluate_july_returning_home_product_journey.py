"""Repeat the August two-view development backtest with July returners and a pre-July model."""
import argparse
from contextlib import closing
import json
import sqlite3

from scripts.evaluate_august_returning_home import returning_visitors
from scripts.evaluate_august_returning_home_product_journey import (
    JOURNEY_MONTHS, OUTPUT as AUGUST_JOURNEY, next_development_view, score,
)
from scripts.evaluate_cart_recommendations import CONTRACT, DB, ROOT, TOP_K, WINDOWS
from scripts.evaluate_july_returning_home_paired_slots import OUTPUT as JULY_HOME
from scripts.evaluate_returning_home_rank10_promotion import OUTPUT as PROMOTION_REPORT, PROMOTED, ROSTER
from scripts.fit_july_returning_home import fit_model
from scripts.score_recommendation_acceptance import window_ms


OUTPUT = ROOT / "reports/mainline/recommendation_july_returning_home_product_journey_20261130.json"
JOINT = "joint_top_ten_candidate_vs_original_popularity"
FIRST = "first_at_one_and_second_at_ten_promotion_vs_original_co_browse_slot"


def july_product_top_ten(model, seed):
    if seed not in model.model.support:
        return ()
    # The homepage adapter returns only positive pairs. The underlying single-seed
    # ranker also fills from training popularity, as the product page does in August.
    items = model.rank(model.model.audit["end_ms"], [seed])["ids"]
    if len(items) != TOP_K or len(set(items)) != TOP_K:
        raise ValueError("Expected ten distinct July product-page recommendations")
    return tuple(items)


def study(*, score_journeys=score):
    previous = json.loads(JULY_HOME.read_bytes())
    promotion = json.loads(PROMOTION_REPORT.read_bytes())["months"]["2015-07"]
    scope = previous["utc_windows_start_inclusive_end_exclusive"]
    windows = {key: window_ms(bounds) for key, bounds in scope.items()}
    role, start, end = JOURNEY_MONTHS["july"]
    if (scope != promotion["utc_windows_start_inclusive_end_exclusive"]
            or windows["train"] != (WINDOWS["train"][0], start)
            or windows["validation"] != (start, end)
            or windows["warmup"][1] != windows["train"][0]):
        raise ValueError("Development windows differ from the archived July study")

    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        popular, model, training = fit_model(db, windows["train"])
        if training != previous["training"]:
            raise ValueError("Pre-July popular ranking or C1 fit differs from the frozen study")
        visitors = returning_visitors(db, windows, scoring_role=role)
        results = score_journeys(visitors, popular, model,
                                 lambda visitor, first: next_development_view(db, visitor, first, "july"),
                                 month="july", product_lookup=july_product_top_ten)
    if (results["returning_visitors"] != previous["july_cohort"]["returning_with_view"]
            or results[ROSTER] != previous[ROSTER] or results[ROSTER] != promotion[ROSTER]
            or results["unslotted_home_paired_best_ranks_sha256"] != previous["unslotted_paired_best_ranks_sha256"]
            or results[PROMOTED] != promotion[PROMOTED]):
        raise ValueError("July visitor roster or paired homepage ranks differ from the archived studies")

    august = json.loads(AUGUST_JOURNEY.read_bytes())
    return {
        "role": "2015-07 retrospective development backtest",
        "utc_windows_start_inclusive_end_exclusive": scope,
        "event_ledger_roles": previous["event_ledger_roles"], "contract": CONTRACT,
        "homepage_reports": [path.relative_to(ROOT).as_posix() for path in (JULY_HOME, PROMOTION_REPORT)],
        "training": training,
        "rules": {
            "roster": "One July view from each returning visitor; use only pre-July history for the homepage seed.",
            "partition_in_order": "Multiple distinct first items; no later July view; next view over 30 minutes later; eligible.",
            "second_target": "All distinct items at the next strictly later qualified July view time within 30 minutes (inclusive). Keep repeats and do not skip any view.",
            "homepages": "Original pre-July popularity, co-browse with popular fill and last-view slot, and the same list with the last-view item moved from tenth to first only if at tenth.",
            "product": "A single pre-July C1 seed for every homepage arm, using positive pairs then pre-July popular fill. Out-of-training-catalog first items remain in the denominator with an empty product list.",
            "metrics": "The same visitor-level joint top-ten and joint homepage-rank-one/product-top-ten scoring as August. The conditional second-step denominator is the number of first-step hits on that particular arm.",
        },
        **results,
        "august_comparison": {
            "report": AUGUST_JOURNEY.relative_to(ROOT).as_posix(),
            "eligible_two_view_visitors": august["cohort_partition"]["eligible_two_view_visitors"],
            "joint_top_ten_net": august[JOINT]["net"],
            "joint_home_first_product_top_ten_promotion_net": august[FIRST]["net"],
            "joint_top_ten_net_positive_in_both_months": min(august[JOINT]["net"], results[JOINT]["net"]) > 0,
            "joint_first_promotion_net_positive_in_both_months": min(august[FIRST]["net"], results[FIRST]["net"]) > 0,
        },
        "limits": "July and August are development cohorts. July contributed to the August training period. These are matches to recorded views, with no homepage exposure, referral or conversion attribution.",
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
            raise SystemExit("Two-step counts differ from the published July report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{result['returning_visitors']:,} July returners, "
          f"{result['cohort_partition']['eligible_two_view_visitors']:,} eligible journeys; "
          f"joint top-ten net {result[JOINT]['net']:+,}, joint first-position net {result[FIRST]['net']:+,}")


if __name__ == "__main__":
    main()
