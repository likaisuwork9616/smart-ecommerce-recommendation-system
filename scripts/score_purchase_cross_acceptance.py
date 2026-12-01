"""Score an authorized independent purchase roster, or a marked synthetic packet, against the frozen pair."""
import argparse
from bisect import bisect_left
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from scripts.evaluate_cart_recommendations import DB, ROOT
from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph
from scripts.purchase_cross_acceptance import POLICY_COMMIT, ServedPurchaseComparison, load_policy
from scripts.score_recommendation_acceptance import natural, packet_rows, require


SCHEMA = 'purchase_cross_transactions_v1'


def write_packet(destination, header, transactions, categories):
    """Publish a complete new directory. Hash the precise JSONL bytes the scorer will consume."""
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError('Choose a new directory for the packet')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        folder = Path(temp) / 'packet'
        folder.mkdir()
        manifest = dict(header)
        for key, rows in (('transactions', transactions), ('categories', categories)):
            file = folder / (key + '.jsonl')
            digest = sha256()
            with file.open('wb') as stream:
                for row in rows:
                    line = (json.dumps(row, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
                    stream.write(line)
                    digest.update(line)
            manifest[key + '_file'] = {'file': file.name, 'sha256': digest.hexdigest()}
        (folder / 'manifest.json').write_text(json.dumps(manifest, indent=2, allow_nan=False) + '\n',
                                              encoding='utf-8', newline='\n')
        folder.rename(destination)
    return destination / 'manifest.json'


def synthetic_packet(destination):
    """Invented IDs, times and transactions. No scoring data or training model is opened."""
    start = 1609459200000
    orders = [
        {'visitor': 900000001, 'transaction': 800000001, 'events': [[start + 2, 13], [start + 5, 17]]},
        {'visitor': 900000002, 'transaction': 800000002, 'events': [[start + 2, 24], [start + 8, 24]]},
        {'visitor': 900000003, 'transaction': 800000003, 'events': [[start + 4, 13], [start + 6, 24]]},
    ]
    histories = [{'item': item, 'initial': [None, None], 'changes': [[start + 2, 5]]}
                 for item in (13, 17, 24)]
    header = {'schema': SCHEMA, 'role': 'synthetic', 'source_version': 'invented-example-v1',
              'policy_commit': POLICY_COMMIT, 'window_utc_ms': [start, start + 1000],
              'transactions': 3, 'opportunities': 5, 'scorable_queries': 4}
    return write_packet(destination, header, orders, histories)


def packet_scope(header, policy, approval_ref):
    require(isinstance(header, dict) and header.get('schema') == SCHEMA, 'Unknown purchase packet schema')
    role = header.get('role')
    require(role in ('independent', 'synthetic'), 'Only independent and synthetic packets enter this scorer')
    require(header.get('policy_commit') == POLICY_COMMIT, 'Wrong frozen purchase comparison')
    window = header.get('window_utc_ms')
    require(isinstance(window, list) and len(window) == 2 and all(map(natural, window)), 'Invalid UTC observation window')
    require(policy['reserved_utc_ms'][1] <= window[0] < window[1], 'Observation window overlaps development or the sealed period')
    require(isinstance(header.get('source_version'), str) and header['source_version'].strip(), 'Missing source version')
    for key in ('transactions', 'opportunities', 'scorable_queries'):
        require(natural(header.get(key)), 'Invalid declared population')
    require(header['transactions'] <= header['opportunities'] and header['scorable_queries'] <= header['opportunities'],
            'Impossible transaction or query counts')
    if role == 'independent':
        require(isinstance(approval_ref, str) and approval_ref.strip() and approval_ref == header.get('approval_ref'),
                'Independent scoring requires the recorded approval reference for this source and window')
    return tuple(window)


def read_category_versions(records, window, locked):
    """One explicit initial state per seed plus its ordered, possibly unknown, later states."""
    catalog = {}
    for record in records:
        require(isinstance(record, dict) and set(record) == {'item', 'initial', 'changes'}, 'Invalid category row')
        item, initial, changes = (record[key] for key in ('item', 'initial', 'changes'))
        require(natural(item) and item not in catalog, 'Invalid or duplicate category item')
        require(isinstance(initial, list) and len(initial) == 2 and isinstance(changes, list), 'Invalid category history')
        before, value = initial
        require((before is None and value is None) or
                (natural(before) and before < window[0] and not locked[0] <= before < locked[1]
                 and (value is None or natural(value))), 'Initial category is not an allowed pre-window observation')
        clocks, values = [], [None if value is None else str(value)]
        for change in changes:
            require(isinstance(change, list) and len(change) == 2, 'Invalid category change')
            clock, value = change
            require(natural(clock) and window[0] <= clock < window[1] and (not clocks or clocks[-1] < clock)
                    and (value is None or natural(value)), 'Invalid, duplicate or unordered category change')
            clocks.append(clock)
            values.append(None if value is None else str(value))
        catalog[item] = clocks, values
    return catalog


def score_transactions(records, history, model, policy, *, window, role, expected):
    seen, used = set(), set()
    result = ServedPurchaseComparison(model.registry)
    for row in records:
        require(isinstance(row, dict) and set(row) == {'visitor', 'transaction', 'events'}, 'Invalid transaction fields')
        visitor, transaction, events = (row[key] for key in ('visitor', 'transaction', 'events'))
        require(natural(visitor) and natural(transaction) and isinstance(events, list) and events, 'Invalid transaction')
        key = visitor, transaction
        require(key not in seen and key not in model.training_orders, 'Duplicate transaction or training overlap')
        seen.add(key)
        items, first = set(), window[1]
        for event in events:
            require(isinstance(event, list) and len(event) == 2 and all(map(natural, event)), 'Invalid transaction event')
            when, item = event
            require(window[0] <= when < window[1], 'Transaction event outside the approved observation window')
            first = min(first, when)
            items.add(item)
        targets = {str(i) for i in items}
        for seed in sorted(items):
            require(seed in history, 'Every seed needs its category history or explicit unknown state')
            clocks, values = history[seed]
            query_category = values[bisect_left(clocks, first)]
            current, _, cross = model.rankings(str(seed), query_category)
            truth = targets - {str(seed)}
            result.add([visitor, transaction, seed], first, truth or None, current, cross)
        used.update(items)
    require(used == history.keys(), 'Category packet contains items outside the roster')
    report = result.report(policy, role=role)
    counts = len(seen), report['all_opportunities'], report['all_scorable_queries']
    require(counts == expected, 'Reconstructed transactions, distinct seeds or scorable queries differ from the manifest')
    return {'transactions': len(seen), **report}


def frozen_august_graph(policy):
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        graph = FrozenPurchaseGraph.load(db, '2015-08')
    for field in ('training_utc_ms', 'training_catalog_sha256', 'purchase_counts_and_categories_sha256', 'cross_directions_sha256'):
        require(graph.receipt[field] == policy[field], 'Frozen acceptance training differs from its policy')
    return graph


def score_packet_files(path, raw, policy, window, *, development_model=None):
    path = Path(path).resolve()
    header = json.loads(raw)
    require((header['role'] == 'development') == (development_model is not None), 'Wrong training model for the packet role')
    with packet_rows(path, header['categories_file']) as records:
        history = read_category_versions(records, window, policy['reserved_utc_ms'])
    model = development_model if development_model is not None else frozen_august_graph(policy)
    counts = tuple(header[k] for k in ('transactions', 'opportunities', 'scorable_queries'))
    with packet_rows(path, header['transactions_file']) as records:
        result = score_transactions(records, history, model, policy, window=window, role=header['role'], expected=counts)
    return {**result, 'schema': SCHEMA, 'source_version': header['source_version'], 'window_utc_ms': list(window),
            'manifest_sha256': sha256(raw).hexdigest(), 'training': model.receipt, 'reserved_test_ranked_queries': 0}


def evaluate_packet(path, *, approval_ref=None):
    path = Path(path).resolve()
    raw = path.read_bytes()
    policy = load_policy()
    window = packet_scope(json.loads(raw), policy, approval_ref)
    return score_packet_files(path, raw, policy, window)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument('--manifest', type=Path)
    options.add_argument('--write-synthetic', type=Path, metavar='NEW_DIR', help='Write a complete invented example packet')
    parser.add_argument('--approval-ref', help='Existing approval reference, required for an independent packet')
    args = parser.parse_args()
    try:
        if args.write_synthetic is not None:
            print(synthetic_packet(args.write_synthetic))
            return
        result = evaluate_packet(args.manifest, approval_ref=args.approval_ref)
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
        parser.exit(2, f'Purchase comparison refused: {exc}\n')
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
