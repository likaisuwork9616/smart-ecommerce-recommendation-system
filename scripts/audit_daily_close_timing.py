"""Audit simulated day-close timing and daily capacity on historical Olist approvals."""

import argparse
import json
from pathlib import Path

import pandas as pd

from scripts.audit_daily_data_contract import EVENT, PINNED_EVENT, ROOT, descriptor, immutable_write, read_json, verify_sources
from scripts.delay_features import CSV_FILES, add_delay_target, build_order_features, load_olist_tables


RAW_DIR = Path('data/raw/olist')
OUTPUT = Path('reports/mainline/olist_daily_close_timing_20261207.json')
BUDGET_OUTPUT = Path('reports/mainline/olist_daily_budget_capacity_20261207.json')
MONTHS = ('2017-12', '2018-02', '2018-04')
HOURS = (0, 12, 24, 48)
CARRIER = 'order_delivered_carrier_date'
PROMISE = 'order_estimated_delivery_date'


def summarize(approvals, outcomes):
    late = outcomes.loc[outcomes['delayed'].eq(1)]
    midnight = late['prediction_time'].dt.normalize() + pd.Timedelta(days=1)
    promise_deadline = pd.to_datetime(late[PROMISE]).dt.normalize() + pd.Timedelta(days=1)
    delivery = late['label_available_time']
    carrier = pd.to_datetime(late[CARRIER], errors='coerce')
    consistent_carrier = carrier.ge(late['prediction_time']) & carrier.le(delivery)

    cutoffs = []
    for hour in HOURS:
        cutoff = midnight + pd.Timedelta(hours=hour)
        still_open = delivery.gt(cutoff)
        cutoffs.append({
            'hours_after_approval_day_end': hour,
            'late_orders_still_undelivered': int(still_open.sum()),
            'late_orders_before_promise_deadline': int((still_open & promise_deadline.gt(cutoff)).sum()),
            'late_orders_before_observed_carrier_handoff': int((consistent_carrier & carrier.gt(cutoff)).sum()),
        })
    return {
        'snapshot_approvals': len(approvals), 'labelled_deliveries': len(outcomes),
        'late_orders': len(late), 'late_orders_with_consistent_carrier_clock': int(consistent_carrier.sum()),
        'cutoffs': cutoffs,
    }


def summarize_budgets(approvals, outcomes):
    all_orders = approvals['prediction_time'].dt.normalize().value_counts()
    labelled = outcomes['prediction_time'].dt.normalize().value_counts()
    dates = {month: pd.date_range(f'{month}-01', periods=pd.Period(month, freq='M').days_in_month)
             for month in MONTHS}

    def summarize_days(days):
        counts = all_orders.reindex(days, fill_value=0)
        labelled_counts = labelled.reindex(days, fill_value=0)
        orders = int(counts.sum())
        return {
            'calendar_days': len(days), 'days_below_ten_approvals': int(counts.lt(10).sum()),
            'minimum_daily_approvals': int(counts.min()), 'maximum_daily_approvals': int(counts.max()),
            'snapshot_approvals': orders, 'labelled_deliveries': int(labelled_counts.sum()),
            'slots_summed_by_day': int((counts // 10).sum()), 'slots_if_period_pooled': orders // 10,
            'daily_slots_using_only_labelled_deliveries': int((labelled_counts // 10).sum()),
        }

    by_month = {month: summarize_days(days) for month, days in dates.items()}
    all_days = pd.DatetimeIndex(day for days in dates.values() for day in days)
    return by_month, summarize_days(all_days)


def audit(root=ROOT, *, budget=False):
    receipt = descriptor(root / EVENT, root)
    if receipt['sha256'] != PINNED_EVENT:
        raise ValueError('Expected the published Olist event source audit')
    files = {(RAW_DIR / name).as_posix() for name in CSV_FILES.values()}
    sources = [record for record in read_json(root / EVENT)['raw_sources'] if record['path'] in files]
    if {row['path'] for row in sources} != files:
        raise ValueError('Missing the six source table receipts')
    verify_sources([receipt, *sources], root)

    tables = load_olist_tables(root / RAW_DIR)
    orders = tables['orders']
    scoped = pd.to_datetime(orders['order_approved_at'], errors='coerce').dt.strftime('%Y-%m').isin(MONTHS)
    tables['orders'] = orders.loc[scoped]
    approvals = build_order_features(tables)
    approvals = approvals.loc[approvals['prediction_time'].ge(approvals['order_purchase_timestamp'])]
    outcomes = add_delay_target(approvals, tables['orders']).merge(
        tables['orders'][['order_id', CARRIER, PROMISE]], on='order_id', validate='one_to_one')
    if budget:
        by_month, totals = summarize_budgets(approvals, outcomes)
        analysis = 'olist_development_approval_daily_budget_capacity'
        method = {
            'approval_clock': 'Original naive Olist timestamp',
            'snapshot_scope': 'Approvals on or after the purchase clock in the three development months',
            'daily_slots': 'Floor approval count / 10 for each calendar day and then sum the daily counts',
            'pooled_slots': 'Floor approval count / 10 once for the entire selected period',
            'labelled_subset': 'Stage 4 completed-delivery calendar date rule, shown as a comparison',
            'scope': 'Retrospective snapshot counts. Operational eligibility, close and data availability remain unknown.',
        }
    else:
        by_month = {
            month: summarize(approvals.loc[approvals['prediction_time'].dt.strftime('%Y-%m').eq(month)],
                             outcomes.loc[outcomes['prediction_time'].dt.strftime('%Y-%m').eq(month)])
            for month in MONTHS
        }
        totals = summarize(approvals, outcomes)
        analysis = 'olist_development_approval_day_close_timing'
        method = {
            'approval_clock': 'Original naive Olist timestamp',
            'day_end': 'Midnight after the original approval date',
            'delivery_label': 'Stage 4 completed-delivery calendar date rule',
            'carrier_clock': 'Approval <= observed carrier handoff <= observed delivery',
            'open_at_cutoff': 'Observed event time strictly after the simulated review time',
            'scope': 'Retrospective observed event clocks. Operational close and data availability remain unknown.',
        }
    verify_sources([receipt, *sources], root)
    return {
        'analysis': analysis,
        'development_months': list(MONTHS), 'event_source_audit': receipt,
        'source_files': [{k: row[k] for k in ('path', 'bytes', 'sha256')} for row in sources],
        'method': method,
        'months': by_month, 'totals': totals,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--budget', action='store_true', help='Audit daily capacity instead of review timing')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--write', action='store_true', help='Save the aggregate report')
    action.add_argument('--check', action='store_true', help='Compare against the published report')
    args = parser.parse_args()
    result = audit(budget=args.budget)
    output = ROOT / (BUDGET_OUTPUT if args.budget else OUTPUT)
    if args.write:
        immutable_write(output, result)
    elif args.check and result != read_json(output):
        raise ValueError('The historical counts differ from the published report')
    print(json.dumps(result['totals'] if args.write or args.check else result, indent=2))


if __name__ == '__main__':
    main()
