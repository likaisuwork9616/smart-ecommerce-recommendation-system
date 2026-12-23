"""Compare one-time Olist list formation with and without previously visible handoffs."""

import argparse
from datetime import timedelta
import json

import pandas as pd

from scripts.audit_daily_close_timing import (
    CARRIER, CSV_FILES, RAW_DIR, ROOT, late_clocks, summarize_months, verified_snapshot,
)
from scripts.compare_olist_candidate_depth import LABELS, POLICIES, completion_times
from scripts.compare_olist_review_shifts import processing_config, queued_reviews, simulate_shift
from scripts.compare_olist_review_queues import (
    RANK_LABELS, daily_rankings, evaluate_review, review_plan, reviewed_orders,
)
from scripts.olist_scan_rechecks import charge_checks, check_cost_table, prefix_checks, prefix_table
from scripts.olist_visibility_limits import (
    dispatch_comparison, dispatch_limits, error_table, gain_limits, limits_table,
    missing_scan_bounds, missing_table, scan_error_bounds, visible_delay_limits,
)


def visible_handoffs(approvals, events, minute, lag):
    """Only expose an event if approval <= event and event + lag < fixed list time.

    Do not use delivery, eventual status, or the existence of a later scan to
    decide eligibility. Absence of a visible scan means 'unknown'.
    """
    return {key for key, limit in visible_delay_limits(approvals, events, minute).items() if lag <= limit}


def select_once(rankings, excluded):
    """Keep daily budgets and ranks intact. Never borrow or refill a seat after selection."""
    batches = {}
    for day, keys in rankings.items():
        limit = len(keys) // 10
        if limit:
            batches[day] = tuple(key for key in keys if key not in excluded)[:limit]
    return batches


def timed_selection(selected, original, plan, policy, handoffs, shift):
    """Reserve idle positions before scheduling so another day cannot inherit them."""
    padded = {day: keys + (None,) * (len(original[day]) - len(keys)) for day, keys in selected.items()}
    queue = [(key, start, position) for key, start, position in queued_reviews(padded, plan, policy)
             if key is not None]
    return simulate_shift(queue, handoffs, *shift, with_hits=True)


DAILY_POLICY = 'weighted_oldest_first'
DAILY_RANK = 'longest_approval_wait'


def approval_breakdown(rankings, inconsistent, before, selected, prior_hits, hits):
    """Attribute gains to original approval dates. Do not rerank or move seats when excluding dates."""
    days = {}
    if not prior_hits <= hits:
        raise ValueError('Unexpected loss of an existing pre-handoff hit')
    gained = hits - prior_hits
    for day, orders in sorted(rankings.items()):
        group = set(orders)
        old = group & before.keys()
        new = group & selected.keys()
        days[day.isoformat()] = {
            'approvals': len(orders), 'daily_slots': len(orders) // 10,
            'preapproval_scans': len(group & inconsistent),
            'baseline_reviewed': len(old), 'excluded': len(old - new), 'added': len(new - old),
            'baseline_hits': len(group & prior_hits), 'hits': len(group & hits),
            'added_hits': len(gained & (new - old)), 'retained_gains': len(gained & old),
            'net': len(group & gained),
        }
    rows = list(days.values())
    affected = [r for r in rows if r['preapproval_scans']]
    best = max((r['net'] for r in rows), default=0)
    return {
        'approval_dates': len(rows), 'dates_with_gains': sum(r['net'] > 0 for r in rows),
        'largest_daily_gain': best, 'net_without_one_largest_day': len(gained) - best,
        'dates_with_preapproval_scans': len(affected), 'preapproval_scans': len(inconsistent),
        'net_without_affected_dates': len(gained) - sum(r['net'] for r in affected),
        'by_approval_date': days,
    }


def compare(approvals, outcomes, events, *, minute, slots, lags, shift=None, show_days=False, lag_limits=False,
            missing_scans=False, scan_errors=False, check_prefix=False, check_ranks=(), check_seconds=(),
            keep_finishes=False, dispatch_minutes=()):
    if dispatch_minutes and shift is None:
        raise ValueError('Dispatch delays require a processing shift')
    check_prefix = check_prefix or bool(check_ranks)
    scan_errors = scan_errors or check_prefix
    projection = approvals[['order_id', 'prediction_time', 'order_purchase_timestamp']]
    rankings = {name: daily_rankings(projection, name) for name in RANK_LABELS}
    baseline = {name: select_once(values, set()) for name, values in rankings.items()}
    original = baseline['earliest_approval']
    plans = {name: review_plan(original, minute, slots, name) for name in POLICIES}
    cutoffs = visible_delay_limits(projection, events, minute)
    excluded = {lag: {key for key, limit in cutoffs.items() if lag <= limit} for lag in lags}
    frozen = {lag: {name: select_once(values, seen) for name, values in rankings.items()}
              for lag, seen in excluded.items()}
    if show_days:
        approval_times = projection.set_index('order_id')['prediction_time']
        early = events.reindex(approval_times.index).lt(approval_times)
        inconsistent = set(early.index[early])
    if lag_limits or missing_scans or scan_errors or dispatch_minutes:
        reference = plans[DAILY_POLICY]
        finishes = ({day: [when] * count for day, (when, count) in reference.items()} if shift is None
                    else completion_times(original, reference, DAILY_POLICY, shift))

    labelled = set(outcomes['order_id'])
    late = {row.Index: (None if pd.isna(row.carrier) else row.carrier, row.delivery)
            for row in late_clocks(outcomes.set_index('order_id')).itertuples()}
    handoffs = {key: carrier for key, (carrier, _) in late.items() if carrier is not None}
    report = {
        'approvals': len(approvals), 'daily_slots': sum(map(len, original.values())),
        'known_late': len(late), 'required': (3 * len(late) + 9) // 10 if late else None,
        'by_policy': {},
    }
    for policy, plan in plans.items():
        by_rank = {}
        for rank, batches in baseline.items():
            before = reviewed_orders(batches, plan)
            initial = evaluate_review(before, labelled, late)
            if shift is not None:
                initial['shift'], prior_hits = timed_selection(batches, batches, plan, policy, handoffs, shift)
            trace_dispatch = dispatch_minutes and policy == DAILY_POLICY and rank == DAILY_RANK
            if trace_dispatch:
                closes = {day: start + timedelta(seconds=shift[0]) for day, (start, _) in plan.items()}
                prior = dispatch_limits(batches, finishes, handoffs)
                prior_in_shift = dispatch_limits(batches, finishes, handoffs, closes=closes)
                if prior.keys() != prior_hits:
                    raise ValueError('Original dispatch opportunities disagree with shift completion')
            scenarios = []
            for lag, lists in frozen.items():
                selected = reviewed_orders(lists[rank], plan)
                removed = before.keys() - selected.keys()
                added = selected.keys() - before.keys()
                if removed != before.keys() & excluded[lag]:
                    raise ValueError('A review slot was removed without a visible scan')
                detail = evaluate_review(selected, labelled, late)
                gain = detail['before_handoff'] - initial['before_handoff']
                if not 0 <= gain <= len(added):
                    raise ValueError('A visible scan cannot remove a confirmed future handoff')
                if shift is not None:
                    timed, hits = timed_selection(lists[rank], batches, plan, policy, handoffs, shift)
                    # Filtering preserves within-day order, so retained orders can only advance.
                    if not prior_hits <= hits or timed['initial_hits'] != detail['before_handoff']:
                        raise ValueError('Unexpected loss of an existing pre-handoff hit')
                    required = report['required']
                    detail['shift'] = {
                        **timed, 'added_hits': len(hits & added), 'retained_gains': len((hits - prior_hits) & before.keys()),
                        'net': len(hits) - len(prior_hits),
                        'shortfall': max(0, required - len(hits)) if required else None,
                    }
                if trace_dispatch:
                    current = dispatch_limits(lists[rank], finishes, handoffs)
                    if current.keys() != hits:
                        raise ValueError('Revised dispatch opportunities disagree with shift completion')
                    in_shift = dispatch_limits(lists[rank], finishes, handoffs, closes=closes)
                    window = dispatch_comparison(prior, current, dispatch_minutes)
                    limited = dispatch_comparison(prior_in_shift, in_shift, dispatch_minutes)
                    for full, restricted in zip(window['delays'], limited['delays'], strict=True):
                        restricted['lost_to_close'] = full['remaining'] - restricted['remaining']
                        restricted['baseline_lost_to_close'] = full['baseline'] - restricted['baseline']
                    detail['dispatch'] = dict(window, within_shift=limited)
                if show_days and policy == DAILY_POLICY and rank == DAILY_RANK:
                    if shift is None:
                        prior_hits = {k for k, t in before.items() if k in handoffs and t < handoffs[k]}
                        hits = {k for k, t in selected.items() if k in handoffs and t < handoffs[k]}
                    detail['daily'] = approval_breakdown(
                        rankings[rank], inconsistent, before, selected, prior_hits, hits)
                scenarios.append({
                    'lag_minutes': lag, 'visible_scans': len(excluded[lag]), 'excluded': len(removed),
                    'added': len(added), 'unused': len(before) - len(selected),
                    'added_outcome_unknown': len(added - labelled), 'removed_outcome_unknown': len(removed - labelled),
                    'net_before_handoff': gain, **detail,
                })
            by_rank[rank] = {'baseline': initial, 'scenarios': scenarios}
        report['by_policy'][policy] = by_rank
    if lag_limits or missing_scans or scan_errors:
        limits = gain_limits(rankings[DAILY_RANK], finishes, cutoffs, handoffs)
        measured = report['by_policy'][DAILY_POLICY][DAILY_RANK]
        initial = measured['baseline']
        if limits['baseline_hits'] != initial.get('shift', initial)['before_handoff']:
            raise ValueError('The delay limits disagree with the frozen baseline')
        for row in measured['scenarios']:
            predicted = next((point['net'] for point in limits['curve']
                              if point['last_lag_minutes'] >= row['lag_minutes']), 0)
            actual = row['shift']['net'] if shift else row['net_before_handoff']
            if predicted != actual:
                raise ValueError('The delay limits disagree with the simulated gain')
        report['lag_limits'] = limits
        if missing_scans:
            bounds = []
            for row in measured['scenarios']:
                bound = missing_scan_bounds(rankings[DAILY_RANK], finishes, cutoffs, handoffs,
                                            row['lag_minutes'], limits['immediate_gain'])
                actual = row['shift']['net'] if shift else row['net_before_handoff']
                if bound['minimum_net'] != actual:
                    raise ValueError('Missing scan bounds disagree with the uniform delay comparison')
                bounds.append(bound)
            report['missing_scans'] = bounds
        if scan_errors:
            report['scan_errors'] = []
            if check_prefix:
                report['prefix_checks'] = []
            for row in measured['scenarios']:
                actual = row['shift']['net'] if shift else row['net_before_handoff']
                for mixed in (False, True):
                    result = scan_error_bounds(rankings[DAILY_RANK], finishes, cutoffs, handoffs,
                                               row['lag_minutes'], limits['baseline_hits'], limits['immediate_gain'],
                                               allow_missing=mixed)
                    if result['clean_net'] != actual:
                        raise ValueError('Scan error bounds disagree with the frozen simulation')
                    report['scan_errors'].append(result)
                    if mixed and check_prefix:
                        checks = prefix_checks(rankings[DAILY_RANK], finishes, cutoffs, handoffs, minute, result,
                                               limits['immediate_gain'])
                        if check_ranks:
                            checks['check_times'] = charge_checks(
                                rankings[DAILY_RANK], finishes, cutoffs, handoffs, minute, shift,
                                result, checks, check_ranks, check_seconds, keep_finishes=keep_finishes)
                        report['prefix_checks'].append(checks)
    return report


def audit(root=ROOT, *, minute=540, slots=(40,) * 5, lags=(0, 60, 360, 1440),
          seconds=None, reviewers=None, end=None, show_days=False, lag_limits=False, missing_scans=False,
          scan_errors=False, check_prefix=False, check_ranks=(), check_seconds=(), keep_finishes=False,
          dispatch_minutes=()):
    if dispatch_minutes:
        if seconds is None or any(type(n) is not int or n < 0 for n in dispatch_minutes):
            raise ValueError('Use nonnegative --dispatch-minutes with --seconds-per-order')
        dispatch_minutes = sorted({0, *dispatch_minutes})
    if keep_finishes and not check_ranks:
        raise ValueError('Use --keep-finishes with --check-ranks and --seconds-per-check')
    if bool(check_ranks) != bool(check_seconds) or (check_ranks and seconds is None):
        raise ValueError('Use --check-ranks and --seconds-per-check together with --seconds-per-order')
    if any(type(n) is not int or n < 0 for n in (*check_ranks, *check_seconds)):
        raise ValueError('Expected nonnegative rank limits and seconds per check')
    if check_ranks:
        check_ranks = sorted(set(check_ranks))
        check_seconds = sorted({0, *check_seconds})
        check_prefix = True
    scan_errors = scan_errors or check_prefix
    if type(minute) is not int or not 0 <= minute < 1440:
        raise ValueError('Expected local review minute between 0 and 1439')
    if len(slots) != 5 or any(type(n) is not int or n < 0 for n in slots):
        raise ValueError('Expected five nonnegative weekday capacities')
    if not lags or any(type(n) is not int or n < 0 for n in lags):
        raise ValueError('Expected nonnegative visibility delays in minutes')
    lags = sorted(set(lags))
    shift, config = processing_config(minute, seconds, reviewers, end)
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        # Read scans for every approval in scope, including orders with no usable outcome.
        source = pd.read_csv(root / RAW_DIR / CSV_FILES['orders'], usecols=['order_id', CARRIER], index_col='order_id')
        scans = pd.to_datetime(source.loc[approvals['order_id'], CARRIER], format='ISO8601', errors='coerce')
        months, totals = summarize_months(approvals, outcomes, lambda a, o: compare(
            a, o, scans, minute=minute, slots=slots, lags=lags, shift=shift, show_days=show_days,
            lag_limits=lag_limits, missing_scans=missing_scans, scan_errors=scan_errors, check_prefix=check_prefix,
            check_ranks=check_ranks, check_seconds=check_seconds, keep_finishes=keep_finishes,
            dispatch_minutes=dispatch_minutes))
    report = {
        'scope': 'olist_development', 'source_audit_sha256': receipt['sha256'],
        'minute': minute, 'weekday_slots': list(slots), 'lag_minutes': lags,
        'method': 'One list at weekday review, prior to any notification. Keep the original daily 10% budget. '
                  'Exclude only scans at or after approval that would have become visible strictly before review. '
                  'All orders without such a scan remain eligible. No live updates, carryover' + (
                      ' or processing time.' if shift is None else ' or reuse of idle positions. '
                      'Compare hits strictly before handoff after each review is completed.'),
        'limitations': 'Simulated visibility only. Ingestion times, scan coverage and package completeness unknown.',
        'months': months, 'totals': totals,
    }
    if shift is not None:
        report['processing'] = config
    if dispatch_minutes:
        report['dispatch_comparison'] = {
            'policy': DAILY_POLICY, 'ranking': DAILY_RANK, 'minutes': dispatch_minutes,
            'method': 'Uniform asynchronous wait after each in-shift completion, including after hours. '
                      'Strictly before handoff. The within_shift comparison also requires delivery by close, '
                      'without next-day carryover. No additional checks or scan errors. No delivery evidence. '
                      '90% refers to all revised opportunities at completion, not the gain.',
        }
    if show_days:
        report['daily_comparison'] = {
            'policy': DAILY_POLICY, 'ranking': DAILY_RANK, 'measure': 'completion' if shift else 'opening',
            'method': 'Only approval dates in the snapshot. Subtract gains without reallocating any positions. '
                      'Flag dates with any recorded handoff before approval, including unselected orders.',
        }
    if lag_limits or missing_scans or scan_errors:
        report['lag_comparison'] = {
            'policy': DAILY_POLICY, 'ranking': DAILY_RANK, 'measure': 'completion' if shift else 'opening',
            'method': 'Last uniform integer delay in minutes retaining the requested share of incremental hits. '
                      'No deadline when the immediate gain is zero. Equal-time scans are unavailable.',
        }
        if missing_scans:
            report['lag_comparison']['missing_scans'] = (
                'Variable lags up to each limit. Worst-case omissions across the entire scope. '
                'Index j in the cost list gives the fewest missing scans that can remove at least j gains.')
        if scan_errors:
            report['lag_comparison']['scan_errors'] = (
                'Fixed lag. One error flips one order exclusion. Keep original ranks and finish positions. '
                'The minimum error count for losing at least j clean hits is at index j. '
                'Worst case only, not an estimate of actual error rates.')
        if check_prefix:
            report['lag_comparison']['prefix_checks'] = (
                'Verify a prefix of each original approval ranking before selection, stopping when usable '
                'positions are filled. Assumes an independent source resolves each checked flag without delay. '
                'All remaining wrong flags share a single error allowance across dates.')
        if check_ranks:
            report['check_workload'] = {
                'check_ranks': check_ranks, 'seconds_per_check': check_seconds,
                'method': 'One serial batch per review shift. All reviewers wait for completion. '
                          'Lookup depth and reference visibility are frozen at opening. No overtime or carryover.',
            }
            if keep_finishes:
                report['check_workload'].update(
                    keep_finishes=True,
                    allocation='Preserve all original finish positions. Check one rank per approval date per pass, '
                               'oldest date first, limited by the spare time of each shared shift.')
    return report


def day_table(report):
    when = '班內完成' if 'processing' in report else '定案'
    lines = [
        '## 新增命中集中在哪些核准日？', '',
        f'加權先舊、等最久。以下按{when}時的命中計算。按原核准日歸屬，同一週一覆核的批次分開列。'
        '只列有合格核准紀錄的日子，包含零名額日。', '',
        '異常日指當天至少有一筆交運早於核准，包含未入選者。兩個扣除欄各自從淨增出發，'
        '只扣掉指定日期的貢獻，不重排其他訂單。最大增幅並列時只扣一天。', '',
        '| 核准月 | 延遲分鐘 | 核准日數 | 有增益日 | 淨增 | 單日最多 | 扣最大日後 | 早於核准 | 異常日數 | 扣全部異常日後 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for data in scope['by_policy'][DAILY_POLICY][DAILY_RANK]['scenarios']:
            row = data['daily']
            net = data['shift']['net'] if 'shift' in data else data['net_before_handoff']
            values = [month, data['lag_minutes'], row['approval_dates'], row['dates_with_gains'], net,
                      row['largest_daily_gain'], row['net_without_one_largest_day'], row['preapproval_scans'],
                      row['dates_with_preapproval_scans'], row['net_without_affected_dates']]
            lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    for data in report['totals']['by_policy'][DAILY_POLICY][DAILY_RANK]['scenarios']:
        lines.extend([
            '', f"### 入庫延遲 {data['lag_minutes']} 分鐘", '',
            '| 核准日 | 核准數 | 名額 | 早於核准 | 原排入 | 排除 | 換入 | 原命中 | 新命中 | 換入命中 | 保留提前 | 淨增 |',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
        ])
        for date, day in data['daily']['by_approval_date'].items():
            values = [date, day['approvals'], day['daily_slots'], day['preapproval_scans'], day['baseline_reviewed'],
                      day['excluded'], day['added'], day['baseline_hits'], day['hits'], day['added_hits'],
                      day['retained_gains'], day['net']]
            lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    return [*lines, '']


def shift_table(report):
    config = report['processing']
    end = config['end_minute']
    lines = [
        '## 逐張覆核後，換入和提前各多幾張？', '',
        f"{config['reviewers']} 人，每張 {config['seconds_per_order']} 秒，最晚 {end // 60:02}:{end % 60:02} 完成。"
        '所有人同時開工，沒有休息。空席保留原位置。必須嚴格早於交運完成。', '',
        '原命中和新命中都按完成時計算。淨增包含換入命中和保留的訂單因排隊提前而多的命中。', '',
        '| 核准月 | 分席 | 排序 | 延遲分鐘 | 完成 | 未完成 | 原命中 | 新命中 | 換入命中 | 保留提前 | 淨增 | 三成缺口 |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for policy, rankings in scope['by_policy'].items():
            for rank, row in rankings.items():
                before = row['baseline']['shift']
                for data in row['scenarios']:
                    after = data['shift']
                    values = [month, LABELS[policy], RANK_LABELS[rank], data['lag_minutes'],
                              after['completed'], after['unfinished'], before['before_handoff'],
                              after['before_handoff'], after['added_hits'], after['retained_gains'],
                              after['net'], after['shortfall'] if after['shortfall'] is not None else '—']
                    lines.append('| ' + ' | '.join(map(str, values)) + ' |')
    return [*lines, '']


def dispatch_table(report):
    lines = [
        '## 覆核後還能等多久？', '',
        '加權先舊、等最久。兩份名單都從每張班內完工時起算，假設背景通知可在下班後送達。'
        '與交運同時就算錯過。重查第二來源的耗時與誤判另計，這裡沒有套用。', '',
        '九成上限是新名單能保留至少九成完工命中的最長整數分鐘。沒有完工命中時留空。'
        '淨增按兩份名單等待相同時間後的差距計算。這是機會試算，沒有成功回條。', '',
        '| 核准月 | 入庫分鐘 | 通知等待分鐘 | 原名單仍及時 | 新名單仍及時 | 新名單完工後損失 | 淨增 | 九成上限分鐘 | 上限時 | 多等一分鐘 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    lines.extend(dispatch_rows(report, within_shift=False))
    lines.extend([
        '', '### 若通知必須在同一班內送達', '',
        '下班當下送達仍算，逾時不順延。因下班少掉的張數只計原本仍趕得上交運的部分。'
        '九成界線沿用新名單完工命中的分母。', '',
        '| 核准月 | 入庫分鐘 | 通知等待分鐘 | 原名單班內 | 新名單班內 | 原名單因下班少 | 新名單因下班少 | 班內淨增 | 九成上限分鐘 | 上限時 | 多等一分鐘 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ])
    lines.extend(dispatch_rows(report, within_shift=True))
    return [*lines, '']


def dispatch_rows(report, *, within_shift):
    for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
        for data in scope['by_policy'][DAILY_POLICY][DAILY_RANK]['scenarios']:
            window = data['dispatch']
            if within_shift:
                window = window['within_shift']
            for row in window['delays']:
                losses = ([row['baseline_lost_to_close'], row['lost_to_close']] if within_shift else
                          [row['lost_after_completion']])
                values = [month, data['lag_minutes'], row['minutes'], row['baseline'], row['remaining'],
                          *losses, row['net'], window['last_minutes_for_90_percent'],
                          window['at_limit'], window['one_minute_later']]
                yield '| ' + ' | '.join('—' if v is None else str(v) for v in values) + ' |'


def markdown(report):
    minute = report['minute']
    schedule = '、'.join(map(str, report['weekday_slots']))
    lines = [
        '# 定名單前能查到交運紀錄，會多命中幾張？', '',
        f'當地 {minute // 60:02}:{minute % 60:02} 一次定案，週末順延到週一。週一至五上限依序為 {schedule} 張。'
        '每日一成名額照原核准數計算。核准時或之後的交運紀錄，加上假設的入庫延遲後，必須早於定案時間才排除。', '',
        '排除、換入和空席只看排入覆核的部分。查不到紀錄仍參加排序。定案後不補位。'
        '命中只計定案時有可靠時間證明尚未交運的已知晚到單，未計入處理工時。', '',
    ]
    for policy in POLICIES:
        lines.extend([
            f'## {LABELS[policy]}', '',
            '| 核准月 | 排序 | 延遲分鐘 | 原排入 | 排除 | 換入 | 空席 | 換入結果未知 | 原命中 | 新命中 | 淨增 | 三成缺口 |',
            '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
        ])
        for month, scope in [*report['months'].items(), ('合計', report['totals'])]:
            for rank, row in scope['by_policy'][policy].items():
                before = row['baseline']
                for data in row['scenarios']:
                    values = [month, RANK_LABELS[rank], data['lag_minutes'], before['reviewed'], data['excluded'],
                              data['added'], data['unused'], data['added_outcome_unknown'], before['before_handoff'],
                              data['before_handoff'], data['net_before_handoff'],
                              data['shortfall'] if data['shortfall'] is not None else '—']
                    lines.append('| ' + ' | '.join(map(str, values)) + ' |')
        lines.append('')
    if 'processing' in report:
        lines.extend(shift_table(report))
    if 'dispatch_comparison' in report:
        lines.extend(dispatch_table(report))
    if 'lag_comparison' in report:
        lines.extend(limits_table(report))
    if 'missing_scans' in report['totals']:
        lines.extend(missing_table(report))
    if 'scan_errors' in report['totals']:
        lines.extend(error_table(report))
    if 'prefix_checks' in report['totals']:
        lines.extend(prefix_table(report))
    if 'check_workload' in report:
        lines.extend(check_cost_table(report))
    if 'daily_comparison' in report:
        lines.extend(day_table(report))
    lines.append('只用開發資料。未確認掃描何時可查、是否涵蓋全單或有無漏登。未發送通知。')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minute', type=int, default=540)
    parser.add_argument('--weekday-slots', type=int, nargs=5, default=[40] * 5)
    parser.add_argument('--lag-minutes', type=int, nargs='+', default=[0, 60, 360, 1440])
    parser.add_argument('--seconds-per-order', type=int, help='Also compare results at completion')
    parser.add_argument('--reviewers', type=int, help='Simultaneous reviewers, default 1')
    parser.add_argument('--end-minute', type=int, help='Inclusive finish deadline, default 1020')
    parser.add_argument('--dispatch-minutes', type=int, nargs='+', default=(),
                        help='Compare delivery waits with and without a shift cutoff, including zero delay')
    parser.add_argument('--show-days', action='store_true', help='Trace weighted longest-wait gains by approval date')
    parser.add_argument('--lag-limits', action='store_true', help='Compute exact whole-minute limits for retaining gains')
    parser.add_argument('--missing-scans', action='store_true',
                        help='Include lag limits and bound lost gains under missing scans and variable delays')
    parser.add_argument('--scan-errors', action='store_true',
                        help='Bound losses after wrong exclusions alone or combined with missed scans')
    parser.add_argument('--check-prefix', action='store_true',
                        help='Find how far a second source would need to recheck each fixed daily ranking')
    parser.add_argument('--check-ranks', type=int, nargs='+', default=(),
                        help='Charge a serial batch of rechecks up to each rank limit before the shift reviews')
    parser.add_argument('--seconds-per-check', type=int, nargs='+', default=(), dest='check_seconds',
                        help='Seconds per lookup for --check-ranks. A zero-second control is always included')
    parser.add_argument('--keep-finishes', action='store_true',
                        help='Limit the batch to the slack before the original shift becomes overloaded')
    parser.add_argument('--markdown', action='store_true')
    args = parser.parse_args()
    try:
        report = audit(minute=args.minute, slots=args.weekday_slots, lags=args.lag_minutes,
                       seconds=args.seconds_per_order, reviewers=args.reviewers, end=args.end_minute,
                       dispatch_minutes=args.dispatch_minutes,
                       show_days=args.show_days, lag_limits=args.lag_limits, missing_scans=args.missing_scans,
                       scan_errors=args.scan_errors, check_prefix=args.check_prefix,
                       check_ranks=args.check_ranks, check_seconds=args.check_seconds, keep_finishes=args.keep_finishes)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(markdown(report) if args.markdown else json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
