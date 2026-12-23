"""Check how often weighting the approval batches helps at fixed capacity and review time."""

import argparse
from collections import defaultdict
from datetime import timedelta
from fractions import Fraction
import json

from scripts.audit_daily_close_timing import ROOT, late_clocks, summarize_months, verified_snapshot
from scripts.compare_olist_review_queues import RANK_LABELS, freeze_lists, review_time


HOURS = range(9, 18)
MAX_SLOTS = 100


def prefixes(batches):
    """Build both queues before checking any outcomes. A prefix represents a staffing level."""
    days = defaultdict(list)
    for day in sorted(batches):
        batch = batches[day]
        for k, item in enumerate(batch, 1):
            days[review_time(day, 0)].append((item, Fraction(k, len(batch))))
    for start, rows in sorted(days.items()):
        # Stable sorting breaks tied quotients by the older approval date.
        ordered = [item for item, _ in rows]
        weighted = [item for item, _ in sorted(rows, key=lambda row: row[1])]
        yield start, ordered, weighted


def compare_grid(batches, handoffs, *, hours=HOURS, limit=MAX_SLOTS, unknown=None, missing_clocks=None):
    """At each seat, record how the two prefixes differ, then accumulate across review dates."""
    if (unknown is None) != (missing_clocks is None):
        raise ValueError('Both unknown outcomes and missing handoff times are required for bounds')
    plans = list(prefixes(batches))
    rows = []
    for hour in hours:
        grid = [dict(hour=hour, capacity=i, reviewed=0, replaced=0, baseline=0, weighted=0, gained=0, lost=0)
                for i in range(1, limit + 1)]
        if unknown is not None:
            for row in grid:
                row.update(added_uncertain=0, removed_uncertain=0)
        for start, original, weighted in plans:
            review = start + timedelta(hours=hour)
            hits = {item for item in original if item in handoffs and handoffs[item] > review}
            if unknown is not None:
                uncertain = {item for item in original if item in unknown
                             or (item in missing_clocks and missing_clocks[item] > review)}
            a, b = set(), set()
            for i, row in enumerate(grid):
                if i < len(original):
                    a.add(original[i])
                    b.add(weighted[i])
                row['reviewed'] += len(a)
                added, removed = b - a, a - b
                row['replaced'] += len(added)
                row['baseline'] += len(a & hits)
                row['weighted'] += len(b & hits)
                row['gained'] += len(added & hits)
                row['lost'] += len(removed & hits)
                if unknown is not None:
                    row['added_uncertain'] += len(added & uncertain)
                    row['removed_uncertain'] += len(removed & uncertain)
        for row in grid:
            row['delta'] = row['weighted'] - row['baseline']
            if unknown is not None:
                row['minimum_delta'] = row['delta'] - row['removed_uncertain']
                row['maximum_delta'] = row['delta'] + row['added_uncertain']
            if row['delta'] != row['gained'] - row['lost']:
                raise ValueError('Weighted review gains and losses differ from the paired totals')
        rows.extend(grid)
    return rows


def summarize(rows):
    changes = [row['delta'] for row in rows]
    return {
        'cases': len(rows), 'unchanged_lists': sum(row['replaced'] == 0 for row in rows),
        'improved': sum(n > 0 for n in changes), 'tied': changes.count(0), 'declined': sum(n < 0 for n in changes),
        'minimum_delta': min(changes), 'maximum_delta': max(changes),
    }


def compare_scope(approvals, outcomes, *, with_bounds=False):
    batches = {rank: freeze_lists(approvals, rank) for rank in RANK_LABELS}
    clocks = late_clocks(outcomes.set_index('order_id'))
    handoffs = clocks['carrier'].dropna().to_dict()
    unknown = set(approvals['order_id']) - set(outcomes['order_id']) if with_bounds else None
    missing = clocks.loc[clocks['carrier'].isna(), 'delivery'].to_dict() if with_bounds else None
    result = {}
    for rank, frozen in batches.items():
        rows = compare_grid(frozen, handoffs, unknown=unknown, missing_clocks=missing)
        result[rank] = {'summary': summarize(rows), 'by_time_and_capacity': rows}
    return result


def across_months(months, rank, field='delta'):
    """Compare the very same capacity and hour across the development months."""
    series = [month[rank]['by_time_and_capacity'] for month in months.values()]
    improved = unchanged = declined = mixed = 0
    for cases in zip(*series, strict=True):
        if len({(row['hour'], row['capacity']) for row in cases}) != 1:
            raise ValueError('Capacity and time differ across months')
        changes = [row[field] for row in cases]
        if min(changes) > 0:
            improved += 1
        elif max(changes) == min(changes) == 0:
            unchanged += 1
        elif min(changes) < 0:
            declined += 1
        else:
            mixed += 1
    return {'improved_every_month': improved, 'improved_or_tied': mixed,
            'tied_every_month': unchanged, 'declined_at_least_once': declined}


def bound_counts(months, total, rank):
    rows = total[rank]['by_time_and_capacity']
    minimum = across_months(months, rank, 'minimum_delta')
    capacities = {row['capacity'] for row in rows}
    for month in months.values():
        capacities.difference_update(row['capacity'] for row in month[rank]['by_time_and_capacity']
                                     if row['minimum_delta'] <= 0)
    return {
        'improved_at_minimum': sum(row['minimum_delta'] > 0 for row in rows),
        'improved_at_maximum': sum(row['maximum_delta'] > 0 for row in rows),
        'monthly_at_minimum': minimum,
        'monthly_at_maximum': across_months(months, rank, 'maximum_delta'),
        'capacities_improved_every_hour_and_month_at_minimum': sorted(capacities),
    }


def audit(root=ROOT, *, with_bounds=False):
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        months, total = summarize_months(approvals, outcomes,
                                         lambda a, o: compare_scope(a, o, with_bounds=with_bounds))
    report = {
        'scope': 'olist_development', 'source_audit_sha256': receipt['sha256'],
        'method': 'Compare oldest-first with weighted oldest-first on the same ranking. Capacities 1 to 100 '
                  'at each whole hour from 09:00 to 17:00. Weekends deferred to Monday. No holidays, '
                  'backfill, notification or processing time. Count known late with a strictly later valid handoff.',
        'months': months, 'totals': total,
        'across_months': {rank: across_months(months, rank) for rank in RANK_LABELS},
    }
    if with_bounds:
        report['outcome_bounds'] = {rank: bound_counts(months, total, rank) for rank in RANK_LABELS}
        report['bounds_method'] = (
            'Only swaps with unknown outcomes or missing valid handoff clocks on known late orders delivered '
            'after review can change the difference. Count favorable removals at the minimum and favorable '
            'additions at the maximum. Each scenario has its own completion.'
        )
    return report


def markdown(report):
    lines = [
        '# 加權分席在不同人力與覆核時間下的變化', '',
        '固定每天一成名額和同一種挑單排序，從先舊單改為加權先舊。每個工作日 1 至 100 席逐一試算，'
        '開始時間取上午 9 點至下午 5 點的每個整點，共 900 組。只計已知晚到且交運時間有效、嚴格晚於覆核的訂單。', '',
        '| 核准月 | 名單 | 改善 | 持平 | 退步 | 持平中完全沒換單 | 最小差額 | 最大差額 |',
        '|---|---|---:|---:|---:|---:|---:|---:|',
    ]
    for month, data in [*report['months'].items(), ('合計', report['totals'])]:
        for rank, label in RANK_LABELS.items():
            counts = data[rank]['summary']
            values = [month, label, counts['improved'], counts['tied'], counts['declined'], counts['unchanged_lists'],
                      f"{counts['minimum_delta']:+d}", f"{counts['maximum_delta']:+d}"]
            lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    lines.extend(['', '每列改善、持平、退步加總為 900。差額是同一情境換入命中減去換出命中的張數。'
                  '合計以三個月一起回放，並非逐月次數相加。', '',
                  '## 相同人力與時間，是否每個月都改善？', '',
                  '| 名單 | 每月都改善 | 部分改善、其餘持平 | 每月都持平 | 至少一個月退步 |',
                  '|---|---:|---:|---:|---:|'])
    for rank, label in RANK_LABELS.items():
        counts = report['across_months'][rank]
        lines.append(f"| {label} | {counts['improved_every_month']} | {counts['improved_or_tied']} | "
                     f"{counts['tied_every_month']} | {counts['declined_at_least_once']} |")
    lines.extend(['', '## 固定每個工作日 40 席，三個月合計相差幾張？', '',
                  '| 名單 | ' + ' | '.join(f'{h:02}:00' for h in HOURS) + ' |',
                  '|---|' + '---:|' * len(HOURS)])
    for rank, label in RANK_LABELS.items():
        rows = report['totals'][rank]['by_time_and_capacity']
        fixed = {r['hour']: r['delta'] for r in rows if r['capacity'] == 40}
        lines.append('| ' + label + ' | ' + ' | '.join(f'{fixed[h]:+d}' for h in HOURS) + ' |')
    if 'outcome_bounds' in report:
        lines.extend(['', '## 把未確認訂單算進去，還有幾組改善？', '',
                      '只計換入及換出中結果未知，或已知晚到、交運時間無法確認且覆核後才送達的訂單。'
                      '不利時只讓換出側的這些訂單命中，有利時只讓換入側命中。兩側共同覆核的訂單抵銷。', '',
                      '| 名單 | 合計改善（不利／已確認／有利） | 每月都改善（不利／已確認／有利） |'
                      ' 有利時仍有月份退步 |', '|---|---:|---:|---:|'])
        for rank, label in RANK_LABELS.items():
            bounds = report['outcome_bounds'][rank]
            low, high = bounds['monthly_at_minimum'], bounds['monthly_at_maximum']
            total = report['totals'][rank]['summary']['improved']
            each = report['across_months'][rank]['improved_every_month']
            lines.append(f"| {label} | {bounds['improved_at_minimum']}／{total}／{bounds['improved_at_maximum']} | "
                         f"{low['improved_every_month']}／{each}／{high['improved_every_month']} | "
                         f"{high['declined_at_least_once']} |")
        lines.extend(['', '不利假設下，三個月、九個時點都比相同人力先舊單多命中的每日席數如下。', ''])
        for rank, label in RANK_LABELS.items():
            seats = report['outcome_bounds'][rank]['capacities_improved_every_hour_and_month_at_minimum']
            lines.append(f"- {label}可符合的席數為{'、'.join(map(str, seats))}。" if seats else f"- {label}沒有符合的席數。")
        lines.extend(['', '每組排班各自試算。不同組別的有利假設未必能同時成立。'])
    lines.extend(['', '這些情境反覆使用同一批開發訂單，次數不能當作未來改善機率。'
                  '週末順延至週一，未計假日、逐單處理時間或實際通知。'])
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--outcome-bounds', action='store_true',
                        help='Bound the paired change from unresolved outcomes and handoff times')
    parser.add_argument('--markdown', action='store_true', help='Show the Chinese summary without per-case counts')
    args = parser.parse_args()
    try:
        result = audit(with_bounds=args.outcome_bounds)
    except (ValueError, OSError):
        parser.error('Check the pinned Olist development sources, approval dates and handoff evidence')
    print(markdown(result) if args.markdown else json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
