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


def monthly_overlap(days, month):
    """Keep day-specific spending separate from the best unchanged run for the month."""
    comparable = [r["selected_late_at_readiness"] for r in month["runs"] if r["status"] == "summarized"]
    required = month["hits_needed_for_30_percent_on_known"]

    def scenario(key):
        def total(name):
            return sum(day[key][name] for day in days)

        def fixed_hits(timing):
            unknown = timing["missing_handoff"] + timing["missing_ready_after_freeze"]
            return timing["before_handoff"] + (0 if key == "confirmed" else unknown)

        fixed = max(map(fixed_hits, comparable), default=None)
        single, pooled, any_order = map(total, ("best_single_list", "pooled_candidates", "any_eligible"))
        counts = {"fixed_run": fixed, "daily_best": single, "pooled_candidates": pooled, "any_eligible": any_order}
        return {
            "opportunities": counts,
            "additional_opportunities": {
                "change_list_daily": None if fixed is None else single - fixed,
                "combine_lists": pooled - single,
                "include_never_selected": any_order - pooled,
            },
            "shortfall": {
                name: None if required is None or n is None else max(0, required - n) for name, n in counts.items()
            },
        }

    return {
        **{k: month[k] for k in ("checked_days", "calendar_days", "known_late", "unknown_outcomes",
                                 "hits_needed_for_30_percent_on_known")},
        "daily_slots_total": sum(day["daily_slots"] for day in days),
        "days_with_identical_lists": sum(day["distinct_lists"] == 1 for day in days),
        "models_changed": [f"{r['version']}/{r['seed']}" for r in month["runs"] if r["status"] == "models_changed"],
        "known_late_by_readiness": {
            category: {
                group: sum(day["known_late_by_readiness"][category][group] for day in days)
                for group in ("every_list", "some_lists", "no_list")
            }
            for category in days[0]["known_late_by_readiness"]
        },
        "confirmed": scenario("confirmed"),
        "if_missing_clocks_favorable": scenario("if_missing_clocks_favorable"),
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
    result["months"] = None
    if outcomes["totals_status"] == "complete":
        groups = {}
        for date, day in result["days"].items():
            groups.setdefault(date[:7], []).append(day)
        months = outcomes["totals"]["monthly_recall"]
        result["months"] = {name: monthly_overlap(days, months[name]) for name, days in groups.items()}
    return result
