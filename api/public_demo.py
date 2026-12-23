"""Serve the checked-in portfolio snapshots with a separate product ID namespace."""
import json
from pathlib import Path
import re
from typing import Annotated

from fastapi import HTTPException, Path as ApiPath

from api.routes import create_service


SNAPSHOTS = Path(__file__).resolve().parents[1] / 'docs' / 'recommendation-demo'
SCENARIO_SOURCE = {'browse': 'cooccurrence', 'cart': 'coadd', 'purchase': 'cobuy'}
ALIAS = re.compile(r'(?:[0-9]+|A|B)')
DESCRIPTION = '公開作品集。pub- 開頭的是展示用匿名代號，保留前置零。僅有商品卡的代號可查三種推薦。'
AS_OF = '2015-08-01T00:00:00Z'
PublicId = Annotated[str, ApiPath(description='公開商品卡的完整代號，例如 pub-06 或 pub-A')]


def valid_ten(items):
    return (len(items) == 10 and all(isinstance(item, str) and ALIAS.fullmatch(item) for item in items)
            and len(set(items)) == 10)


def validate_fallback_order(alias, scenario, rows, popular):
    """Check the direct prefix and every fallback inferable from the public top ten."""
    direct = [item for item, source in rows if source != 'popular']
    fills = [item for item, source in rows if source == 'popular']
    if [item for item, _ in rows] != direct + fills:
        raise ValueError(f'Direct {scenario} seats follow popularity in product card {alias}')
    excluded = {alias, *direct}
    expected = [row['item'] for row in popular if row['item'] not in excluded][:len(fills)]
    # Removing the seed itself can require an eleventh item not shown on the homepage.
    if fills[:len(expected)] != expected:
        raise ValueError(f'Popular {scenario} seats out of order in product card {alias}')


def load_snapshots(directory):
    def read(name):
        return json.loads((directory / f'{name}.json').read_bytes())

    homepage = read('popularity')
    if homepage['training_window_utc'] != {'start': '2015-05-04T00:00:00Z', 'end_exclusive': AS_OF}:
        raise ValueError('Unexpected popularity training window')
    popularity = homepage['rankings']
    if popularity.keys() != SCENARIO_SOURCE.keys():
        raise ValueError('Incomplete popularity lists')
    for scenario, rows in popularity.items():
        if not valid_ten([row['item'] for row in rows]) or any(type(row['count']) is not int or row['count'] <= 0 for row in rows):
            raise ValueError('Expected ten distinct counted items in every homepage list')
        if any(first['count'] < second['count'] for first, second in zip(rows, rows[1:])):
            raise ValueError(f'Homepage {scenario} counts out of order')

    home_seats = {row['item'] for rows in popularity.values() for row in rows}
    first_view = read('home-first-view')
    home_seats.update(row['item'] for side in ('baseline', 'candidate') for row in first_view[side])
    returning_seats = {item for case in read('returning-home-cases').values()
                       for side in ('baseline', 'candidate') for item in case[side]}
    promotion_seats = {item for case in read('returning-home-promotion-cases').values()
                       for side in ('baseline', 'candidate') for stage in ('before', 'after') for item in case[side][stage]}
    cards = {}
    for name, expected in [('popular-products', home_seats), ('returning-home-products', returning_seats),
                           ('returning-home-promotion-products', promotion_seats)]:
        group = read(name)
        if set(group) != expected - cards.keys():
            raise ValueError(f'Conflicting or missing public card aliases in {name}')
        cards.update(group)
    original = read('cases')
    if (original['paired']['item'], original['popular']['item']) != ('A', 'B') or cards.keys() & {'A', 'B'}:
        raise ValueError('Unexpected original product aliases')
    cards.update(A=original['paired'], B=original['popular'])
    for alias, card in cards.items():
        if not ALIAS.fullmatch(alias) or card['item'] != alias or card['rankings'].keys() != SCENARIO_SOURCE.keys():
            raise ValueError(f'Invalid product card {alias}')
        for scenario, rows in card['rankings'].items():
            items = [item for item, source in rows]
            if (not valid_ten(items) or alias in items
                    or any(source not in (SCENARIO_SOURCE[scenario], 'popular') for item, source in rows)):
                raise ValueError(f'Invalid {scenario} seats in product card {alias}')
            validate_fallback_order(alias, scenario, rows, popularity[scenario])
    for scenario, rows in popularity.items():
        if cards['B']['rankings'][scenario] != [[row['item'], 'popular'] for row in rows]:
            raise ValueError(f'Original fallback case and homepage differ for {scenario}')
    return popularity, cards


class PublicCatalog:
    """Translate only public card aliases. No private model or database is used."""
    def __init__(self, directory=SNAPSHOTS):
        self.popularity, self.cards = load_snapshots(directory)

    def info(self):
        aliases = sorted(self.cards, key=lambda a: (a.isdecimal(), int(a) if a.isdecimal() else a))
        return {'mode': 'public_demo', 'product_count': len(aliases), 'product_ids': ['pub-' + a for a in aliases],
                'description': DESCRIPTION}

    def popular(self, scenario, top_k):
        source = 'popularity' if scenario == 'browse' else 'popular'
        return [{'rank': rank, 'item_id': 'pub-' + row['item'], 'source': source, 'count': row['count']}
                for rank, row in enumerate(self.popularity[scenario][:top_k], 1)]

    def for_product(self, scenario, item, top_k):
        alias = item.removeprefix('pub-')
        if not item.startswith('pub-') or alias not in self.cards:
            raise HTTPException(404, '這個代號沒有公開商品卡。請查詢公開名冊列出的 pub- 代號。')
        rows = self.cards[alias]['rankings'][scenario][:top_k]
        return [{'rank': rank, 'item_id': 'pub-' + target,
                 'source': 'popularity' if scenario == 'browse' and source == 'popular' else source}
                for rank, (target, source) in enumerate(rows, 1)]


app = create_service(PublicCatalog(), title='公開作品集推薦 API', description=DESCRIPTION, as_of=AS_OF, item_id_type=PublicId)


if __name__ == '__main__':
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8001)
    uvicorn.run(app, host='127.0.0.1', port=parser.parse_args().port)
