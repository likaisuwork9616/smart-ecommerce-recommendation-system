"""Check frozen Olist lists against an independent reconstruction using only order clocks and IDs."""

import argparse
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, datetime
import json

import pandas as pd

from scripts.audit_daily_close_timing import CSV_FILES, MONTHS, RAW_DIR, ROOT, verified_snapshot
from scripts.compare_olist_review_queues import RANK_LABELS, freeze_lists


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


def verify(root=ROOT):
    with verified_snapshot(root) as (receipt, _, approvals, _):
        rows = read_decision_rows(root / RAW_DIR / CSV_FILES['orders'])
        result = compare_inputs(rows, approvals)
    return {
        'status': 'verified', 'scope': 'olist_development', 'source_audit_sha256': receipt['sha256'],
        'selection_columns': list(COLUMNS), 'availability_at_decision': 'unverified',
        'interpretation': 'Only the exported clocks and deterministic lists were checked. '
                          'No evidence of original arrival time, day closure or operational eligibility.',
        **result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result = verify()
    except (OSError, ValueError):
        parser.error('Cannot verify the source receipts, approval clocks or daily lists')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
