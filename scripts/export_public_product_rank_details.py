"""Publish one level of anonymous product details for every seat on the 63 primary cards."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import re

from fastapi import HTTPException

from api.public_demo import SCENARIO_SOURCE, SNAPSHOTS, load_snapshots
from scripts import export_public_cross_purchase_cards as purchase
from scripts.verify_public_purchase_comparison import public_rankings


OUTPUT = SNAPSHOTS / 'product-rank-details.json'
REPORT = purchase.ROOT / 'reports/mainline/public_product_rank_details_20261201.json'
ITEM = re.compile(r'(?:[AB]|[0-9]+|[PD]-[0-9]{3,})')


def origins(cards, alternatives):
    coadd = public_rankings(cards)
    for alias, card in sorted(cards.items()):
        for scenario, rows in card['rankings'].items():
            yield alias, scenario, rows
        yield alias, 'purchase_coadd', coadd[alias][1]
        for name in ('same', 'cross'):
            yield alias, 'purchase_' + name, alternatives['cards'][alias][name]


def public_receipt(details, cards, alternatives):
    if (set(details) != {'schema_version', 'as_of_utc', 'cards'} or details['schema_version'] != 1
            or details['as_of_utc'] != purchase.SNAPSHOT_TIME):
        raise ValueError('Unexpected public detail version, training cutoff or fields')
    sources, destinations = Counter(), set()
    for _, arm, rows in origins(cards, alternatives):
        sources[arm] += len(rows)
        destinations.update(row[0] for row in rows)
    extra = details['cards']
    if set(extra) != destinations - cards.keys():
        raise ValueError('Every displayed product must have exactly one corresponding detail card')
    available, seats, secondary = Counter(), Counter(), set()
    for alias, card in extra.items():
        if (not ITEM.fullmatch(alias) or alias.startswith('D-') or set(card) != {'item','rankings'}
                or alias != card['item'] or set(card['rankings']) != set(SCENARIO_SOURCE)):
            raise ValueError('Invalid product detail alias, fields or modes')
        for mode, rows in card['rankings'].items():
            if not rows and mode == 'browse':
                continue
            if len(rows) != 10 or len({row[0] for row in rows}) != 10:
                raise ValueError('Expected ten distinct ranked products for an available mode')
            available[mode] += 1
            for row in rows:
                if (len(row) != 2 or not ITEM.fullmatch(row[0]) or row[0] == alias
                        or row[1] not in (SCENARIO_SOURCE[mode], 'popular')):
                    raise ValueError('Invalid detail seat, source or unexpected public field')
                seats[mode] += 1
                if row[0].startswith('D-'):
                    secondary.add(row[0])
    encoded = json.dumps(details, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    return {'primary_cards': len(cards), 'listing_slots_by_strategy': dict(sorted(sources.items())),
            'distinct_linked_products': len(destinations), 'existing_primary_destinations': len(destinations & cards.keys()),
            'additional_detail_cards': len(extra), 'available_detail_lists': dict(sorted(available.items())),
            'new_detail_seats': dict(sorted(seats.items())), 'new_secondary_aliases': len(secondary),
            'details_sha256': sha256(encoded.encode('ascii')).hexdigest(), 'reserved_test_ranked_queries': 0}


def build():
    from api.main import Catalog

    alternatives, bindings, cards = purchase.build_with_bindings()
    if alternatives != json.loads(purchase.OUTPUT.read_bytes()):
        raise ValueError('Rebuilt purchase comparisons differ from the published aliases or rankings')
    by_alias = {alias: raw for raw, alias in bindings.items()}
    destinations = {row[0] for _, _, rows in origins(cards, alternatives) for row in rows}
    catalog = Catalog()
    extra = {}
    initial = len(bindings)
    for alias in sorted(destinations - cards.keys()):
        raw = by_alias[alias]
        ranks = {}
        for mode in SCENARIO_SOURCE:
            try:
                rows = catalog.for_product(mode, raw, 10)
            except HTTPException as exc:
                if mode != 'browse' or exc.status_code != 404:
                    raise
                rows = []
            seats = []
            for expected_rank, row in enumerate(rows, 1):
                if row['rank'] != expected_rank:
                    raise ValueError('Serving ranks are not contiguous')
                other, source = row['item_id'], row['source']
                if other not in bindings:
                    bindings[other] = f'D-{len(bindings)-initial+1:03d}'
                seats.append([bindings[other], 'popular' if source == 'popularity' else source])
            ranks[mode] = seats
        extra[alias] = {'item': alias, 'rankings': ranks}
    if len(set(bindings.values())) != len(bindings):
        raise ValueError('Multiple products map to one alias')
    return {'schema_version': 1, 'as_of_utc': purchase.SNAPSHOT_TIME, 'cards': extra}, cards, alternatives


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--public-only', action='store_true')
    args = parser.parse_args()
    if args.public_only:
        details = json.loads(OUTPUT.read_bytes())
        cards = load_snapshots(SNAPSHOTS)[1]
        alternatives = json.loads(purchase.OUTPUT.read_bytes())
    else:
        details, cards, alternatives = build()
    receipt = public_receipt(details, cards, alternatives)
    if args.check or args.public_only:
        if details != json.loads(OUTPUT.read_bytes()) or receipt != json.loads(REPORT.read_bytes()):
            raise SystemExit('Public product details or their verified receipt differ')
    else:
        OUTPUT.write_text(json.dumps(details, separators=(',', ':')) + '\n', encoding='utf8', newline='\n')
        REPORT.write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf8', newline='\n')
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
