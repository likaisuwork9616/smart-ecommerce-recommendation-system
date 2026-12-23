"""Optional carrier event availability evidence for a frozen daily roster."""
from __future__ import annotations

from datetime import datetime

from scripts.check_daily_approval_handoff import HandoffError, PendingData, duration_summary, timestamp
from scripts.daily_receipt_durations import check_duration


QUERYABLE = "carrier_handoff_queryable_at"
TOTALS = ("eligible_orders", "without_recorded_handoff", "recorded_handoffs", "known_query_times", "missing_query_times")
GROUPS = ("handoff_at_or_after", "visible_before", "queryable_at_or_after", "unknown_query_time")


def read_query_time(row, where, handoff, cutoff, *, declared):
    """Null explicitly records an unknown first-query time, never an immediate arrival."""
    if row.get(QUERYABLE) is not None and not declared:
        raise PendingData("Provide carrier_visibility_source_ref for carrier query times")
    if not declared:
        return None
    if handoff is None and row.get(QUERYABLE) is not None:
        raise HandoffError(f"Carrier query time without a handoff in {where}")
    if handoff is not None and QUERYABLE not in row:
        raise PendingData(f"Missing {where}.{QUERYABLE}. Use null for an unknown first-query time")
    if row.get(QUERYABLE) is None:
        return None
    clock = timestamp(row, QUERYABLE, where)
    if not handoff <= clock < cutoff:
        raise HandoffError(f"Carrier query time outside the handoff and evaluation window in {where}")
    return clock


def at_checkpoint(handoffs, queryable, when, cutoff):
    """Partition all recorded handoffs, independently of eventual outcomes or ranks."""
    if when is None:
        return {"status": "missing_ready_clock"}
    if when > cutoff:
        return {"status": "outside_evaluation_window"}
    groups = dict.fromkeys(GROUPS, 0)
    for key, occurred in handoffs.items():
        if occurred >= when:
            field = "handoff_at_or_after"
        elif key not in queryable:
            field = "unknown_query_time"
        elif queryable[key] < when:
            field = "visible_before"
        else:
            field = "queryable_at_or_after"
        groups[field] += 1
    return {"status": "checked", **groups}


def visibility_summary(verified, handoffs, queryable, cutoff):
    approval = verified.approval
    freeze = datetime.fromisoformat(approval.summary["roster_timing"]["roster_frozen_at_utc"])
    ready_text = verified.summary["score_timing"].get("roster_and_scores_ready_at_utc")
    ready = datetime.fromisoformat(ready_text) if ready_text else None
    waits = [(clock - handoffs[key]).total_seconds() for key, clock in queryable.items()]
    return {
        "status": "carrier_visibility_checked",
        "eligible_orders": len(approval.order_clocks),
        "without_recorded_handoff": len(approval.order_clocks) - len(handoffs),
        "recorded_handoffs": len(handoffs), "known_query_times": len(queryable),
        "missing_query_times": len(handoffs) - len(queryable),
        "handoff_to_queryable_seconds": duration_summary(waits),
        "at_roster_freeze": at_checkpoint(handoffs, queryable, freeze, cutoff),
        "at_score_readiness": at_checkpoint(handoffs, queryable, ready, cutoff),
        "selection_changed": False, "source_review": "required",
    }


def check_saved_visibility(date, data, reports, start, frozen, ready, cutoff):
    """Check what can be reconstructed from the archived daily aggregates, without reading order IDs."""
    approval = reports["handoff"]["checks"]["approval_roster"]
    notices = reports["notifications"]
    outcomes = reports["outcomes"]
    stages = notices["notification_outcomes"]["handoff_by_stage"]["all_known_late_orders"]
    error = f"Saved carrier visibility differs from daily evidence on {date}"
    if (not isinstance(data, dict) or data.keys() != {
            *TOTALS, "status", "selection_changed", "source_review", "handoff_to_queryable_seconds",
            "at_roster_freeze", "at_score_readiness"}
            or data["status"] != "carrier_visibility_checked" or data["selection_changed"] is not False
            or data["source_review"] != "required"):
        raise HandoffError(error)
    eligible, absent, recorded, known, missing = (data[key] for key in TOTALS)
    sizes = [r["eligible_orders"] for r in (approval, notices, outcomes)]
    counts = [*sizes, *stages.values(), *outcomes["outcomes"].values(), *(data[key] for key in TOTALS)]
    if (any(type(value) is not int or value < 0 for value in counts)
            or any(size != eligible for size in sizes)
            or eligible != sum(outcomes["outcomes"].values()) or eligible != absent + recorded
            or recorded != known + missing or absent < stages["missing_handoff"]
            or recorded < sum(stages.values()) - stages["missing_handoff"]):
        raise HandoffError(error)
    waits = data["handoff_to_queryable_seconds"]
    span = (cutoff - start).total_seconds()
    check_duration(f"carrier query on {date}", waits, known, 0, span)
    if known and waits["maximum"] >= span:
        raise HandoffError(error)

    def check_point(row, when, later_events):
        if when is None:
            if row != {"status": "missing_ready_clock"}:
                raise HandoffError(error)
            return
        if not isinstance(row, dict) or row.keys() != {*GROUPS, "status"} or row["status"] != "checked":
            raise HandoffError(error)
        future, visible, pending, unknown = (row[key] for key in GROUPS)
        if (any(type(row[key]) is not int or row[key] < 0 for key in GROUPS)
                or future + visible + pending + unknown != recorded or future < later_events
                or visible + pending > known or unknown > missing
                or (pending and waits["maximum"] == 0)
                or (when == cutoff and (future or pending))):
            raise HandoffError(error)

    first, second = data["at_roster_freeze"], data["at_score_readiness"]
    after_freeze = stages["waiting_for_scores"] + stages["after_ready"] + stages["after_freeze_missing_ready"]
    check_point(first, frozen, after_freeze)
    check_point(second, ready, stages["after_ready"])
    if ready is None:
        return
    # Handoffs before freeze remain before readiness. Known query times cannot become unknown.
    added = first["handoff_at_or_after"] - second["handoff_at_or_after"]
    added_unknown = second["unknown_query_time"] - first["unknown_query_time"]
    still_waiting = first["queryable_at_or_after"] - (second["visible_before"] - first["visible_before"])
    if (not 0 <= added_unknown <= added or second["visible_before"] < first["visible_before"]
            or (ready == frozen and first != second)
            or (still_waiting > 0 and waits["maximum"] <= (ready - frozen).total_seconds())):
        raise HandoffError(error)


def visibility_changes(previous, updated):
    """Separate event coverage, unknown query times and corrections to either end of a wait."""
    old, new = previous.carrier_query_times, updated.carrier_query_times
    coverage = {
        "previous_clock_count": len(old) if old is not None else None,
        "updated_clock_count": len(new) if new is not None else None,
    }
    if old is None or new is None:
        return {"status": "missing_visibility_source", **coverage}
    before, after = previous.carrier_handoffs, updated.carrier_handoffs
    both = before.keys() & after.keys()
    known = old.keys() & new.keys()
    earlier = later = shorter = longer = 0
    for key in known:
        earlier += new[key] < old[key]
        later += new[key] > old[key]
        prior_wait = old[key] - before[key]
        revised_wait = new[key] - after[key]
        shorter += revised_wait < prior_wait
        longer += revised_wait > prior_wait
    return {
        "status": "compared", **coverage,
        "source_ref_matches": previous.visibility_source_ref == updated.visibility_source_ref,
        "added_with_handoff": len(new.keys() - before.keys()),
        "removed_with_handoff": len(old.keys() - after.keys()),
        "on_shared_handoffs": {
            "total": len(both), "newly_known": len((new.keys() - old.keys()) & both),
            "no_longer_known": len((old.keys() - new.keys()) & both),
            "still_unknown": len(both - old.keys() - new.keys()), "known_in_both": len(known),
        },
        "query_time": {"moved_earlier": earlier, "moved_later": later, "unchanged": len(known) - earlier - later},
        "wait": {"shorter": shorter, "longer": longer, "unchanged": len(known) - shorter - longer},
    }
