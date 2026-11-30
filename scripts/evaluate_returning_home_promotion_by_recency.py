"""Compare tenth-to-first last-view promotion by time since the last pre-month view."""
import argparse
from collections import Counter
from contextlib import closing
from functools import partial
import hashlib
import json
from math import isclose
import sqlite3

from scripts.evaluate_cart_recommendations import DB, ROOT, WINDOWS, digest_row
from scripts.evaluate_returning_home_rank10_promotion import (
    ARMS, ORIGINAL, OUTPUT as PREVIOUS, PROMOTED, ROSTER, august_study, july_study, score_visitors, summarize,
)
from scripts.score_recommendation_acceptance import window_ms


OUTPUT = ROOT / "reports/mainline/recommendation_returning_home_promotion_by_recency_20261130.json"
DAY_MS = 86_400_000
BANDS = ("within_7_days", "over_7_to_30_days", "over_30_days", "no_prior_view")
GROUP_ROSTER = "visitor_last_view_and_group_sha256"


def recency_band(month_start, last_view):
    if last_view is None:
        return "no_prior_view"
    gap = month_start - last_view
    if gap <= 0:
        raise ValueError("The prior view must be strictly before the month starts")
    if gap <= 7 * DAY_MS:
        return "within_7_days"
    if gap <= 30 * DAY_MS:
        return "over_7_to_30_days"
    return "over_30_days"


def last_view_before_month(db, visitor, windows):
    row = db.execute("""
        SELECT i, t FROM qualified WHERE v=? AND e='view' AND (
            (role='warmup' AND t>=? AND t<?) OR (role='train' AND t>=? AND t<?)
        ) ORDER BY t DESC, CAST(i AS INTEGER) ASC LIMIT 1
    """, (visitor, *windows["warmup"], *windows["train"])).fetchone()
    return row if row is not None else (None, None)


def arm_metrics(summary, promoted):
    return {
        "promoted_visitors": promoted, "hits_at_1": summary["hits_at_k"]["1"],
        "mrr_at_10": summary["mrr_at_10"],
    }


def score_grouped_ranks(visitors, popular, model, month_start, last_view_for):
    """Score once, retaining paired-rank counts for exact acceptance arithmetic."""
    pairs = {band: {arm: Counter() for arm in ARMS} for band in BANDS}
    counts, promotions, group_roster = Counter(), Counter(), hashlib.sha256()

    def audit(visitor, seed, old, new, promoted):
        prior_item, last_view = last_view_for(visitor)
        if prior_item != seed or (last_view is None) != (seed is None):
            raise ValueError("Prior view differs from the seed used to rank the homepage")
        band = recency_band(month_start, last_view)
        digest_row(group_roster, [visitor, seed, last_view, band])
        counts[band] += 1
        for arm in ARMS:
            pairs[band][arm][old[arm], new[arm]] += 1
            promotions[band, arm] += arm in promoted

    result = score_visitors(visitors, popular, model, rank_audit=audit)
    groups = {}
    for band in BANDS:
        groups[band] = {
            "scored_visitors": counts[band],
            "arms": {
                arm: arm_metrics(summarize(pairs[band][arm]), promotions[band, arm]) for arm in ARMS
            },
        }
    result["groups"] = groups
    result[GROUP_ROSTER] = group_roster.hexdigest()
    return result, pairs


def score_by_recency(visitors, popular, model, month_start, last_view_for):
    result, _ = score_grouped_ranks(visitors, popular, model, month_start, last_view_for)
    return result


def reconcile_groups(groups, archive):
    scored = archive["scored_visitors"]
    if sum(group["scored_visitors"] for group in groups.values()) != scored:
        raise ValueError("Recency groups do not partition the archived visitor roster")
    for arm in ARMS:
        original = archive["arms"][arm]
        if sum(group["arms"][arm]["promoted_visitors"] for group in groups.values()) != original["promoted_visitors"]:
            raise ValueError(f"{arm} recency groups differ from the archived promotion count")
        for key, expected in original["hits_at_k"]["1"].items():
            if sum(group["arms"][arm]["hits_at_1"][key] for group in groups.values()) != expected:
                raise ValueError(f"{arm} recency groups differ from the archived Hit@1 {key}")
        for key, expected in original["mrr_at_10"].items():
            weighted = sum(group["scored_visitors"] * group["arms"][arm]["mrr_at_10"][key]
                           for group in groups.values() if group["scored_visitors"]) / scored
            if not isclose(weighted, expected, rel_tol=0, abs_tol=1e-14):
                raise ValueError(f"{arm} recency groups differ from the archived MRR@10 {key}")


def score_development_month(month, scope, study_month, score):
    windows = {role: window_ms(bounds) for role, bounds in scope.items()}
    july = window_ms(("2015-07-01T00:00:00Z", "2015-08-01T00:00:00Z"))
    scoring_window = {"2015-07": july, "2015-08": WINDOWS["validation"]}[month]
    month_start = scoring_window[0]
    if windows != {"warmup": (1430611200000, WINDOWS["train"][0]),
                   "train": (WINDOWS["train"][0], month_start), "validation": scoring_window}:
        raise ValueError("Expected the frozen warmup, training and development windows")
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        last_view_for = partial(last_view_before_month, db, windows=windows)
        return study_month(score=partial(score, month_start=month_start, last_view_for=last_view_for))


def replay(month, archive, study_month):
    scope = archive["utc_windows_start_inclusive_end_exclusive"]
    result = score_development_month(month, scope, study_month, score_by_recency)
    for key in (ROSTER, ORIGINAL, PROMOTED, "arms", "utc_windows_start_inclusive_end_exclusive"):
        if result[key] != archive[key]:
            raise ValueError(f"{month} replay differs from archived rankings or roster: {key}")
    reconcile_groups(result["groups"], archive)
    return {
        "utc_windows_start_inclusive_end_exclusive": scope, "scored_visitors": archive["scored_visitors"],
        ROSTER: result[ROSTER], ORIGINAL: result[ORIGINAL], PROMOTED: result[PROMOTED],
        GROUP_ROSTER: result[GROUP_ROSTER], "groups": result["groups"],
    }


def study():
    archive = json.loads(PREVIOUS.read_bytes())
    return {
        "role": "July and August 2015 returning-visitor development backtests",
        "previous_report": PREVIOUS.relative_to(ROOT).as_posix(),
        "rules": {
            "clock": "Elapsed milliseconds from the visitor's last qualified warmup or training view to 00:00 UTC at the start of the scoring month. One day is exactly 86,400,000 ms. At a tied last-view timestamp, select the smallest numeric item ID.",
            "bands": "0 < gap <= 7 days; 7 < gap <= 30 days; gap > 30 days; separate group for returning visitors without a prior view.",
            "ranking": archive["rules"]["arms"] + " " + archive["rules"]["promotion"],
            "target": archive["rules"]["target"],
            "metrics": "A paired first-place gain or loss is based on the best rank among the first-view targets. MRR@10 is averaged over every scored visitor in the band, including zero for each miss.",
        },
        "months": {month: replay(month, archive["months"][month], study_month) for month, study_month in
                   (("2015-07", july_study), ("2015-08", august_study))},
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
            raise SystemExit("Recomputed recency groups differ from the report")
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, results in report["months"].items():
        counts = {band: group["scored_visitors"] for band, group in results["groups"].items()}
        print(month, counts)


if __name__ == "__main__":
    main()
