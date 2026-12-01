"""Exercise the packet reader and frozen ranker on every development transaction, including singletons."""
import argparse
from contextlib import closing
from itertools import groupby
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from scripts.evaluate_cart_recommendations import DB, ROOT
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_purchase_baskets import purchase_rows
from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph, PERIODS
from scripts.purchase_cross_acceptance import POLICY_COMMIT, load_policy
from scripts.score_purchase_cross_acceptance import SCHEMA, score_packet_files, write_packet
from scripts.verify_purchase_cross_acceptance_development import OUTPUT as REFERENCE


OUTPUT = ROOT / 'reports/mainline/purchase_cross_packet_roundtrip_20261201.json'


def monthly_records(db, role, start, end):
    transactions, items = [], set()
    for (visitor, tx), events in groupby(purchase_rows(db, role, window=(start, end)), key=lambda row: row[:2]):
        entries = [[when, int(item)] for _, _, item, when in events]
        items.update(item for _, item in entries)
        transactions.append({'visitor': int(visitor), 'transaction': int(tx), 'events': entries})
    histories = []
    for seed in sorted(items):
        category, _, timestamp = category_as_of(db, str(seed), start)
        changes = [[t, int(value) if state == 'known' and not orphan and value is not None else None]
                   for t, state, value, orphan in db.execute(
                       "SELECT t,state,value,orphan FROM versions WHERE i=? AND p='categoryid' AND t>=? AND t<? ORDER BY t",
                       (str(seed), start, end))]
        histories.append({'item': seed, 'initial': [timestamp, int(category) if category is not None else None],
                          'changes': changes})
    return transactions, histories


def verify_month(db, month, reference, policy, directory):
    role, start, end = PERIODS[month]
    transactions, histories = monthly_records(db, role, start, end)
    header = {'schema': SCHEMA, 'role': 'development', 'source_version': 'frozen-development-' + month,
              'policy_commit': POLICY_COMMIT, 'window_utc_ms': [start, end],
              'transactions': len(transactions), 'opportunities': reference['all_opportunities'],
              'scorable_queries': reference['all_scorable_queries']}
    manifest = write_packet(directory / month, header, transactions, histories)
    raw = manifest.read_bytes()
    graph = FrozenPurchaseGraph.load(db, month)
    result = score_packet_files(manifest, raw, policy, (start, end), development_model=graph)
    for key, value in reference.items():
        if key != 'training_catalog' and result[key] != value:
            raise ValueError(f'Packet result differs from the independent {month} comparison: {key}')
    if graph.receipt['training_catalog_sha256'] != reference['training_catalog']['ids_and_membership_sha256']:
        raise ValueError('Packet trained on the wrong serving population')
    file_info = json.loads(raw)
    return {'transactions': len(transactions), 'events': sum(len(r['events']) for r in transactions),
            'distinct_seed_items_with_category_history': len(histories),
            'within_month_category_versions': sum(len(row['changes']) for row in histories),
            'opportunities': result['all_opportunities'], 'scorable_queries': result['all_scorable_queries'],
            'inside_scorable': result['inside_catalog']['paired']['scored_queries'],
            'outside_scorable': result['outside_catalog_offline']['paired']['scored_queries'],
            'ranked_seats_compared': sum(sum(result[group][arm]['slots_by_source'].values())
                                         for group in ('inside_catalog', 'outside_catalog_offline')
                                         for arm in ('baseline', 'candidate')),
            'manifest_sha256': result['manifest_sha256'],
            'private_transaction_file_sha256': file_info['transactions_file']['sha256'],
            'private_category_file_sha256': file_info['categories_file']['sha256'],
            'roster_sha256': result['roster_and_catalog_eligibility_sha256'],
            'rankings_sha256': result['paired_rankings_sources_and_targets_sha256'],
            'all_individual_gates_and_both_visitor_intervals_match': True, 'independent_gates_met': None}


def study():
    reference = json.loads(REFERENCE.read_bytes())['months']
    policy = load_policy()
    private = ROOT / '.runtime'
    private.mkdir(exist_ok=True)
    with (TemporaryDirectory(prefix='purchase-packet-', dir=private) as temporary,
          closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db):
        months = {month: verify_month(db, month, reference[month], policy, Path(temporary)) for month in PERIODS}
    return {'scope': 'Historical development packets scored through the same JSONL reader, category cutoff and ranking functions as the independent entry point.',
            'reference': REFERENCE.relative_to(ROOT).as_posix(), 'months': months,
            'formal_scored_queries': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Purchase packet round-trip differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, row in result['months'].items():
        print(month, row['transactions'], row['opportunities'], row['scorable_queries'], row['ranked_seats_compared'])


if __name__ == '__main__':
    main()
