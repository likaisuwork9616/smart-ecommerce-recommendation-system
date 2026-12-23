"""How much of a fixed candidate ranking would need an independent scan check?"""

from collections import Counter, defaultdict
from datetime import timedelta

from scripts.compare_olist_review_queues import review_time


MAX_ERRORS = 5


def daily_prefix_hits(keys, slots, visible, handoffs, budget=MAX_ERRORS):
    """Worst hits for each protected prefix and each remaining number of wrong flags.

    Check ranks in order. Stop when every usable finish is already assigned.
    Beyond the protected prefix, a wrong flag can either skip the order or
    reintroduce it. All finish times and original ranks remain fixed.
    """
    # Only the first len(slots) + budget unfiltered orders could ever be needed.
    prefix = [(0, 0)]
    candidates = []
    used = clean = 0
    for key in keys:
        if not slots or used >= len(slots) + budget:
            break
        filtered = key in visible
        candidates.append((filtered, handoffs.get(key)))
        if not filtered:
            if used < len(slots):
                clean += key in handoffs and slots[used] < handoffs[key]
            used += 1
        if prefix[-1][0] < len(slots):
            prefix.append((used, clean))

    # suffix[j][e] is the fewest hits from the remaining ranks with j finishes
    # already assigned and at most e more bad flags. No candidate means no hits.
    hits = [[clean] * (budget + 1) for _ in prefix]
    suffix = [[0] * (budget + 1) for _ in range(len(slots) + 1)]
    for index in reversed(range(len(candidates))):
        filtered, deadline = candidates[index]
        current = []
        for j, finish in enumerate(slots):
            hit = deadline is not None and finish < deadline
            take = [count + hit for count in suffix[j + 1]]
            skip = suffix[j]
            normal, flipped = (skip, take) if filtered else (take, skip)
            current.append([normal[0], *(min(normal[e], flipped[e - 1]) for e in range(1, budget + 1))])
        suffix = [*current, suffix[-1]]
        if index < len(prefix):
            filled, earned = prefix[index]
            hits[index] = [earned + count for count in suffix[filled]]
    return hits


def combine_days(curves, prefix, budget=MAX_ERRORS):
    """Spend one shared error allowance over all approval dates, even for a shared Monday shift."""
    return combine_bounds((rows[min(prefix, len(rows) - 1)] for rows in curves), budget)


def combine_bounds(days, budget=MAX_ERRORS):
    minimum = [0] * (budget + 1)
    for day in days:
        minimum = [min(day[i] + minimum[e - i] for i in range(e + 1)) for e in range(budget + 1)]
    return minimum


def check_depth(keys, visible, positions):
    """How many ranks would fill the planned positions before any cost is charged?"""
    if not positions:
        return 0
    for rank, key in enumerate(keys, 1):
        positions -= int(key not in visible)
        if not positions:
            return rank
    return len(keys)


def allocate_spare_checks(starts, finishes, limits, duration, cost):
    """Use the slack after the last planned position, sharing each batch across approval days."""
    shifts = defaultdict(list)
    for day, start in starts.items():
        if limits[day]:
            shifts[start].append(day)
    assigned = Counter()
    by_shift = {}
    for start, days in sorted(shifts.items()):
        last = max(finishes[day][-1] for day in days)
        spare = duration - int((last - start).total_seconds())
        if spare < 0 or cost < 0:
            raise ValueError('Expected a nonnegative lookup cost and an in-shift finish')
        total = sum(limits[day] for day in days)
        budget = min(total, spare // cost) if cost else total
        # Each pass checks just the next rank per active date. A full date drops out.
        active = sorted(days)
        left = budget
        while left:
            for day in active[:left]:
                assigned[day] += 1
                left -= 1
            active = [day for day in active if assigned[day] < limits[day]]
        by_shift[start.date().isoformat()] = {
            'spare_seconds': spare, 'requested': total, 'assigned': budget,
            'lookup_seconds': budget * cost, 'remaining_seconds': spare - budget * cost,
        }
    return assigned, by_shift


def charge_checks(rankings, finishes, scan_limits, handoffs, minute, shift, reference, checks, ranks, seconds,
                  *, keep_finishes=False):
    """Freeze the lookup workload before evaluating labels. All reviewers wait for one serial lookup batch."""
    lag = reference['max_lag_minutes']
    baseline = reference['clean_hits'] - reference['clean_net']
    visible = {key for key, limit in scan_limits.items() if lag <= limit}
    starts = {day: review_time(day, minute) for day in rankings}
    depth = {day: check_depth(keys, visible, len(finishes.get(day, ()))) for day, keys in rankings.items()}
    duration = shift[0]
    output = []
    for cap in ranks:
        limits = {day: min(cap, width) for day, width in depth.items()}
        planned = Counter()
        for day, width in limits.items():
            planned[starts[day]] += width
        target = checks['curve'][min(cap, len(checks['curve']) - 1)]
        if (sum(planned.values()) != target['orders_checked']
                or max(planned.values(), default=0) != target['peak_checks_per_shift']):
            raise ValueError('Check workload disagrees with the frozen plan')
        for cost in seconds:
            assigned = limits
            batch = planned
            if keep_finishes:
                assigned, schedule = allocate_spare_checks(starts, finishes, limits, duration, cost)
                batch = Counter()
                for day, width in assigned.items():
                    batch[starts[day]] += width
            curves = []
            available = 0
            for day, keys in rankings.items():
                start = starts[day]
                delay = min(duration, batch[start] * cost)
                moved = [t + timedelta(seconds=delay) for t in finishes.get(day, ())
                         if (t - start).total_seconds() + delay <= duration]
                available += len(moved)
                profile = daily_prefix_hits(keys, moved, visible, handoffs)
                curves.append(profile[min(assigned[day], len(profile) - 1)])
            minimum = combine_bounds(curves)
            if not cost and (minimum[0] != reference['clean_hits']
                             or minimum[1] - baseline != target['net_with_one_error']
                             or minimum[5] - baseline != target['net_with_five_errors']):
                raise ValueError('Zero-time checks must preserve the original bounds')
            output.append({
                'daily_rank_limit': cap, 'seconds_per_check': cost, 'planned_checks': sum(batch.values()),
                'peak_lookup_seconds': max(batch.values(), default=0) * cost,
                'shifts_with_unfinished_checks': sum(n * cost > duration for n in batch.values()),
                'usable_finishes': available, 'clean_hits': minimum[0],
                'net_with_one_error': minimum[1] - baseline, 'net_with_five_errors': minimum[5] - baseline,
                'change_vs_no_checks_with_five_errors': minimum[5] - baseline - reference['net_with_five_errors'],
            })
            if keep_finishes:
                if available != sum(map(len, finishes.values())):
                    raise ValueError('Checks displaced a protected finish')
                output[-1].update({
                    'by_review_date': schedule,
                    'skipped_checks': sum(planned.values()) - sum(batch.values()),
                    'shifts_without_checks': sum(not row['assigned'] for row in schedule.values()),
                    'partially_checked_shifts': sum(0 < row['assigned'] < row['requested'] for row in schedule.values()),
                })
    return output


def prefix_checks(rankings, finishes, scan_limits, handoffs, minute, reference, immediate_gain):
    lag = reference['max_lag_minutes']
    baseline = reference['clean_hits'] - reference['clean_net']
    visible = {key for key, last in scan_limits.items() if last >= lag}
    days = {day: daily_prefix_hits(keys, finishes.get(day, ()), visible, handoffs)
            for day, keys in sorted(rankings.items())}
    width = max((len(rows) - 1 for rows in days.values()), default=0)
    required = (9 * immediate_gain + 9) // 10 if immediate_gain else None
    curve = []
    for cap in range(width + 1):
        checks = Counter()
        for day, rows in days.items():
            checks[review_time(day, minute).date()] += min(cap, len(rows) - 1)
        hits = combine_days(days.values(), cap)
        curve.append({
            'daily_rank_limit': cap, 'orders_checked': sum(checks.values()),
            'peak_checks_per_shift': max(checks.values(), default=0),
            'net_with_one_error': hits[1] - baseline, 'net_with_five_errors': hits[5] - baseline,
        })
    for field in ('net_with_one_error', 'net_with_five_errors'):
        if curve[0][field] != reference[field] or curve[-1][field] != reference['clean_net']:
            raise ValueError('Protected ranks disagree with the unprotected or fully checked list')
    boundaries = {}
    for name, field in (('one', 'net_with_one_error'), ('five', 'net_with_five_errors')):
        boundaries[name] = (next((row for row in curve if row[field] >= required), None)
                            if required is not None else None)
    return {
        'lag_minutes': lag, 'required_for_90_percent': required, 'clean_net': reference['clean_net'],
        'first_sufficient_prefix': boundaries, 'curve': curve,
        'single_error_impact_by_approval_date': {
            day.isoformat(): {
                'largest_loss': rows[0][0] - rows[0][1],
                'ranks_to_check_to_prevent_loss': next(i for i, row in enumerate(rows) if row[0] == row[1]),
            }
            for day, rows in days.items()
        },
    }


def prefix_table(report):
    lines = [
        '## 定案前要交叉核對前幾名？', '',
        '假設另一來源能在定案前正確核對排除判定。每日從原排序第一名開始，包含被排除者。'
        '查滿指定名次或排滿當天可用位置就停。每班最多查幾張按實際開工日加總，包含週一合併的日期。', '',
        '| 核准月 | 延遲分鐘 | 最多錯幾張 | 九成所需 | 不複查淨增下限 | 每日查到第幾名 | '
        '整期查幾張 | 每班最多查幾張 | 複查後淨增下限 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for data in scope['prefix_checks']:
            for name, count, key in (('one', 1, 'net_with_one_error'), ('five', 5, 'net_with_five_errors')):
                point = data['first_sufficient_prefix'][name]
                values = [month, data['lag_minutes'], count, data['required_for_90_percent'] or '—',
                          data['curve'][0][key]]
                if point is None:
                    values += ['無增益' if not data['required_for_90_percent'] else '延遲已超限', '—', '—', '—']
                else:
                    values += [point['daily_rank_limit'], point['orders_checked'],
                               point['peak_checks_per_shift'], point[key]]
                lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    lines.extend(['', '錯誤包含漏登和誤排除，每列共用一份額度。名次 0 代表不用加查。'
                  '以開發資料回推所需範圍，未扣除查詢時間，也未確認第二來源可用。', ''])
    alerts = []
    for data in report['totals']['prefix_checks']:
        for day, row in data['single_error_impact_by_approval_date'].items():
            if row['largest_loss'] > 1:
                alerts.append(f"| {day} | {data['lag_minutes']} | {row['largest_loss']} | "
                              f"{row['ranks_to_check_to_prevent_loss']} |")
    if alerts:
        lines.extend(['### 哪些日期只錯一張就可能少中兩張以上？', '',
                      '只用於事後核對。最右欄以當日單一判定錯誤不再造成任何損失為準。', '',
                      '| 核准日 | 延遲分鐘 | 最多少中 | 避免損失需查到第幾名 |',
                      '|---|---:|---:|---:|', *alerts, ''])
    return lines


def check_cost_table(report):
    protect = report['check_workload'].get('keep_finishes', False)
    details = []
    lines = [
        '## 查詢占用班內時間，還值得多查嗎？', '',
        '每班先逐張查，查完才開始覆核。週末累積到同一班的訂單共用查詢時間。'
        '查詢量按原班次可用位置先排定，沒有利用延後開工才出現的交運資訊。', '',
        '| 核准月 | 延遲分鐘 | 每日查到第幾名 | 每張查幾秒 | 預計查幾張 | 最忙一班需幾秒 | 查不完的班次 | '
        '可完工位置 | 無錯命中 | 錯 1 張淨增下限 | 錯 5 張淨增下限 | 錯 5 張時比不查多中 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for data in scope['prefix_checks']:
            for row in data['check_times']:
                values = [month, data['lag_minutes'], row['daily_rank_limit'], row['seconds_per_check'],
                          row['planned_checks'], row['peak_lookup_seconds'], row['shifts_with_unfinished_checks'],
                          row['usable_finishes'], row['clean_hits'], row['net_with_one_error'],
                          row['net_with_five_errors'], row['change_vs_no_checks_with_five_errors']]
                lines.append('| ' + ' | '.join(map(str, values)) + ' |')
                if protect:
                    values = [month, data['lag_minutes'], row['daily_rank_limit'], row['seconds_per_check'],
                              row['planned_checks'], row['skipped_checks'], len(row['by_review_date']),
                              row['shifts_without_checks'], row['partially_checked_shifts']]
                    details.append('| ' + ' | '.join(map(str, values)) + ' |')
    if protect:
        lines[2:2] = ['本表只用班內餘裕。先保留原來能做完的所有位置，再把查詢安排在開工前段。'
                      '工作完成時間仍可能延後到交運之後。', '']
        lines.extend(['', '### 哪些班次無法查滿？', '',
                      '各核准日依序輪流查一張，同輪先查較早核准日。只計原本有查詢需求的班次。', '',
                      '| 核准月 | 延遲分鐘 | 每日查到第幾名 | 每張查幾秒 | 排入查詢 | 未排入 | '
                      '需查班次 | 完全未查班次 | 只查部分班次 |',
                      '|---|---:|---:|---:|---:|---:|---:|---:|---:|', *details])
    return [*lines, '', '淨增相對於不看交運的原名單。最右欄則對照相同延遲下只查第一來源的下限。'
            '錯誤筆數為整期上限。尚未實測查詢速度。', '']
