"""Compare month-start and query-time seed categories on the same three development rosters."""
import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import sqlite3

from scripts.audit_retailrocket_cart_support import DB, ROOT
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of, training_catalog
from scripts.evaluate_june_single_product_category_fill import OUTPUT as JUNE_REPORT, study as june_study
from scripts.evaluate_single_product_category_fill import OUTPUT as LATER_REPORT, PairedQueries, category_policies
from scripts.evaluate_single_product_next_view import MONTHS, OUTPUT as PAGE_REPORT, TRAIN_START, evaluate_month
from scripts.score_recommendation_acceptance import window_ms


OUTPUT = ROOT / "reports/mainline/recommendation_monthly_category_snapshot_20261201.json"
STATES = ("unknown_both", "became_known", "became_unknown", "changed_known_category", "same_known_category")


def transition(at_cutoff, at_query):
    if at_cutoff is None:
        return "unknown_both" if at_query is None else "became_known"
    if at_query is None:
        return "became_unknown"
    return "same_known_category" if at_cutoff == at_query else "changed_known_category"


class SnapshotAudit:
    def __init__(self, popular, by_category, categories_at_cutoff, query_category, direct_count):
        self.popular = popular
        self.by_category = by_category
        self.month_category = lru_cache(maxsize=None)(categories_at_cutoff)
        self.query_category = query_category
        self.direct_count = lru_cache(maxsize=None)(direct_count)
        self.pairs = {scope: PairedQueries() for scope in ("all", "cold", "warm")}
        self.transitions = {scope: Counter() for scope in self.pairs}
        self.consulted = {scope: Counter() for scope in self.pairs}
        self.old_digest = hashlib.sha256()
        self.new_digest = hashlib.sha256()

    def observe(self, visitor, timestamp, seed, targets, _, original):
        scope = "warm" if original else "cold"
        direct = self.direct_count(seed) if original else 0
        month_category = self.month_category(seed)
        query_category = self.query_category(seed, timestamp)
        state = transition(month_category, query_category)
        # Directly supported ten-item lists do not consult either category when ranking.
        consulted = direct < TOP_K
        original_category = query_category if consulted else None
        original_arms, seats = category_policies(seed, original, direct, original_category, self.popular, self.by_category)
        as_of = original_arms[-1]
        if consulted and month_category != query_category:
            monthly = category_policies(seed, original, direct, month_category, self.popular, self.by_category)[0][-1]
        else:
            monthly = as_of
        changed = as_of != monthly
        original_ranks = tuple(first_hit(arm, targets) for arm in original_arms)
        before = original_ranks[-1]
        after = first_hit(monthly, targets) if changed else before
        digest_row(self.old_digest, [visitor, timestamp, seed, targets, direct, original_category,
                                     *original_arms[1:], seats, original_ranks])
        digest_row(self.new_digest, [visitor, timestamp, seed, targets, direct, month_category, query_category,
                                     as_of, monthly, before, after])
        for group in ("all", scope):
            self.transitions[group][state] += 1
            if consulted:
                self.consulted[group][state] += 1
            self.pairs[group].add(visitor, before, after, changed)
        return direct, month_category, query_category, as_of, monthly, before, after

    def report(self, prior):
        if self.old_digest.hexdigest() != prior["fallback_rankings_first_hits_and_sources_sha256"]:
            raise ValueError("Query-time component rankings, seat sources or first hits differ from the frozen four arms")
        result = {}
        for scope, pair in self.pairs.items():
            previous = prior["scopes"][scope]
            counts = self.transitions[scope]
            consulted = self.consulted[scope]
            summary = pair.report()
            reference = previous["arms"]["category_on_cold_and_warm"]
            if (counts.total() != previous["queries"] or summary["scored_queries"] != counts.total()
                    or summary["distinct_visitors"] != previous["distinct_visitors"]
                    or consulted.total() != previous["query_category_consulted"]
                    or summary["baseline"]["hits_at_10"] != reference["hits"]
                    or summary["baseline"]["mrr_at_10"] != reference["mrr_at_10"]):
                raise ValueError(f"Query-time category cohort or scores differ on {scope} pages")
            result[scope] = {
                "category_transitions_from_month_start": {key: counts[key] for key in STATES},
                "queries_where_ranking_consults_category": consulted.total(),
                "transitions_where_ranking_consults_category": {key: consulted[key] for key in STATES},
                "unchanged_protected_direct_rankings": counts.total() - consulted.total(),
                "snapshot_vs_query_time": summary,
            }
        return {
            "single_page_roster_sha256": prior["single_page_roster_sha256"],
            "original_p0_c1_rankings_sha256": prior["original_p0_c1_rankings_sha256"],
            "replayed_query_time_four_arm_sha256": self.old_digest.hexdigest(),
            "paired_categories_rankings_and_first_hits_sha256": self.new_digest.hexdigest(), "scopes": result,
        }


def study(*, observer_factory=None):
    june_original = json.loads(JUNE_REPORT.read_bytes())
    previous = {"2015-06": june_original["june"], **json.loads(LATER_REPORT.read_bytes())["months"]}
    cutoffs = {"2015-06": window_ms(june_original["windows_utc_start_inclusive_end_exclusive"]["train"])[1],
               **{month: start for month, (_, start, _) in MONTHS.items()}}
    pages = json.loads(PAGE_REPORT.read_bytes())["months"]
    audits = {}

    def make_month_observer(month, db, training):
        start = cutoffs[month]
        items, popular, by_category, catalog_fit = training_catalog(db, (TRAIN_START, start))
        expected = previous[month]["training"]
        if month == "2015-06":
            expected = expected["category_popularity"]
        if (expected != catalog_fit or items.keys() != training.catalog
                or tuple(popular) != training.popularity[:len(popular)]):
            raise ValueError(f"{month} frozen candidate catalog, categories or popularity order changed")

        def category_at_cutoff(seed):
            # Cold items can have category snapshots even if they had no qualifying training views.
            return items[seed] if seed in items else category_as_of(db, seed, start)[0]

        audit = SnapshotAudit(popular, by_category, category_at_cutoff,
                              lambda seed, timestamp: category_as_of(db, seed, timestamp)[0], training.direct_count)
        audits[month] = audit
        if observer_factory is None:
            return audit.observe
        extra = observer_factory(month, db, popular, by_category)

        def observe(visitor, timestamp, seed, targets, popular_list, original):
            clocks = audit.observe(visitor, timestamp, seed, targets, popular_list, original)
            extra(visitor, timestamp, seed, targets, original, clocks)

        return observe

    months = {}
    if june_study(observer_factory=make_month_observer) != june_original:
        raise ValueError("June reconstruction differs from the earlier development report")
    months["2015-06"] = audits.pop("2015-06").report(previous["2015-06"])
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for month in MONTHS:
            if evaluate_month(db, month, observer_factory=make_month_observer) != pages[month]:
                raise ValueError(f"{month} single-product query roster or references changed")
            months[month] = audits.pop(month).report(previous[month])
    return {
        "role": "June, July and August 2015 retrospective single-product development comparison",
        "references": [path.relative_to(ROOT).as_posix() for path in (JUNE_REPORT, LATER_REPORT, PAGE_REPORT)],
        "rules": {
            "baseline": "Original full category policy, with latest seed category timestamp strictly before the view.",
            "candidate": "Same policy using the latest seed category timestamp strictly before the month. "
                         "Independently look up pre-month metadata on a cold seed as well. Candidate item categories, "
                         "catalog, co-view prefix, popularity, tie breaks and warm/cold fills remain frozen in both arms.",
            "states": "Category transitions run from month start to query time. The last prior version can be missing, "
                      "unknown, conflicted or orphan; all count as unknown. Record all queries, including full direct "
                      "lists whose rankings never use category, and separately the queries that consult category.",
            "metrics": "Gained and lost queries compare month-start snapshot minus query-time ranking. All cold, warm "
                       "and combined results are query-weighted. The 95% intervals draw visitors with replacement "
                       "2,000 times within each month and scope, preserving all their queries.",
        },
        "limits": "Source timestamps record property versions; the experiment has no production ingestion times, "
                  "refresh costs, inventory guarantees or exposure measurements.",
        "months": months, "product_default": "existing C1 browse list", "formal_acceptance": "pending independent roster",
        "formal_scored_queries": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Monthly snapshot replay differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, data in result["months"].items():
        pair = data["scopes"]["all"]["snapshot_vs_query_time"]
        print(month, pair["changed_rankings"], "changed lists; net hits", pair["net_hits"])


if __name__ == "__main__":
    main()
