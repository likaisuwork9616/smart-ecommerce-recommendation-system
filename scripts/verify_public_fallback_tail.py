"""Check the public eleventh-place fallbacks against the rebuilt training index."""
import argparse
import json
import sqlite3

from api import rebuilt_index
from api.public_demo import SNAPSHOTS, load_snapshots, validate_fallback_order
from scripts.export_home_popularity import public_snapshot


def recount(db):
    # A repeated purchase of the same item within one visitor/transaction counts once.
    return {
        'cart': db.execute("""
            SELECT i, COUNT(*) FROM qualified WHERE e = 'addtocart'
            GROUP BY i ORDER BY COUNT(*) DESC, CAST(i AS INTEGER) LIMIT 11
        """).fetchall(),
        'purchase': db.execute("""
            SELECT i, COUNT(*) FROM (
                SELECT DISTINCT v, x, i FROM qualified WHERE e = 'transaction'
            ) GROUP BY i ORDER BY COUNT(*) DESC, CAST(i AS INTEGER) LIMIT 11
        """).fetchall(),
    }


def browse_target(browse, cards, item, alias, rank, expected):
    """Follow a published direct browse edge without using any cart or purchase fill."""
    board = cards[alias]['rankings']['browse']
    rows = browse.recommend(item)['recommendations']
    if (len(board) != 10 or len(rows) != 10 or board[rank - 1] != [expected, 'cooccurrence']
            or rows[rank - 1]['rank'] != rank or rows[rank - 1]['source'] != 'cooccurrence'):
        raise ValueError(f'Unexpected public browse evidence at {alias}, rank {rank}')
    return rows[rank - 1]['item_id']


def check_tail(mode, counts, top, rows, cards, target, label):
    if len(counts) != 11 or counts[:10] != [tuple(row) for row in top]:
        raise ValueError(f'Recount differs from the frozen {mode} top ten')
    if counts[-1][0] != target or label in {row['item'] for row in rows}:
        raise ValueError(f'Independent product evidence differs for {mode} rank 11')
    extended = rows + [{'item': label, 'count': counts[-1][1]}]
    seeds = []
    for alias, card in cards.items():
        board = card['rankings'][mode]
        validate_fallback_order(alias, mode, board, extended)
        if [label, 'popular'] in board:
            seeds.append(alias)
    return {'rank': 11, 'public_item': label, 'count': counts[-1][1], 'filled_cards': sorted(seeds)}


def verify():
    index = rebuilt_index.load()
    popularity, cards = load_snapshots(SNAPSHOTS)
    if public_snapshot(index.popularity) != rebuilt_index.read_json(SNAPSHOTS / 'popularity.json'):
        raise ValueError('Frozen homepage counts or aliases differ')
    details = rebuilt_index.read_json(SNAPSHOTS / 'product-rank-details.json')['cards']
    if cards.keys() & details.keys():
        raise ValueError('Overlapping public card aliases')
    cards.update(details)
    # The frozen homepage binding authenticates these two starting points.
    lookup = {}
    for mode, rows in popularity.items():
        for public, (item, _) in zip(rows, index.popularity[mode], strict=True):
            if lookup.setdefault(public['item'], item) != item:
                raise ValueError('Homepage product aliases disagree across modes')
    item_03 = browse_target(index.browse, cards, lookup['11'], '11', 10, '03')
    item_59 = browse_target(index.browse, cards, item_03, '03', 7, '59')
    with rebuilt_index.connect_readonly(index.database) as db:
        counts = recount(db)
    result = {}
    for mode, target, label, expected in (
        ('cart', lookup['22'], '22', ['18', '31']),
        ('purchase', item_59, '59', ['12', '17', '18', '22', '32']),
    ):
        result[mode] = check_tail(mode, counts[mode], index.popularity[mode], popularity[mode], cards, target, label)
        if result[mode]['filled_cards'] != expected:
            raise ValueError(f'Public card coverage changed for {mode} rank 11')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result = verify()
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, IndexError) as exc:
        parser.exit(1, f'Public fallback check failed ({type(exc).__name__}). '
                       'Check the rebuilt training index and public product snapshots.\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
