"""Check frozen Olist lists against an independent reconstruction using only order clocks and IDs."""

import argparse
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import json

import pandas as pd

from scripts.audit_daily_close_timing import (
    CSV_FILES, MONTHS, RAW_DIR, ROOT, late_clocks, snapshot_sources, verified_snapshot,
)
from scripts.audit_daily_data_contract import descriptor, verify_sources
from scripts.compare_olist_review_queues import RANK_LABELS, freeze_lists, review_plan, review_time
from scripts.olist_approval_gaps import trace_purchases
from scripts.olist_handoff_clocks import CARRIER, DELIVERY, audit_handoff_clocks


COLUMNS = ('order_id', 'order_purchase_timestamp', 'order_approved_at')


def read_decision_rows(path):
    """Read no delivery, outcome, promise, payment or master columns for the independent ranking."""
    raw = pd.read_csv(path, usecols=list(COLUMNS), dtype=str, keep_default_na=False)
    return raw.loc[:, list(COLUMNS)].itertuples(index=False, name=None)


def approval_batches(rows):
    batches = defaultdict(list)
    excluded = Counter()
    seen = set()
    for key, purchased, approved in rows:
        if approved[:7] not in MONTHS:
            continue
        if not key or key in seen:
            raise ValueError('Missing or duplicate approval identifier')
        seen.add(key)
        try:
            approval = datetime.fromisoformat(approved)
            purchase = datetime.fromisoformat(purchased) if purchased else None
        except ValueError:
            raise ValueError('Unparseable order clock in a development month') from None
        if purchase is None or purchase > approval:
            excluded[approval.date()] += 1
            continue
        batches[approval.date()].append((key, purchase, approval))
    return batches, excluded


def rank_check(batches, rank, expected):
    def score(row):
        return row[2] - row[1] if rank == 'longest_approval_wait' else row[2]

    checked = tied_days = selected_tied = outside_tied = replaceable = 0
    for day, batch in batches.items():
        limit = len(batch) // 10
        by_id = sorted(batch, key=lambda entry: entry[0])
        ordered = sorted(by_id, key=score, reverse=rank != 'earliest_approval')
        if tuple(row[0] for row in ordered[:limit]) != expected.get(day, ()):
            raise ValueError('Reconstructed daily selection differs from the frozen order')
        checked += limit
        if limit and score(ordered[limit - 1]) == score(ordered[limit]):
            tie = score(ordered[limit])
            inside = sum(score(row) == tie for row in ordered[:limit])
            outside = sum(score(row) == tie for row in ordered[limit:])
            tied_days += 1
            selected_tied += inside
            outside_tied += outside
            replaceable += min(inside, outside)
    return {
        'slots_checked': checked, 'days_with_boundary_ties': tied_days,
        'selected_at_boundary_ties': selected_tied, 'unselected_at_boundary_ties': outside_tied,
        'maximum_replacements_by_tie_break': replaceable,
    }


def calendar_coverage(months, batches, excluded):
    """Report only what was present in the export. Missing records do not establish zero activity."""
    absent, following = [], []
    days = 0
    for month in months:
        year, number = map(int, month.split('-'))
        gap = set()
        for day_number in range(1, monthrange(year, number)[1] + 1):
            day = date(year, number, day_number)
            days += 1
            if day not in batches and day not in excluded:
                absent.append(day.isoformat())
                gap.add(day)
            elif gap:
                batch = batches.get(day, ())
                following.append({
                    'approval_day': day.isoformat(), 'preceding_days_without_rows': len(gap),
                    'eligible': len(batch), 'slots': len(batch) // 10,
                    'purchased_on_preceding_days_without_rows': sum(t.date() in gap for _, t, _ in batch),
                })
                gap.clear()
    return {
        'calendar_days': days, 'days_without_exported_approvals': absent,
        'days_with_only_excluded_rows': sorted(d.isoformat() for d in excluded
                                               if d not in batches and d.isoformat()[:7] in months),
        'first_observation_after_gap_within_month': following, 'day_completeness': 'unverified',
    }


def compare_inputs(rows, approvals):
    batches, excluded = approval_batches(rows)
    projection = approvals[['order_id', 'order_purchase_timestamp', 'prediction_time']]
    actual = {key: (purchase, approval) for key, purchase, approval in projection.itertuples(index=False, name=None)}
    original = {key: (purchase, approval) for batch in batches.values() for key, purchase, approval in batch}
    if len(actual) != len(projection) or actual != original:
        raise ValueError('Reconstructed approval roster or clocks differ from snapshot')
    frozen = {rank: freeze_lists(approvals, rank) for rank in RANK_LABELS}
    expected_days = {day for day, batch in batches.items() if len(batch) >= 10}
    if any(set(lists) != expected_days for lists in frozen.values()):
        raise ValueError('Frozen selection has unexpected approval days')

    def summarize(months):
        group = {d: v for d, v in batches.items() if d.isoformat()[:7] in months}
        omitted = sum(n for d, n in excluded.items() if d.isoformat()[:7] in months)
        return {
            'calendar': calendar_coverage(months, group, excluded),
            'approval_days': len(group), 'eligible': sum(map(len, group.values())),
            'excluded_purchase_clock': omitted, 'days_without_slots': sum(len(v) < 10 for v in group.values()),
            'daily_slots': sum(len(v) // 10 for v in group.values()),
            'rankings': {rank: rank_check(group, rank, expected) for rank, expected in frozen.items()},
        }

    return {'months': {m: summarize([m]) for m in MONTHS}, 'totals': summarize(MONTHS)}


def review_after_gaps(approvals, outcomes, calendar):
    """Inspect the first exported day after each within-month gap without shifting approval dates."""
    observations = calendar['first_observation_after_gap_within_month']
    lists = {name: freeze_lists(approvals, name) for name in RANK_LABELS}
    plan = review_plan(lists['earliest_approval'], 540, (40,) * 5, 'oldest_first')
    clocks = late_clocks(outcomes.set_index('order_id'))
    handoffs = clocks['carrier'].dropna().to_dict()
    labelled = set(outcomes['order_id'])
    rows = []
    for observation in observations:
        day = date.fromisoformat(observation['approval_day'])
        earliest = day - timedelta(days=observation['preceding_days_without_rows'])
        batch = approvals[approvals['prediction_time'].dt.date == day]
        purchased = batch['order_purchase_timestamp'].dt.date
        from_gap = set(batch.loc[(purchased >= earliest) & (purchased < day), 'order_id'])
        if len(batch) != observation['eligible'] or len(from_gap) != observation['purchased_on_preceding_days_without_rows']:
            raise ValueError('Gap and approval snapshots differ')
        review, seats = plan.get(day, (review_time(day, 540), 0))

        def counts(keys):
            orders = set(keys)
            hits = orders.intersection(clocks.index)
            timely = {key for key in hits if key in handoffs and handoffs[key] > review}
            return {
                'orders': len(orders), 'purchased_during_gap': len(orders & from_gap),
                'outcomes_unknown': len(orders - labelled), 'known_late': len(hits),
                'before_handoff': len(timely), 'before_handoff_purchased_during_gap': len(timely & from_gap),
            }

        rankings = {}
        for name, batches in lists.items():
            selected = batches.get(day, ())
            rankings[name] = {
                'selected': counts(selected), 'reviewed': counts(selected[:seats]),
                'not_reviewed': counts(selected[seats:]),
            }
        rows.append({
            'approval_day': day.isoformat(), 'review_time': review.isoformat(), 'assigned_seats': seats,
            'all_approvals': counts(batch['order_id']), 'purchased_during_gap': counts(from_gap),
            'pooled_candidates': counts(set().union(*(b.get(day, ()) for b in lists.values()))),
            'rankings': rankings,
        })
    return {
        'method': 'First observed approval day after each gap within a development month. '
                  'Review next weekday at 09:00, 40 seats, oldest approval day first, no backfill. '
                  'Counts before handoff require a confirmed late outcome and a strictly later valid clock.',
        'days': rows,
    }


def verify(root=ROOT, *, after_gaps=False, trace_gaps=False, audit_clocks=False):
    with verified_snapshot(root) as (receipt, _, approvals, outcomes):
        rows = read_decision_rows(root / RAW_DIR / CSV_FILES['orders'])
        if trace_gaps:
            rows = list(rows)
        result = compare_inputs(rows, approvals)
        if trace_gaps:
            result['purchases_during_gaps'] = trace_purchases(rows, result['totals']['calendar'])
        if after_gaps:
            result['review_after_gaps'] = review_after_gaps(approvals, outcomes, result['totals']['calendar'])
        if audit_clocks:
            raw = pd.read_csv(root / RAW_DIR / CSV_FILES['orders'], usecols=['order_id', CARRIER, DELIVERY],
                              dtype=str, keep_default_na=False)
            raw = raw.loc[raw['order_id'].isin(approvals['order_id'])]
            result['handoff_clocks'] = audit_handoff_clocks(approvals, outcomes, raw, result['totals']['calendar'])
    return {
        'status': 'verified', 'scope': 'olist_development', 'source_audit_sha256': receipt['sha256'],
        'selection_columns': list(COLUMNS), 'availability_at_decision': 'unverified',
        'interpretation': 'Only the exported clocks and deterministic lists were checked. '
                          'No evidence of original arrival time, day closure or operational eligibility.',
        **result,
    }


def inspect_source(root, source):
    """Return a public status for one pinned path, without disclosing local error details."""
    path = root / source['path']
    try:
        if not path.resolve().is_relative_to(root.resolve()):
            return 'invalid_path'
        if not path.exists():
            return 'missing'
        actual = descriptor(path, root)
    except (OSError, RuntimeError, ValueError):
        return 'unreadable'
    if actual['path'] != source['path']:
        return 'invalid_path'
    if actual['bytes'] != source['bytes']:
        return 'size_mismatch'
    return 'verified' if actual['sha256'] == source['sha256'] else 'digest_mismatch'


def check_sources(root=ROOT):
    receipt, sources = snapshot_sources(root)
    files = [{'path': source['path'], 'expected_bytes': source['bytes'], 'status': inspect_source(root, source)}
             for source in sources]
    verify_sources([receipt], root)
    statuses = Counter(row['status'] for row in files)
    invalid = len(files) - statuses['verified'] - statuses['missing']
    return {
        'status': 'invalid_files' if invalid else 'missing_files' if statuses['missing'] else 'source_files_verified',
        'source_audit_sha256': receipt['sha256'], 'verified': statuses['verified'],
        'missing': statuses['missing'], 'invalid': invalid, 'files': files,
        'day_completeness': 'unverified',
    }


def source_table(result):
    labels = {'verified': '相符', 'missing': '缺檔', 'size_mismatch': '大小不符', 'digest_mismatch': '指紋不符',
              'unreadable': '無法讀取', 'invalid_path': '位置不符'}
    lines = [
        '# Olist 覆核試算所需的來源檔案', '',
        f"相符 {result['verified']} 份，缺檔 {result['missing']} 份，其他異常 {result['invalid']} 份。", '',
        '| 專案內路徑 | 預期位元組 | 核對結果 |', '|---|---:|---|',
    ]
    for row in result['files']:
        lines.append(f"| `{row['path']}` | {row['expected_bytes']:,} | {labels[row['status']]} |")
    lines.extend(['', '這一步只比對已公布的檔案大小和指紋，無法確認每日實際訂單是否齊全。'])
    if result['status'] == 'source_files_verified':
        lines.append('可繼續執行 `python -m scripts.audit_daily_close_timing --check-all` 核對歷史報告。')
    else:
        lines.append('請核對原始檔案。尚未備妥時，可用 `python -m scripts.rehearse_daily_handoff` 演練合成資料。')
    return '\n'.join(lines)


def gap_table(result):
    """Keep calendar coverage, clock evidence and fixed-budget review on the same verified snapshot."""
    clocks = result['handoff_clocks']
    lines = [
        '# Olist 核准缺日與下一個工作日覆核試算', '',
        '只看三個開發月。名額按每天合格核准單的一成取整。空白日期代表匯出檔沒有核准紀錄，不能認定零單或休業。', '',
        '| 核准月 | 曆日 | 有合格單的天數 | 無核准紀錄 | 僅有排除單 | 合格單 | 名額 | 交運早於核准 | 已知晚到 | 其中交運早於核准 | 結果未知 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]

    def add(label, *numbers):
        lines.append('| ' + ' | '.join([label, *(f'{n:,}' for n in numbers)]) + ' |')

    for month, group in [*result['months'].items(), ('合計', result['totals'])]:
        calendar = group['calendar']
        missing = len(calendar['days_without_exported_approvals'])
        excluded = len(calendar['days_with_only_excluded_rows'])
        evidence = clocks['totals'] if month == '合計' else clocks['months'][month]
        all_orders, late = evidence['all_approvals'], evidence['known_late']
        if (group['approval_days'] + missing + excluded != calendar['calendar_days']
                or group['eligible'] != all_orders['orders']):
            raise ValueError('Calendar and handoff coverage differ')
        add(month, calendar['calendar_days'], group['approval_days'], missing, excluded, group['eligible'],
            group['daily_slots'], all_orders['carrier_before_approval'], late['orders'],
            late['carrier_before_approval'], evidence['unknown_outcome']['orders'])

    gaps = result['purchases_during_gaps']['gaps']
    if gaps:
        lines.extend(['', '## 沒有核准紀錄的日期仍有多少訂單？', '',
                      '| 下單日 | 下單 | 同月核准日與張數 | 月內未見核准 |', '|---|---:|---|---:|'])
        for gap in gaps:
            for row in gap['days']:
                approvals = '、'.join(f"{day}（{n:,}）" for day, n in row['approval_days'].items()) or '—'
                lines.append(f"| {row['purchase_day']} | {row['purchases']:,} | {approvals} | "
                             f"{row['no_approval_observed_in_month']:,} |")
        if any(gap['first_observation_in_month_after_gap'] is None for gap in gaps):
            lines.extend(['', '缺日延續到月底時，只追到該月底，不把下月的核准回填到本月。'])
    else:
        lines.extend(['', '這批資料沒有完全缺少核准紀錄的日期。'])

    observed = result['review_after_gaps']['days']
    by_day = clocks['first_observation_after_gap']
    if [row['approval_day'] for row in observed] != [
            gap['first_observation_in_month_after_gap'] for gap in gaps
            if gap['first_observation_in_month_after_gap'] is not None]:
        raise ValueError('Approval gap dates differ from review dates')
    for row in observed:
        day = row['approval_day']
        review = datetime.fromisoformat(row['review_time'])
        lines.extend(['', f"## {day} 核准，{review:%Y-%m-%d %H:%M} 覆核", '',
                      '工作日按週一至週五試算，每天上午 9 點共 40 席，先處理較早核准日。'
                      f"本批分到 {row['assigned_seats']} 席，不補位。", '',
                      '| 範圍 | 張數 | 交運早於核准 | 結果未知 | 已知晚到 | 晚到且交運早於核准 | 晚到且覆核時還來得及 |',
                      '|---|---:|---:|---:|---:|---:|---:|'])
        for key, title in (('all_approvals', '全部合格單'), ('purchased_during_gap', '其中缺日下單')):
            group = row[key]
            evidence = by_day[day] if key == 'all_approvals' else by_day[day][key]
            late = evidence['known_late']
            if (group['orders'] != evidence['all_approvals']['orders'] or group['known_late'] != late['orders']
                    or group['outcomes_unknown'] != evidence['unknown_outcome']['orders']):
                raise ValueError('Approval gap outcomes differ from handoff evidence')
            add(title, group['orders'], evidence['all_approvals']['carrier_before_approval'], group['outcomes_unknown'],
                group['known_late'], late['carrier_before_approval'], group['before_handoff'])
        total = row['all_approvals']['before_handoff']
        pooled = row['pooled_candidates']['before_handoff']
        lines.extend(['', f'有 {total} 張已知晚到單在覆核時還來得及。三份候選合併去重後涵蓋 {pooled} 張，'
                      f'另有 {total - pooled} 張不在任何一份名單。', '',
                      '| 排序 | 入選 | 已覆核 | 已覆核且來得及 | 入選但未覆核且來得及 | 未入選且來得及 |',
                      '|---|---:|---:|---:|---:|---:|'])
        for key, title in RANK_LABELS.items():
            rank = row['rankings'][key]
            selected, reviewed, pending = rank['selected'], rank['reviewed'], rank['not_reviewed']
            if (reviewed['orders'] != row['assigned_seats'] or not 0 <= selected['before_handoff'] <= pooled <= total
                    or any(selected[k] != reviewed[k] + pending[k] for k in selected)):
                raise ValueError('Approval gap review counts do not reconcile')
            add(title, selected['orders'], reviewed['orders'], reviewed['before_handoff'], pending['before_handoff'],
                total - selected['before_handoff'])
        lines.extend(['', '最後三欄只計已知晚到且交運時間有效、嚴格晚於覆核時間的訂單。'
                      '同一張單可能出現在不同排序，不可跨列相加。'])
    lines.extend(['', '請核對來源方的營運日曆、逐日核准總數、時區、原始入庫時間與事件版本。'
                  '這份試算無法確認當時可見的資料或實際通知成效。'])
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--gap-report', action='store_true',
                      help='Print one Chinese review of approval gaps, handoff clocks and next-weekday capacity')
    mode.add_argument('--audit-clocks', action='store_true',
                      help='Diagnose carrier clock inconsistencies after freezing all daily rankings')
    mode.add_argument('--trace-gaps', action='store_true',
                      help='Follow purchases on days with no exported approvals through the end of that month')
    mode.add_argument('--review-after-gaps', action='store_true',
                      help='Compare selected and reviewed lists on the first exported day after each gap')
    mode.add_argument('--check-sources', nargs='?', const='json', choices=('json', 'markdown'),
                      help='Check every required source against the pinned receipt without running the replay')
    args = parser.parse_args()
    try:
        if args.check_sources:
            result = check_sources()
            print(source_table(result) if args.check_sources == 'markdown' else json.dumps(result, indent=2))
            return 1 if result['invalid'] else 2 if result['missing'] else 0
        if args.gap_report:
            print(gap_table(verify(after_gaps=True, trace_gaps=True, audit_clocks=True)))
            return 0
        result = verify(after_gaps=args.review_after_gaps, trace_gaps=args.trace_gaps, audit_clocks=args.audit_clocks)
    except (OSError, ValueError):
        if args.check_sources:
            parser.exit(1, 'Cannot verify the published Olist source receipt\n')
        parser.error('Cannot verify the source receipts, approval clocks or daily lists')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    raise SystemExit(main())
