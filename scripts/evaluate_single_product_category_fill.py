"""Compare cold and warm category fallbacks on the full single-product next-view development roster."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import sqlite3

from scripts.audit_retailrocket_cart_support import DB, ROOT
from scripts.evaluate_august_returning_home_product_journey import rate
from scripts.evaluate_august_returning_home_slot import hit_rate_interval, rank_summary
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import TOP_K, digest_row
from scripts.evaluate_cold_product_categories import OUTPUT as COLD_REPORT, category_as_of, fallback_lists, training_catalog
from scripts.evaluate_single_product_next_view import MONTHS, OUTPUT as PAGE_REPORT, TRAIN_START, evaluate_month
from scripts.score_home_first_view_acceptance import BOOTSTRAP
from scripts.score_recommendation_acceptance import RECIPROCAL_SCALE, visitor_interval


OUTPUT = ROOT / "reports/mainline/recommendation_single_product_category_fill_20261201.json"
ARMS = ("original_c1", "global_on_cold", "category_on_cold", "category_on_cold_and_warm")
SOURCES = ("direct_co_view", "category_popularity", "global_popularity")
COLD = "cold_category_vs_cold_global"
WARM = "warm_category_vs_cold_category"


def warm_fallback(seed, original, direct_count, category_items):
    """Preserve the positive prefix and its ranks; the original popular suffix may retain the seed."""
    if not 0 <= direct_count <= len(original) or len(original) != TOP_K:
        raise ValueError("Expected a full C1 ranking and valid positive prefix length")
    if direct_count == TOP_K or not category_items:
        return original, 0
    direct = original[:direct_count]
    excluded = {*direct, seed}
    matching = tuple(item for item in category_items if item not in excluded)[:TOP_K - direct_count]
    if not matching:
        return original, 0
    selected = set(matching)
    mixed = (*direct, *matching, *(item for item in original[direct_count:] if item not in selected))[:TOP_K]
    return mixed, len(matching)


def category_policies(seed, original, direct_count, category, popular, by_category):
    """Return the four frozen policy lists and the number of category seats in the final arm."""
    if not original:
        global_list, category_list, seats = fallback_lists(seed, category, popular, by_category)
        return ((), global_list, category_list, category_list), seats
    mixed, seats = warm_fallback(seed, original, direct_count, by_category.get(category, ()))
    return (original, original, original, mixed), seats


class QueryGroup:
    def __init__(self):
        self.visitors = set()
        self.counts = Counter()
        self.coverage = Counter()
        self.hits = {arm: Counter() for arm in ARMS}
        self.sources = {arm: Counter() for arm in ARMS}

    def add(self, visitor, listings, ranks, direct_count, category, category_seats, cold):
        self.visitors.add(visitor)
        self.counts["queries"] += 1
        self.counts["protected_full_direct_list"] += direct_count == TOP_K
        self.counts["query_category_consulted"] += direct_count < TOP_K
        self.counts["known_query_category"] += category is not None
        self.counts["with_same_category_seats"] += category_seats > 0
        for index, (arm, items, rank) in enumerate(zip(ARMS, listings, ranks, strict=True)):
            self.coverage[arm] += bool(items)
            self.hits[arm][rank] += 1
            if rank is None:
                continue
            includes_category = index == 3 or (index == 2 and cold)
            if rank <= direct_count:
                source = "direct_co_view"
            elif includes_category and rank <= direct_count + category_seats:
                source = "category_popularity"
            else:
                source = "global_popularity"
            self.sources[arm][source] += 1

    def report(self):
        n = self.counts["queries"]
        result = {key: self.counts[key] for key in (
            "queries", "protected_full_direct_list", "query_category_consulted", "known_query_category",
            "with_same_category_seats")}
        arms = {}
        for arm in ARMS:
            positions = self.hits[arm]
            hits = n - positions[None]
            if sum(self.sources[arm].values()) != hits:
                raise ValueError("Every first hit must have exactly one seat source")
            arms[arm] = {
                "with_ten": self.coverage[arm], "coverage": rate(self.coverage[arm], n), "hits": hits,
                "hr_at_10": rate(hits, n),
                "mrr_at_10": rate(sum(positions[i] / i for i in range(1, TOP_K + 1)), n),
                "first_hit_by_source": {source: self.sources[arm][source] for source in SOURCES},
            }
        return {**result, "distinct_visitors": len(self.visitors), "arms": arms}


class PairedQueries:
    def __init__(self):
        self.ranks = Counter()
        self.changed = 0
        self.by_visitor = defaultdict(lambda: [0, 0, 0])

    def add(self, visitor, old, new, changed):
        self.ranks[old, new] += 1
        self.changed += changed
        cluster = self.by_visitor[visitor]
        cluster[0] += 1
        cluster[1] += int(new is not None) - int(old is not None)
        cluster[2] += (RECIPROCAL_SCALE // new if new else 0) - (RECIPROCAL_SCALE // old if old else 0)

    def report(self):
        result = rank_summary(self.ranks)
        n = result.pop("scored_visitors")
        hit_totals = {v: (q, hits) for v, (q, hits, _) in self.by_visitor.items()}
        interval = hit_rate_interval(hit_totals)
        if interval is not None:
            rank_totals = {v: (q * RECIPROCAL_SCALE, units) for v, (q, _, units) in self.by_visitor.items()}
            interval["mrr_at_10_delta_95_percentile"] = visitor_interval(rank_totals, BOOTSTRAP)["hit_rate_delta_95_percentile"]
        return {**result, "scored_queries": n, "distinct_visitors": len(self.by_visitor),
                "changed_rankings": self.changed, "changed_ranking_rate": rate(self.changed, n), "visitor_bootstrap": interval}


class MonthAudit:
    def __init__(self, popular, by_category, category_lookup, direct_count):
        self.popular = popular
        self.by_category = by_category
        self.category_lookup = category_lookup
        self.direct_count = lru_cache(maxsize=None)(direct_count)
        self.scopes = {scope: QueryGroup() for scope in ("all", "cold", "warm")}
        self.pairs = {key: {scope: PairedQueries() for scope in ("all", specific)}
                      for key, specific in ((COLD, "cold"), (WARM, "warm"))}
        self.digest = hashlib.sha256()

    def observe(self, visitor, timestamp, seed, targets, _, original):
        cold = not original
        scope = "cold" if cold else "warm"
        direct = 0 if cold else self.direct_count(seed)
        category = self.category_lookup(seed, timestamp) if direct < TOP_K else None
        listings, category_seats = category_policies(seed, original, direct, category, self.popular, self.by_category)
        if any(len(items) != TOP_K for items in listings[1:]):
            raise ValueError("Every fallback arm must serve ten items")
        distinct_hits = {items: first_hit(items, targets) for items in set(listings)}
        ranks = tuple(distinct_hits[items] for items in listings)
        digest_row(self.digest, [visitor, timestamp, seed, targets, direct, category, *listings[1:], category_seats, ranks])
        for group in ("all", scope):
            self.scopes[group].add(visitor, listings, ranks, direct, category, category_seats, cold)
        for key, start in ((COLD, 1), (WARM, 2)):
            changed = listings[start] != listings[start + 1]
            for group, pair in self.pairs[key].items():
                if group == "all" or group == scope:
                    pair.add(visitor, ranks[start], ranks[start + 1], changed)
        return listings, ranks

    def report(self, original):
        scopes = {key: value.report() for key, value in self.scopes.items()}
        reference = original["single_product_pages"]
        all_pages = scopes["all"]
        if (all_pages["queries"] != reference["queries"] or all_pages["distinct_visitors"] != reference["distinct_visitors"]
                or scopes["cold"]["queries"] != reference["outside_training_view_catalog"]
                or all_pages["arms"]["original_c1"]["hits"] != reference["paired"]["candidate"]["hits_at_10"]
                or all_pages["arms"]["original_c1"]["with_ten"] != reference["with_top_ten"]):
            raise ValueError("Full or cold product-page cohorts do not reconcile with C1")
        comparisons = {key: {scope: pair.report() for scope, pair in groups.items()} for key, groups in self.pairs.items()}
        for key, specific in ((COLD, "cold"), (WARM, "warm")):
            group = comparisons[key][specific]
            overall = comparisons[key]["all"]
            for count in ("candidate_only_gained", "baseline_only_lost", "net_hits", "changed_rankings"):
                if group[count] != overall[count]:
                    raise ValueError("A scoped fallback comparison changed the other population")
        return {
            "single_page_roster_sha256": reference["roster_sha256"], "original_p0_c1_rankings_sha256": reference["rankings_sha256"],
            "fallback_rankings_first_hits_and_sources_sha256": self.digest.hexdigest(),
            "scopes": scopes, "comparisons": comparisons,
        }


def study():
    pages = json.loads(PAGE_REPORT.read_bytes())["months"]
    previous_cold = json.loads(COLD_REPORT.read_bytes())["months"]
    months = {}
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for month, (_, start, _) in MONTHS.items():
            categories, popular, by_category, training_summary = training_catalog(db, (TRAIN_START, start))
            if training_summary != previous_cold[month]["training"]:
                raise ValueError("Frozen candidate categories or training-view ranks changed")
            audit = None

            def observer_factory(scored_month, source, training):
                nonlocal audit
                if (scored_month != month or categories.keys() != training.catalog
                        or tuple(popular) != training.popularity[:len(popular)] or training.direct_count is None):
                    raise ValueError("Product-page training catalogs or popularity order differ")
                audit = MonthAudit(popular, by_category, lambda item, at: category_as_of(source, item, at)[0],
                                   training.direct_count)
                return audit.observe

            reference = evaluate_month(db, month, observer_factory=observer_factory)
            if reference != pages[month]:
                raise ValueError(f"{month} single-product reference roster, rankings or scoring changed")
            months[month] = {"windows_ms": reference["utc_windows_ms_start_inclusive_end_exclusive"],
                             "training": training_summary, **audit.report(reference)}
    return {
        "role": "July and August 2015 retrospective development backtests on all labelled single-product pages",
        "single_page_reference": PAGE_REPORT.relative_to(ROOT).as_posix(),
        "cold_category_reference": COLD_REPORT.relative_to(ROOT).as_posix(),
        "rules": {
            "population": "All labelled monthly single-item view timestamps. Score the next distinct view basket, "
                          "including repeats and items outside the training catalog. Each labelled query counts once.",
            "cold": "When C1 has no list, compare a global training popularity ten with the frozen exact-category "
                    "popularity prefix then global fill. Exclude the seed and duplicates.",
            "warm": "Keep all positive C1 ranks. Fill remaining seats with same-category training items by view count "
                    "then numeric ID, excluding the seed and positive prefix. Fill any remainder from the original "
                    "C1 popularity suffix in order, skipping duplicates; it may contain the seed. Full positive lists "
                    "are unchanged. Missing categories or no eligible category item retain the original C1 list.",
            "categories": "For each candidate use the latest category strictly before the training cutoff, and for "
                          "a seed with available seats use the latest version strictly before this view. "
                          "Unknown, conflicted or orphan categories never fall back to older versions.",
            "source": "Credit the earliest matching seat once. A category slot can contain the original item at the "
                      "same rank; changed rankings count only actual ordered-list differences.",
            "interval": "Resample visitors 2,000 times within month and population, keeping all their labelled "
                        "queries and rank differences. Divide each draw by its query count. Use exact reciprocal "
                        "rank units of 1/2520 for paired MRR@10.",
        },
        "months": months,
        "limits": "The v1 product model used properties for diagnostics; category fallback is a separate development "
                  "candidate. Results are matches to historical views with no measured recommendation exposures.",
        "product_default": "existing C1 browse list", "formal_acceptance": "pending independent roster",
        "formal_scored_queries": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = study()
    if args.check:
        if output != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Full product-page category outcomes differ from the published report")
    else:
        OUTPUT.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, data in output["months"].items():
        print(month, {scenario: results["all"]["net_hits"] for scenario, results in data["comparisons"].items()})


if __name__ == "__main__":
    main()
