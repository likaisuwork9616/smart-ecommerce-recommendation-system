"""Check every integer weekday allocation at the same weekly and active-date capacity.

This reproduces the 09:00 weekday example using the three Olist development
months. Only aggregate counts leave the process.
"""

import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta
import json
from math import comb

from scripts.audit_daily_close_timing import MONTHS, RAW_DIR, ROOT, summarize_handoff_budget, verified_snapshot


METRICS = ('slots_processed', 'maximum_late_orders', 'maximum_if_missing_handoffs_were_later')


def review_work(rows):
    """Independently reconstruct the 09:00 workload from the original order columns."""
    approvals, certain, possible = Counter(), Counter(), Counter()
    reviews = {}
    for row in rows:
        raw = row['order_approved_at']
        if raw[:7] not in MONTHS:
            continue
        approved = datetime.fromisoformat(raw)
        if approved < datetime.fromisoformat(row['order_purchase_timestamp']):
            continue
        day = approved.date()
        review = approved.replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
        while review.weekday() >= 5:
            review += timedelta(days=1)
        reviews[day] = review.date()
        approvals[day] += 1
        if row['order_status'] != 'delivered' or not row['order_delivered_customer_date']:
            continue
        delivered = datetime.fromisoformat(row['order_delivered_customer_date'])
        promised = datetime.fromisoformat(row['order_estimated_delivery_date'])
        if delivered < approved or not day <= promised.date() < delivered.date():
            continue
        carrier = row['order_delivered_carrier_date']
        clock = datetime.fromisoformat(carrier) if carrier else None
        if clock is not None and approved <= clock <= delivered:
            if clock > review:
                certain[day] += 1
                possible[day] += 1
        elif delivered > review:
            possible[day] += 1

    work = [Counter() for _ in METRICS]
    for day, count in approvals.items():
        cap = count // 10
        if cap:
            for totals, n in zip(work, (cap, certain[day], possible[day]), strict=True):
                totals[reviews[day]] += min(cap, n)
    return work


def compare_allocations(work, daily):
    """Tuesday through Friday occur equally often, Monday occurs more often.

    Both totals can match only when Monday keeps its original capacity.
    """
    frequency = Counter(day.weekday() for day in work[0])
    rest = [frequency[i] for i in range(1, 5)]
    if not rest[0] or len(set(rest)) != 1 or frequency[0] <= rest[0] or len(frequency) != 5:
        raise ValueError('Unexpected active weekdays for the fixed-capacity comparison')
    remaining = daily * 4

    def capped(counts, weekday, limit):
        return sum(min(n, limit) for day, n in counts.items() if day.weekday() == weekday)

    # Precompute sums for each weekday to avoid revisiting orders for every schedule.
    tables = [
        [[capped(counts, i, cap) for cap in range(remaining + 1)] for i in range(5)]
        for counts in work
    ]

    def totals(plan):
        mon, tue, wed, thu, fri = plan
        return tuple(a[mon] + b[tue] + c[wed] + d[thu] + e[fri] for a, b, c, d, e in tables)

    baseline = totals([daily] * 5)
    outcomes = Counter()
    examples = {}
    for tue in range(remaining + 1):
        for wed in range(remaining - tue + 1):
            for thu in range(remaining - tue - wed + 1):
                plan = (daily, tue, wed, thu, remaining - tue - wed - thu)
                result = totals(plan)
                outcomes[result] += 1
                examples.setdefault(result, plan)
    if sum(outcomes.values()) != comb(remaining + 3, 3):
        raise ValueError('Incomplete weekday allocation coverage')
    maxima = tuple(map(max, zip(*outcomes)))
    return {
        'active_dates_monday_to_friday': [frequency[i] for i in range(5)],
        'capacity_per_full_week': daily * 5,
        'capacity_on_review_dates_with_slots': sum(frequency.values()) * daily,
        'allocations_checked': sum(outcomes.values()),
        'uniform': dict(zip(METRICS, baseline, strict=True)),
        'maxima': dict(zip(METRICS, maxima, strict=True)),
        'allocations_reaching_each_maximum': {
            metric: sum(n for result, n in outcomes.items() if result[i] == maxima[i])
            for i, metric in enumerate(METRICS)
        },
        'allocations_reaching_all_maxima': outcomes[maxima],
        'joint_example_monday_to_friday': examples.get(maxima),
    }


def verify(root=ROOT):
    with verified_snapshot(root) as (_, _, approvals, outcomes):
        with (root / RAW_DIR / 'olist_orders_dataset.csv').open(encoding='utf-8-sig', newline='') as stream:
            work = review_work(csv.DictReader(stream))
        result = compare_allocations(work, 40)
        schedules = [[40] * 5]
        if result['joint_example_monday_to_friday'] is not None:
            schedules.append(result['joint_example_monday_to_friday'])
        report = summarize_handoff_budget(approvals, outcomes, minutes=(540,), weekday_slots=schedules)
        rows = report['cutoffs'][0]['weekday_deferral']['weekday_scenarios']
        for index, plan in enumerate(schedules):
            row = next(r for r in rows if r['slots_monday_to_friday'] == list(plan))
            expected = result['maxima' if index else 'uniform']
            if (row['capacity_on_review_dates_with_slots'] != result['capacity_on_review_dates_with_slots']
                    or any(row[k] != value for k, value in expected.items())):
                raise ValueError('Independent counts differ from the weekday review report')
    return {'status': 'verified', 'scope': 'olist_development', 'months': list(MONTHS),
            'minutes_after_approval_day_end': 540, **result}


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(verify(), indent=2))
