"""Replay the tenth-to-first adoption rules on July, August and synthetic rosters."""
import argparse
import json
from math import isclose

from scripts.evaluate_august_returning_home_paired_slots import study as august_study
from scripts.evaluate_cart_recommendations import ROOT
from scripts.evaluate_july_returning_home_paired_slots import study as july_study
from scripts.evaluate_returning_home_promotion_by_recency import (
    GROUP_ROSTER, OUTPUT as RECENCY, score_development_month,
)
from scripts.evaluate_returning_home_rank10_promotion import ARMS, ORIGINAL, OUTPUT as PROMOTION, PROMOTED, ROSTER
from scripts.returning_home_promotion_acceptance_boundary_cases import synthetic_cases
from scripts.score_returning_home_promotion_acceptance import POLICY_COMMIT, score_promotion


OUTPUT = ROOT / "reports/mainline/recommendation_returning_home_promotion_acceptance_development_20261130.json"
WINDOWS_FIELD = "utc_windows_start_inclusive_end_exclusive"


def check_population(actual, scored, hits, mrr):
    if actual["scored_visitors"] != scored or actual["hits_at_1"] != hits:
        raise ValueError("Visitor count or paired first-place counts differ from the development report")
    hit_delta = 100 * hits["net"] / scored
    if not isclose(actual["hit_at_1_delta_percentage_points"], hit_delta, rel_tol=0, abs_tol=1e-12):
        raise ValueError("First-place net change per visitor differs from the development report")
    units = actual["reciprocal_rank_units"]
    if units["scale"] != 2520:
        raise ValueError("Expected exact rank weights in units of 1/2520")
    for version in ("before", "after"):
        # Archived MRR is stored as a double. Its precision separates consecutive integer
        # totals for both development rosters, including the larger August population.
        expected_units = mrr[version] * scored * 2520
        if not isclose(units[version], expected_units, rel_tol=0, abs_tol=1e-6):
            raise ValueError(f"{version} exact reciprocal-rank total differs from the archive")
    for metric in ("before", "after", "delta"):
        if not isclose(actual["mrr_at_10"][metric], mrr[metric], rel_tol=0, abs_tol=1e-14):
            raise ValueError(f"MRR@10 {metric} differs from the development report")


def replay(month, whole, recency, study_month):
    result = score_development_month(month, recency[WINDOWS_FIELD], study_month, score_promotion)
    scored = result["overall"]["scored_visitors"]
    for archived in (whole, recency):
        if scored != archived["scored_visitors"]:
            raise ValueError(f"{month} roster size differs from the development report")
        for field in (ROSTER, ORIGINAL, PROMOTED, WINDOWS_FIELD):
            if result[field] != archived[field]:
                raise ValueError(f"{month} roster, ranks or cutoffs differ in {field}")
    if result[GROUP_ROSTER] != recency[GROUP_ROSTER] or result["groups"] != recency["groups"]:
        raise ValueError(f"{month} recency assignment or band metrics differ from the development report")
    if result["arms"] != whole["arms"]:
        raise ValueError(f"{month} whole-roster metrics differ from the development report")
    distant = recency["groups"]["over_30_days"]
    acceptance = result["promotion_acceptance"]
    for arm in ARMS:
        all_visitors, over_30 = whole["arms"][arm], distant["arms"][arm]
        check_population(acceptance[arm]["overall"], scored, all_visitors["hits_at_k"]["1"], all_visitors["mrr_at_10"])
        check_population(acceptance[arm]["over_30_days"], distant["scored_visitors"],
                         over_30["hits_at_1"], over_30["mrr_at_10"])
        if acceptance[arm]["all_gates_pass"] is not True or acceptance[arm]["decision"] != "adopt_promotion":
            raise ValueError(f"{month} {arm} differs from the four published development thresholds")
    return {
        WINDOWS_FIELD: result[WINDOWS_FIELD],
        "scored_visitors": scored, "over_30_days_visitors": distant["scored_visitors"],
        ROSTER: result[ROSTER], ORIGINAL: result[ORIGINAL],
        PROMOTED: result[PROMOTED], GROUP_ROSTER: result[GROUP_ROSTER],
        "promotion_acceptance": acceptance,
    }


def study():
    whole = json.loads(PROMOTION.read_bytes())["months"]
    recency = json.loads(RECENCY.read_bytes())["months"]
    return {
        "role": "July and August 2015 development replays and synthetic gate checks",
        "policy": "docs/HOME_RETURNING_VISITOR_ACCEPTANCE.md#rank10-promotion-gates",
        "policy_commit": POLICY_COMMIT,
        "development_references": [path.relative_to(ROOT).as_posix() for path in (PROMOTION, RECENCY)],
        "arms": {
            "baseline": "popularity with last-view slot",
            "candidate": "co-browse with popular fill and last-view slot",
        },
        "months": {month: replay(month, whole[month], recency[month], study_month)
                   for month, study_month in (("2015-07", july_study), ("2015-08", august_study))},
        "synthetic_boundaries": synthetic_cases(),
        "homepage_default": "original browse popularity", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="rebuild and compare with the published report")
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Promotion acceptance replay differs from the published development report")
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, row in report["months"].items():
        print(f"{month}: {row['scored_visitors']:,} total, {row['over_30_days_visitors']:,} over 30 days; "
              "both arms meet the four development thresholds")


if __name__ == "__main__":
    main()
