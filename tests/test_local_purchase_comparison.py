from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from api.main import Catalog, create_app
from api.public_demo import app as public_app
from scripts.basket_demo_model import BasketDemoModel
from scripts.evaluate_cart_recommendations import CartModel
from tests.http_fixture import local_server, request


ROUTE = '/api/recommendations/also-bought/'


class PurchaseComparisonApiTests(unittest.TestCase):
    def test_direct_purchase_and_cart_layers_route_truncation_and_boundaries(self):
        popularity = [str(i) for i in range(1, 13)]
        cart = CartModel({'100': ['2', '21', '4']}, ['31', *popularity], {'100', '21'}, {})
        baskets = BasketDemoModel(cart, {'100': ['1', '2'], '99': popularity[:10]}, popularity + ['100', '99'])
        with (TemporaryDirectory() as temp, patch('api.main.BasketDemoModel.load', return_value=baskets),
              patch('api.main.C1DemoModel.load') as browsing, local_server(create_app(Catalog(Path(temp)))) as port):
            browsing.return_value.search.side_effect = lambda key, limit: [{'item_id': '777'}] if key == '777' else []
            status, body = request(port, ROUTE + '100/compare-coadd')
            self.assertEqual(status, 200)
            self.assertEqual(body['baseline'], request(port, ROUTE + '100')[1]['recommendations'])
            self.assertEqual([(s['item_id'], s['source']) for s in body['candidate']],
                             [('1', 'cobuy'), ('2', 'cobuy'), ('21', 'coadd'), ('4', 'coadd'),
                              *[(x, 'popular') for x in ('3', '5', '6', '7', '8', '9')]])
            self.assertEqual([s['rank'] for s in body['candidate']], list(range(1, 11)))
            shortened = request(port, ROUTE + '100/compare-coadd?top_k=4')[1]
            self.assertEqual(shortened['baseline'], body['baseline'][:4])
            self.assertEqual(shortened['candidate'], body['candidate'][:4])
            for seed in ['99', '777']:
                status, same = request(port, ROUTE + seed + '/compare-coadd')
                self.assertEqual(status, 200)
                self.assertEqual(same['candidate'], same['baseline'])
            for url, code in [('555/compare-coadd', 404), ('pub-A/compare-coadd', 422),
                              ('100/compare-coadd?top_k=0', 422), ('100/compare-coadd?top_k=11', 422)]:
                self.assertEqual(request(port, ROUTE + url)[0], code)

    def test_unavailable_training_and_public_mode(self):
        with (TemporaryDirectory() as temp, patch('api.main.BasketDemoModel.load', side_effect=FileNotFoundError()),
              local_server(create_app(Catalog(Path(temp)))) as port):
            self.assertEqual(request(port, ROUTE + '1/compare-coadd')[0], 503)
        with local_server(public_app) as port:
            self.assertEqual(request(port, ROUTE + 'pub-06/compare-coadd')[0], 404)
            self.assertFalse(any('compare-coadd' in path for path in request(port, '/openapi.json')[1]['paths']))


if __name__ == '__main__':
    unittest.main()
