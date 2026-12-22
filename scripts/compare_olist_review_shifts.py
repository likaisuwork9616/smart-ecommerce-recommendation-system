"""Replay timed Olist reviews on frozen daily lists, with a fixed same-day shift."""

import argparse
from collections import defaultdict
from datetime import timedelta
import json

from scripts.audit_daily_close_timing import MONTHS, ROOT, late_clocks, summarize_months, verified_snapshot
from scripts.compare_olist_review_queues import ORDERS, RANK_LABELS, freeze_lists, review_plan


def queued_reviews(batches, plan, order):
    """Freeze positions within each review day before looking at any outcomes."""
    days = defaultdict(list)
    for day in sorted(plan, reverse=order.endswith('newest_first')):
        review, count = plan[day]
        days[review].extend(enumerate(batches[day][:count]))
    for start, queue in days.items():
        if order.startswith('round_robin'):
            queue.sort(key=lambda pair: pair[0])  # Stable ties preserve the order of approval days.
        for position, (_, key) in enumerate(queue):
            yield key, start, position


def simulate_shift(queue, handoffs, shift_seconds, seconds_per_order, reviewers):
    """Process equal-length tasks in queue order. Any uncompleted work expires at shift end."""
    completed = initial = unfinished_hits = waiting = processing = 0
    for key, start, position in queue:
        begins = position // reviewers * seconds_per_order
        finishes = begins + seconds_per_order
        completed += finishes <= shift_seconds
        carrier = handoffs.get(key)
        if carrier is None or carrier <= start:
            continue
        initial += 1
        if finishes > shift_seconds:
            unfinished_hits += 1
        elif carrier <= start + timedelta(seconds=begins):
            waiting += 1
        elif carrier <= start + timedelta(seconds=finishes):
            processing += 1
    return {
        'scheduled': len(queue), 'completed': completed, 'unfinished': len(queue) - completed,
        'initial_hits': initial, 'lost_unfinished': unfinished_hits, 'lost_waiting': waiting,
        'lost_processing': processing, 'before_handoff': initial - unfinished_hits - waiting - processing,
    }


def compare_shifts(approvals, outcomes, *, start, end, slots, durations, reviewers):
    lists = {name: freeze_lists(approvals, name) for name in RANK_LABELS}
    plans = {order: review_plan(lists['earliest_approval'], start, slots, order) for order in ORDERS}
    queues = {
        rank: {order: list(queued_reviews(batches, plan, order)) for order, plan in plans.items()}
        for rank, batches in lists.items()
    }
    clocks = late_clocks(outcomes.set_index('order_id'))
    handoffs = clocks['carrier'].dropna().to_dict()
    target = (len(clocks) * 3 + 9) // 10 if len(clocks) else None
    scenarios = []
    for staff in reviewers:
        for seconds in durations:
            results = {}
            for rank, by_order in queues.items():
                results[rank] = {}
                for order, queue in by_order.items():
                    detail = simulate_shift(queue, handoffs, (end - start) * 60, seconds, staff)
                    detail['shortfall'] = max(0, target - detail['before_handoff']) if target else None
                    results[rank][order] = detail
            scenarios.append({'reviewers': staff, 'seconds_per_order': seconds, 'rankings': results})
    return {
        'snapshot_approvals': len(approvals), 'daily_slots': sum(map(len, lists['earliest_approval'].values())),
        'known_late': len(clocks), 'required_for_30_percent': target, 'scenarios': scenarios,
    }


def audit(root=ROOT, *, start=540, end=1020, slots=(40,) * 5, durations=(60, 300, 600, 900), reviewers=(1,)):
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= 1440:
        raise ValueError('Expected start and end minutes within a single day, with start before end')
    if len(slots) != 5 or any(type(n) is not int or n < 0 for n in slots):
        raise ValueError('Expected five nonnegative weekday capacities')
    if not durations or not reviewers or any(type(n) is not int or n < 1 for n in (*durations, *reviewers)):
        raise ValueError('Expected positive integer processing seconds and reviewer counts')
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        months, totals = summarize_months(approvals, outcomes, lambda a, o: compare_shifts(
            a, o, start=start, end=end, slots=slots, durations=sorted(set(durations)), reviewers=sorted(set(reviewers)),
        ))
    return {
        'status': 'verified', 'scope': 'olist_development', 'approval_months': list(MONTHS),
        'source_audit_sha256': receipt['sha256'], 'slots_monday_to_friday': list(slots),
        'start_minute': start, 'end_minute': end,
        'method': 'Select floor(10%) per approval day. Defer weekends to Monday. Keep the scheduled order, '
                  'including unknown outcomes. Assume equal durations, simultaneous starts and no breaks. '
                  'Finish by shift end and strictly before handoff. No backfill or carryover.',
        'interpretation': 'Development replay only. Staff availability, service times and notifications unverified.',
        'months': months, 'totals': totals,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start-minute', type=int, default=540, help='Local minutes after midnight, default 09:00')
    parser.add_argument('--end-minute', type=int, default=1020, help='Inclusive finish deadline, default 17:00')
    parser.add_argument('--weekday-slots', type=int, nargs=5, metavar=('MON', 'TUE', 'WED', 'THU', 'FRI'),
                        default=[40] * 5)
    parser.add_argument('--seconds-per-order', type=int, nargs='+', default=[60, 300, 600, 900])
    parser.add_argument('--reviewers', type=int, nargs='+', default=[1])
    args = parser.parse_args()
    try:
        result = audit(start=args.start_minute, end=args.end_minute, slots=args.weekday_slots,
                       durations=args.seconds_per_order, reviewers=args.reviewers)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
