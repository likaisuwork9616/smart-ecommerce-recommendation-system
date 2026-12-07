"""Count historical late orders still open at simulated day-close review times."""

import argparse
import json
from pathlib import Path

import pandas as pd

from scripts.audit_daily_data_contract import EVENT, PINNED_EVENT, ROOT, descriptor, immutable_write, read_json, verify_sources
from scripts.delay_features import CSV_FILES, add_delay_target, build_order_features, load_olist_tables


RAW_DIR = Path('data/raw/olist')
OUTPUT = Path('reports/mainline/olist_daily_close_timing_20261207.json')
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


def audit(root=ROOT):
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
    by_month = {
        month: summarize(approvals.loc[approvals['prediction_time'].dt.strftime('%Y-%m').eq(month)],
                         outcomes.loc[outcomes['prediction_time'].dt.strftime('%Y-%m').eq(month)])
        for month in MONTHS
    }
    totals = summarize(approvals, outcomes)
    verify_sources([receipt, *sources], root)
    return {
        'analysis': 'olist_development_approval_day_close_timing',
        'development_months': list(MONTHS), 'event_source_audit': receipt,
        'source_files': [{k: row[k] for k in ('path', 'bytes', 'sha256')} for row in sources],
        'method': {
            'approval_clock': 'Original naive Olist timestamp',
            'day_end': 'Midnight after the original approval date',
            'delivery_label': 'Stage 4 completed-delivery calendar date rule',
            'carrier_clock': 'Approval <= observed carrier handoff <= observed delivery',
            'open_at_cutoff': 'Observed event time strictly after the simulated review time',
            'scope': 'Retrospective observed event clocks. Operational close and data availability remain unknown.',
        },
        'months': by_month, 'totals': totals,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--write', action='store_true', help='Save the aggregate report')
    action.add_argument('--check', action='store_true', help='Compare against the published report')
    args = parser.parse_args()
    result = audit()
    if args.write:
        immutable_write(ROOT / OUTPUT, result)
    elif args.check and result != read_json(ROOT / OUTPUT):
        raise ValueError('The historical day-close counts differ from the published report')
    print(json.dumps(result['totals'] if args.write or args.check else result, indent=2))


if __name__ == '__main__':
    main()
