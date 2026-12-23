"""Compare one-time Olist list formation with and without previously visible handoffs."""

import argparse
from datetime import timedelta
import json

import pandas as pd

from scripts.audit_daily_close_timing import (
    CARRIER, CSV_FILES, RAW_DIR, ROOT, late_clocks, summarize_months, verified_snapshot,
)
from scripts.compare_olist_candidate_depth import LABELS, POLICIES
from scripts.compare_olist_review_queues import (
    RANK_LABELS, daily_rankings, evaluate_review, review_plan, review_time, reviewed_orders,
)


def visible_handoffs(approvals, events, minute, lag):
    """Only expose an event if approval <= event and event + lag < fixed list time.

    Do not use delivery, eventual status, or the existence of a later scan to
    decide eligibility. Absence of a visible scan means 'unknown'.
    """
    if events.index.has_duplicates or events.index.hasnans:
        raise ValueError('Expected a single order-level carrier timestamp per order')
    result = set()
    for key, approval in approvals[['order_id', 'prediction_time']].itertuples(index=False, name=None):
        stamp = events.get(key)
        if pd.isna(stamp) or stamp < approval:
            continue
        elapsed = review_time(approval.date(), minute) - stamp
        if elapsed > timedelta(0) and elapsed / timedelta(minutes=1) > lag:
            result.add(key)
    return result


def select_once(rankings, excluded):
    """Keep daily budgets and ranks intact. Never borrow or refill a seat after selection."""
    batches = {}
    for day, keys in rankings.items():
        limit = len(keys) // 10
        if limit:
            batches[day] = tuple(key for key in keys if key not in excluded)[:limit]
    return batches


def compare(approvals, outcomes, events, *, minute, slots, lags):
    projection = approvals[['order_id', 'prediction_time', 'order_purchase_timestamp']]
    rankings = {name: daily_rankings(projection, name) for name in RANK_LABELS}
    baseline = {name: select_once(values, set()) for name, values in rankings.items()}
    original = baseline['earliest_approval']
    plans = {name: review_plan(original, minute, slots, name) for name in POLICIES}
    excluded = {lag: visible_handoffs(projection, events, minute, lag) for lag in lags}
    frozen = {lag: {name: select_once(values, seen) for name, values in rankings.items()}
              for lag, seen in excluded.items()}

    labelled = set(outcomes['order_id'])
    late = {row.Index: (None if pd.isna(row.carrier) else row.carrier, row.delivery)
            for row in late_clocks(outcomes.set_index('order_id')).itertuples()}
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
                scenarios.append({
                    'lag_minutes': lag, 'visible_scans': len(excluded[lag]), 'excluded': len(removed),
                    'added': len(added), 'unused': len(before) - len(selected),
                    'added_outcome_unknown': len(added - labelled), 'removed_outcome_unknown': len(removed - labelled),
                    'net_before_handoff': gain, **detail,
                })
            by_rank[rank] = {'baseline': initial, 'scenarios': scenarios}
        report['by_policy'][policy] = by_rank
    return report


def audit(root=ROOT, *, minute=540, slots=(40,) * 5, lags=(0, 60, 360, 1440)):
    if type(minute) is not int or not 0 <= minute < 1440:
        raise ValueError('Expected local review minute between 0 and 1439')
    if len(slots) != 5 or any(type(n) is not int or n < 0 for n in slots):
        raise ValueError('Expected five nonnegative weekday capacities')
    if not lags or any(type(n) is not int or n < 0 for n in lags):
        raise ValueError('Expected nonnegative visibility delays in minutes')
    lags = sorted(set(lags))
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        # Read scans for every approval in scope, including orders with no usable outcome.
        source = pd.read_csv(root / RAW_DIR / CSV_FILES['orders'], usecols=['order_id', CARRIER], index_col='order_id')
        scans = pd.to_datetime(source.loc[approvals['order_id'], CARRIER], format='ISO8601', errors='coerce')
        months, totals = summarize_months(approvals, outcomes, lambda a, o: compare(
            a, o, scans, minute=minute, slots=slots, lags=lags))
    return {
        'scope': 'olist_development', 'source_audit_sha256': receipt['sha256'],
        'minute': minute, 'weekday_slots': list(slots), 'lag_minutes': lags,
        'method': 'One list at weekday review, prior to any notification. Keep the original daily 10% budget. '
                  'Exclude only scans at or after approval that would have become visible strictly before review. '
                  'All orders without such a scan remain eligible. No live updates, carryover or processing time.',
        'limitations': 'Simulated visibility only. Ingestion times, scan coverage and package completeness unknown.',
        'months': months, 'totals': totals,
    }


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
    lines.append('只用開發資料。未確認掃描何時可查、是否涵蓋全單或有無漏登。未發送通知。')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minute', type=int, default=540)
    parser.add_argument('--weekday-slots', type=int, nargs=5, default=[40] * 5)
    parser.add_argument('--lag-minutes', type=int, nargs='+', default=[0, 60, 360, 1440])
    parser.add_argument('--markdown', action='store_true')
    args = parser.parse_args()
    try:
        report = audit(minute=args.minute, slots=args.weekday_slots, lags=args.lag_minutes)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(markdown(report) if args.markdown else json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
