"""Measure how far the Olist candidate search must extend to cover 30% with perfect hindsight."""

import argparse
from collections import Counter
import json

from scripts.audit_daily_close_timing import ROOT, late_clocks, summarize_months, verified_snapshot
from scripts.compare_olist_review_queues import (
    RANK_LABELS, daily_rankings, review_plan, review_time,
)


POLICIES = ('oldest_first', 'weighted_oldest_first')
LABELS = dict(zip(POLICIES, ('先舊單', '加權先舊'), strict=True))


def search_depths(rankings):
    """First extra position needed to reach an order in any list. Freeze before using outcomes."""
    if not rankings:
        raise ValueError('Expected at least one ranking')
    first = next(iter(rankings.values()))
    depths = {}
    for batches in rankings.values():
        if batches.keys() != first.keys():
            raise ValueError('Rankings must cover the same approval dates')
        for day, keys in batches.items():
            if len(set(keys)) != len(keys) or set(keys) != set(first[day]):
                raise ValueError('Each ranking must contain the same unique orders on each day')
            quota = len(keys) // 10
            if not quota:
                continue
            offsets = depths.setdefault(day, {})
            for rank, key in enumerate(keys, 1):
                extra = max(0, rank - quota)
                offsets[key] = min(offsets.get(key, extra), extra)
    return depths


def depth_curve(depths, plan, hits, required):
    """Expand each prefix by the same number of places. Never move a seat across days."""
    if depths.keys() != plan.keys():
        raise ValueError('Each approval date needs a seat allocation')
    candidates, reachable, fitting = Counter(), Counter(), Counter()
    for day, offsets in depths.items():
        _, seats = plan[day]
        if type(seats) is not int or not 0 <= seats <= len(offsets) // 10:
            raise ValueError('Approval-day allocation exceeds its daily budget')
        candidates.update(offsets.values())
        distances = sorted(position for key, position in offsets.items() if key in hits)
        reachable.update(distances)
        fitting.update(distances[:seats])
    rows = []
    size = available = ceiling = 0
    minimum = None
    for extra in range(max(candidates, default=0) + 1):
        size += candidates[extra]
        available += reachable[extra]
        ceiling += fitting[extra]
        rows.append({
            'extra_per_list': extra, 'distinct_candidates': size, 'reachable_in_pool': available,
            'ceiling': ceiling, 'shortfall': max(0, required - ceiling) if required else None,
        })
        if required and minimum is None and ceiling >= required:
            minimum = extra
    return {
        'scheduled': sum(n for _, n in plan.values()), 'minimum_extra_per_list': minimum,
        'status': 'no_known_late' if not required else 'insufficient' if minimum is None else 'reachable',
        'curve': rows,
    }


def compare_depth(approvals, outcomes, minute, slots):
    projection = approvals[['order_id', 'prediction_time', 'order_purchase_timestamp']]
    ranks = {name: daily_rankings(projection, name) for name in RANK_LABELS}
    depths = search_depths(ranks)
    batches = {day: keys[:len(keys) // 10] for day, keys in ranks['earliest_approval'].items() if day in depths}
    plans = {order: review_plan(batches, minute, slots, order) for order in POLICIES}
    late = late_clocks(outcomes.set_index('order_id'))
    hits = {row.Index for row in late.dropna(subset=['carrier']).itertuples()
            if row.carrier > review_time(row.approval_day.date(), minute)}
    required = (3 * len(late) + 9) // 10 if len(late) else None
    return {
        'approvals': len(approvals), 'daily_slots': sum(map(len, batches.values())),
        'known_late': len(late), 'required': required, 'confirmed_reachable': len(hits),
        'by_policy': {name: depth_curve(depths, plan, hits, required) for name, plan in plans.items()},
    }


def audit(root=ROOT, *, minute=540, slots=(40,) * 5):
    if type(minute) is not int or not 0 <= minute < 1440:
        raise ValueError('Expected local review minute between 0 and 1439')
    if len(slots) != 5 or any(type(n) is not int or n < 0 for n in slots):
        raise ValueError('Expected five nonnegative weekday capacities')
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        months, total = summarize_months(approvals, outcomes, lambda a, o: compare_depth(a, o, minute, slots))
    return {
        'scope': 'olist_development', 'source_audit_sha256': receipt['sha256'],
        'minute': minute, 'weekday_slots': list(slots), 'rankings': list(RANK_LABELS),
        'method': 'Expand all three prefixes by the same count on days with positive daily budget. '
                  'Deduplicate candidates before applying the original review seats by approval date. '
                  'Count only known late orders with a valid handoff strictly after weekday review. '
                  'Hindsight ceiling only. No ranking changes, backfill, notifications or processing time.',
        'months': months, 'totals': total,
    }


def markdown(report):
    minute = report['minute']
    slots = '、'.join(map(str, report['weekday_slots']))
    lines = [
        '# 每份候選名單要往後多看幾名？', '',
        f'週一至週五最多排入 {slots} 張，當地 {minute // 60:02}:{minute % 60:02} 覆核。週末順延到週一。',
        '早單、晚單與等最久各從當日一成名額往後看相同名次。合併去重後，只能使用原核准日的覆核席次。'
        '零名額日不擴充。只計已知晚到、交運時間合理且嚴格晚於覆核的訂單。', '',
        '| 核准月 | 分席 | 原名額 | 排入 | 三成所需 | 原候選上限 | 每份至少多看 | 少看一名上限 | 達標時上限 | 達標時去重候選 | 全看上限 |',
        '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for policy, result in scope['by_policy'].items():
            rows, n = result['curve'], result['minimum_extra_per_list']
            limit = '無已知晚到' if not scope['required'] else '仍不足' if n is None else n
            cells = [month, LABELS[policy], scope['daily_slots'], result['scheduled'], scope['required'] or '—',
                     rows[0]['ceiling'], limit, rows[n - 1]['ceiling'] if n else '—',
                     rows[n]['ceiling'] if n is not None else '—',
                     rows[n]['distinct_candidates'] if n is not None else '—', rows[-1]['ceiling']]
            lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    lines.extend(['', '事後上限假設能預先挑對訂單。擴充候選不增加通知或覆核名額，也沒有實際發送通知。'
                  '合計按三個月共同計算，不能保證各月都達標。'])
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minute', type=int, default=540)
    parser.add_argument('--weekday-slots', type=int, nargs=5, default=[40] * 5)
    parser.add_argument('--markdown', action='store_true')
    args = parser.parse_args()
    try:
        report = audit(minute=args.minute, slots=args.weekday_slots)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(markdown(report) if args.markdown else json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
