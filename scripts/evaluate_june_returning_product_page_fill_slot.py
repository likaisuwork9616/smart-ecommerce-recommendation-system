"""Replay the frozen popularity-fill-only tenth-seat policy on June returning visitors."""
import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
import hashlib
import json
from math import isclose
import sqlite3

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_august_returning_home import returning_visitors
from scripts.evaluate_august_returning_home_product_journey import JOURNEY_MONTHS, next_development_view, score
from scripts.evaluate_august_returning_home_slot import hit_rate_interval
from scripts.evaluate_cart_popular_fill import first_hit, summarize
from scripts.evaluate_cart_recommendations import CONTRACT, DB, ROOT, TOP_K, digest_row
from scripts.evaluate_july_home_first_view_pair import JULY_START
from scripts.evaluate_july_returning_home_product_journey import july_product_top_ten
from scripts.evaluate_returning_product_page_indirect_fill_slot import ACTIONS, OUTPUT as PRIOR, comparison
from scripts.evaluate_returning_product_page_indirect_slot import replace_tenth
from scripts.fit_july_returning_home import fit_model
from scripts.score_recommendation_acceptance import window_ms


OUTPUT = ROOT / "reports/mainline/recommendation_june_returning_product_page_fill_slot_20261201.json"
JUNE_START = "2015-06-01T00:00:00Z"


def check_raw_partition(db, windows, partition):
    """Check all four eligibility counts using only distinct raw view times and items."""
    counts = dict(db.execute("""
        WITH prior AS (
            SELECT DISTINCT v FROM raw WHERE bad='' AND (
                (role='warmup' AND t>=? AND t<?) OR (role='train' AND t>=? AND t<?)
            )
        ), view_times AS (
            SELECT v,t,COUNT(DISTINCT i) AS item_count FROM raw
            WHERE role='train' AND t>=? AND t<? AND e='view' AND bad='' AND v IN (SELECT v FROM prior)
            GROUP BY v,t
        ), ordered AS (
            SELECT *, ROW_NUMBER() OVER visitor_times AS position, LEAD(t) OVER visitor_times AS next_t
            FROM view_times WINDOW visitor_times AS (PARTITION BY v ORDER BY t)
        )
        SELECT CASE WHEN item_count>1 THEN 'multiple_first_items'
                    WHEN next_t IS NULL THEN 'no_later_june_view'
                    WHEN next_t-t>? THEN 'next_view_after_30_minutes'
                    ELSE 'eligible_two_view_visitors' END AS outcome, COUNT(*)
        FROM ordered WHERE position=1 GROUP BY outcome
    """, (*windows["warmup"], *windows["train"], *windows["validation"], GAP_MS)))
    if Counter(counts) != Counter(partition):
        raise ValueError("June cohort partitions disagree between the raw and qualified event records")


def score_month(visitors, popular, model, next_view):
    @lru_cache(maxsize=None)
    def neighbors(seed):
        return {item for item, count in model.neighbors.get(seed, ()) if count > 0}

    @lru_cache(maxsize=None)
    def guarded_list(seed, original):
        if not original:
            return "outside_training_catalog", original
        if original[-1] in neighbors(seed):
            return "kept_direct_tenth", original
        candidate = replace_tenth(seed, original, neighbors, model.p0)
        action = "replaced_popularity_fill" if candidate != original else "no_candidate_for_popularity_fill"
        return action, candidate

    actions = Counter()
    pairs = Counter()
    clusters = {}
    slots = hashlib.sha256()
    old_ranks, new_ranks = [], []

    def audit(visitor, seed, targets, _home_rank, original):
        action, candidate = guarded_list(seed, original)
        before, after = first_hit(original, targets), first_hit(candidate, targets)
        if original[:-1] != candidate[:-1] or (before != after and {before, after} != {None, TOP_K}):
            raise ValueError("A visitor's ranking may change only at the tenth seat")
        actions[action] += 1
        pairs[before is not None, after is not None] += 1
        clusters[visitor] = (1, int(after is not None) - int(before is not None))
        old_ranks.append(before)
        new_ranks.append(after)
        digest_row(slots, [visitor, seed, action, original, candidate, before, after])

    journey = score(visitors, popular, model, next_view, month="june", product_lookup=july_product_top_ten,
                    product_audit=audit)
    partition = journey["cohort_partition"]
    eligible = partition["eligible_two_view_visitors"]
    if not eligible or len(clusters) != eligible or actions.total() != eligible or pairs.total() != eligible:
        raise ValueError("June product-page scoring must retain every eligible visitor")
    baseline, candidate = summarize(old_ranks), summarize(new_ranks)
    paired = comparison(pairs)
    covered = journey["product_page"]["with_top_ten"]
    if (sum(partition.values()) != journey["returning_visitors"]
            or eligible - covered != actions["outside_training_catalog"]
            or baseline["hit_queries"] != journey["product_page"]["hits_at_10"]
            or candidate["hit_queries"] - baseline["hit_queries"] != paired["net"]
            or not isclose(candidate["mrr_at_10"] - baseline["mrr_at_10"], paired["mrr_at_10_delta"],
                           abs_tol=1e-14)):
        raise ValueError("June coverage, ranks or paired results disagree")
    return {
        "returning_visitors": journey["returning_visitors"], "cohort_partition": partition,
        "eligible_visitors": eligible, "eligible_two_view_roster_sha256": journey["eligible_two_view_roster_sha256"],
        "rankings_and_first_hits_sha256": slots.hexdigest(),
        "with_top_ten_on_both_arms": covered, "top_ten_coverage_rate": covered / eligible,
        "slot_actions": {action: actions[action] for action in ACTIONS},
        "baseline": baseline, "candidate": candidate, "paired_vs_baseline": paired,
        "paired_hit_rate_interval": hit_rate_interval(clusters),
    }


def study():
    roles = json.loads((ROOT / CONTRACT).read_bytes())["time_roles"]
    scope = {"warmup": roles["warmup"], "train": [roles["train"][0], JUNE_START],
             "validation": [JUNE_START, JULY_START]}
    windows = {name: window_ms(bounds) for name, bounds in scope.items()}
    role, start, end = JOURNEY_MONTHS["june"]
    if (windows["warmup"][1] != windows["train"][0] or windows["train"][1] != start
            or windows["validation"] != (start, end) or role != "train"):
        raise ValueError("Expected warm-up, pre-June training and June-only development windows")
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        popular, model, training = fit_model(db, windows["train"])
        results = score_month(returning_visitors(db, windows, scoring_role=role), popular, model,
                              lambda visitor, first: next_development_view(db, visitor, first, "june"))
        check_raw_partition(db, windows, results["cohort_partition"])
    prior = json.loads(PRIOR.read_bytes())
    comparison_months = {}
    for month, data in prior["months"].items():
        comparison_months[month] = {
            "eligible_visitors": data["eligible_visitors"],
            "changed_seats": data["slot_actions"]["replaced_popularity_fill"],
            "baseline_hits": data["baseline"]["hit_queries"], "candidate_hits": data["candidate"]["hit_queries"],
            "paired_vs_baseline": data["paired_vs_baseline"],
        }
    return {
        "role": "Retrospective June 2015 development replication of the rule selected on July and August.",
        "utc_windows_start_inclusive_end_exclusive": scope,
        "event_ledger_roles": {"warmup": "warmup", "train": "train", "validation": role},
        "training": training, "frozen_rule_reference": PRIOR.relative_to(ROOT).as_posix(),
        "policy": prior["rules"]["policy"], "candidate_order": prior["rules"]["candidate_order"],
        "roster": "June first view of a returning visitor with any qualified pre-June warm-up or training event. "
                  "Keep a single first item and the entire next strictly later view-time basket within June and "
                  "30 minutes inclusive. Retain unsupported seeds as two empty lists.",
        "roster_check": "All four June visitor partition counts match a separate SQL window query over raw valid "
                        "events, grouping by visitor and distinct view time and counting distinct items at that time.",
        **results, "previous_development_months": comparison_months,
        "limits": "June uses only May training. June also contributes to the July and August fits. "
                  "The three retrospective development cohorts cannot establish prospective or online lift.",
        "product_default": "original single-seed C1 with popularity fill", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="rerun June and compare with the published aggregate")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Recomputed June product-page results differ from the published report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{result['eligible_visitors']:,} eligible June visitors; original {result['baseline']['hit_queries']}, "
          f"fill-only {result['candidate']['hit_queries']}, net {result['paired_vs_baseline']['net']:+}")


if __name__ == "__main__":
    main()
