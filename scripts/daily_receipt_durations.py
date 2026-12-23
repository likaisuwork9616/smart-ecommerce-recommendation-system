"""Consistency checks possible from archived duration summaries alone."""

from scripts.check_daily_approval_handoff import HandoffError, duration_summary


STATISTICS = ("minimum", "median", "maximum")


def check_duration(label, summary, count, lower, upper):
    """Reject missing, nonnumeric or impossible seconds. Empty groups have no statistics."""
    if not count:
        if summary != duration_summary([]):
            raise HandoffError(f"Unexpected saved duration for empty {label}")
        return
    if (not isinstance(summary, dict) or summary.keys() != set(STATISTICS)
            or any(type(x) not in (float, int) or not lower <= x <= upper for x in summary.values())):
        raise HandoffError(f"Saved duration outside the window for {label}")
    low, middle, high = (summary[name] for name in STATISTICS)
    if (not low <= middle <= high or (count == 1 and low != high)
            or (count == 2 and middle != (low + high) / 2)):
        raise HandoffError(f"Invalid saved median or range for {label}")


def check_daily_waits(date, dispatch, start, end, frozen, ready, observed):
    """All send times lie in the observation window, even without a score timestamp."""
    count = dispatch["successful_receipts"]
    approval_wait = dispatch["approval_to_sent_seconds"]
    ready_wait = dispatch["ready_to_sent_seconds"]
    shortest = ((ready or frozen) - end).total_seconds()
    longest = (observed - start).total_seconds()
    check_duration(f"approval to send on {date}", approval_wait, count, shortest, longest)
    if ready is None:
        if ready_wait is not None:
            raise HandoffError(f"Saved wait requires a ready clock on {date}")
        return
    check_duration(f"ready to send on {date}", ready_wait, count, 0, (observed - ready).total_seconds())
    # Each approval is within the business day. These two bounds also apply
    # to the corresponding order statistics even if their orders differ.
    if count:
        earliest = (ready - end).total_seconds()
        latest = (ready - start).total_seconds()
        for name in STATISTICS:
            difference = approval_wait[name] - ready_wait[name]
            if not earliest - 1e-6 <= difference <= latest + 1e-6:
                raise HandoffError(f"Saved approval and ready waits disagree on {date}")


def check_pooled_duration(label, summary, groups):
    """Check extrema and recover the exact median when all contributing days have at most three values."""
    groups = [(count, row) for count, row in groups if count]
    if not groups:
        check_duration(label, summary, 0, 0, 0)
        return
    lower = min(row["minimum"] for _, row in groups)
    upper = max(row["maximum"] for _, row in groups)
    check_duration(label, summary, sum(n for n, _ in groups), lower, upper)
    if summary["minimum"] != lower or summary["maximum"] != upper:
        raise HandoffError(f"Saved duration range differs from daily evidence for {label}")
    if all(n <= 3 for n, _ in groups):
        values = []
        for n, row in groups:
            values.append(row["minimum"])
            if n == 3:
                values.append(row["median"])
            if n >= 2:
                values.append(row["maximum"])
        if summary != duration_summary(values):
            raise HandoffError(f"Saved duration median differs from daily evidence for {label}")


def check_period_waits(totals, days):
    """A day may declare score clocks even when it had no successful deliveries."""
    ready_days = [day for day in days if day["roster_and_scores_ready_at_utc"] is not None]
    expected = {"ready_to_sent_days": len(ready_days),
                "ready_to_sent_receipts": sum(day["successful_receipts"] for day in ready_days)}
    if any(type(totals[key]) is not int or totals[key] != value for key, value in expected.items()):
        raise HandoffError("Saved ready wait coverage differs from daily evidence")
    for field, records in (("approval_to_sent_seconds", days), ("ready_to_sent_seconds", ready_days)):
        if not records:
            if totals[field] is not None:
                raise HandoffError("Saved wait totals require a ready clock")
            continue
        check_pooled_duration(field, totals[field], [(day["successful_receipts"], day[field]) for day in records])
