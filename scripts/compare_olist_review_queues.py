"""Replay approval-time lists on the three Olist development months, without sending alerts."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
import json

import pandas as pd

from scripts.audit_daily_close_timing import (
    MONTHS, ROOT, late_clocks, review_allocations, summarize_months, verified_snapshot,
)
from scripts.olist_queue_reference import random_reference


ORDERS = ('oldest_first', 'newest_first', 'round_robin_oldest_first', 'round_robin_newest_first')
RANKINGS = ('earliest_approval', 'latest_approval')


def freeze_lists(approvals, ranking):
    """Sort only by historical order clocks and a deterministic tie breaker."""
    ordered = approvals[['order_id', 'prediction_time']].copy()
    sort_key = 'prediction_time'
    if ranking == 'longest_approval_wait':
        sort_key = 'approval_wait'
        ordered[sort_key] = ordered['prediction_time'] - approvals['order_purchase_timestamp']
        if ordered[sort_key].lt(pd.Timedelta(0)).any():
            raise ValueError('Approval precedes purchase')
    elif ranking not in RANKINGS:
        raise ValueError('Unknown approval ranking')
    if ordered['order_id'].duplicated().any() or ordered.isna().any().any():
        raise ValueError('Expected one valid approval per order and a known ranking rule')
    ordered = ordered.sort_values([sort_key, 'order_id'], ascending=[ranking == 'earliest_approval', True])
    batches = {}
    for day, frame in ordered.groupby(ordered['prediction_time'].dt.date):
        slots = len(frame) // 10
        if slots:
            batches[day] = tuple(frame['order_id'].iloc[:slots])
    return batches


def review_time(day, minute):
    review = datetime.combine(day, time()) + timedelta(days=1, minutes=minute)
    if review.weekday() >= 5:
        review += timedelta(days=7 - review.weekday())
    return review


def review_plan(batches, minute, schedule, order):
    """Apply the actual review weekday's capacity without spilling work into another day."""
    by_review = defaultdict(list)
    for day in sorted(batches, reverse=order.endswith('newest_first')):
        by_review[review_time(day, minute)].append(day)
    admitted = {}
    for review, days in by_review.items():
        due = [len(batches[day]) for day in days]
        counts = review_allocations(due, schedule[review.weekday()], rotate=order.startswith('round_robin'))
        for day, count in zip(days, counts, strict=True):
            admitted[day] = review, count
    return admitted


def reviewed_orders(batches, plan):
    return {key: review for day, (review, count) in plan.items() for key in batches[day][:count]}


def handoff_status(carrier, review):
    if carrier is None:
        return 'missing_handoff'
    return 'before_handoff' if carrier > review else 'at_or_after_handoff'


def evaluate_review(reviewed, labelled, late):
    """Apply the observed labels only after the list and the review seats are frozen."""
    hits = reviewed.keys() & late.keys()
    timing = Counter()
    possible = 0
    for key in hits:
        carrier, delivery = late[key]
        timing[handoff_status(carrier, reviewed[key])] += 1
        possible += carrier is None and delivery > reviewed[key]
    early = timing['before_handoff']
    required = (3 * len(late) + 9) // 10
    return {
        'reviewed': len(reviewed), 'outcome_unknown': len(reviewed.keys() - labelled),
        'known_late': len(hits), 'before_handoff': early,
        'at_or_after_handoff': timing['at_or_after_handoff'], 'missing_handoff': timing['missing_handoff'],
        'possible_if_missing_clocks_favorable': early + possible,
        'shortfall': max(0, required - early) if required else None,
        'optimistic_shortfall': max(0, required - early - possible) if required else None,
    }


def late_flow(clocks, selected, reviewed):
    """Partition all known late orders, including days with no slot and orders never reviewed."""
    groups = ('not_selected', 'selected_not_reviewed', 'reviewed')
    buckets = ('before_handoff', 'at_or_after_handoff', 'missing_handoff')
    flow = {group: dict.fromkeys(buckets, 0) for group in groups}
    for key, status in clocks.items():
        stage = 'reviewed' if key in reviewed else 'selected_not_reviewed' if key in selected else 'not_selected'
        flow[stage][status] += 1
    return flow


def candidate_ceiling(lists, plan, available, required):
    """Keep the seats allocated to each original day fixed, even when choosing with hindsight."""
    daily_best = pooled = eligible = 0
    for day, (_, capacity) in plan.items():
        choices = [batches[day] for batches in lists.values()]
        reachable = available.get(day, set())
        daily_best += max(len(reachable.intersection(batch[:capacity])) for batch in choices)
        pooled += min(capacity, len(reachable.intersection(set().union(*choices))))
        eligible += min(capacity, len(reachable))
    return {
        'best_prefix_per_approval_day': daily_best, 'pooled_candidates': pooled, 'any_eligible': eligible,
        'pooled_shortfall': max(0, required - pooled) if required else None,
        'gap_outside_pool_with_same_seats': eligible - pooled,
    }


def candidate_groups(order_ids, lists):
    """Partition every approval once, including days too small to have any seats."""
    early, late = ({key for batch in lists[rank].values() for key in batch} for rank in RANKINGS)
    return {
        'earliest_only': early - late,
        'latest_only': late - early,
        'both': early & late,
        'neither': set(order_ids) - (early | late),
    }


def coverage_by_group(groups, labelled, timing):
    rows = {}
    for name, members in groups.items():
        clocks = Counter(timing[k] for k in members.intersection(timing))
        rows[name] = {
            'approvals': len(members), 'outcome_unknown': len(members - labelled),
            'known_on_time': len(members & labelled) - sum(clocks.values()), 'known_late': sum(clocks.values()),
            'before_handoff': clocks['before_handoff'], 'at_or_after_handoff': clocks['at_or_after_handoff'],
            'missing_handoff': clocks['missing_handoff'],
        }
    return rows


def review_change(baseline, candidate, labelled, timing):
    """Count gains and losses on equal-sized lists without sharing order IDs."""
    added, removed = candidate.keys() - baseline.keys(), baseline.keys() - candidate.keys()
    if len(added) != len(removed):
        raise ValueError('Compared reviews must spend the same number of seats')
    gained = sum(timing.get(key) == 'before_handoff' for key in added)
    lost = sum(timing.get(key) == 'before_handoff' for key in removed)
    return {
        'replaced': len(added), 'kept': len(candidate) - len(added),
        'gained_before_handoff': gained, 'lost_before_handoff': lost, 'net_before_handoff': gained - lost,
        'added_outcome_unknown': len(added - labelled), 'removed_outcome_unknown': len(removed - labelled),
    }


def expanded_pool(lists, waiting, plans, confirmed, possible, required, original):
    """Separate additional candidate coverage from gains retained after daily limits."""
    combined = {**lists, 'longest_approval_wait': waiting}
    extra = {
        day: set(orders).difference(*(batches[day] for batches in lists.values()))
        for day, orders in waiting.items()
    }
    result = {'additional_candidates': sum(map(len, extra.values()))}
    for key, available in (('confirmed', confirmed), ('if_missing_clocks_favorable', possible)):
        opportunities = sum(len(orders & available.get(day, set())) for day, orders in extra.items())
        by_order = {}
        for order, plan in plans.items():
            ceiling = candidate_ceiling(combined, plan, available, required)
            gain = ceiling['pooled_candidates'] - original[order][key]['pooled_candidates']
            by_order[order] = {**ceiling, 'additional_hits': gain, 'blocked_by_daily_limits': opportunities - gain}
        result[key] = {'newly_reachable': opportunities, 'by_order': by_order}
    return result


def compare_queues(approvals, outcomes, *, minutes, schedule, compare_wait=False, with_reference=False):
    lists = {rule: freeze_lists(approvals, rule) for rule in RANKINGS}
    populations = Counter(approvals['prediction_time'].dt.date) if with_reference else None
    waiting = freeze_lists(approvals, 'longest_approval_wait') if compare_wait else None
    seats = sum(map(len, lists['earliest_approval'].values()))
    labelled = set(outcomes['order_id'])
    groups = candidate_groups(approvals['order_id'], lists)
    clocks = late_clocks(outcomes.set_index('order_id'))
    late = {
        row.Index: (row.carrier.to_pydatetime() if pd.notna(row.carrier) else None,
                    row.delivery.to_pydatetime())
        for row in clocks.itertuples()
    }
    approval_days = clocks['approval_day'].dt.date.to_dict()
    required = (3 * len(late) + 9) // 10 if late else None
    points = []
    for minute in minutes:
        reviews = {day: review_time(day, minute) for day in set(approval_days.values())}
        timing = {
            key: handoff_status(late[key][0], reviews[day]) for key, day in approval_days.items()
        }
        confirmed, possible = defaultdict(set), defaultdict(set)
        for key, day in approval_days.items():
            if timing[key] == 'before_handoff':
                confirmed[day].add(key)
                possible[day].add(key)
            elif timing[key] == 'missing_handoff' and late[key][1] > reviews[day]:
                possible[day].add(key)
        plans = {order: review_plan(lists['earliest_approval'], minute, schedule, order) for order in ORDERS}
        results = {}
        for rank, batches in lists.items():
            selected = {key for batch in batches.values() for key in batch}
            results[rank] = {}
            for order, plan in plans.items():
                reviewed = reviewed_orders(batches, plan)
                results[rank][order] = {
                    **evaluate_review(reviewed, labelled, late),
                    'known_late_flow': late_flow(timing, selected, reviewed),
                }
        ceilings = {
            order: {'confirmed': candidate_ceiling(lists, plan, confirmed, required),
                    'if_missing_clocks_favorable': candidate_ceiling(lists, plan, possible, required)}
            for order, plan in plans.items()
        }
        point = {'minutes_after_approval_day_end': minute, 'rankings': results,
                 'coverage_by_group': coverage_by_group(groups, labelled, timing),
                 'hindsight_ceilings': ceilings}
        if with_reference:
            point['random_reference'] = {
                order: {'confirmed': random_reference(populations, plan, confirmed),
                        'if_missing_clocks_favorable': random_reference(populations, plan, possible)}
                for order, plan in plans.items()
            }
        if waiting is not None:
            point['expanded_pool'] = expanded_pool(lists, waiting, plans, confirmed, possible, required, ceilings)
            point['longest_approval_wait'] = {}
            for order, plan in plans.items():
                candidate = reviewed_orders(waiting, plan)
                point['longest_approval_wait'][order] = {
                    **evaluate_review(candidate, labelled, late),
                    'change_from': {
                        name: review_change(reviewed_orders(batches, plan), candidate, labelled, timing)
                        for name, batches in lists.items()
                    },
                }
        points.append(point)
    return {
        'snapshot_approvals': len(approvals), 'daily_slots': seats, 'known_late': len(late),
        'required_for_30_percent': required, 'cutoffs': points,
    }


def audit(root=ROOT, *, minutes=(540,), schedule=(40,) * 5, compare_wait=False, with_reference=False):
    if len(schedule) != 5 or any(type(n) is not int or n < 0 for n in schedule):
        raise ValueError('Expected five nonnegative weekday capacities')
    if not minutes or any(type(n) is not int or not 0 <= n <= pd.Timedelta.max // pd.Timedelta(minutes=1) for n in minutes):
        raise ValueError('Expected nonnegative offsets within the supported minute range')
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        months, totals = summarize_months(approvals, outcomes, lambda a, o: compare_queues(
            a, o, minutes=sorted(set(minutes)), schedule=schedule, compare_wait=compare_wait,
            with_reference=with_reference,
        ))
    report = {
        'status': 'verified', 'scope': 'olist_development', 'approval_months': list(MONTHS),
        'source_audit_sha256': receipt['sha256'], 'slots_monday_to_friday': list(schedule),
        'selection': 'Rank all snapshot approvals by time, then ascending order ID. Keep floor(10%) by approval day.',
        'review': 'Defer weekend reviews to Monday at the same local time. No holidays, carryover or backfill.',
        'interpretation': 'Historical notification opportunities only. Operational eligibility and availability unverified.',
        'months': months, 'totals': totals,
    }
    if compare_wait:
        report['wait_comparison'] = (
            'Rank by descending purchase-to-approval duration, then ascending order ID. '
            'The original two-list hindsight ceilings do not include this third ranking. '
            'The separate expanded pool takes the union of all three before applying the same daily limits.'
        )
    if with_reference:
        report['reference_method'] = (
            'Draw without replacement from all approvals in each original day using its assigned review seats. '
            'Report the mean and the 2.5th and 97.5th percentiles of the total count, conditional on these records.'
        )
    return report


def markdown(report):
    """Render the in-memory development audit. Keep actual rankings separate from hindsight bounds."""
    orders = dict(zip(ORDERS, ('先舊單', '先新單', '輪流先舊', '輪流先新'), strict=True))
    caps = '、'.join(map(str, report['slots_monday_to_friday']))
    wait = 'wait_comparison' in report
    reference = 'reference_method' in report
    rows = [*report['months'].items(), ('合計', report['totals'])]
    lines = [
        '# Olist 每日 10% 提醒回放', '',
        f'週一到週五每日覆核上限依序為 {caps} 席。週末順延到週一，不跨日補位。',
        '每個核准日各取一成，無條件捨去。順序決定先覆核哪個核准日，早單、晚單則是在同一天內挑單的方式。',
        '只計已知晚到且在覆核當下尚未交運的訂單。結果未知或缺交運時間都不列入命中。'
        '這是開發資料回放，未發送通知，也未確認營運資料當時是否可用。', '',
    ]
    if wait:
        lines.extend(['等最久是依下單至核准的時間由長至短挑單。淨增減以晚單名單為比較基準。', ''])
    if reference:
        lines.extend(['隨機對照保留各核准日實際分到的席數，從當天全部核准單不重複抽取。'
                      '範圍是固定這批訂單後，隨機命中總數的第 2.5 和 97.5 百分位。'
                      '只計時間已確認的機會，不能用來推估未來月份。', ''])
    for index, point in enumerate(report['totals']['cutoffs']):
        minutes = point['minutes_after_approval_day_end']
        lines.extend([
            f'## 日結後 {minutes} 分鐘', '',
            '| 核准月 | 覆核順序 | 覆核席數 | 已知晚到 | 三成所需 | 早單 | 晚單 |'
            + (' 等最久 | 換入命中 | 換出命中 | 淨增減 |' if wait else '')
            + (' 隨機平均 | 隨機範圍 |' if reference else ''),
            '|---|---|---:|---:|---:|---:|---:|' + ('---:|---:|---:|---:|' if wait else '')
            + ('---:|---:|' if reference else ''),
        ])
        bounds, expanded = [], []
        for month, data in rows:
            cutoff = data['cutoffs'][index]
            if cutoff['minutes_after_approval_day_end'] != minutes:
                raise ValueError('Inconsistent cutoff across months')
            target = data['required_for_30_percent']
            for order, label in orders.items():
                early, late = (cutoff['rankings'][name][order] for name in RANKINGS)
                cells = [month, label, early['reviewed'], data['known_late'], target if target is not None else '—',
                         early['before_handoff'], late['before_handoff']]
                if wait:
                    candidate = cutoff['longest_approval_wait'][order]
                    change = candidate['change_from']['latest_approval']
                    cells.extend([candidate['before_handoff'], change['gained_before_handoff'],
                                  change['lost_before_handoff'], f"{change['net_before_handoff']:+d}"])
                if reference:
                    ref = cutoff['random_reference'][order]['confirmed']
                    cells.extend([f"{ref['expected_hits']:.2f}", f"{ref['p025']} 至 {ref['p975']}"])
                lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
                limit = cutoff['hindsight_ceilings'][order]['confirmed']
                gap = limit['pooled_shortfall']
                counts = [month, label, limit['best_prefix_per_approval_day'], limit['pooled_candidates'],
                          limit['any_eligible'], gap if gap is not None else '—']
                bounds.append('| ' + ' | '.join(map(str, counts)) + ' |')
                if wait:
                    pool = cutoff['expanded_pool']
                    timing = pool['confirmed']
                    row = timing['by_order'][order]
                    possible = pool['if_missing_clocks_favorable']['by_order'][order]
                    gap = row['pooled_shortfall']
                    values = [month, label, pool['additional_candidates'], timing['newly_reachable'],
                              row['blocked_by_daily_limits'], row['additional_hits'], row['pooled_candidates'],
                              possible['pooled_candidates'], gap if gap is not None else '—']
                    expanded.append('| ' + ' | '.join(map(str, values)) + ' |')
        lines.extend([
            '', '### 早單與晚單的事後上限', '',
            '這裡假設事先知道結果，但每個核准日仍受原分配席數限制。合併候選只用早單和晚單，重複入選只算一次。', '',
            '| 核准月 | 覆核順序 | 每天挑一份 | 合併候選 | 全部合格單 | 合併後離三成還差 |',
            '|---|---|---:|---:|---:|---:|', *bounds, '',
        ])
        if expanded:
            lines.extend([
                '### 加入等最久的名單後，事後上限增加多少？', '',
                '先扣掉早單與晚單已選到的訂單。新增機會只計確定還來得及的晚到單，'
                '再扣掉受每日名額限制的張數。三成缺口以時間已確認的三份合併上限計算。', '',
                '| 核准月 | 覆核順序 | 新候選 | 新增機會 | 名額不足 | 可多涵蓋 | 三份合併上限 | 缺時間均有利 | 三成缺口 |',
                '|---|---|---:|---:|---:|---:|---:|---:|---:|', *expanded, '',
            ])
    return '\n'.join(lines).rstrip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=int, nargs='+', default=[540])
    parser.add_argument('--compare-approval-wait', action='store_true',
                        help='Compare the longest purchase-to-approval waits with each original ranking')
    parser.add_argument('--random-reference', action='store_true',
                        help='Compare with independent uniform draws at the same seats per approval day')
    parser.add_argument('--weekday-slots', type=int, nargs=5, metavar=('MON', 'TUE', 'WED', 'THU', 'FRI'),
                        default=[40] * 5)
    parser.add_argument('--markdown', action='store_true',
                        help='Show a Traditional Chinese comparison of the frozen lists and hindsight ceilings')
    args = parser.parse_args()
    try:
        result = audit(minutes=args.minutes, schedule=args.weekday_slots, compare_wait=args.compare_approval_wait,
                       with_reference=args.random_reference)
    except ValueError as exc:
        parser.error(str(exc))
    print(markdown(result) if args.markdown else json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
