import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from api.public_demo import SNAPSHOTS, PublicCatalog
from scripts.verify_public_portfolio import verify_cards
from tests.http_fixture import local_server, request


def public_json(name):
    return json.loads((SNAPSHOTS / (name + '.json')).read_bytes())


class PublicRecommendationsTests(unittest.TestCase):
    def test_lookup_every_card_and_popularity_count_over_http(self):
        from api.public_demo import app

        with local_server(app) as port:
            self.assertEqual(verify_cards(port, SNAPSHOTS), {'catalog_aliases': 63, 'product_rankings': 189,
                             'product_seats': 1890, 'popularity_seats_with_counts': 30})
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
