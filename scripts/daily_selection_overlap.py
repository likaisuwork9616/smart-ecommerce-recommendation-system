"""Measure overlap of the verified daily lists without exporting any order identifiers."""


def daily_overlap(selections, readiness, slots):
    """Count distinct orders within this day before applying the daily slot ceiling."""
    lists = {frozenset(selected) for selected in selections.values()}
    candidates = frozenset.union(*lists)
    common = frozenset.intersection(*lists)
    partial = candidates - common
    confirmed = readiness["before_handoff"]
    possible = confirmed | readiness["missing_handoff"] | readiness["missing_ready_after_freeze"]

    def opportunities(orders):
        # The best list may differ by day and by clock scenario. No new list is issued.
        return {
            "best_single_list": max(len(selected & orders) for selected in lists),
            "pooled_candidates": min(slots, len(candidates & orders)),
            "any_eligible": min(slots, len(orders)),
        }

    return {
        "daily_slots": slots,
        "distinct_lists": len(lists),
        "candidate_orders": len(candidates),
        "orders_on_every_list": len(common),
        "known_late_by_readiness": {
            name: {"every_list": len(orders & common), "some_lists": len(orders & partial),
                   "no_list": len(orders - candidates)}
            for name, orders in readiness.items()
        },
        "confirmed": opportunities(confirmed),
        "if_missing_clocks_favorable": opportunities(possible),
    }


def overlap_report(report):
    """Discard all candidate metrics if any day or the reference evidence failed."""
    result = {key: report[key] for key in (
        "status", "calendar_sha256", "calendar_coverage", "evidence_sha256", "verified_days",
        "source_review", "model_applicability",
    )}
    result.update(report_scope="selection_overlap", hindsight_only=True)
    if report["status"] != "revisions_verified":
        result["reason"] = "Resolve incomplete dates or mismatched evidence before comparing lists"
        return result
    outcomes = report["checks"]["outcomes"]
    result["totals_status"] = outcomes["totals_status"]
    result["days"] = {day: row["selection_overlap"] for day, row in outcomes["days"].items()}
    return result
