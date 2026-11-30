"""Describe the items responsible for fill-only tenth-seat gains on two development rosters."""
import argparse
from collections import Counter
import json

from scripts.evaluate_cart_recommendations import ROOT
from scripts.evaluate_returning_product_page_indirect_fill_slot import OUTPUT as SLOT_REPORT, study as replay


OUTPUT = ROOT / "reports/mainline/recommendation_returning_product_page_fill_gain_concentration_20261130.json"
MONTHS = ("2015-07", "2015-08")


def summarize(pairs, aliases):
    targets = Counter()
    seeds = set()
    for (seed, target), count in pairs.items():
        targets[target] += count
        seeds.add(seed)
    gains = targets.total()
    frequencies = sorted(targets.values(), reverse=True)
    largest = max(frequencies, default=0)
    top_three = sum(frequencies[:3])
    histogram = Counter(frequencies)
    return {
        "gains": gains, "distinct_target_items": len(targets), "distinct_seed_items": len(seeds),
        "distinct_seed_target_pairs": len(pairs), "largest_pair_gains": max(pairs.values(), default=0),
        "number_of_targets_by_gain_count": {str(n): histogram[n] for n in sorted(histogram)},
        "leading_targets": sorted(aliases[item] for item, count in targets.items() if count == largest),
        "largest_target_gains": largest, "largest_target_share": largest / gains if gains else None,
        "top_three_target_gains": top_three, "top_three_target_share": top_three / gains if gains else None,
    }


def gain_aliases(items):
    return {item: f"P{index:02d}" for index, item in enumerate(sorted(items, key=int), 1)}


def describe(monthly_pairs):
    pooled = monthly_pairs[MONTHS[0]] + monthly_pairs[MONTHS[1]]
    aliases = gain_aliases({item for pair in pooled for item in pair})
    # Group only the two endpoints of each gain, with the same aliases in both months.
    seeds_by_target = {}
    for month, pairs in monthly_pairs.items():
        for (seed, target), count in pairs.items():
            per_month = seeds_by_target.setdefault(aliases[target], {m: {} for m in MONTHS})
            per_month[month][aliases[seed]] = count
    targets = []
    shared = []
    for item, sources in sorted(seeds_by_target.items()):
        counts = {month: sum(sources[month].values()) for month in MONTHS}
        if all(counts.values()):
            shared.append(item)
        targets.append({"target": item, "gains_by_month": counts,
                        "seed_gain_counts_by_month": {m: dict(sorted(sources[m].items())) for m in MONTHS}})
    return {
        "months": {m: summarize(monthly_pairs[m], aliases) for m in MONTHS},
        "pooled_visitor_months": summarize(pooled, aliases),
        "targets_present_in_both_months": shared, "targets": targets,
    }


def study(*, on_change=None):
    pairs = {month: Counter() for month in MONTHS}

    def on_gain(month, seed, target):
        pairs[month][seed, target] += 1

    previous = replay(on_gain=on_gain, on_change=on_change)
    if previous != json.loads(SLOT_REPORT.read_bytes()):
        raise ValueError("Fill-only replay differs from its archived three-arm report")
    result = describe(pairs)
    for month, row in result["months"].items():
        original = previous["months"][month]
        if row["gains"] != original["paired_vs_baseline"]["candidate_only_gained"]:
            raise ValueError(f"{month} item gains do not reconcile with original-vs-fill-only scoring")
        row.update({key: original[key] for key in (
            "utc_windows_start_inclusive_end_exclusive", "eligible_visitors", "eligible_two_view_roster_sha256",
            "three_rank_tens_and_first_hits_sha256",
        )})
        row["changed_visitors"] = original["slot_actions"]["replaced_popularity_fill"]
    return {
        "role": "July and August 2015 retrospective development gain concentration",
        "reference": SLOT_REPORT.relative_to(ROOT).as_posix(),
        "rules": {
            "gain": "One visitor per month whose original product list missed and whose fill-only policy hit. Attribute to the inserted tenth item matching the next timestamp, including when multiple actual items tied.",
            "aliases": "Report-local P labels index the numerically sorted union of seeds and successful target items in both months, identically across roles and months.",
            "shares": "Denominator is gained visitor-months in the specified scope. Count all tied leaders; the top-three total uses at most three distinct items, independent of ties.",
            "pooling": "The pooled count adds visitor-months; the same visitor may occur in both development rosters. Monthly product aliases can be compared directly.",
        }, **result, "formal_acceptance": "pending independent roster", "formal_scored_visitors": 0,
        "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="recompute and compare the published aggregate")
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Recomputed gain concentration differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, row in report["months"].items():
        print(f"{month}: {row['gains']} gains across {row['distinct_target_items']} target items")


if __name__ == "__main__":
    main()
