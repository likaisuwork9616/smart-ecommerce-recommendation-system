"""Replay timed Olist reviews on frozen daily lists, with a fixed same-day shift."""

import argparse
from collections import defaultdict
from datetime import timedelta
from fractions import Fraction
import json

from scripts.audit_daily_close_timing import MONTHS, ROOT, late_clocks, summarize_months, verified_snapshot
from scripts.compare_olist_review_queues import ORDERS, RANK_LABELS, WEIGHTED, freeze_lists, review_plan


def processing_config(minute, seconds, reviewers, end):
    """Resolve a single optional shift for paired comparisons and hindsight ceilings."""
    if seconds is None:
        if reviewers is not None or end is not None:
            raise ValueError('Specify --seconds-per-order to use --reviewers or --end-minute')
        return None, None
    reviewers = 1 if reviewers is None else reviewers
    end = 1020 if end is None else end
    if type(end) is not int or not minute < end <= 1440:
        raise ValueError('Expected a shift end after the start, at most 1440')
    if any(type(n) is not int or n <= 0 for n in (seconds, reviewers)):
        raise ValueError('Expected positive processing seconds and reviewers')
    shift = ((end - minute) * 60, seconds, reviewers)
    return shift, {'end_minute': end, 'reviewers': reviewers, 'seconds_per_order': seconds}


def queued_reviews(batches, plan, order):
    """Freeze positions within each review day before looking at any outcomes."""
    days = defaultdict(list)
    for day in sorted(plan, reverse=order.endswith('newest_first')):
        review, count = plan[day]
        batch = batches[day]
        if order in WEIGHTED:
            # Use the original daily quota even when only a prefix can be admitted.
            days[review].extend((Fraction(i, len(batch)), key) for i, key in enumerate(batch[:count], 1))
        else:
            days[review].extend(enumerate(batch[:count]))
    for start, queue in days.items():
        if order.startswith('round_robin') or order in WEIGHTED:
            queue.sort(key=lambda pair: pair[0])  # Stable ties preserve the order of approval days.
        for position, (_, key) in enumerate(queue):
            yield key, start, position


def simulate_shift(queue, handoffs, shift_seconds, seconds_per_order, reviewers, *, with_hits=False):
    """Process equal-length tasks in queue order. Any uncompleted work expires at shift end."""
    completed = initial = unfinished_hits = waiting = processing = 0
    hits = set() if with_hits else None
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
        elif with_hits:
            hits.add(key)
    summary = {
        'scheduled': len(queue), 'completed': completed, 'unfinished': len(queue) - completed,
        'initial_hits': initial, 'lost_unfinished': unfinished_hits, 'lost_waiting': waiting,
        'lost_processing': processing, 'before_handoff': initial - unfinished_hits - waiting - processing,
    }
    # Only the in-memory paired comparison needs identities. Reports keep the aggregates.
    return (summary, hits) if with_hits else summary


def minimum_staff(queue, handoffs, shift_seconds, seconds_per_order):
    """Find the smallest constant team for each target, without enumerating team sizes."""
    rounds = shift_seconds // seconds_per_order
    peak = max((position + 1 for _, _, position in queue), default=0)
    finish_all = (peak + rounds - 1) // rounds if rounds else (None if peak else 0)
    initial = impossible = required = 0
    for key, start, position in queue:
        carrier = handoffs.get(key)
        if carrier is None or carrier <= start:
            continue
        initial += 1
        allowed = rounds
        if rounds:
            full, remainder = divmod(carrier - start, timedelta(seconds=seconds_per_order))
            # A finish exactly at handoff does not count, even at the end of the shift.
            allowed = min(rounds, full if remainder else full - 1)
        if not allowed:
            impossible += 1
        else:
            # Position p (zero based) must be in one of the first allowed batches.
            required = max(required, position // allowed + 1)
    return {
        'peak_scheduled': peak, 'minimum_to_finish_all': finish_all,
        'initial_hits': initial, 'unavoidable_losses': impossible, 'maximum_hits': initial - impossible,
        'minimum_to_keep_all_hits': None if impossible else required, 'minimum_for_maximum_hits': required,
    }


def compare_shifts(approvals, outcomes, *, start, end, slots, durations, reviewers, with_staffing=False,
                   with_weighted=False):
    lists = {name: freeze_lists(approvals, name) for name in RANK_LABELS}
    orders = ORDERS + WEIGHTED if with_weighted else ORDERS
    plans = {order: review_plan(lists['earliest_approval'], start, slots, order) for order in orders}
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
    summary = {
        'snapshot_approvals': len(approvals), 'daily_slots': sum(map(len, lists['earliest_approval'].values())),
        'known_late': len(clocks), 'required_for_30_percent': target, 'scenarios': scenarios,
    }
    if with_staffing:
        summary['staffing'] = []
        for seconds in durations:
            rankings = {
                rank: {order: minimum_staff(queue, handoffs, (end - start) * 60, seconds)
                       for order, queue in by_order.items()}
                for rank, by_order in queues.items()
            }
            summary['staffing'].append({'seconds_per_order': seconds, 'rankings': rankings})
    return summary


def audit(root=ROOT, *, start=540, end=1020, slots=(40,) * 5, durations=(60, 300, 600, 900), reviewers=(1,),
          with_staffing=False, with_weighted=False):
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= 1440:
        raise ValueError('Expected start and end minutes within a single day, with start before end')
    if len(slots) != 5 or any(type(n) is not int or n < 0 for n in slots):
        raise ValueError('Expected five nonnegative weekday capacities')
    if not durations or not reviewers or any(type(n) is not int or n < 1 for n in (*durations, *reviewers)):
        raise ValueError('Expected positive integer processing seconds and reviewer counts')
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        months, totals = summarize_months(approvals, outcomes, lambda a, o: compare_shifts(
            a, o, start=start, end=end, slots=slots, durations=sorted(set(durations)), reviewers=sorted(set(reviewers)),
            with_staffing=with_staffing, with_weighted=with_weighted,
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


ORDER_LABELS = dict(zip(ORDERS, ('先舊單', '先新單', '輪流先舊', '輪流先新'), strict=True))
ORDER_LABELS.update(zip(WEIGHTED, ('加權先舊', '加權先新'), strict=True))


def markdown(report, order):
    """Show one cross-day order at a time, with all three within-day rankings."""
    def clock(m):
        return f'{m // 60:02}:{m % 60:02}'

    def row(values):
        return '| ' + ' | '.join('無法達成' if x is None else str(x) for x in values) + ' |'

    schedule = '、'.join(map(str, report['slots_monday_to_friday']))
    months = [*report['months'].items(), ('合計', report['totals'])]
    lines = [
        f'# Olist 逐張覆核試算（{ORDER_LABELS[order]}）', '',
        f"當地 {clock(report['start_minute'])} 開始，最晚 {clock(report['end_minute'])} 完成。"
        f'週一至週五依序最多排入 {schedule} 張。週末順延到週一，不遞補、不跨日。',
        '每天按核准件數取一成，無條件捨去。早單和晚單看核准時間，等最久看下單至核准的時間。'
        '所有人同時上班，假設每張耗時相同，沒有休息。未知結果也占時間。', '',
        '開工命中只計已知晚到且開工時尚未交運的訂單。先扣未完成，再扣排隊和處理期間交運的張數。'
        '與交運同時完成也算錯過。三成缺口按全部已知晚到單計算，沒有已知晚到單時顯示「—」。'
        '這是開發資料回放，未發送通知。', '',
    ]
    if order in WEIGHTED:
        lines.extend(['跨日分席和逐張處理使用同一順序。每次優先處理原名額除以「已分席數加一」最高的核准日，'
                      '同分時按標題所列的先舊或先新決定。', ''])
    for index, scenario in enumerate(report['totals']['scenarios']):
        lines.extend([
            f"## {scenario['reviewers']} 人，每張 {scenario['seconds_per_order']} 秒", '',
            '| 核准月 | 排序 | 排入 | 完成 | 未完成 | 開工命中 | 未完成損失 | 排隊損失 | 處理損失 | 趕上交運 | 三成缺口 |',
            '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
        ])
        for month, data in months:
            for rank, label in RANK_LABELS.items():
                d = data['scenarios'][index]['rankings'][rank][order]
                lines.append(row([month, label, d['scheduled'], d['completed'], d['unfinished'], d['initial_hits'],
                                  d['lost_unfinished'], d['lost_waiting'], d['lost_processing'], d['before_handoff'],
                                  d['shortfall'] if d['shortfall'] is not None else '—']))
        lines.append('')
    if 'staffing' in report['totals']:
        lines.extend([
            '## 固定人數的下限', '',
            '做完全部排入的工作和保留開工命中是兩個不同目標。先到交運時點或班次太短時，'
            '即使每張都能立刻開始，也可能無法保留全部命中。沒有工作或命中要保留時，人數下限為 0。'
            '下限由這批歷史資料推算，不限於上面列出的人數。', '',
            '| 每張秒數 | 核准月 | 排序 | 單日最多排入 | 全做完最少人數 | 開工命中 | 全保留最少人數 | 必失 | 最多保留 | 達上限最少人數 |',
            '|---:|---|---|---:|---:|---:|---:|---:|---:|---:|',
        ])
        for index, scenario in enumerate(report['totals']['staffing']):
            for month, data in months:
                for rank, label in RANK_LABELS.items():
                    d = data['staffing'][index]['rankings'][rank][order]
                    lines.append(row([scenario['seconds_per_order'], month, label, d['peak_scheduled'],
                                      d['minimum_to_finish_all'], d['initial_hits'], d['minimum_to_keep_all_hits'],
                                      d['unavoidable_losses'], d['maximum_hits'], d['minimum_for_maximum_hits']]))
    return '\n'.join(lines).rstrip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start-minute', type=int, default=540, help='Local minutes after midnight, default 09:00')
    parser.add_argument('--end-minute', type=int, default=1020, help='Inclusive finish deadline, default 17:00')
    parser.add_argument('--weekday-slots', type=int, nargs=5, metavar=('MON', 'TUE', 'WED', 'THU', 'FRI'),
                        default=[40] * 5)
    parser.add_argument('--seconds-per-order', type=int, nargs='+', default=[60, 300, 600, 900])
    parser.add_argument('--reviewers', type=int, nargs='+', default=[1])
    parser.add_argument('--staffing', action='store_true', help='Find the minimum constant team sizes for each goal')
    parser.add_argument('--weighted-review', action='store_true',
                        help='Include weighted_oldest_first and weighted_newest_first in the shift replay')
    parser.add_argument('--markdown', nargs='?', const='oldest_first', choices=ORDER_LABELS, metavar='ORDER',
                        help='Show a Chinese table for one queue order, default oldest_first')
    args = parser.parse_args()
    try:
        result = audit(start=args.start_minute, end=args.end_minute, slots=args.weekday_slots,
                       durations=args.seconds_per_order, reviewers=args.reviewers, with_staffing=args.staffing,
                       with_weighted=args.weighted_review or args.markdown in WEIGHTED)
    except ValueError as exc:
        parser.error(str(exc))
    print(markdown(result, args.markdown) if args.markdown else json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
