"""Reserve a fixed part of each scheduled prefix for draws outside all active candidate lists."""

from collections import Counter
from math import inf

from scripts.olist_queue_reference import reference_values


def pooled_orders(lists):
    return {day: set().union(*(batches[day] for batches in lists.values()))
            for day in next(iter(lists.values()))}


def minimum_changes(costs, needed, limit):
    """Choose one feasible tail length per day. Cost of gain j is the j-th non-hit's depth."""
    best = [0] + [inf] * needed
    for day in costs:
        updated = best.copy()
        for gain, cost in enumerate(day, 1):
            if cost > limit or gain > needed:
                break
            for total in range(gain, needed + 1):
                if best[total - gain] + cost < updated[total]:
                    updated[total] = best[total - gain] + cost
        best = updated
    return best[needed]


def tail_requirements(batches, excluded, plan, confirmed, target):
    """Hindsight bound. Replacing past the last available outside hit cannot improve the count."""
    original, costs = 0, []
    for day, (_, seats) in plan.items():
        hits = confirmed.get(day, set())
        outside = len(hits - excluded[day])
        prefix = batches[day][:seats]
        original += len(hits.intersection(prefix))
        replaceable = prefix[max(0, seats - outside):]
        costs.append([depth for depth, key in enumerate(reversed(replaceable), 1) if key not in hits])
    depths = sorted(depth for day in costs for depth in day)
    needed = max(0, target - original) if target is not None else None
    result = {'original_hits': original, 'needed': needed, 'maximum_hits': original + len(depths)}
    if needed is None:
        return {**result, 'status': 'no_known_late'}
    if needed > len(depths):
        return {**result, 'status': 'unreachable'}
    if not needed:
        return {**result, 'status': 'already_met', 'minimum_changes': 0, 'minimum_daily_limit': 0,
                'minimum_changes_at_limit': 0}
    # Each day's costs are strictly increasing, so a cap admits every cheaper gain on that day.
    limit = depths[needed - 1]
    return {
        **result, 'status': 'reachable', 'minimum_daily_limit': limit,
        'minimum_changes': minimum_changes(costs, needed, depths[-1]),
        'minimum_changes_at_limit': minimum_changes(costs, needed, limit),
        'shortfall_with_one_fewer': needed - sum(depth < limit for depth in depths),
    }


def outside_requirements(lists, plans, confirmed, target):
    excluded = pooled_orders(lists)
    return {order: {rank: tail_requirements(batches, excluded, plan, confirmed, target)
                    for rank, batches in lists.items()} for order, plan in plans.items()}


def outside_slots(lists, populations, plans, confirmed, limits):
    """Choose seat counts without using outcomes. Only the removed prefix tail varies by ranking."""
    excluded = pooled_orders(lists)
    results = {}
    for order, plan in plans.items():
        original = {rank: sum(len(confirmed.get(day, set()).intersection(batches[day][:seats]))
                              for day, (_, seats) in plan.items()) for rank, batches in lists.items()}
        cases = []
        for limit in limits:
            draws, removed = [], Counter()
            for day, (_, seats) in plan.items():
                size = populations[day] - len(excluded[day])
                take = min(limit, seats, size)
                if not take:
                    continue
                hits = confirmed.get(day, set())
                draws.append((size, len(hits - excluded[day]), take))
                for rank, batches in lists.items():
                    tail = batches[day][seats - take:seats]
                    removed[rank] += len(hits.intersection(tail))
            mean, low, high = reference_values(tuple(sorted(draws)))
            best = sum(min(available, n) for _, available, n in draws)
            ranks = {}
            for rank, before in original.items():
                kept = before - removed[rank]
                ranks[rank] = {
                    'original_hits': before, 'removed_hits': removed[rank], 'retained_hits': kept,
                    'expected_net': round(mean - removed[rank], 6), 'expected_hits': round(kept + mean, 6),
                    'p025': kept + low, 'p975': kept + high, 'maximum_hits': kept + best,
                }
            cases.append({
                'limit_per_approval_day': limit, 'approval_days_changed': len(draws),
                'reserved_seats': sum(n for _, _, n in draws),
                'expected_added_hits': mean, 'maximum_added_hits': best, 'rankings': ranks,
            })
        results[order] = cases
    return results


def outside_table(rows, index, orders, labels):
    lines = [
        '### 保留部分覆核席位給名單外訂單', '',
        '按核准日從排入覆核的末端讓出席位。從當天所有名單都沒選到的訂單中等機率抽取，不重複抽單。'
        '三成所需仍按已知晚到總數計算。隨機範圍為總命中數的第 2.5 和 97.5 百分位。'
        '最後一欄假設事先知道換入哪些訂單最有利，保留的席位都不重排。', '',
        '| 核准月 | 覆核順序 | 排序 | 每日最多換入 | 實際換入 | 原命中 | 換出命中 | 平均換入命中 | '
        '平均淨增減 | 平均命中 | 隨機範圍 | 三成所需 | 最多命中 |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, data in rows:
        groups = data['cutoffs'][index]['outside_slots']
        target = data['required_for_30_percent']
        for order, name in orders.items():
            for case in groups[order]:
                for rank, r in case['rankings'].items():
                    cells = [month, name, labels[rank], case['limit_per_approval_day'], case['reserved_seats'],
                             r['original_hits'], r['removed_hits'], f"{case['expected_added_hits']:.2f}",
                             f"{r['expected_net']:+.2f}", f"{r['expected_hits']:.2f}",
                             f"{r['p025']} 至 {r['p975']}", target if target is not None else '—', r['maximum_hits']]
                    lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    lines.extend([
        '', '### 保留前段排序時，至少要換幾席？', '',
        '假設能事先知道換入結果，各核准日可自行決定讓出幾席。最少總席數和每日最小上限分別求解。'
        '「限量後最少」是在每日最小上限下，達到三成所需的最少換入總數。', '',
        '| 核准月 | 覆核順序 | 排序 | 原命中 | 尚缺 | 最多命中 | 判讀 | 最少總席數 | 每日最小上限 | 限量後最少 | 上限少一席時尚缺 |',
        '|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|',
    ])
    status = {'reachable': '可達', 'already_met': '原已達標', 'unreachable': '仍不足', 'no_known_late': '無已知晚到'}
    for month, data in rows:
        groups = data['cutoffs'][index]['outside_requirements']
        for order, name in orders.items():
            for rank, r in groups[order].items():
                cells = [month, name, labels[rank], r['original_hits'], r['needed'], r['maximum_hits'],
                         status[r['status']], r.get('minimum_changes'), r.get('minimum_daily_limit'),
                         r.get('minimum_changes_at_limit'), r.get('shortfall_with_one_fewer')]
                lines.append('| ' + ' | '.join('—' if v is None else str(v) for v in cells) + ' |')
    return lines + ['']
