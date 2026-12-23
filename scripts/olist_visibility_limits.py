"""Exact common ingestion-delay limits for gains from visible Olist handoffs."""

from bisect import bisect_left, insort
from collections import Counter
from datetime import timedelta

import pandas as pd

from scripts.compare_olist_review_queues import review_time


def visible_delay_limits(approvals, events, minute):
    """Last whole-minute delay at which each scan precedes the one-time review."""
    if events.index.has_duplicates or events.index.hasnans:
        raise ValueError('Expected a single order-level carrier timestamp per order')
    result = {}
    for key, approval in approvals[['order_id', 'prediction_time']].itertuples(index=False, name=None):
        stamp = events.get(key)
        if pd.isna(stamp) or stamp < approval:
            continue
        elapsed = review_time(approval.date(), minute) - stamp
        if elapsed > timedelta(0):
            minutes, partial = divmod(elapsed, timedelta(minutes=1))
            result[key] = int(minutes) if partial else int(minutes) - 1
    return result


def gain_limits(rankings, finishes, scan_limits, handoffs):
    """Count the earlier scans needed to move each late order into a timely slot.

    For an order at one-based rank p with k possible finishes, at least p - k
    earlier scans must be visible. The (p - k)-th largest visibility limit is
    the last tolerable common lag. Inputs are fixed before using outcomes here.
    """
    base = 0
    deadlines = Counter()
    for day, orders in rankings.items():
        slots = finishes.get(day, ())
        if not slots:
            continue
        earlier = []
        for position, key in enumerate(orders, 1):
            if key in scan_limits:
                insort(earlier, scan_limits[key])
                continue
            if key not in handoffs:
                continue
            possible = bisect_left(slots, handoffs[key])
            if not possible:
                continue
            needed = position - possible
            if needed <= 0:
                base += 1
            elif needed <= len(earlier):
                deadlines[earlier[-needed]] += 1
    maximum = sum(deadlines.values())
    curve = []
    retained = 0
    for limit in sorted(deadlines, reverse=True):
        retained += deadlines[limit]
        curve.append({'last_lag_minutes': limit, 'net': retained, 'next_minute_net': retained - deadlines[limit]})
    thresholds = []
    for percent in (100, 90, 75, 50):
        required = (percent * maximum + 99) // 100
        boundary = next((row for row in curve if row['net'] >= required), None)
        thresholds.append({
            'percent_of_gain': percent, 'required_gain': required if maximum else None,
            'boundary': boundary,
        })
    return {'baseline_hits': base, 'immediate_gain': maximum, 'thresholds': thresholds, 'curve': curve[::-1]}


def limits_table(report):
    when = '班內完成' if 'processing' in report else '定案'
    lines = [
        '## 交運紀錄最晚多久要能查到？', '',
        f'加權先舊、等最久，按{when}時的命中計算。保留比例只看即時可查比原本多出的命中，所需張數向上取整。'
        '延遲按交運至可查的完整分鐘試算，恰好在定案時可查仍算趕不上。', '',
        '| 核准月 | 原命中 | 即時淨增 | 保留比例 | 需多中 | 最多延遲分鐘 | 該分鐘淨增 | 再晚一分鐘淨增 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        result = scope['lag_limits']
        for target in result['thresholds']:
            boundary = target['boundary']
            values = [month, result['baseline_hits'], result['immediate_gain'], f"{target['percent_of_gain']}%",
                      target['required_gain'] or '—']
            values += ([boundary['last_lag_minutes'], boundary['net'], boundary['next_minute_net']]
                       if boundary else ['—'] * 3)
            lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    return [*lines, '', '沒有即時增益時不設門檻。合計不保證每月都能保留相同比例。'
            '假設每筆延遲相同，且可見後不撤回、不更正。', '']
