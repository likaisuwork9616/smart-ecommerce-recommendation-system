"""Evaluate a single fixed daily seed-category refresh against query-time and monthly refreshes."""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json

from scripts.audit_retailrocket_cart_support import ROOT
from scripts.evaluate_august_returning_home_product_journey import rate
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_monthly_category_snapshot import OUTPUT as MONTHLY_REPORT, study as replay_snapshots
from scripts.evaluate_single_product_category_fill import PairedQueries, category_policies


OUTPUT = ROOT / "reports/mainline/recommendation_daily_category_snapshot_20261201.json"
DAY_MS = 86_400_000


def utc_midnight(timestamp):
    return timestamp - timestamp % DAY_MS


class DailyGroup:
    def __init__(self):
        self.against_query = PairedQueries()
        self.against_month = PairedQueries()
        self.hits = Counter()
        self.counts = Counter()
        self.day_keys = set()
        self.month_keys = set()

    def add(self, visitor, seed, day, consulted, month_category, day_category, query_category,
            as_of, monthly, daily, before, month_rank, day_rank):
        self.against_query.add(visitor, before, day_rank, as_of != daily)
        self.against_month.add(visitor, month_rank, day_rank, monthly != daily)
        self.hits[before is not None, month_rank is not None, day_rank is not None] += 1
        self.counts["same_month_and_query_list"] += monthly == as_of
        self.counts["same_day_and_query_list"] += daily == as_of
        self.counts["same_month_and_query_category"] += month_category == query_category
        self.counts["same_day_and_query_category"] += day_category == query_category
        if consulted:
            self.counts["consulted"] += 1
            self.counts["same_month_and_query_category_consulted"] += month_category == query_category
            self.counts["same_day_and_query_category_consulted"] += day_category == query_category
            self.day_keys.add((seed, day))
            self.month_keys.add(seed)

    def report(self, previous):
        original = previous["snapshot_vs_query_time"]
        daily = self.against_query.report()
        month = self.against_month.report()
        queries = original["scored_queries"]
        consulted = self.counts["consulted"]
        if (daily["scored_queries"] != queries or month["scored_queries"] != queries
                or daily["distinct_visitors"] != original["distinct_visitors"]
                or daily["baseline"] != original["baseline"] or month["baseline"] != original["candidate"]
                or daily["candidate"] != month["candidate"] or consulted != previous["queries_where_ranking_consults_category"]
                or queries - self.counts["same_month_and_query_list"] != original["changed_rankings"]):
            raise ValueError("Daily comparison differs from the month-start or query-time reference scores")
        restored = self.hits[True, False, True]
        still_lost = self.hits[True, False, False]
        if (restored + still_lost != original["baseline_only_lost"]
                or self.hits[False, True, True] + self.hits[False, True, False] != original["candidate_only_gained"]
                or original["net_hits"] + month["net_hits"] != daily["net_hits"]
                or sum(self.hits.values()) != queries):
            raise ValueError("Three-clock hit counts do not reconcile")
        return {
            "queries": queries, "distinct_visitors": daily["distinct_visitors"],
            "month_list_equals_query_list": self.counts["same_month_and_query_list"],
            "day_list_equals_query_list": self.counts["same_day_and_query_list"],
            "month_list_agreement_rate": rate(self.counts["same_month_and_query_list"], queries),
            "day_list_agreement_rate": rate(self.counts["same_day_and_query_list"], queries),
            "month_category_equals_query_category": self.counts["same_month_and_query_category"],
            "day_category_equals_query_category": self.counts["same_day_and_query_category"],
            "cache_keys_where_category_is_used": {
                "queries": consulted, "distinct_month_seed_keys": len(self.month_keys),
                "distinct_day_seed_keys": len(self.day_keys), "repeated_daily_lookups_avoided": consulted - len(self.day_keys),
                "share_of_queries_reusing_daily_key": rate(consulted - len(self.day_keys), consulted),
                "monthly_category_agreement_rate": rate(self.counts["same_month_and_query_category_consulted"], consulted),
                "daily_category_agreement_rate": rate(self.counts["same_day_and_query_category_consulted"], consulted),
            },
            "monthly_vs_query_time_hit_gap": original["net_hits"],
            "daily_vs_query_time": daily, "daily_vs_month_start": month,
            "monthly_losses_relative_to_query_time": {
                "total": original["baseline_only_lost"], "recovered_by_daily": restored, "still_lost_in_daily": still_lost,
                "recovered_share": rate(restored, restored + still_lost),
                "new_losses_among_previous_shared_hits": self.hits[True, True, False],
            },
            "monthly_gains_relative_to_query_time": {
                "total": original["candidate_only_gained"], "retained_by_daily": self.hits[False, True, True],
                "dropped_in_daily": self.hits[False, True, False], "new_daily_only_hits": self.hits[False, False, True],
            },
        }


class DailyAudit:
    def __init__(self, popular, by_category, category_lookup):
        self.popular = popular
        self.by_category = by_category
        self.day_category = lru_cache(maxsize=None)(category_lookup)
        self.groups = {scope: DailyGroup() for scope in ("all", "cold", "warm")}
        self.signature = hashlib.sha256()

    def observe(self, visitor, timestamp, seed, targets, original, clocks):
        direct, month_category, query_category, as_of, monthly, before, month_rank = clocks
        day = utc_midnight(timestamp)
        category = self.day_category(seed, day)
        consulted = direct < TOP_K
        if not consulted or category == query_category:
            daily, day_rank = as_of, before
        elif category == month_category:
            daily, day_rank = monthly, month_rank
        else:
            rankings, _ = category_policies(seed, original, direct, category, self.popular, self.by_category)
            daily = rankings[-1]
            day_rank = first_hit(daily, targets)
        digest_row(self.signature, [visitor, timestamp, seed, targets, direct, month_category, category, query_category,
                                   as_of, monthly, daily, before, month_rank, day_rank])
        for key in ("all", "warm" if original else "cold"):
            self.groups[key].add(visitor, seed, day, consulted, month_category, category, query_category,
                                 as_of, monthly, daily, before, month_rank, day_rank)

    def report(self, previous):
        return {
            "single_page_roster_sha256": previous["single_page_roster_sha256"],
            "query_time_four_arm_sha256": previous["replayed_query_time_four_arm_sha256"],
            "monthly_snapshot_comparison_sha256": previous["paired_categories_rankings_and_first_hits_sha256"],
            "three_clocks_categories_rankings_and_first_hits_sha256": self.signature.hexdigest(),
            "scopes": {scope: group.report(previous["scopes"][scope]) for scope, group in self.groups.items()},
        }


def study():
    archive = json.loads(MONTHLY_REPORT.read_bytes())
    audits = {}

    def observer_factory(month, db, popular, by_category):
        audit = DailyAudit(popular, by_category, lambda seed, cutoff: category_as_of(db, seed, cutoff)[0])
        audits[month] = audit
        return audit.observe

    if replay_snapshots(observer_factory=observer_factory) != archive:
        raise ValueError("The original monthly-versus-query-time replay changed")
    return {
        "role": "June, July and August 2015 retrospective development comparison of a daily UTC seed-category refresh",
        "reference": MONTHLY_REPORT.relative_to(ROOT).as_posix(),
        "rules": {
            "daily": "The seed category is the latest valid version strictly before UTC midnight starting the query "
                     "day. At an exact midnight query that same instant is the exclusive cutoff. Missing/invalid, "
                     "conflicting or orphan latest versions remain unknown; never use a later or older replacement.",
            "fixed": "Only the seed-category clock changes. All item candidates, categories, popularity and "
                     "co-view prefixes remain frozen at their monthly fit and use the same four-arm W ranking.",
            "recovery": "Restored monthly losses count individual queries hit by query-time W, missed by monthly "
                        "W and hit again by daily W. Net daily-minus-monthly hits also count all other gains and losses.",
            "cache": "When the ranker consults a category, count each distinct (seed, UTC day) once, including "
                     "unknown categories. Full directly supported C1 lists need no category lookup. Key reuse "
                     "estimates saved lookups for a retained per-day cache, not measured latency or throughput.",
            "metrics": "Both comparisons use the original labelled queries including repeats. Within each month "
                       "and scope bootstrap whole visitors 2,000 times and keep all their queries for HR and MRR.",
        },
        "months": {month: audit.report(archive["months"][month]) for month, audit in audits.items()},
        "limits": "Event and snapshot timestamps are historical; actual delivery time, exposure and online impacts "
                  "are unavailable. Formal acceptance is pending an independent roster.",
        "product_default": "existing C1 browse list", "formal_acceptance": "pending independent roster",
        "formal_scored_queries": 0,
        "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Daily category snapshot differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, data in result["months"].items():
        score = data["scopes"]["all"]
        print(month, "net hits vs query time", score["daily_vs_query_time"]["net_hits"],
              "vs month start", score["daily_vs_month_start"]["net_hits"])


if __name__ == "__main__":
    main()
