"""How far must an approval-day candidate pool expand under the existing review seats?"""

from bisect import bisect_left
from itertools import accumulate

from scripts.audit_daily_close_timing import minimum_review_limit


def expansion_limits(gains, needed):
    """Compare concentrating all replacements and spreading them under the smallest daily limit."""
    if needed is None:
        return {'status': 'no_known_late'}
    if not needed:
        return {'status': 'pool_sufficient', 'minimum_days': 0, 'minimum_daily_limit': 0, 'days_at_limit': 0}
    limit = minimum_review_limit(gains, needed)
    if limit['status'] != 'reachable':
        return {'status': 'insufficient_even_with_all_approvals'}
    per_day = limit['minimum_slots_per_review_date']
    ordered = sorted(gains.values(), reverse=True)

    def fewest_days(sizes):
        return 1 + bisect_left(list(accumulate(sizes)), needed)

    return {
        'status': 'reachable', 'minimum_days': fewest_days(ordered),
        'minimum_daily_limit': per_day, 'days_at_limit': fewest_days(min(n, per_day) for n in ordered),
        'gain_at_limit': limit['ceiling_at_minimum'], 'gain_with_one_fewer': limit['ceiling_with_one_fewer'],
    }


def candidate_gap(lists, plans, confirmed, target):
    """Prefer known hits in the current union. Each new hit must still fit its own approval day."""
    pooled = {day: set().union(*(batches[day] for batches in lists.values()))
              for day in next(iter(lists.values()))}
    results = {}
    for order, plan in plans.items():
        rows = {}
        for day in sorted(confirmed):
            reachable = confirmed[day]
            inside = len(reachable.intersection(pooled.get(day, ())))
            outside = len(reachable) - inside
            seats = plan[day][1] if day in plan else 0
            kept = min(inside, seats)
            gain = min(outside, seats - kept)
            rows[day.isoformat()] = {
                'assigned_seats': seats, 'pool_hits': kept, 'outside_reachable': outside,
                'additional_hits': gain, 'blocked_outside': outside - gain,
            }
        original = sum(row['pool_hits'] for row in rows.values())
        gains = {day: row['additional_hits'] for day, row in rows.items()}
        needed = max(0, target - original) if target is not None else None
        results[order] = {
            'pool_hits': original, 'needed': needed,
            'outside_reachable': sum(row['outside_reachable'] for row in rows.values()),
            'blocked_outside': sum(row['blocked_outside'] for row in rows.values()),
            'maximum_gain': sum(gains.values()), 'approval_days_with_gain': sum(n > 0 for n in gains.values()),
            'limits': expansion_limits(gains, needed), 'by_approval_day': rows,
        }
    return results


def concentration(daily):
    """Minimum number of approval days accounting for a share of observed orders, including ties."""
    positive = sorted((n for n in daily.values() if n), reverse=True)
    total = sum(positive)
    if not total:
        return {'orders': 0, 'active_days': 0, 'peak': 0, 'peak_days': [], 'top_three': 0,
                'days_to_half': None, 'days_to_four_fifths': None}
    cumulative = list(accumulate(positive))
    return {
        'orders': total, 'active_days': len(positive), 'peak': positive[0],
        'peak_days': sorted(day for day, n in daily.items() if n == positive[0]),
        'top_three': sum(positive[:3]),
        'days_to_half': 1 + bisect_left(cumulative, (total + 1) // 2),
        'days_to_four_fifths': 1 + bisect_left(cumulative, (4 * total + 4) // 5),
    }


def capacity_split(gaps, daily_slots, confirmed):
    """Remove only the weekday staffing constraint, reserving pool hits first in both cases."""
    result = {}
    for order, gap in gaps.items():
        rows = {}
        for day, eligible in confirmed.items():
            current = gap['by_approval_day'][day.isoformat()]
            outside = current['outside_reachable']
            inside = len(eligible) - outside
            slots = daily_slots.get(day, 0)
            if not 0 <= current['assigned_seats'] <= slots or inside < 0:
                raise ValueError('Assigned seats exceed the approval-day budget or the pool is inconsistent')
            pool_full = min(slots, inside)
            outside_full = min(slots - pool_full, outside)
            recovered = outside_full - current['additional_hits']
            blocked = outside - outside_full
            if recovered < 0 or blocked + recovered != current['blocked_outside']:
                raise ValueError('Outside capacity losses do not reconcile')
            rows[day.isoformat()] = {
                'outside_now': current['additional_hits'], 'outside_staffing_loss': recovered,
                'outside_daily_limit_loss': blocked, 'pool_staffing_loss': pool_full - current['pool_hits'],
                'pool_daily_limit_loss': inside - pool_full,
            }
        fields = ('outside_now', 'outside_staffing_loss', 'outside_daily_limit_loss',
                  'pool_staffing_loss', 'pool_daily_limit_loss')
        totals = {field: sum(row[field] for row in rows.values()) for field in fields}
        result[order] = {**totals, 'by_approval_day': rows}
    return result


def capacity_table(rows, index, orders):
    lines = [
        '### 名單外訂單被排班還是每日一成名額擋住？', '',
        '兩種情境都先保留合併候選可命中的晚到單，再用同一天的空位換入名單外訂單。'
        '只放寬覆核人力時，仍按原來的核准日、時點及一成名額計算。', '',
        '| 核准月 | 覆核順序 | 名單外來得及 | 現有席位可換入 | 排滿一成可再換入 | 排滿仍受限 | '
        '候選內因排班受限 | 候選內因一成受限 |',
        '|---|---|---:|---:|---:|---:|---:|---:|',
    ]
    for month, data in rows:
        point = data['cutoffs'][index]
        for order, label in orders.items():
            row = point['gap_capacity'][order]
            cells = [month, label, point['candidate_gap'][order]['outside_reachable'], row['outside_now'],
                     row['outside_staffing_loss'], row['outside_daily_limit_loss'], row['pool_staffing_loss'],
                     row['pool_daily_limit_loss']]
            lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    return lines + ['', '名單外來得及的張數等於其右側三欄合計。最後兩欄只看候選內的損失。'
                    '這是事後上限，不代表加人後一定能找出這些訂單。', '']


def gap_concentration(gaps):
    daily = next(iter(gaps.values()))['by_approval_day']
    outside = {day: row['outside_reachable'] for day, row in daily.items()}
    result = {'outside_reachable': concentration(outside), 'by_order': {}}
    for order, report in gaps.items():
        days = report['by_approval_day']
        if ({day: row['outside_reachable'] for day, row in days.items()} != outside
                or any(row['additional_hits'] + row['blocked_outside'] != outside[day] for day, row in days.items())):
            raise ValueError('Daily candidate gaps differ across review orders')
        result['by_order'][order] = {
            field: concentration({day: row[field] for day, row in days.items()})
            for field in ('additional_hits', 'blocked_outside')
        }
    return result


def concentration_table(rows, index, orders):
    lines = [
        '### 名單外仍來得及的晚到單集中在哪幾天？', '',
        '按核准日計數。每種覆核順序都將同一批名單外訂單分為可換入和席位不足兩類。'
        '可換入是假設事先知道結果的上限。各列分開按張數由多到少排列，不可把不同列的前三日相加。', '',
        '| 核准月 | 範圍 | 張數 | 有紀錄天數 | 最多的一天（並列取最早） | 單日最多 | 前三日合計 | 至少涵蓋一半所需天數 | 至少涵蓋八成所需天數 |',
        '|---|---|---:|---:|---|---:|---:|---:|---:|',
    ]
    for month, data in rows:
        summary = data['cutoffs'][index]['gap_concentration']
        groups = [('名單外全部', summary['outside_reachable'])]
        for order, label in orders.items():
            for key, scope in (('additional_hits', '可換入'), ('blocked_outside', '席位不足')):
                groups.append((f'{label}／{scope}', summary['by_order'][order][key]))
        for label, group in groups:
            cells = [month, label, group['orders'], group['active_days'], next(iter(group['peak_days']), None),
                     group['peak'], group['top_three'], group['days_to_half'], group['days_to_four_fifths']]
            lines.append('| ' + ' | '.join('—' if x is None else str(x) for x in cells) + ' |')
    return lines + ['']


def gap_table(rows, index, orders):
    status = {'no_known_late': '無已知晚到', 'pool_sufficient': '合併已足夠',
              'insufficient_even_with_all_approvals': '全部仍不足', 'reachable': '需換入'}
    lines = [
        '### 要從名單外換入幾張才可能達三成？', '',
        '只計已知晚到且確定趕得上交運的訂單。先保留各核准日合併候選能命中的訂單，'
        '再以同一天的名單外訂單替換其餘席位。未增加每日預算。', '',
        '最少天數允許集中換入。每日最小上限則讓每個核准日最多換入同樣張數，'
        '最後一欄是在這項限制下最少要動到幾個核准日。各欄都是事先知道結果的下限。', '',
        '| 核准月 | 覆核順序 | 合併命中 | 尚缺 | 名單外可及 | 受限 | 最多可補 | 判讀 | 最少天數 | 每日最小上限 | 限量後最少天數 |',
        '|---|---|---:|---:|---:|---:|---:|---|---:|---:|---:|',
    ]
    for month, data in rows:
        gap = data['cutoffs'][index]['candidate_gap']
        for order, label in orders.items():
            d = gap[order]
            limits = d['limits']
            cells = [month, label, d['pool_hits'], d['needed'], d['outside_reachable'], d['blocked_outside'],
                     d['maximum_gain'], status[limits['status']], limits.get('minimum_days'),
                     limits.get('minimum_daily_limit'), limits.get('days_at_limit')]
            lines.append('| ' + ' | '.join('—' if x is None else str(x) for x in cells) + ' |')
    return lines + ['']
