"""Exact timing limits for visibility before review and dispatch after completion."""

from bisect import bisect_left, insort
from collections import Counter
from datetime import timedelta

import pandas as pd

from scripts.compare_olist_review_queues import review_time


def last_whole_minute(elapsed):
    """Largest integer minute strictly within a positive interval, including subsecond gaps."""
    minutes, partial = divmod(elapsed, timedelta(minutes=1))
    return int(minutes) if partial else int(minutes) - 1


def dispatch_limits(batches, finishes, handoffs, *, closes=None):
    """Keep seats frozen. A delivery exactly at close is allowed, one at handoff is too late."""
    result = {}
    for day, positions in finishes.items():
        for key, finish in zip(batches[day], positions):
            if key not in handoffs or finish >= handoffs[key]:
                continue
            limit = last_whole_minute(handoffs[key] - finish)
            if closes is not None:
                if finish > closes[day]:
                    raise ValueError('Completion after the scheduled close')
                remaining = (closes[day] - finish) // timedelta(minutes=1)
                limit = min(limit, int(remaining))
            result[key] = limit
    return result


def dispatch_comparison(prior, current, delays):
    """Both lists wait the same time. A relative gain can grow even as both counts fall."""
    if any(current.get(key, -1) < limit for key, limit in prior.items()):
        raise ValueError('Removing known handoffs cannot shorten an existing opportunity')
    ordered = sorted(current.values())
    # Drop floor(n / 10) at most. The next expiry is inclusive; ties expire together.
    boundary = ordered[len(ordered) // 10] if ordered else None
    rows = []
    for delay in delays:
        baseline = sum(limit >= delay for limit in prior.values())
        remaining = sum(limit >= delay for limit in ordered)
        rows.append({
            'minutes': delay, 'baseline': baseline, 'remaining': remaining,
            'lost_after_completion': len(current) - remaining, 'net': remaining - baseline,
        })
    return {
        'last_minutes_for_90_percent': boundary,
        'at_limit': sum(limit >= boundary for limit in ordered) if ordered else None,
        'one_minute_later': sum(limit > boundary for limit in ordered) if ordered else None,
        'delays': rows,
    }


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
            result[key] = last_whole_minute(elapsed)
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


def omission_costs(days):
    """Smallest total omissions that can lose at least j of the incremental hits, for every j.

    Each day's histogram maps an omission count to the additional hits first
    lost at that count. One omission may cost multiple hits. Combine dates by
    total losses, then close gaps where a tie made an exact loss infeasible.
    """
    costs = {0: 0}
    for thresholds in days:
        if not thresholds:
            continue
        options = {0: 0}
        lost = 0
        for missing, count in sorted(thresholds.items()):
            lost += count
            options[lost] = missing
        merged = {}
        for previous, spent in costs.items():
            for more, price in options.items():
                combined = previous + more
                total = spent + price
                if combined not in merged or merged[combined] > total:
                    merged[combined] = total
        costs = merged
    maximum = max(costs)
    result = [costs[maximum]] * (maximum + 1)
    for index in range(maximum - 1, -1, -1):
        result[index] = min(result[index + 1], costs.get(index, result[index + 1]))
    return result


def missing_scan_bounds(rankings, finishes, scan_limits, handoffs, lag, immediate_gain):
    """Worst case with unequal lags up to lag minutes and additional missing scans.

    A visible scan can only remove a nontimely order. Thus the common maximum
    lag minimizes gains. For a fixed number of omissions in an approval day,
    losing the first visible scans in ranking order removes the most scans
    from every prefix simultaneously, so the resulting lower bound is tight.
    """
    thresholds = []
    for day, keys in rankings.items():
        slots = finishes.get(day, ())
        if not slots:
            continue
        visible = 0
        lost_at = Counter()
        for position, key in enumerate(keys, 1):
            if key in scan_limits:
                visible += scan_limits[key] >= lag
                continue
            if key not in handoffs:
                continue
            possible = bisect_left(slots, handoffs[key])
            needed = position - possible
            if possible and 0 < needed <= visible:
                lost_at[visible - needed + 1] += 1
        thresholds.append(lost_at)
    costs = omission_costs(thresholds)
    gain = len(costs) - 1
    required = (9 * immediate_gain + 9) // 10 if immediate_gain else None
    first_failure = None
    if required is not None:
        first_failure = 0 if gain < required else costs[gain - required + 1]
    return {
        'max_lag_minutes': lag, 'minimum_net': gain, 'required_for_90_percent': required,
        'net_with_one_missing': sum(cost > 1 for cost in costs),
        'net_with_five_missing': sum(cost > 5 for cost in costs),
        'minimum_missing_below_90_percent': first_failure,
        'minimum_omissions_by_lost_hit_count': costs,
    }


def daily_error_thresholds(keys, slots, visible, handoffs, *, allow_missing):
    """Fewest wrong order flags needed for each loss, letting later ranks fill vacated slots.

    A state records the number of occupied positions and timely hits. Only the cheapest path
    to each state matters because the remaining ranked orders and finish positions are fixed.
    An unfiltered non-hit is never worth excluding in a worst case: keeping it can only delay
    later orders. A correctly filtered scan can re-enter only in the mixed-error scenario.
    """
    if not slots:
        return 0, {}
    states = {(0, 0): 0}
    completed = {}
    for key in keys:
        filtered = key in visible
        if filtered and not allow_missing:
            continue
        stop = bisect_left(slots, handoffs[key]) if key in handoffs else 0
        if filtered and stop:
            raise ValueError('A visible handoff cannot be a future hit')
        following = {}
        for (filled, hits), cost in states.items():
            hit = filled < stop
            if filtered or hit:
                price = cost + int(not filtered)
                state = (filled, hits)
                if price < following.get(state, price + 1):
                    following[state] = price
            price = cost + int(filtered)
            total = hits + hit
            if filled + 1 == len(slots):
                completed[total] = min(completed.get(total, price), price)
            else:
                state = (filled + 1, total)
                if price < following.get(state, price + 1):
                    following[state] = price
        states = following
        if not states:
            break
    for (_, hits), cost in states.items():
        completed[hits] = min(completed.get(hits, cost), cost)
    clean = next(hits for hits, cost in completed.items() if not cost)
    # Convert a per-day frontier into added losses at each distinct cost.
    maximum_loss = {0: 0}
    for hits, cost in completed.items():
        maximum_loss[cost] = max(maximum_loss.get(cost, 0), clean - hits)
    thresholds = {}
    prior = 0
    for cost, lost in sorted(maximum_loss.items()):
        if lost > prior:
            thresholds[cost] = lost - prior
            prior = lost
    return clean, thresholds


def scan_error_bounds(rankings, finishes, scan_limits, handoffs, lag, baseline, immediate_gain, *, allow_missing):
    """Bound lost hits under wrong exclusions alone, or one shared budget for both error directions."""
    visible = {key for key, limit in scan_limits.items() if lag <= limit}
    days = [daily_error_thresholds(keys, finishes.get(day, ()), visible, handoffs, allow_missing=allow_missing)
            for day, keys in rankings.items()]
    clean = sum(hits for hits, _ in days)
    costs = omission_costs(thresholds for _, thresholds in days)
    if len(costs) != clean + 1:
        raise ValueError('Wrong exclusions must be able to remove all hits')
    net = clean - baseline
    required = (9 * immediate_gain + 9) // 10 if immediate_gain else None
    return {
        'max_lag_minutes': lag, 'allow_missing': allow_missing,
        'clean_hits': clean, 'clean_net': net,
        'net_with_one_error': sum(cost > 1 for cost in costs) - baseline,
        'net_with_five_errors': sum(cost > 5 for cost in costs) - baseline,
        'minimum_errors_below_90_percent': costs[max(0, net - required + 1)] if required else None,
        'minimum_errors_without_advantage': costs[max(0, net)],
        'minimum_errors_by_lost_hit_count': costs,
    }


def error_table(report):
    lines = [
        '## 誤排除還能處理的訂單，會少中幾張？', '',
        '以加權先舊、等最久為準。延遲固定為各列分鐘數。每張訂單的排除判定錯一次算一筆，'
        '誤排除後仍依原排序往後取。合併兩種錯誤時，誤排除和漏登共用同一額度。', '',
        '| 核准月 | 延遲分鐘 | 允許的錯誤 | 無錯淨增 | 最多錯 1 筆淨增下限 | 最多錯 5 筆淨增下限 | '
        '跌破九成最少錯幾筆 | 不再優於原名單最少錯幾筆 |',
        '|---|---:|---|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for row in scope['scan_errors']:
            threshold = row['minimum_errors_below_90_percent']
            values = [month, row['max_lag_minutes'], '誤排除或漏登' if row['allow_missing'] else '僅誤排除',
                      row['clean_net'], row['net_with_one_error'], row['net_with_five_errors'],
                      threshold if threshold is not None else '—', row['minimum_errors_without_advantage']]
            lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    return [*lines, '', '九成以即時可查的新增命中為準。淨增為負表示少於原名單。'
            '這是最不利組合的影響，無法推算實際錯誤率。', '']


def missing_table(report):
    lines = [
        '## 部分交運紀錄漏登，還能保留多少增益？', '',
        '每筆延遲可以不同，均不超過指定分鐘數。另從整個期間最多漏掉 1 或 5 筆原可查的交運紀錄。'
        '假設其餘紀錄準確，排班與排序固定。各欄列出最不利情況下仍能多命中的張數。', '',
        '| 核准月 | 延遲上限分鐘 | 即時淨增 | 九成所需 | 未漏登下限 | 漏 1 筆下限 | 漏 5 筆下限 | 跌破九成最少漏幾筆 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for row in scope['missing_scans']:
            n = row['minimum_missing_below_90_percent']
            values = [month, row['max_lag_minutes'], scope['lag_limits']['immediate_gain'],
                      row['required_for_90_percent'] or '—', row['minimum_net'], row['net_with_one_missing'],
                      row['net_with_five_missing'], n if n is not None else '—']
            lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    return [*lines, '', '最少漏 0 筆表示延遲本身就可能讓增益低於九成。沒有即時增益時不設門檻。'
            '合計共用同一漏登筆數，不能直接加總各月下限。', '']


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
