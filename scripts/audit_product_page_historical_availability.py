"""Audit strictly earlier available values on two frozen ten-item development rankings."""
import argparse
from bisect import bisect_left
from collections import Counter
from functools import lru_cache
import hashlib
import json

from scripts.audit_retailrocket_cart_support import ROOT
from scripts.evaluate_august_returning_home_product_journey import rate
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import TOP_K, digest_row
from scripts.evaluate_june_single_product_category_fill import OUTPUT as JUNE
from scripts.evaluate_monthly_category_snapshot import OUTPUT as MONTHLY, study as replay
from scripts.evaluate_single_product_category_fill import OUTPUT as LATER, SOURCES, PairedQueries, category_policies


OUTPUT = ROOT / "reports/mainline/recommendation_product_page_historical_availability_20261201.json"
ENDS = {"2015-06": 1435708800000, "2015-07": 1438387200000, "2015-08": 1441065600000}
ARMS = ("global_on_cold", "category_on_cold_and_warm")
VALUES = {"known_one": 1, "known_zero": 0, "unknown": None}


def available_value(state, value, orphan):
    if orphan:
        raise ValueError("The Stage 8 orphan flag applies only to categoryid")
    return int(value) if state == "known" and value in ("0", "1") else None


def availability_lookup(db, month_end):
    if not 0 < month_end <= ENDS["2015-08"]:
        raise ValueError("The latest permitted development boundary is the end of August")

    @lru_cache(maxsize=None)
    def history(item):
        rows = db.execute("""
            SELECT t,state,value,orphan FROM versions
            WHERE i=? AND p='available' AND t<? ORDER BY t
        """, (item, month_end))
        times, values = [], []
        for timestamp, state, value, orphan in rows:
            times.append(timestamp)
            values.append(available_value(state, value, orphan))
        return times, values

    def at(item, before):
        if before >= month_end:
            raise ValueError("Availability query outside the development window")
        times, values = history(item)
        position = bisect_left(times, before) - 1
        return values[position] if position >= 0 else None

    return at


@lru_cache(maxsize=None)
def seat_sources(direct, category):
    if not 0 <= direct <= direct + category <= TOP_K:
        raise ValueError("Direct and category seats exceed the frozen ten positions")
    return (SOURCES[0],) * direct + (SOURCES[1],) * category + (SOURCES[2],) * (TOP_K - direct - category)


def source_matrix(counter):
    return {source: {name: counter[source, value] for name, value in VALUES.items()} for source in SOURCES}


def filtered_hit(items, flags, targets):
    """Retain unknown seats and stable order; the first survivor can be a different target."""
    kept = tuple(i for i, flag in enumerate(flags) if flag != 0)
    for rank, i in enumerate(kept, 1):
        if items[i] in targets:
            return rank, i
    return None, None


class AvailabilityGroup:
    def __init__(self):
        self.pair = PairedQueries()
        self.seats = Counter()
        self.before_hits = Counter()
        self.after_hits = Counter()
        self.remaining = Counter()
        self.ones = Counter()
        self.first_zero_rescued = 0

    def add(self, visitor, labels, known_ones, kept, before, after, survivor_index):
        self.seats.update(labels)
        self.ones[known_ones] += 1
        self.remaining[kept] += 1
        self.pair.add(visitor, before, after, kept < TOP_K)
        if before is not None:
            original_hit = labels[before - 1]
            self.before_hits[original_hit] += 1
            if original_hit[1] == 0 and after is not None:
                self.first_zero_rescued += 1
        if after is not None:
            self.after_hits[labels[survivor_index]] += 1

    def report(self, reference):
        pair = self.pair.report()
        n = pair["scored_queries"]
        remaining = sum(k * count for k, count in self.remaining.items())
        ones = sum(k * count for k, count in self.ones.items())
        first_zeros = sum(self.before_hits[source, 0] for source in SOURCES)
        if (pair["baseline"]["hits_at_10"] != reference["hits"]
                or pair["baseline"]["mrr_at_10"] != reference["mrr_at_10"] or reference["with_ten"] != n
                or any(sum(self.before_hits[source, v] for v in VALUES.values())
                       != reference["first_hit_by_source"][source] for source in SOURCES)
                or sum(self.seats.values()) != TOP_K * n or sum(self.after_hits.values()) != pair["candidate"]["hits_at_10"]
                or TOP_K * n - remaining != sum(self.seats[source, 0] for source in SOURCES)
                or ones != sum(self.seats[source, 1] for source in SOURCES)
                or sum(self.after_hits[source, 0] for source in SOURCES)
                or first_zeros != pair["baseline_only_lost"] + self.first_zero_rescued or pair["candidate_only_gained"]):
            raise ValueError("Available-state seats, first hits or reference scores do not reconcile")
        return {
            "queries": n, "seats_before": source_matrix(self.seats),
            "first_hits_before": source_matrix(self.before_hits), "first_hits_after": source_matrix(self.after_hits),
            "remaining_seats_histogram_zero_to_ten": [self.remaining[k] for k in range(TOP_K + 1)],
            "known_one_seats_histogram_zero_to_ten": [self.ones[k] for k in range(TOP_K + 1)],
            "coverage_before_ten": reference["with_ten"], "coverage_after_any": n - self.remaining[0],
            "coverage_after_ten": self.remaining[TOP_K], "coverage_after_any_rate": rate(n - self.remaining[0], n),
            "coverage_after_ten_rate": rate(self.remaining[TOP_K], n), "mean_remaining_seats": rate(remaining, n),
            "mean_known_one_seats": rate(ones, n),
            "original_zero_first_hits_preserved_by_other_target": self.first_zero_rescued,
            "removed_known_zero_vs_original": pair,
        }


class AvailabilityAudit:
    def __init__(self, popular, by_category, at):
        self.popular = popular
        self.by_category = by_category
        self.at = at
        self.groups = {scope: {arm: AvailabilityGroup() for arm in ARMS} for scope in ("all", "cold", "warm")}
        self.digest = hashlib.sha256()

    def observe(self, visitor, timestamp, seed, targets, original, clocks):
        direct, _, category, as_of, _, previous_rank, _ = clocks
        rankings, category_seats = category_policies(seed, original, direct, category, self.popular, self.by_category)
        old, same_category = rankings[1], rankings[-1]
        if same_category != as_of:
            raise ValueError("Replayed category ranking changed")
        availability = {item: self.at(item, timestamp) for item in set(old).union(same_category)}
        flags, old_ranks, filtered_ranks = [], [], []
        scope = "warm" if original else "cold"
        for arm, items, categories in zip(ARMS, (old, same_category), (0, category_seats), strict=True):
            values = tuple(availability[item] for item in items)
            labels = tuple(zip(seat_sources(direct, categories), values, strict=True))
            before = first_hit(items, targets)
            after, survivor_index = filtered_hit(items, values, targets)
            kept = TOP_K - values.count(0)
            known_ones = values.count(1)
            for group in ("all", scope):
                self.groups[group][arm].add(visitor, labels, known_ones, kept, before, after, survivor_index)
            flags.append(values)
            old_ranks.append(before)
            filtered_ranks.append(after)
        if previous_rank != old_ranks[-1]:
            raise ValueError("Category first hit differs from the frozen reference")
        digest_row(self.digest, [visitor, timestamp, seed, targets, direct, category_seats, old, same_category,
                                 *flags, old_ranks, filtered_ranks])

    def report(self, reference):
        result = {scope: {arm: group.report(reference["scopes"][scope]["arms"][arm]) for arm, group in arms.items()}
                  for scope, arms in self.groups.items()}
        return {
            "single_page_roster_sha256": reference["single_page_roster_sha256"],
            "frozen_four_arm_rankings_sha256": reference["fallback_rankings_first_hits_and_sources_sha256"],
            "paired_rankings_seat_states_and_first_hits_sha256": self.digest.hexdigest(), "scopes": result,
        }


def study():
    previous = {"2015-06": json.loads(JUNE.read_bytes())["june"], **json.loads(LATER.read_bytes())["months"]}
    frozen_snapshot = json.loads(MONTHLY.read_bytes())
    audits, inventory = {}, {}

    def make_audit(month, db, popular, by_category):
        month_end = ENDS[month]
        versions = Counter()
        for state, value, orphan, count in db.execute("""
            SELECT state,value,orphan,COUNT(*) FROM versions WHERE p='available' AND t<? GROUP BY state,value,orphan
        """, (month_end,)):
            versions[available_value(state, value, orphan)] += count
        inventory[month] = {name: versions[key] for name, key in VALUES.items()}
        audit = AvailabilityAudit(popular, by_category, availability_lookup(db, month_end))
        audits[month] = audit
        return audit.observe

    if replay(observer_factory=make_audit) != frozen_snapshot:
        raise ValueError("Underlying monthly and query-time reference replay changed")
    return {
        "role": "Retrospective historical available-state diagnosis on single-item product pages, June to August 2015",
        "references": [path.relative_to(ROOT).as_posix() for path in (JUNE, LATER, MONTHLY)],
        "rules": {
            "arms": "G serves the original C1 on warm items, global training popularity on cold items. W is the "
                    "frozen full category-fill policy using the seed category strictly before each query.",
            "clock": "On each recommended item take the latest available version strictly before the view. A "
                     "missing, conflicting or invalid latest version is unknown. The orphan flag belongs to categoryid.",
            "filter": "Delete only seats with a known 0. Keep unknowns, preserve order and leave holes unfilled "
                      "by other products. Re-evaluate the first remaining target against the entire next-view basket.",
            "denominator": "Retain all original queries for coverage, hit rate and MRR, including filtered-empty "
                           "lists, repeat-only targets and targets outside the catalogue. A seat counts once per list, "
                           "including the same product appearing on other queries.",
        },
        "cumulative_available_versions_strictly_before_month_end": inventory,
        "months": {month: audit.report(previous[month]) for month, audit in audits.items()},
        "limits": "Stage 8 v1 treats these compressed historical property snapshots as diagnostics. Version timestamps "
                  "do not measure continuous stock, purchase eligibility, source delivery time or actual exposure. "
                  "A recorded view can follow a known 0. Known 1 and retained seats (known 1 plus unknown) are distinct.",
        "product_default": "existing C1 browse list", "formal_acceptance": "pending independent roster",
        "formal_scored_queries": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Historical availability audit differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, record in result["months"].items():
        print(month, [record["scopes"]["all"][arm]["removed_known_zero_vs_original"]["net_hits"] for arm in ARMS])


if __name__ == "__main__":
    main()
