"""Reserve a fixed part of each scheduled prefix for draws outside all active candidate lists."""

from collections import Counter

from scripts.olist_queue_reference import reference_values


def outside_slots(lists, populations, plans, confirmed, limits):
    """Choose seat counts without using outcomes. Only the removed prefix tail varies by ranking."""
    excluded = {day: set().union(*(batches[day] for batches in lists.values()))
                for day in next(iter(lists.values()))}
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
    return lines + ['']
