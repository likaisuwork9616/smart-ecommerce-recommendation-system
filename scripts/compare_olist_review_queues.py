"""Replay approval-time lists on the three Olist development months, without sending alerts."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
import json

import pandas as pd

from scripts.audit_daily_close_timing import (
    MONTHS, ROOT, late_clocks, review_allocations, summarize_months, verified_snapshot,
)
from scripts.olist_candidate_gap import (
    candidate_gap, capacity_split, capacity_table, concentration_table, gap_concentration, gap_table,
)
from scripts.olist_outside_slots import outside_requirements, outside_slots, outside_table
from scripts.olist_queue_reference import random_reference
from scripts.olist_queue_ties import tie_sensitivity, tied_groups
from scripts.olist_queue_uncertainty import compare_unknowns


ORDERS = ('oldest_first', 'newest_first', 'round_robin_oldest_first', 'round_robin_newest_first')
WEIGHTED = ('weighted_oldest_first', 'weighted_newest_first')
RANKINGS = ('earliest_approval', 'latest_approval')
RANK_LABELS = {'earliest_approval': '早單', 'latest_approval': '晚單', 'longest_approval_wait': '等最久'}


def daily_rankings(approvals, ranking):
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
    return {day: tuple(frame['order_id']) for day, frame in ordered.groupby(ordered['prediction_time'].dt.date)}


def freeze_lists(approvals, ranking):
    """Spend only the original approval-day quota, irrespective of candidate search depth."""
    return {day: keys[:len(keys) // 10] for day, keys in daily_rankings(approvals, ranking).items() if len(keys) >= 10}


def review_time(day, minute):
    review = datetime.combine(day, time()) + timedelta(days=1, minutes=minute)
    if review.weekday() >= 5:
        review += timedelta(days=7 - review.weekday())
    return review


def weighted_allocations(due, limit):
    """Allocate seats by highest averages. Input order resolves exact ties without floats."""
    if sum(due) <= limit:
        return list(due)
    assigned = [0] * len(due)
    for _ in range(limit):
        best = None
        for i, slots in enumerate(due):
            if assigned[i] == slots:
                continue
            if best is None or slots * (assigned[best] + 1) > due[best] * (assigned[i] + 1):
                best = i
        assigned[best] += 1
    return assigned


def review_plan(batches, minute, schedule, order):
    """Apply the actual review weekday's capacity without spilling work into another day."""
    by_review = defaultdict(list)
    for day in sorted(batches, reverse=order.endswith('newest_first')):
        by_review[review_time(day, minute)].append(day)
    admitted = {}
    for review, days in by_review.items():
        due = [len(batches[day]) for day in days]
        if order in WEIGHTED:
            counts = weighted_allocations(due, schedule[review.weekday()])
        else:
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


def review_order_change(baseline, candidate, labelled, timing, *, uncertain_clocks=None):
    """Attribute same-ranking swaps to their actual review dates without moving any work."""
    if any(baseline[key] != candidate[key] for key in baseline.keys() & candidate.keys()):
        raise ValueError('Unchanged orders must keep their review time')
    summary = review_change(baseline, candidate, labelled, timing)
    if uncertain_clocks is not None:
        # Common reviews have one outcome and one clock, so they cancel in both scenarios.
        added = len((candidate.keys() - baseline.keys()) & uncertain_clocks)
        removed = len((baseline.keys() - candidate.keys()) & uncertain_clocks)
        net = summary['net_before_handoff']
        summary['net_bounds'] = {
            'added_possible_missing_handoff': added, 'removed_possible_missing_handoff': removed,
            'minimum': net - removed - summary['removed_outcome_unknown'],
            'maximum': net + added + summary['added_outcome_unknown'],
        }
    changes = defaultdict(Counter)
    for current, other, field in ((candidate, baseline, 'added'), (baseline, candidate, 'removed')):
        for key in current.keys() - other.keys():
            day = current[key].date().isoformat()
            changes[day][field] += 1
            changes[day][field + '_hits'] += timing.get(key) == 'before_handoff'
    days = {}
    for date, row in sorted(changes.items()):
        if row['added'] != row['removed']:
            raise ValueError('Compared orders must spend the same seats on each review day')
        days[date] = {'replaced': row['added'], 'gained': row['added_hits'], 'lost': row['removed_hits'],
                      'net': row['added_hits'] - row['removed_hits']}
    net = [row['net'] for row in days.values()]
    return {
        **summary, 'changed_review_days': len(net), 'improved_days': sum(n > 0 for n in net),
        'declined_days': sum(n < 0 for n in net), 'unchanged_hit_days': net.count(0),
        'net_without_largest_gain': sum(net) - max([0, *net]), 'by_review_day': days,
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


def review_window(reviewed, late):
    """Find the latest whole minute on each fixed review date retaining all or 90% of hits."""
    # A handoff at 10:00 is already too late at 10:00. At 10:00:01, 10:00 still works.
    expiries = []
    for key in reviewed.keys() & late.keys():
        carrier = late[key][0]
        if carrier is not None and carrier > reviewed[key]:
            midnight = reviewed[key].replace(hour=0, minute=0, second=0, microsecond=0)
            minutes, remainder = divmod(carrier - midnight, timedelta(minutes=1))
            expiries.append(minutes + bool(remainder))
    expiries.sort()
    first = expiries[0] if expiries and expiries[0] < 1440 else None
    # Up to floor(n / 10) hits can be lost while retaining at least 90%.
    def latest(allowed):
        return min(1439, expiries[allowed] - 1) if expiries else None

    return {
        'initial_hits': len(expiries),
        'last_minute_retaining_all': latest(0),
        'first_loss_minute': first,
        'lost_at_first_minute': expiries.count(first) if first is not None else 0,
        'last_minute_retaining_90_percent': latest(len(expiries) // 10),
        'hits_at_2359': sum(t >= 1440 for t in expiries),
    }


def time_change(original, current, late):
    """Split changes in confirmed opportunities by review membership first, then by clock."""
    def confirmed(reviewed):
        return {key for key in reviewed.keys() & late.keys()
                if handoff_status(late[key][0], reviewed[key]) == 'before_handoff'}

    before, after = confirmed(original), confirmed(current)
    return {
        'original_hits': len(before), 'current_hits': len(after), 'retained_hits': len(before & after),
        'lost_review_seat': len(before - current.keys()), 'gained_review_seat': len(after - original.keys()),
        'lost_at_later_review': len((before - after) & current.keys()),
        'gained_at_earlier_review': len((after - before) & original.keys()),
        'net_before_handoff': len(after) - len(before),
    }


def compare_queues(approvals, outcomes, *, minutes, schedule, compare_wait=False, with_reference=False,
                   compare_times=False, with_window=False, with_unknowns=False, with_gap=False, with_ties=False,
                   outside_limits=(), with_concentration=False, with_capacity=False, with_weighted=False,
                   compare_orders=False):
    lists = {rule: freeze_lists(approvals, rule) for rule in RANKINGS}
    populations = Counter(approvals['prediction_time'].dt.date) if with_reference or outside_limits else None
    waiting = freeze_lists(approvals, 'longest_approval_wait') if compare_wait else None
    all_lists = lists if waiting is None else {**lists, 'longest_approval_wait': waiting}
    ties = {rank: tied_groups(approvals, rank) for rank in all_lists} if with_ties else None
    seats = sum(map(len, lists['earliest_approval'].values()))
    labelled = set(outcomes['order_id'])
    unknown = set(approvals['order_id']) - labelled if with_unknowns else None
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
    first_reviews = None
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
        orders = ORDERS + WEIGHTED if with_weighted else ORDERS
        plans = {order: review_plan(lists['earliest_approval'], minute, schedule, order) for order in orders}
        reviews_by_rank = {
            rank: {order: reviewed_orders(batches, plan) for order, plan in plans.items()}
            for rank, batches in lists.items()
        }
        results = {}
        for rank, batches in lists.items():
            selected = {key for batch in batches.values() for key in batch}
            results[rank] = {}
            for order, reviewed in reviews_by_rank[rank].items():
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
            reviews_by_rank['longest_approval_wait'] = {
                order: reviewed_orders(waiting, plan) for order, plan in plans.items()
            }
            for order, candidate in reviews_by_rank['longest_approval_wait'].items():
                point['longest_approval_wait'][order] = {
                    **evaluate_review(candidate, labelled, late),
                    'change_from': {
                        name: review_change(reviews_by_rank[name][order], candidate, labelled, timing)
                        for name in lists
                    },
                }
        if compare_orders:
            uncertain_clocks = None
            if with_unknowns:
                uncertain_clocks = {key for day, keys in possible.items() for key in keys - confirmed.get(day, set())}
            point['review_order_changes'] = {
                rank: {order: review_order_change(by_order['oldest_first'], reviewed, labelled, timing,
                                                  uncertain_clocks=uncertain_clocks)
                       for order, reviewed in by_order.items() if order != 'oldest_first'}
                for rank, by_order in reviews_by_rank.items()
            }
        if with_ties:
            point['tie_sensitivity'] = tie_sensitivity(all_lists, ties, confirmed, plans)
        if outside_limits:
            point['outside_slots'] = outside_slots(all_lists, populations, plans, confirmed, outside_limits)
            point['outside_requirements'] = outside_requirements(all_lists, plans, confirmed, required)
        if with_gap or with_concentration or with_capacity:
            point['candidate_gap'] = candidate_gap(all_lists, plans, confirmed, required)
        if with_capacity:
            slots = {day: len(batch) for day, batch in lists['earliest_approval'].items()}
            point['gap_capacity'] = capacity_split(point['candidate_gap'], slots, confirmed)
        if with_concentration:
            point['gap_concentration'] = gap_concentration(point['candidate_gap'])
        if with_unknowns:
            point['outcome_bounds'] = compare_unknowns(all_lists, plans, confirmed, possible, unknown, len(late))
        if with_window:
            point['review_windows'] = {
                rank: {order: review_window(reviewed, late) for order, reviewed in by_order.items()}
                for rank, by_order in reviews_by_rank.items()
            }
        if compare_times:
            if first_reviews is None:
                first_reviews = reviews_by_rank
            else:
                point['change_from_first'] = {
                    rank: {order: time_change(first_reviews[rank][order], reviewed, late)
                           for order, reviewed in by_order.items()}
                    for rank, by_order in reviews_by_rank.items()
                }
        points.append(point)
    return {
        'snapshot_approvals': len(approvals), 'daily_slots': seats, 'known_late': len(late),
        'required_for_30_percent': required, 'cutoffs': points,
    }


def audit(root=ROOT, *, minutes=(540,), schedule=(40,) * 5, compare_wait=False, with_reference=False,
          compare_times=False, with_window=False, with_unknowns=False, with_gap=False, with_ties=False,
          outside_limits=(), with_concentration=False, with_capacity=False, with_weighted=False, compare_orders=False):
    if any(type(n) is not int or n < 0 for n in outside_limits):
        raise ValueError('--outside-slots requires nonnegative limits per approval day')
    if len(schedule) != 5 or any(type(n) is not int or n < 0 for n in schedule):
        raise ValueError('Expected five nonnegative weekday capacities')
    if not minutes or any(type(n) is not int or not 0 <= n <= pd.Timedelta.max // pd.Timedelta(minutes=1) for n in minutes):
        raise ValueError('Expected nonnegative offsets within the supported minute range')
    if compare_times and len(set(minutes)) < 2:
        raise ValueError('--compare-times requires at least two distinct --minutes values')
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        months, totals = summarize_months(approvals, outcomes, lambda a, o: compare_queues(
            a, o, minutes=sorted(set(minutes)), schedule=schedule, compare_wait=compare_wait,
            with_reference=with_reference, compare_times=compare_times, with_window=with_window,
            with_unknowns=with_unknowns, with_gap=with_gap, with_ties=with_ties,
            outside_limits=sorted(set(outside_limits)), with_concentration=with_concentration, with_capacity=with_capacity,
            with_weighted=with_weighted, compare_orders=compare_orders,
        ))
    report = {
        'status': 'verified', 'scope': 'olist_development', 'approval_months': list(MONTHS),
        'source_audit_sha256': receipt['sha256'], 'slots_monday_to_friday': list(schedule),
        'selection': 'Rank all snapshot approvals by time, then ascending order ID. Keep floor(10%) by approval day.',
        'review': 'Defer weekend reviews to Monday at the same local time. No holidays, carryover or backfill.',
        'interpretation': 'Historical notification opportunities only. Operational eligibility and availability unverified.',
        'months': months, 'totals': totals,
    }
    if compare_orders:
        report['review_order_baseline'] = 'oldest_first'
        if with_unknowns:
            report['review_order_bounds_method'] = (
                'Hold shared reviews fixed. Only swapped orders with unknown outcomes or late deliveries '
                'after review and missing usable handoff times can change the net opportunity count.'
            )
    if with_weighted:
        report['weighted_method'] = (
            'Within each review date, award the next seat to the approval day maximizing its original daily '
            'slots divided by one plus seats already assigned. Resolve ties by oldest or newest approval day.'
        )
    if compare_wait:
        report['wait_comparison'] = (
            'Rank by descending purchase-to-approval duration, then ascending order ID. '
            'The original two-list hindsight ceilings do not include this third ranking. '
            'The separate expanded pool takes the union of all three before applying the same daily limits.'
        )
    if outside_limits:
        report['outside_method'] = (
            'Replace the last scheduled seats of each approval day, up to the chosen limit. Draw uniformly '
            'without replacement from approvals outside the union of all active full lists, including unknowns. '
            'No extra seats or carryover. Maximum hits and the separate minimum exchange requirements '
            'assume perfect knowledge of replacements. Requirements allow a different count on each day.'
        )
    if with_ties:
        report['tie_method'] = (
            'Change only tied orders on the same approval day. Each list and reviewed prefix is '
            'evaluated separately at the scheduled time, using confirmed hits only. Uniform random '
            'tie breaks within each group are independent across days. Bounds are marginal, not additive.'
        )
    if with_reference:
        report['reference_method'] = (
            'Draw without replacement from all approvals in each original day using its assigned review seats. '
            'Report the mean and the 2.5th and 97.5th percentiles of the total count, conditional on these records.'
        )
    if with_gap or with_concentration or with_capacity:
        report['candidate_gap_method'] = (
            'Reserve confirmed hits from the pooled lists first. Count only additional confirmed hits that fit '
            'the same approval day. Daily rows cover approval days with at least one confirmed opportunity.'
        )
    if with_capacity:
        report['gap_capacity_method'] = (
            'Compare assigned review seats against the entire daily 10% budget with identical approval dates '
            'and review times. Give confirmed hits from the candidate union priority in both scenarios.'
        )
    if with_concentration:
        report['gap_concentration_method'] = (
            'Count orders by approval day, not review day. Sort the outside, replaceable and blocked counts '
            'separately. Report every tied peak date and the fewest dates covering at least 50% and 80%.'
        )
    if with_unknowns:
        report['outcome_bounds_method'] = (
            'Stress scenarios conditional on a positive late count. All unknowns late and missed versus only '
            'reachable unknowns late and hit, allowing favorable missing clocks. Unknown eligibility is unverified. '
            'The pooled hindsight row may replace orders within each approval day at its assigned capacity.'
        )
    if with_window:
        report['review_window_method'] = (
            'Hold the reviewed orders and dates fixed. Minutes are local minutes since midnight on each '
            'review date, ending at 23:59. Retention is relative to confirmed hits at this offset.'
        )
    if compare_times:
        report['time_comparison'] = {
            'baseline_minutes': min(minutes),
            'method': 'Compare confirmed hits at each offset to the smallest offset. Attribute changes in review '
                      'membership first, then timing changes among orders reviewed in both plans.',
        }
    return report


def uncertainty_table(rows, index, orders):
    def percent(value):
        return f'{value:.2%}' if value is not None else '—'

    labels = {**RANK_LABELS, 'pooled_hindsight': '合併事後上限'}
    lines = [
        '### 結果未知時，三成目標還差多少？', '',
        '不利情境假設所有未知結果都晚到且沒趕上。最有利情境先把缺交運時間的已知晚到單計到送達前，'
        '再假設只有能排進去的未知訂單晚到且趕得上，同時增加命中數和晚到總數。'
        '只在晚到總數大於零時比較。全部沒有晚到可能時以「—」表示。', '',
        '各份名單沿用原來的覆核順序。合併列假設事後知道結果，可在每天的完整候選內重新挑單，'
        '仍不能超出該核准日分到的席數。這些是假設範圍，不能把未知結果當成已確認的命中。', '',
        '| 核准月 | 覆核順序 | 排序 | 未知候選 | 能補入 | 不利涵蓋率 | 最有利命中 | 最有利晚到總數 | 最有利涵蓋率 | 三成所需 | 三成缺口 |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, data in rows:
        bounds = data['cutoffs'][index]['outcome_bounds']
        for order, label in orders.items():
            for rank, by_order in bounds.items():
                d = by_order[order]
                cells = [month, label, labels[rank], d['unknown_candidates'], d['unknown_fitting'],
                         percent(d['adverse_recall']), d['favorable_hits'], d['favorable_late'],
                         percent(d['favorable_recall']), d['favorable_required_for_30_percent'], d['favorable_shortfall']]
                lines.append('| ' + ' | '.join('—' if x is None else str(x) for x in cells) + ' |')
    return lines + ['']


def window_table(rows, index, orders):
    def clock(value):
        return f'{value // 60:02}:{value % 60:02}' if value is not None else '—'

    lines = [
        '### 同一覆核日最晚能等到幾點？', '',
        '固定本次排入覆核的訂單，只把當地時刻往後移到同一天的 23:59。'
        '保留九成以起始命中數為分母。起始為零時不列最晚時間。'
        '首次減少欄為「—」代表當天沒有再減少。', '',
        '| 核准月 | 覆核順序 | 排序 | 起始命中 | 全數保留至 | 首次減少 | 首次少幾張 | 至少九成保留至 | 23:59 仍命中 |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|',
    ]
    for month, data in rows:
        windows = data['cutoffs'][index]['review_windows']
        for order, label in orders.items():
            for rank, by_order in windows.items():
                window = by_order[order]
                cells = [month, label, RANK_LABELS[rank], window['initial_hits'],
                         clock(window['last_minute_retaining_all']), clock(window['first_loss_minute']),
                         window['lost_at_first_minute'], clock(window['last_minute_retaining_90_percent']),
                         window['hits_at_2359']]
                lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    return lines + ['']


def time_table(rows, index, baseline, orders):
    lines = [
        f'### 與日結後 {baseline} 分鐘比較', '',
        '只比較已知晚到且趕得上交運的張數。先分出失去或新取得覆核席位的訂單，'
        '再看兩次都覆核的訂單中，有幾張因改晚而錯過交運，或因改早而趕上。'
        '週末順延到週一時保留原時分，日結後的分鐘數較大，實際覆核仍可能較早。', '',
        '| 核准月 | 覆核順序 | 排序 | 原命中 | 仍命中 | 失去席位 | 新增席位 | 改晚錯過 | 改早趕上 | 現命中 | 淨增減 |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, data in rows:
        changes = data['cutoffs'][index]['change_from_first']
        for order, label in orders.items():
            for rank, by_order in changes.items():
                diff = by_order[order]
                cells = [month, label, RANK_LABELS[rank], diff['original_hits'], diff['retained_hits'],
                         diff['lost_review_seat'], diff['gained_review_seat'], diff['lost_at_later_review'],
                         diff['gained_at_earlier_review'], diff['current_hits'], f"{diff['net_before_handoff']:+d}"]
                lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    return lines + ['']


def tie_table(rows, index, orders):
    lines = [
        '### 只改變同分順序的影響', '',
        '完整入選與各覆核順序分開試算，採用相同的預定覆核時刻。上下限不能相加。'
        '隨機範圍是每天在同分組內等機率抽取後，總命中數的第 2.5 和 97.5 百分位。', '',
        '| 核准月 | 排序 | 範圍 | 席數 | 邊界同分天數 | 最多可換 | 原命中 | 最少 | 最多 | 隨機平均 | 隨機範圍 |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, data in rows:
        for rank, result in data['cutoffs'][index]['tie_sensitivity'].items():
            cases = [('完整入選', result['selected'])]
            cases.extend((name, result['reviewed'][key]) for key, name in orders.items())
            for name, case in cases:
                ref = case['random_tie_break']
                cells = [month, RANK_LABELS[rank], name, case['seats'], case['boundary_tied_days'],
                         case['maximum_replacements'], case['actual_hits'], case['minimum_hits'], case['maximum_hits'],
                         f"{ref['expected_hits']:.2f}", f"{ref['p025']} 至 {ref['p975']}"]
                lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    return lines + ['']


def order_change_table(rows, index, orders):
    lines = [
        '### 同一份名單改變跨日順序，換入和換出各影響幾張？', '',
        '每列與同一排序的先舊單比較。每個覆核日席數固定。增、平、減只計有換單的覆核日，'
        '依交運前命中數的變化分類。最後一欄扣除單日最大正增量，沒有正增量時保留原差額。', '',
        '| 核准月 | 名單 | 覆核順序 | 換單席數 | 換入命中 | 換出命中 | 淨增減 | 有換單的覆核日 | 增／平／減 | 扣除最大增量後 |',
        '|---|---|---|---:|---:|---:|---:|---:|---|---:|',
    ]
    for month, data in rows:
        changes = data['cutoffs'][index]['review_order_changes']
        for rank, variants in changes.items():
            for order, row in variants.items():
                days = '／'.join(str(row[k]) for k in ('improved_days', 'unchanged_hit_days', 'declined_days'))
                cells = [month, RANK_LABELS[rank], orders[order], row['replaced'], row['gained_before_handoff'],
                         row['lost_before_handoff'], f"{row['net_before_handoff']:+d}", row['changed_review_days'],
                         days, f"{row['net_without_largest_gain']:+d}"]
                lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    return lines + ['']


def order_bounds_table(rows, index, orders):
    lines = [
        '### 補齊未知結果和交運時間後，換單的淨增減可能是多少？', '',
        '兩邊同時覆核的訂單相互抵銷。缺交運只計已知晚到、交運時間不可用且覆核後才送達的訂單。'
        '下限只讓換出側的未知或缺交運單命中，上限只讓換入側命中。這是張數的假設範圍。', '',
        '| 核准月 | 名單 | 覆核順序 | 已確認淨增減 | 換入未知 | 換出未知 | 換入缺交運 | 換出缺交運 | 下限 | 上限 |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, data in rows:
        for rank, variants in data['cutoffs'][index]['review_order_changes'].items():
            for order, row in variants.items():
                bounds = row['net_bounds']
                cells = [month, RANK_LABELS[rank], orders[order], f"{row['net_before_handoff']:+d}",
                         row['added_outcome_unknown'], row['removed_outcome_unknown'],
                         bounds['added_possible_missing_handoff'], bounds['removed_possible_missing_handoff'],
                         f"{bounds['minimum']:+d}", f"{bounds['maximum']:+d}"]
                lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    return lines + ['']


def markdown(report):
    """Render the in-memory development audit. Keep actual rankings separate from hindsight bounds."""
    orders = dict(zip(ORDERS, ('先舊單', '先新單', '輪流先舊', '輪流先新'), strict=True))
    if 'weighted_method' in report:
        orders.update(zip(WEIGHTED, ('加權先舊', '加權先新'), strict=True))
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
    if 'weighted_method' in report:
        lines.extend(['加權分席只在同一覆核日比較。每批用原名額除以「已分到的席數加一」，'
                      '下一席給商數最高的批次。商數相同才按核准日期先舊或先新。', ''])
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
        if 'candidate_gap_method' in report:
            lines.extend(gap_table(rows, index, orders))
        if 'review_order_baseline' in report:
            lines.extend(order_change_table(rows, index, orders))
        if 'review_order_bounds_method' in report:
            lines.extend(order_bounds_table(rows, index, orders))
        if 'gap_concentration_method' in report:
            lines.extend(concentration_table(rows, index, orders))
        if 'gap_capacity_method' in report:
            lines.extend(capacity_table(rows, index, orders))
        if 'tie_method' in report:
            lines.extend(tie_table(rows, index, orders))
        if 'outside_method' in report:
            lines.extend(outside_table(rows, index, orders, RANK_LABELS))
        if 'outcome_bounds_method' in report:
            lines.extend(uncertainty_table(rows, index, orders))
        if 'review_window_method' in report:
            lines.extend(window_table(rows, index, orders))
        if index and 'time_comparison' in report:
            lines.extend(time_table(rows, index, report['time_comparison']['baseline_minutes'], orders))
    return '\n'.join(lines).rstrip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=int, nargs='+', default=[540])
    parser.add_argument('--weighted-review', action='store_true',
                        help='Also allocate each review day by highest averages weighted by approval-day slots')
    parser.add_argument('--compare-review-orders', action='store_true',
                        help='Compare each ordering to oldest-first on the same ranking by actual review date')
    parser.add_argument('--compare-approval-wait', action='store_true',
                        help='Compare the longest purchase-to-approval waits with each original ranking')
    parser.add_argument('--random-reference', action='store_true',
                        help='Compare with independent uniform draws at the same seats per approval day')
    parser.add_argument('--tie-sensitivity', action='store_true',
                        help='Bound confirmed hits when changing only tie breaks at selection and review')
    parser.add_argument('--outside-slots', type=int, nargs='+', default=(), metavar='N',
                        help='Reserve up to N scheduled seats per approval day for draws outside the candidate union')
    parser.add_argument('--compare-times', action='store_true',
                        help='Separate seat changes from clock changes relative to the smallest minute offset')
    parser.add_argument('--review-window', action='store_true',
                        help='Find the latest minute retaining all or 90 percent of current hits on the same dates')
    parser.add_argument('--outcome-bounds', action='store_true',
                        help='Bound coverage and the target shortfall when outcomes or handoff clocks are missing')
    parser.add_argument('--candidate-gap', action='store_true',
                        help='Find the fewest approval days and daily replacements needed beyond the candidate pool')
    parser.add_argument('--gap-concentration', action='store_true',
                        help='Include candidate gaps and how many approval days account for half or 80 percent')
    parser.add_argument('--gap-capacity', action='store_true',
                        help='Split missed opportunities between staffing and the daily 10 percent budget')
    parser.add_argument('--weekday-slots', type=int, nargs=5, metavar=('MON', 'TUE', 'WED', 'THU', 'FRI'),
                        default=[40] * 5)
    parser.add_argument('--markdown', action='store_true',
                        help='Show a Traditional Chinese comparison of the frozen lists and hindsight ceilings')
    args = parser.parse_args()
    try:
        result = audit(minutes=args.minutes, schedule=args.weekday_slots, compare_wait=args.compare_approval_wait,
                       with_reference=args.random_reference, compare_times=args.compare_times,
                       with_window=args.review_window, with_unknowns=args.outcome_bounds, with_gap=args.candidate_gap,
                       with_ties=args.tie_sensitivity, outside_limits=args.outside_slots,
                       with_concentration=args.gap_concentration, with_capacity=args.gap_capacity,
                       with_weighted=args.weighted_review, compare_orders=args.compare_review_orders)
    except ValueError as exc:
        parser.error(str(exc))
    print(markdown(result) if args.markdown else json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
