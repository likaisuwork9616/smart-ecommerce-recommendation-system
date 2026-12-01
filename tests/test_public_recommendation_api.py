import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from api.public_demo import SNAPSHOTS, PublicCatalog
from tests.test_local_recommendation_api import local_server, request


def public_json(name):
    return json.loads((SNAPSHOTS / (name + '.json')).read_bytes())


class PublicRecommendationsTests(unittest.TestCase):
    def test_lookup_every_card_and_popularity_count_over_http(self):
        from api.public_demo import app

        cards = {card['item']: card for card in public_json('cases').values()}
        for name in ('popular-products', 'returning-home-products', 'returning-home-promotion-products'):
            group = public_json(name)
            self.assertFalse(cards.keys() & group.keys())
            cards.update(group)
        routes = {'browse': 'also-viewed', 'cart': 'also-added', 'purchase': 'also-bought'}
        with local_server(app) as port:
            status, info = request(port, '/api/catalog-info')
            self.assertEqual((status, info['mode'], info['product_count']), (200, 'public_demo', 63))
            self.assertEqual(set(info['product_ids']), {'pub-' + alias for alias in cards})
            self.assertIn('匿名代號', info['description'])
            for scenario, route in routes.items():
                status, data = request(port, '/api/popular-products?scenario=' + scenario)
                self.assertEqual(status, 200)
                self.assertEqual([(row['item_id'], row['count']) for row in data['recommendations']],
                                 [('pub-' + row['item'], row['count']) for row in public_json('popularity')['rankings'][scenario]])
                for alias, card in cards.items():
                    item = 'pub-' + alias
                    status, data = request(port, f'/api/recommendations/{route}/{item}')
                    self.assertEqual((status, data['scenario'], data['item_id']), (200, scenario, item))
                    expected = [{'item_id': 'pub-' + target, 'rank': rank,
                                 'source': 'popularity' if scenario == 'browse' and source == 'popular' else source}
                                for rank, (target, source) in enumerate(card['rankings'][scenario], 1)]
                    self.assertEqual(data['recommendations'], expected)
            for alias in ('23', 'pub-6', 'pub-999999'):
                self.assertEqual(request(port, '/api/recommendations/also-added/' + alias)[0], 404)
            self.assertEqual(request(port, '/api/recommendations/also-viewed/pub-06?top_k=11')[0], 422)
            self.assertEqual(len(request(port, '/api/recommendations/also-viewed/pub-06?top_k=2')[1]['recommendations']), 2)

    def test_conflicting_aliases_missing_cards_or_unexpected_sources_fail_validation(self):
        for problem in ('duplicate', 'missing', 'source'):
            with self.subTest(problem=problem), TemporaryDirectory() as temporary:
                dest = Path(temporary) / 'cards'
                shutil.copytree(SNAPSHOTS, dest, ignore=shutil.ignore_patterns('*.js', '*.css'))
                additional = dest / 'returning-home-products.json'
                cards = json.loads(additional.read_bytes())
                if problem == 'duplicate':
                    cards['11'] = public_json('popular-products')['11']
                elif problem == 'missing':
                    del cards['06']
                else:
                    cards['06']['rankings']['cart'][0][1] = 'cobuy'
                additional.write_text(json.dumps(cards), encoding='utf-8')
                with self.assertRaises(ValueError):
                    PublicCatalog(dest)

    def test_public_service_imports_without_the_research_code_or_private_models(self):
        root = SNAPSHOTS.parents[1]
        with TemporaryDirectory() as temporary:
            clone = Path(temporary)
            for folder in ('api', 'docs/recommendation-demo', 'web/api-explorer'):
                shutil.copytree(root / folder, clone / folder, ignore=shutil.ignore_patterns('__pycache__'))
            check = ("import sys; sys.path.insert(0, sys.argv[1]); from api.public_demo import app; "
                     "assert '/api/catalog-info' in app.openapi()['paths']")
            subprocess.run([sys.executable, '-I', '-B', '-c', check, str(clone)], cwd=clone, check=True)


if __name__ == '__main__':
    unittest.main()
