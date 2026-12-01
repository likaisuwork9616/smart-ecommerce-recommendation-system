"""Compare replacing only a popularity-filled tenth seat to both frozen product-page lists."""
import argparse
from collections import Counter
import hashlib
import json

from scripts.evaluate_august_returning_home_product_journey import paired_outcomes
from scripts.evaluate_cart_popular_fill import first_hit, summarize
from scripts.evaluate_cart_recommendations import ROOT, TOP_K, digest_row
from scripts.evaluate_returning_product_page_indirect_slot import (
    AUGUST_REPORT, COVERAGE_REPORT, JULY_REPORT, OUTPUT as UNRESTRICTED_REPORT,
    august_study, compare_month as replay_unrestricted, july_study,
)


OUTPUT = ROOT / "reports/mainline/recommendation_returning_product_page_indirect_fill_slot_20261130.json"
ACTIONS = ("kept_direct_tenth", "replaced_popularity_fill", "no_candidate_for_popularity_fill", "outside_training_catalog")


def fill_only_ranking(source, original, unrestricted):
    """Decide from the original tenth seat's training source before looking at targets."""
    if source == "popularity_fill":
        return unrestricted
    return original


def comparison(pairs):
    changes = paired_outcomes(pairs)
    n = pairs.total()
    return {**changes, "hit_rate_at_10_delta": changes["net"] / n,
            "mrr_at_10_delta": changes["net"] / (TOP_K * n)}


def compare_month(month, replay, journey_path, coverage, archived, *, on_gain=None, on_change=None,
                  inspect_fill_choice=None):
    actions = Counter()
    versus_baseline = Counter()
    versus_unrestricted = Counter()
    candidate_ranks = []
    slots = hashlib.sha256()

    def observe(visitor, seed, targets, source, original, unrestricted, baseline_rank, unrestricted_rank):
        guarded = fill_only_ranking(source, original, unrestricted)
        guarded_rank = first_hit(guarded, targets)
        if not original:
            actions["outside_training_catalog"] += 1
        elif source == "direct_co_browse":
            actions["kept_direct_tenth"] += 1
        elif guarded != original:
            actions["replaced_popularity_fill"] += 1
            if on_change is not None:
                on_change(month, seed, guarded[-1], guarded[-1] in targets, baseline_rank, guarded_rank)
        else:
            actions["no_candidate_for_popularity_fill"] += 1
        for rank in (baseline_rank, unrestricted_rank):
            if rank != guarded_rank and {rank, guarded_rank} != {None, TOP_K}:
                raise ValueError("Only the tenth seat may change a visitor's first hit")
        if on_gain is not None and baseline_rank is None and guarded_rank is not None:
            if source != "popularity_fill" or guarded_rank != TOP_K or guarded[-1] not in targets:
                raise ValueError("Expected the newly inserted fill-only tenth seat to match an actual target")
            on_gain(month, seed, guarded[-1])
        versus_baseline[baseline_rank is not None, guarded_rank is not None] += 1
        versus_unrestricted[unrestricted_rank is not None, guarded_rank is not None] += 1
        candidate_ranks.append(guarded_rank)
        seats = [ranking[-1] if ranking else None for ranking in (original, unrestricted, guarded)]
        digest_row(slots, [visitor, seed, source, *seats, baseline_rank, unrestricted_rank, guarded_rank])

    prior = replay_unrestricted(month, replay, journey_path, coverage, observe_slots=observe,
                                inspect_fill_choice=inspect_fill_choice)
    if prior != archived:
        raise ValueError(f"{month} original unrestricted-seat replay differs from the archived report")
    n = prior["eligible_visitors"]
    candidate = summarize(candidate_ranks)
    baseline = prior["baseline"]
    unrestricted = prior["candidate"]
    vs_baseline = comparison(versus_baseline)
    vs_unrestricted = comparison(versus_unrestricted)
    fill = prior["changed_by_displaced_source"]["popularity_fill"]
    direct = prior["changed_by_displaced_source"]["direct_co_browse"]
    if (len(candidate_ranks) != n or actions.total() != n
            or actions["outside_training_catalog"] != prior["slot_actions"]["outside_training_catalog"]
            or actions["replaced_popularity_fill"] != fill["visitors"]
            or vs_baseline["candidate_only_gained"] != fill["candidate_only_gained"]
            or vs_baseline["baseline_only_lost"] != fill["baseline_only_lost"]
            or vs_unrestricted["candidate_only_gained"] != direct["baseline_only_lost"]
            or vs_unrestricted["baseline_only_lost"] != direct["candidate_only_gained"]
            or candidate["hit_queries"] != baseline["hit_queries"] + vs_baseline["net"]
            or candidate["hit_queries"] != unrestricted["hit_queries"] + vs_unrestricted["net"]):
        raise ValueError(f"{month} conditional policy results disagree with the paired source attribution")
    return {
        "utc_windows_start_inclusive_end_exclusive": prior["utc_windows_start_inclusive_end_exclusive"],
        "eligible_visitors": n, "eligible_two_view_roster_sha256": prior["eligible_two_view_roster_sha256"],
        "unrestricted_paired_rank_ten_and_first_hits_sha256": prior["paired_rank_ten_and_first_hits_sha256"],
        "three_rank_tens_and_first_hits_sha256": slots.hexdigest(),
        "slot_actions": {action: actions[action] for action in ACTIONS},
        "baseline": baseline, "unrestricted": unrestricted, "candidate": candidate,
        "paired_vs_baseline": vs_baseline, "paired_vs_unrestricted": vs_unrestricted,
    }


def study(*, on_gain=None, on_change=None):
    coverage = json.loads(COVERAGE_REPORT.read_bytes())["months"]
    prior = json.loads(UNRESTRICTED_REPORT.read_bytes())["months"]
    return {
        "role": "July and August 2015 returning-visitor product-page development backtests",
        "unrestricted_reference": UNRESTRICTED_REPORT.relative_to(ROOT).as_posix(),
        "rules": {
            "population": "Every eligible returning visitor in the original monthly two-view roster, including unsupported seeds and unchanged lists. One observation per visitor per month.",
            "policy": "Use the unrestricted two-hop candidate only when the original tenth product came from popularity fill. Keep a direct tenth, an empty list or a filled seat without an eligible candidate. The first nine seats always stay fixed.",
            "candidate_order": "Exclude the seed, its direct neighbors and the original full ten. Sort by distinct common training neighbors descending, training views descending and numeric item ID ascending.",
            "comparisons": "Both paired comparisons use the fill-only policy as the candidate. Score the earliest match to any actual next-view item within 30 minutes. An empty list scores zero.",
            "three_way_digest": "In original roster order hash compact JSON lines [visitor, seed, original tenth source, original tenth, unrestricted tenth, fill-only tenth, original first hit, unrestricted first hit, fill-only first hit]. Missing values are null.",
        },
        "months": {month: compare_month(month, replay, path, coverage[month], prior[month],
                                        on_gain=on_gain, on_change=on_change)
                   for month, replay, path in (("2015-07", july_study, JULY_REPORT), ("2015-08", august_study, AUGUST_REPORT))},
        "limits": "This source-specific rule follows inspection of these same development months. July contributes to the August training graph. No independent acceptance roster has been scored.",
        "homepage_default": "original browse popularity", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="recompute both months and verify the published aggregate")
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Recomputed fill-only tenth-seat results differ from the published report")
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, row in report["months"].items():
        print(f"{month}: {row['slot_actions']['replaced_popularity_fill']} changed, "
              f"{row['baseline']['hit_queries']} -> {row['candidate']['hit_queries']} hits")


if __name__ == "__main__":
    main()
