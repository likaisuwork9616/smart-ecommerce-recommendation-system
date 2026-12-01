"""Build next-order replay product details from the same pre-August public-serving models."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'docs/recommendation-demo/next-order-products.json'
REPORT = ROOT / 'reports/mainline/first_cart_purchase_replay_products_20261201.json'
REPLAYS = ROOT / 'docs/view-to-cart/next-order-replays.json'
SOURCES = {'browse':'cooccurrence', 'cart':'coadd', 'purchase':'cobuy'}


def public_receipt(cards, replays):
    if set(cards) != {'schema_version','as_of_utc','cards'} or cards['schema_version'] != 1 or cards['as_of_utc'] != '2015-08-01T00:00:00Z':
        raise ValueError('Unexpected cutoff or public fields')
    wanted = set()
    by_case, origins, available, seats = {}, Counter(), Counter(), Counter()
    for name, case in replays['cases'].items():
        anchors = {case['cart_item'], *case['other_purchased']}
        origins['cart_item'] += 1
        origins['other_purchased'] += len(case['other_purchased'])
        for arm, ranking in case['rankings'].items():
            origins[arm] += len(ranking['seats'])
            anchors.update(s['item'] for s in ranking['seats'])
        if wanted & anchors:
            raise ValueError('Anonymous case namespaces overlap')
        wanted.update(anchors)
        by_case[name] = len(anchors)
        # Both directly comparable serving routes must reproduce the original cart-time lists.
        for mode, arm in (('purchase','current'),('cart','cart')):
            listed = [[s['item'],s['source']] for s in case['rankings'][arm]['seats']]
            if listed != cards['cards'][case['cart_item']]['rankings'][mode]:
                raise ValueError('Seed product ranks differ from the original transaction replay')
    if set(cards['cards']) != wanted:
        raise ValueError('Expected one card per original seed, purchased other item and ranked product')
    for alias, card in cards['cards'].items():
        if set(card) != {'item','rankings'} or alias != card['item'] or set(card['rankings']) != SOURCES.keys():
            raise ValueError('Unexpected product fields, alias or scenarios')
        for mode, rows in card['rankings'].items():
            if not isinstance(rows,list) or len(rows) not in (0,10) or len({row[0] for row in rows}) != len(rows):
                raise ValueError('Invalid list length or duplicate recommendation')
            for target, source in rows:
                if (not re.fullmatch(alias[0] + r'[0-9]{2,}',target) or target == alias or source not in ('popular',SOURCES[mode])):
                    raise ValueError('Invalid product namespace or recommendation source')
            available[mode] += bool(rows)
            seats[mode] += len(rows)
    canonical = json.dumps(cards,sort_keys=True,separators=(',', ':'),allow_nan=False)
    return {'as_of_utc':cards['as_of_utc'], 'cards_per_case':by_case,'cards':len(wanted),
            'entry_points':dict(origins),'available_lists_by_scenario':dict(available),'ranked_seats_by_scenario':dict(seats),
            'public_snapshot_sha256':sha256(canonical.encode()).hexdigest(),'reserved_test_ranked_queries':0}


def build():
    from fastapi import HTTPException
    from api.main import AS_OF, Catalog
    from scripts import export_first_cart_purchase_replays as cases

    replays, receipt, bindings = cases.build_with_bindings()
    if replays != json.loads(REPLAYS.read_bytes()) or receipt != json.loads(cases.REPORT.read_bytes()):
        raise ValueError('Original case selection, real item bindings or published ranks changed')
    catalog = Catalog()
    cards = {}
    for name in ('gain','loss'):
        aliases = bindings[name]
        for raw, alias in tuple(aliases.items()):
            ranks = {}
            for mode in SOURCES:
                try:
                    rows = catalog.for_product(mode,raw,10)
                except HTTPException as exc:
                    if exc.status_code != 404:
                        raise
                    rows = []
                slots = []
                for n, rec in enumerate(rows,1):
                    if rec['rank'] != n:
                        raise ValueError('Noncontiguous product ranks')
                    target = rec['item_id']
                    public = aliases.setdefault(target, f'{alias[0]}{len(aliases)+1:02d}')
                    source = rec['source']
                    slots.append([public, 'popular' if source == 'popularity' else source])
                ranks[mode] = slots
            cards[alias] = {'item':alias,'rankings':ranks}
    return {'schema_version':1,'as_of_utc':AS_OF,'cards':cards}, replays


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    methods = cli.add_mutually_exclusive_group()
    methods.add_argument('--check',action='store_true')
    methods.add_argument('--public-only',action='store_true')
    args = cli.parse_args()
    if args.public_only:
        cards, replays = json.loads(OUTPUT.read_bytes()), json.loads(REPLAYS.read_bytes())
    else:
        cards, replays = build()
    receipt = public_receipt(cards,replays)
    if args.check or args.public_only:
        if cards != json.loads(OUTPUT.read_bytes()) or receipt != json.loads(REPORT.read_bytes()):
            raise SystemExit('Public product details or publication evidence differ')
    else:
        OUTPUT.write_text(json.dumps(cards,separators=(',', ':'))+'\n',encoding='utf8',newline='\n')
        REPORT.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8',newline='\n')
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
