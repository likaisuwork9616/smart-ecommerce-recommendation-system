"""Export the same-category and cross-category alternatives on the 63 established public product cards."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

from api.public_demo import SNAPSHOTS, load_snapshots


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = SNAPSHOTS / 'purchase-cross-cards.json'
REPORT = ROOT / 'reports/mainline/public_cross_purchase_cards_20261201.json'
SNAPSHOT_TIME = '2015-08-01T00:00:00Z'
SOURCES = ('cobuy', 'cross_category', 'category', 'popular')


def public_receipt(snapshot, cards):
    if (set(snapshot) != {'schema_version','as_of_utc','cards'} or snapshot['schema_version'] != 1 or snapshot['as_of_utc'] != SNAPSHOT_TIME
            or set(snapshot['cards']) != set(cards) or len(cards) != 63):
        raise ValueError('All 63 original public seeds must use the frozen August snapshot')
    category_alias = re.compile(r'C[0-9]{2,}')
    product_alias = re.compile(r'(?:[AB]|[0-9]+|P-[0-9]{3,})')
    counts, sources, new_aliases = Counter(), Counter(), set()
    for seed, alternate in snapshot['cards'].items():
        if set(alternate) != {'seed_category', 'same', 'cross'}:
            raise ValueError('Unexpected fields on a public card')
        query = alternate['seed_category']
        if query is not None and not category_alias.fullmatch(query):
            raise ValueError('Expected a public category alias')
        current = [tuple(s) for s in cards[seed]['rankings']['purchase']]
        before = current
        for name, insert in (('same','category'), ('cross','cross_category')):
            rows = alternate[name]
            slots = [(s[0],s[1]) for s in rows]
            members = [i for i,_ in slots]
            direct = [s for s in before if s[1] == 'cobuy']
            additions = [s for s in slots if s[1] == insert]
            used = {i for i,_ in direct + additions}
            if (len(slots) != 10 or len(set(members)) != 10 or seed in members
                    or slots != (direct + additions + [s for s in before if s[0] not in used])[:10]):
                raise ValueError('Card does not preserve direct seats and the ordered remaining fallback')
            for entry in rows:
                item, source = entry[:2]
                if source not in SOURCES or not product_alias.fullmatch(item):
                    raise ValueError('Invalid cross-purchase product alias or source')
                if item.startswith('P-'):
                    new_aliases.add(item)
                if source == 'cross_category':
                    if (name != 'cross' or len(entry) != 4 or not query or not category_alias.fullmatch(entry[2])
                            or query == entry[2] or type(entry[3]) is not int or entry[3] < 2):
                        raise ValueError('Expected another training category and at least two supporting visitors')
                elif len(entry) != 2:
                    raise ValueError('Unexpected public fields on an ordinary purchase seat')
            if name == 'cross':
                counts['with_cross_seats'] += bool(additions)
                counts['changed_items_or_order_vs_current'] += [r[0] for r in current] != members
                counts['changed_items_or_order_vs_same'] += [r[0] for r in before] != members
                sources.update(s for _,s in slots)
            before = slots
    canonical = json.dumps(snapshot, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return {'cards': len(cards), 'ranks_in_three_lists': 30 * len(cards), 'new_public_item_aliases': len(new_aliases),
            **dict(counts), 'candidate_seats_by_source': dict(sorted(sources.items())),
            'public_snapshot_sha256': sha256(canonical.encode('ascii')).hexdigest(), 'reserved_test_ranked_queries': 0}


def build_with_bindings():
    from api.serving_cache import load_if_prepared
    from scripts.basket_demo_model import BasketDemoModel
    from scripts.evaluate_cart_recommendations import DB, WINDOWS
    from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph
    from scripts.verify_public_purchase_comparison import verified_bindings
    from scripts.verify_purchase_category_to_item import orders, raw_category, raw_rank, train

    cards = load_snapshots(SNAPSHOTS)[1]
    prepared = load_if_prepared(ROOT)
    baskets = prepared.baskets if prepared else BasketDemoModel.load(ROOT)
    bindings = verified_bindings(baskets)
    raw_by_alias = {alias: raw for raw,alias in bindings.items()}
    initial = len(bindings)
    category_aliases = {}
    def label(item):
        if item not in bindings:
            bindings[item] = f'P-{len(bindings) - initial + 1:03d}'
        return bindings[item]
    def category_label(category):
        if category is None:
            return None
        if category not in category_aliases:
            category_aliases[category] = f'C{len(category_aliases) + 1:02d}'
        return category_aliases[category]

    snapshot = {'schema_version': 1, 'as_of_utc': SNAPSHOT_TIME, 'cards': {}}
    start, cutoff = WINDOWS['train']
    uri = (ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        graph = FrozenPurchaseGraph.load(db, '2015-08')
        support = {}
        direct, popular, local, directions, fit = train(orders(db,'train',start,cutoff),
                    lambda i: raw_category(db,i,cutoff), qualified_support=support)
        if fit != graph.receipt['cross_directions_sha256']:
            raise ValueError('Raw purchase directions do not match the frozen graph')
        for seed in sorted(cards):
            raw = raw_by_alias[seed]
            cat = raw_category(db, raw, cutoff)
            prefix, tail = ('cobuy',direct.get(raw, ())), ('popular',popular)
            local_layer = ('category',local.get(cat, ()))
            current, same, cross = graph.rankings(raw, cat)
            if (raw not in graph.registry or current != raw_rank(raw,[prefix,tail])
                    or same != raw_rank(raw,[prefix,local_layer,tail])
                    or cross != raw_rank(raw,[prefix,('cross_category',directions.get(cat, ())),local_layer,tail])
                    or [[bindings[i],s] for i,s in current] != cards[seed]['rankings']['purchase']):
                raise ValueError('Raw and fitted rankings or the original public card differ')
            public = {'seed_category': category_label(cat), 'same': [], 'cross': []}
            for name, slots in (('same',same), ('cross',cross)):
                for item, source in slots:
                    seat = [label(item), source]
                    if source == 'cross_category':
                        other = raw_category(db, item, cutoff)
                        if other != graph.target_categories[item] or support[cat, item] != graph.support[cat, item]:
                            raise ValueError('Raw training support or frozen target category differs')
                        seat.extend((category_label(other),support[cat,item]))
                    public[name].append(seat)
            snapshot['cards'][seed] = public
    return snapshot, bindings, cards


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    snapshot, _, cards = build_with_bindings()
    receipt = public_receipt(snapshot, cards)
    if args.check:
        if snapshot != json.loads(OUTPUT.read_bytes()) or receipt != json.loads(REPORT.read_bytes()):
            raise SystemExit('Public cross-purchase cards differ')
    else:
        OUTPUT.write_text(json.dumps(snapshot, ensure_ascii=True, separators=(',',':')) + '\n', encoding='utf-8', newline='\n')
        REPORT.write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(receipt)


if __name__ == '__main__':
    main()
