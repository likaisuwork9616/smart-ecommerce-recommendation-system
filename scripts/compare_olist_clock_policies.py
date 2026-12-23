"""Evaluate deterministic clock-only Olist shortlists under the existing 10% budget."""

import argparse
from collections import Counter
from itertools import islice
import json

import pandas as pd

from scripts.audit_daily_close_timing import ROOT, late_clocks, summarize_months, verified_snapshot
from scripts.compare_olist_candidate_depth import LABELS, POLICIES
from scripts.compare_olist_review_shifts import queued_reviews, simulate_shift
from scripts.compare_olist_review_queues import (
    RANK_LABELS, daily_rankings, evaluate_review, handoff_status, review_order_change, review_plan, review_time,
    reviewed_orders,
)


BASELINE = 'longest_approval_wait'
RULES = {BASELINE: '等最久', 'interleaved': '輪流挑選', 'points': '名次積分', 'stratified_wait': '分組等最久'}


def alternate(ranks):
    """Take the next unseen order from each list in turn. Repeats do not consume a turn."""
    streams = [iter(keys) for keys in ranks]
    seen = set()
    while True:
        before = len(seen)
        for stream in streams:
            for key in stream:
                if key not in seen:
                    seen.add(key)
                    yield key
                    break
        if len(seen) == before:
            break


def select_day(early, latest, waiting, extra):
    """Freeze exactly K selections for each rule. IDs break ties within each input list."""
    n = len(early)
    limit = n // 10
    if not limit:
        return {name: () for name in RULES}
    depth = min(n, limit + extra)
    prefixes = [keys[:depth] for keys in (waiting, early, latest)]
    points = Counter()
    for prefix in prefixes:
        for index, key in enumerate(prefix):
            points[key] += depth - index
    wait_position = {key: i for i, key in enumerate(waiting)}
    # Equal-count chronological groups. Use all N rows, including the remainder.
    winners = [min(early[i * n // limit:(i + 1) * n // limit], key=wait_position.get) for i in range(limit)]
    return {
        BASELINE: waiting[:limit],
        'interleaved': tuple(islice(alternate(prefixes), limit)),
        'points': tuple(sorted(points, key=lambda k: (-points[k], wait_position[k]))[:limit]),
        'stratified_wait': tuple(sorted(winners, key=wait_position.get)),
    }


def freeze_policies(approvals, extra):
    if type(extra) is not int or extra < 0:
        raise ValueError('Expected a nonnegative extension for each list')
    projection = approvals[['order_id', 'prediction_time', 'order_purchase_timestamp']]
    ranks = {name: daily_rankings(projection, name) for name in RANK_LABELS}
    frozen = {name: {} for name in RULES}
    original_pool = set()
    for day, early in ranks['earliest_approval'].items():
        limit = len(early) // 10
        if not limit:
            continue
        for batches in ranks.values():
            original_pool.update(batches[day][:limit])
        selected = select_day(early, ranks['latest_approval'][day], ranks[BASELINE][day], extra)
        for rule, keys in selected.items():
            if len(keys) != limit or len(set(keys)) != limit:
                raise ValueError('A selection changed the daily budget')
            frozen[rule][day] = keys
    return frozen, original_pool


def shift_changes(frozen, plan, policy, handoffs, required, shift):
    """Changing lists can move a retained order ahead of or behind its handoff."""
    work = {}
    for rule, batches in frozen.items():
        queue = list(queued_reviews(batches, plan, policy))
        summary, hits = simulate_shift(queue, handoffs, *shift, with_hits=True)
        work[rule] = (summary, {key for key, _, _ in queue}, hits)
    base, original, before = work[BASELINE]
    results = {}
    for rule, (summary, selected, after) in work.items():
        if summary['completed'] != base['completed'] or summary['scheduled'] != base['scheduled']:
            raise ValueError('Compared rules must spend the same slots and work time')
        results[rule] = {
            **summary, 'shortfall': max(0, required - len(after)) if required else None,
            'added_hits': len(after - original), 'removed_hits': len(before - selected),
            'retained_gains': len((after - before) & original),
            'retained_losses': len((before - after) & selected),
            'net': len(after) - len(before),
        }
    return results


def compare(approvals, outcomes, *, minute, slots, extra, shift=None):
    frozen, pool = freeze_policies(approvals, extra)
    plans = {name: review_plan(frozen[BASELINE], minute, slots, name) for name in POLICIES}
    labelled = set(outcomes['order_id'])
    clocks = late_clocks(outcomes.set_index('order_id'))
    late, timing, uncertain = {}, {}, set()
    for row in clocks.itertuples():
        carrier = None if pd.isna(row.carrier) else row.carrier
        when = review_time(row.approval_day.date(), minute)
        timing[row.Index] = handoff_status(carrier, when)
        late[row.Index] = (carrier, row.delivery)
        if carrier is None and row.delivery > when:
            uncertain.add(row.Index)
    by_policy = {}
    for policy, plan in plans.items():
        baseline = reviewed_orders(frozen[BASELINE], plan)
        rows = {}
        for rule, lists in frozen.items():
            selected = reviewed_orders(lists, plan)
            outside = selected.keys() - pool
            rows[rule] = {
                **evaluate_review(selected, labelled, late),
                'outside_original_pool': len(outside),
                'outside_hits': sum(timing.get(key) == 'before_handoff' for key in outside),
                'change': review_order_change(baseline, selected, labelled, timing, uncertain_clocks=uncertain),
            }
        by_policy[policy] = rows
    result = {
        'approvals': len(approvals), 'known_late': len(late), 'daily_slots': sum(map(len, frozen[BASELINE].values())),
        'required': (3 * len(late) + 9) // 10 if late else None, 'by_policy': by_policy,
    }
    if shift is not None:
        handoffs = clocks['carrier'].dropna().to_dict()
        result['shift'] = {name: shift_changes(frozen, plan, name, handoffs, result['required'], shift)
                           for name, plan in plans.items()}
    return result


def audit(root=ROOT, *, minute=540, slots=(40,) * 5, extra=7, seconds=None, reviewers=None, end=None):
    if type(minute) is not int or not 0 <= minute < 1440:
        raise ValueError('Expected local review minute between 0 and 1439')
    if len(slots) != 5 or any(type(n) is not int or n < 0 for n in slots):
        raise ValueError('Expected five nonnegative weekday capacities')
    if type(extra) is not int or extra < 0:
        raise ValueError('Expected a nonnegative extension for each list')
    shift = None
    if seconds is not None:
        reviewers = 1 if reviewers is None else reviewers
        end = 1020 if end is None else end
        if type(end) is not int or not minute < end <= 1440:
            raise ValueError('Expected a shift end after the start, at most 1440')
        if any(type(n) is not int or n <= 0 for n in (seconds, reviewers)):
            raise ValueError('Expected positive processing seconds and reviewers')
        shift = ((end - minute) * 60, seconds, reviewers)
    elif reviewers is not None or end is not None:
        raise ValueError('Specify --seconds-per-order to use --reviewers or --end-minute')
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        months, total = summarize_months(approvals, outcomes, lambda a, o: compare(
            a, o, minute=minute, slots=slots, extra=extra, shift=shift))
    report = {
        'scope': 'olist_development', 'source_audit_sha256': receipt['sha256'],
        'minute': minute, 'weekday_slots': list(slots), 'extra_per_list': extra,
        'method': 'Freeze K=floor(N/10) before outcomes. Interleave longest wait, earliest and latest approvals. '
                  'Points give descending integer scores within each expanded prefix. Stratified wait takes '
                  'one longest wait from each of K consecutive approval groups. Compare to longest wait '
                  'at identical weekday seats. No notifications' + (
                      ' or processing time.' if shift is None else '. Base table uses shift start.'),
        'months': months, 'totals': total,
    }
    if shift is not None:
        report['processing'] = {'end_minute': end, 'reviewers': reviewers, 'seconds_per_order': seconds}
    return report


def shift_table(report):
    config = report['processing']
    end = config['end_minute']
    lines = [
        '## 逐張做完後，哪些命中改變了？', '',
        f"{config['reviewers']} 人，每張 {config['seconds_per_order']} 秒，最晚 {end // 60:02}:{end % 60:02} 完成。"
        '所有人同時開始，沒有休息，未完成不移到隔日，必須在交運前完成才算命中。', '',
        '相同分席下與等最久比較。換入及換出只算一邊排到的訂單。兩邊都排到的訂單，可能因隊列位置不同而改變命中。', '',
        '| 核准月 | 分席 | 挑選方式 | 完成 | 命中 | 換入命中 | 換出命中 | 保留多中 | 保留少中 | 淨增減 | 缺口 |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for policy, label in LABELS.items():
            for rule, name in RULES.items():
                row = scope['shift'][policy][rule]
                cells = [month, label, name, row['completed'], row['before_handoff'], row['added_hits'],
                         row['removed_hits'], row['retained_gains'], row['retained_losses'], f"{row['net']:+d}",
                         row['shortfall'] if row['shortfall'] is not None else '—']
                lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
    return lines + ['']


def markdown(report):
    minute, extra = report['minute'], report['extra_per_list']
    slots = '、'.join(map(str, report['weekday_slots']))
    lines = [
        '# 只看下單和核准時間，能多找到幾張晚到單？', '',
        f'當地 {minute // 60:02}:{minute % 60:02} 覆核，週一到週五最多排入 {slots} 張，週末順延。'
        f'輪流與積分各從三份名單往後多看 {extra} 名，分組則從全日取單。每種都只取當天核准數的一成，無條件捨去。', '',
        '按相同席次與等最久比較。命中只計已知晚到且確認在覆核後才交運的訂單。名單外指原三份各取一成後的聯集之外。'
        '差額範圍只改變換入、換出的未知結果及仍可能趕上的缺交運單。', '',
    ]
    for policy, label in LABELS.items():
        lines.extend([f'## 跨日{label}', '',
                      '| 核准月 | 挑選方式 | 覆核 | 命中 | 缺口 | 換入 | 多命中 | 少命中 | 淨增減 | 差額範圍 | 名單外覆核 | 名單外命中 |',
                      '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|'])
        for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
            for rule, name in RULES.items():
                row = scope['by_policy'][policy][rule]
                change = row['change']
                bounds = change['net_bounds']
                cells = [month, name, row['reviewed'], row['before_handoff'],
                         row['shortfall'] if row['shortfall'] is not None else '—',
                         change['replaced'], change['gained_before_handoff'], change['lost_before_handoff'],
                         f"{change['net_before_handoff']:+d}", f"{bounds['minimum']:+d} 至 {bounds['maximum']:+d}",
                         row['outside_original_pool'], row['outside_hits']]
                lines.append('| ' + ' | '.join(map(str, cells)) + ' |')
        lines.append('')
    if 'processing' in report:
        lines.extend(shift_table(report))
        lines.append('前兩張表以開工時點計算，末表加入逐張處理時間。實際資料到齊時間與通知結果仍待驗證。')
    else:
        lines.append('開發月歷史回放，未計處理耗時、實際資料到齊時間或通知結果。沒有已知晚到單時不判定三成缺口。')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minute', type=int, default=540)
    parser.add_argument('--weekday-slots', type=int, nargs=5, default=[40] * 5)
    parser.add_argument('--extra', type=int, default=7, help='Extra candidates per list, without changing slots')
    parser.add_argument('--markdown', action='store_true')
    parser.add_argument('--seconds-per-order', type=int, help='Compare changes at completion using equal durations')
    parser.add_argument('--reviewers', type=int, help='Parallel reviewers for timed shifts, default 1')
    parser.add_argument('--end-minute', type=int, help='Last allowed finish minute, default 1020 (17:00)')
    args = parser.parse_args()
    try:
        report = audit(minute=args.minute, slots=args.weekday_slots, extra=args.extra, seconds=args.seconds_per_order,
                       reviewers=args.reviewers, end=args.end_minute)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(markdown(report) if args.markdown else json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
