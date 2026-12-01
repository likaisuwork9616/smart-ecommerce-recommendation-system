"""Evaluate as-of category and global training popularity only on previously empty browse lists."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
import sqlite3
from statistics import median

from scripts.audit_retailrocket_cart_support import CONTRACT, DB, GAP_MS, ROOT
from scripts.evaluate_august_returning_home import returning_visitors
from scripts.evaluate_august_returning_home_product_journey import JOURNEY_MONTHS, next_development_view
from scripts.evaluate_august_returning_home_slot import hit_rate_interval, rank_summary
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import TOP_K, digest_row
from scripts.evaluate_returning_product_page_indirect_fill_slot import OUTPUT as RANK_REPORT
from scripts.evaluate_returning_product_page_misses import OUTPUT as MISS_REPORT
from scripts.score_home_first_view_acceptance import BOOTSTRAP
from scripts.score_recommendation_acceptance import RECIPROCAL_SCALE, visitor_interval, window_ms


OUTPUT = ROOT / "reports/mainline/recommendation_cold_product_categories_20261201.json"
MONTHS = {"2015-07": "july", "2015-08": "august"}
ARMS = ("empty", "global_popular", "category_then_global")


def category_as_of(db, item, before):
    # Read the latest version first. Filtering to known values inside WHERE would revive obsolete categories.
    row = db.execute("""
        SELECT t,state,value,orphan FROM versions
        WHERE i=? AND p='categoryid' AND t<? ORDER BY t DESC LIMIT 1
    """, (item, before)).fetchone()
    if row is None:
        return None, "no_prior_version", None
    timestamp, state, value, orphan = row
    if orphan:
        return None, "orphan", timestamp
    if state != "known" or value is None:
        return None, state, timestamp
    return value, "known", timestamp


def training_catalog(db, bounds):
    """Freeze both the item popularity and each candidate's category before the month starts."""
    counts = db.execute("""
        SELECT i, COUNT(*) AS views FROM qualified WHERE role='train' AND e='view' AND t>=? AND t<?
        GROUP BY i ORDER BY views DESC, CAST(i AS INTEGER)
    """, bounds)
    item_categories, popular = {}, []
    by_category = defaultdict(list)
    states = Counter()
    views_total = 0
    signature = hashlib.sha256()
    for item, views in counts:
        category, state, _ = category_as_of(db, item, bounds[1])
        states[state] += 1
        views_total += views
        item_categories[item] = category
        digest_row(signature, [item, views, category])
        if len(popular) <= TOP_K:
            popular.append(item)
        if category is not None and len(by_category[category]) <= TOP_K:
            by_category[category].append(item)
    return item_categories, popular, by_category, {
        "trained_view_items": len(item_categories), "qualified_view_events": views_total,
        "item_category_states_at_cutoff": dict(sorted(states.items())), "categories_with_items": len(by_category),
        "ranked_items_views_and_categories_sha256": signature.hexdigest(),
    }


def fallback_lists(seed, category, popular, by_category):
    global_list = tuple(item for item in popular if item != seed)[:TOP_K]
    matching = tuple(item for item in by_category.get(category, ()) if item != seed)[:TOP_K]
    used = set(matching)
    mixed = (*matching, *(item for item in global_list if item not in used))[:TOP_K]
    return global_list, mixed, len(matching)


def paired(records, baseline, candidate):
    pairs = Counter()
    hit_clusters, rank_clusters = {}, {}
    for visitor, ranks in records.items():
        before, after = ranks[baseline], ranks[candidate]
        pairs[before, after] += 1
        hit_clusters[visitor] = (1, int(after is not None) - int(before is not None))
        before_units = RECIPROCAL_SCALE // before if before else 0
        after_units = RECIPROCAL_SCALE // after if after else 0
        rank_clusters[visitor] = (RECIPROCAL_SCALE, after_units - before_units)
    interval = hit_rate_interval(hit_clusters)
    if interval is not None:
        interval["mrr_at_10_delta_95_percentile"] = visitor_interval(rank_clusters, BOOTSTRAP)["hit_rate_delta_95_percentile"]
    return {**rank_summary(pairs), "visitor_bootstrap": interval}


def score_cold(rows, item_categories, popular, by_category, query_category):
    coverage = {arm: Counter() for arm in ARMS}
    states, reach, hit_sources = Counter(), Counter(), Counter()
    known_age = []
    records = {}
    signature = hashlib.sha256()
    for visitor, first, seed, targets in rows:
        if seed in item_categories or visitor in records or not targets:
            raise ValueError("Expected a unique cold visitor and a nonempty next-view basket")
        category, state, version = query_category(seed, first)
        states[state] += 1
        if category is not None:
            known_age.append((first - version) / 86_400_000)
        global_list, mixed, matching = fallback_lists(seed, category, popular, by_category)
        others = targets - {seed}
        reachable = {item for item in others if item in item_categories}
        if not others:
            reach["repeat_only"] += 1
        elif reachable:
            reach["at_least_one_other_training_item"] += 1
        else:
            reach["other_items_all_outside_training"] += 1
        reach["with_same_category_candidates"] += bool(matching)
        reach["with_reachable_same_category_target"] += category is not None and any(
            item_categories[item] == category for item in reachable
        )

        ranks = {}
        for arm, items in zip(ARMS, ((), global_list, mixed), strict=True):
            if len(items) != len(set(items)) or seed in items or any(item not in item_categories for item in items):
                raise ValueError("Fallback list contains an excluded item")
            coverage[arm]["any"] += bool(items)
            coverage[arm]["full_ten"] += len(items) == TOP_K
            ranks[arm] = first_hit(items, targets)
        rank = ranks["category_then_global"]
        if rank is not None:
            hit_sources["same_category" if rank <= matching else "global_fill"] += 1
        records[visitor] = ranks
        digest_row(signature, [visitor, first, seed, sorted(targets, key=int), category, global_list, mixed,
                               ranks["global_popular"], rank])

    n = len(records)
    targets = ("repeat_only", "at_least_one_other_training_item", "other_items_all_outside_training")
    if sum(reach[key] for key in targets) != n:
        raise ValueError("Cold target partitions do not cover the roster")
    return {
        "cold_visitors": n, "cold_roster_categories_rankings_and_first_hits_sha256": signature.hexdigest(),
        "seed_category_states_at_query": dict(sorted(states.items())), "known_query_categories": len(known_age),
        "known_snapshot_age_days": {"minimum": min(known_age), "median": median(known_age), "maximum": max(known_age)}
                                   if known_age else None,
        "same_category_candidates_available": reach["with_same_category_candidates"],
        "target_partition": {key: reach[key] for key in targets},
        "with_reachable_same_category_target": reach["with_reachable_same_category_target"],
        "coverages": {arm: {key: counts[key] for key in ("any", "full_ten")} for arm, counts in coverage.items()},
        "category_first_hit_source": {key: hit_sources[key] for key in ("same_category", "global_fill")},
        "comparisons": {
            "global_vs_empty": paired(records, "empty", "global_popular"),
            "category_vs_empty": paired(records, "empty", "category_then_global"),
            "category_vs_global": paired(records, "global_popular", "category_then_global"),
        },
    }


def evaluate_month(db, month, label, archived, misses):
    windows = {k: window_ms(v) for k, v in archived["utc_windows_start_inclusive_end_exclusive"].items()}
    role, start, end = JOURNEY_MONTHS[label]
    if windows["train"][1] != start or windows["validation"] != (start, end):
        raise ValueError(f"{month} time cutoffs disagree with the original roster")
    categories, popular, by_category, training = training_catalog(db, windows["train"])
    cold = []
    eligible = 0
    roster = hashlib.sha256()
    for visitor, _, _, first, seeds in returning_visitors(db, windows, scoring_role=role):
        if len(seeds) != 1:
            continue
        successor = next_development_view(db, visitor, first, label)
        if successor is None or successor[0] - first > GAP_MS:
            continue
        seed, = seeds
        when, targets = successor
        digest_row(roster, [visitor, first, seed, when, sorted(targets, key=int)])
        eligible += 1
        if seed not in categories:
            cold.append((visitor, first, seed, targets))
    if (roster.hexdigest() != archived["eligible_two_view_roster_sha256"] or eligible != archived["eligible_visitors"]
            or len(cold) != archived["slot_actions"]["outside_training_catalog"]):
        raise ValueError(f"{month} returning-visitor roster or number of empty lists changed")
    result = score_cold(cold, categories, popular, by_category, lambda seed, first: category_as_of(db, seed, first))
    if result["target_partition"]["repeat_only"] != misses["overlapping_miss_counts"]["repeat_only_with_unknown_seed"]:
        raise ValueError(f"{month} cold repeat-only cohort differs from the earlier miss analysis")
    base_hits = archived["baseline"]["hit_queries"]
    return {
        "utc_windows_start_inclusive_end_exclusive": archived["utc_windows_start_inclusive_end_exclusive"],
        "training": training, "eligible_two_view_roster_sha256": roster.hexdigest(),
        "eligible_visitors": eligible, **result,
        "all_eligible_with_existing_lists_preserved": {
            "unchanged_nonempty_lists": eligible - len(cold), "original_hits": base_hits,
            "global_fallback_hits": base_hits + result["comparisons"]["global_vs_empty"]["net_hits"],
            "category_fallback_hits": base_hits + result["comparisons"]["category_vs_empty"]["net_hits"],
        },
    }


def study():
    rankings = json.loads(RANK_REPORT.read_bytes())["months"]
    misses = json.loads(MISS_REPORT.read_bytes())["months"]
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        months = {m: evaluate_month(db, m, label, rankings[m], misses[m]) for m, label in MONTHS.items()}
    return {
        "role": "July and August 2015 retrospective development study for empty product-page lists",
        "contract": CONTRACT, "roster_reference": RANK_REPORT.relative_to(ROOT).as_posix(),
        "rules": {
            "scope": "Previously empty C1 product lists only, on the archived two-view returning-visitor roster. "
                     "Score all actual targets, including repeat-only and entirely unreachable baskets.",
            "inputs": "The v1 contract uses categoryid for diagnostics. This separate exploratory candidate uses "
                      "only the latest category version strictly before the query for the cold seed and strictly "
                      "before the monthly cutoff for every trained item. Absent, invalid, conflicting or orphan "
                      "latest versions are unknown. Older values never replace unknown versions.",
            "ranking": "Global qualified training view count descending, numeric ID ascending. Category fallback "
                       "uses the same order within the exact category, then fills from the global list. Both "
                       "exclude the seed and duplicate IDs. All candidates had qualifying pre-month training views.",
            "evaluation": "One pair of observations per cold visitor. HR@10 and MRR@10 use every cold visitor, "
                          "including unavailable targets. Intervals resample paired visitors 2,000 times within each month.",
        },
        "limits": "Monthly snapshots and an untimed taxonomy cannot establish real-time inventory, serving latency, "
                  "recommendation exposure or causal impact. July contributes training data to August.",
        "months": months, "product_default": "existing C1 browse list", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Cold-category study differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, data in result["months"].items():
        pair = data["comparisons"]["category_vs_global"]
        print(month, data["cold_visitors"], "empty C1 lists; global and category hits",
              pair["baseline"]["hits_at_10"], pair["candidate"]["hits_at_10"])


if __name__ == "__main__":
    main()
