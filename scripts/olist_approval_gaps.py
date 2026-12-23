"""Trace purchases on days without exported approvals, without assigning any earlier seats."""

from calendar import monthrange
from collections import Counter
from datetime import date, datetime, timedelta


def gap_periods(calendar):
    periods = []
    for value in sorted(calendar['days_without_exported_approvals']):
        day = date.fromisoformat(value)
        if not periods or day.day == 1 or day - periods[-1][-1] != timedelta(days=1):
            periods.append([])
        periods[-1].append(day)
    return periods


def trace_purchases(rows, calendar):
    """Count by purchase day, leaving unobserved and out-of-month approvals unresolved."""
    periods = gap_periods(calendar)
    approvals = {day.isoformat(): Counter() for period in periods for day in period}
    observed = {row['approval_day']: row for row in calendar['first_observation_after_gap_within_month']}
    seen = set()
    for key, purchased, approved in rows:
        day = purchased[:10]
        if day not in approvals:
            continue
        if not key or key in seen:
            raise ValueError('Missing or duplicate purchase identifier on a day without approvals')
        seen.add(key)
        purchase = datetime.fromisoformat(purchased)
        if approved[:7] != day[:7]:
            approvals[day][None] += 1
            continue
        approval = datetime.fromisoformat(approved)
        if approval.date() < purchase.date() or approval.date().isoformat() in approvals:
            raise ValueError('Purchase and approval clocks contradict the approval calendar')
        approvals[day][approval.date().isoformat()] += 1

    def counts(values):
        return {
            'purchases': sum(values.values()),
            'approval_days': {k: values[k] for k in sorted(k for k in values if k is not None)},
            'no_approval_observed_in_month': values[None],
        }

    gaps = []
    for period in periods:
        total, daily = Counter(), []
        for day in period:
            values = approvals[day.isoformat()]
            total.update(values)
            daily.append({'purchase_day': day.isoformat(), **counts(values)})
        end = period[-1]
        following = None
        if end.day != monthrange(end.year, end.month)[1]:
            following = (end + timedelta(days=1)).isoformat()
            check = observed.pop(following, None)
            if (not check or check['preceding_days_without_rows'] != len(period)
                    or check['purchased_on_preceding_days_without_rows'] != total[following]):
                raise ValueError('Purchase counts differ from the first observation after the gap')
        gaps.append({'first_observation_in_month_after_gap': following, 'days': daily, **counts(total)})
    if observed:
        raise ValueError('First observation has no matching gap')
    return {
        'method': 'Only purchases on days without exported approvals. Follow approvals through the '
                  'same month, without inferring arrival, cancellations, day closure or earlier eligibility.',
        'gaps': gaps,
    }
