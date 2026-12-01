from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from api.main import Catalog, create_app
from api.public_demo import app as public_app
from api.purchase_cross_category import FIRST_MS, PurchaseCategoryModel
from tests.http_fixture import local_server, request


ROUTE = '/api/recommendations/also-bought/22/compare-cross-category'


class LocalCrossCategoryTests(unittest.TestCase):
    def test_invalid_clock_and_count_never_load_storage_private_route_absent_from_public(self):
        catalog = Catalog()
        with (patch.object(catalog, 'for_product') as original, patch.object(catalog, 'purchase_category_model') as extras,
              local_server(create_app(catalog)) as port):
            for query in ('as_of=2015-07-31T23:59:59.999Z', 'as_of=2015-09-01T00:00:00Z',
                          'as_of=2015-08-01T00:00:00', 'as_of=2015-08-01T00:00:00.0001Z', 'top_k=11', 'basis=other'):
                self.assertEqual(request(port, ROUTE + '?' + query)[0], 422)
            original.assert_not_called()
            extras.assert_not_called()
        with local_server(public_app) as port:
            self.assertEqual(request(port, ROUTE)[0], 404)
            self.assertFalse(any('cross-category' in p for p in request(port, '/openapi.json')[1]['paths']))

    def test_strict_asof_latest_unknown_and_target_training_evidence(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'props.db'
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE versions(i,p,t,state,value,orphan)')
                db.executemany("INSERT INTO versions VALUES ('22','categoryid',?,?,?,?)", [
                    (FIRST_MS - 1, 'known', '8', 0), (FIRST_MS, 'known', '9', 0), (FIRST_MS + 1, 'unknown', None, 0)])
                db.commit()
            popular = [str(i) for i in range(1, 12)]
            direct = [{'rank': i, 'item_id': item, 'source': 'cobuy' if i == 1 else 'popular'}
                      for i, item in enumerate(['14', *popular[:9]], 1)]
            model = PurchaseCategoryModel(path.as_uri() + '?mode=ro', popular, {'8': ['15']}, {'16': '7', '17': '8'},
                                          {'8': ['16'], '9': ['17']}, {('8', '16'): 5, ('9', '17'): 2})
            catalog = Catalog()
            with (patch.object(catalog, 'for_product', return_value=direct),
                  patch('api.main.PurchaseCategoryModel.load', return_value=model) as loader,
                  local_server(create_app(catalog)) as port):
                with ThreadPoolExecutor(max_workers=3) as workers:
                    results = list(workers.map(lambda _: request(port, ROUTE + '?top_k=3'), range(3)))
                loader.assert_called_once()
                status, answer = results[0]
                self.assertEqual(status, 200)
                self.assertEqual(answer['seed_query_category'], '8')
                self.assertEqual([s['source'] for s in answer['candidate']], ['cobuy', 'cross_category', 'category'])
                self.assertEqual(answer['candidate'][1], {'rank': 2, 'item_id': '16', 'source': 'cross_category',
                                                          'supporting_training_visitors': 5, 'target_training_category': '7'})
                self.assertNotIn('supporting_training_visitors', answer['candidate'][0])
                self.assertEqual(request(port, ROUTE + '?basis=same&top_k=3')[1], answer)
                current = request(port, ROUTE + '?basis=current&top_k=3')[1]
                self.assertEqual(current['baseline'], direct[:3])
                self.assertEqual(current['candidate'], answer['candidate'])
                self.assertNotEqual(current['baseline'], answer['baseline'])
                after = request(port, ROUTE + '?as_of=2015-08-01T00:00:00.001Z')[1]
                self.assertEqual(after['seed_query_category'], '9')
                self.assertEqual(after['candidate'][1]['target_training_category'], '8')
                unknown = request(port, ROUTE + '?as_of=2015-08-01T00:00:00.002Z')[1]
                self.assertIsNone(unknown['seed_query_category'])
                self.assertEqual(unknown['baseline'], unknown['candidate'])

    def test_missing_private_inputs_and_original_unknown_item(self):
        with (TemporaryDirectory() as folder, local_server(create_app(Catalog(Path(folder)))) as port):
            self.assertEqual(request(port, ROUTE)[0], 503)
        from fastapi import HTTPException
        catalog = Catalog()
        with (patch.object(catalog, 'for_product', side_effect=HTTPException(404, 'Unknown')),
              patch.object(catalog, 'purchase_category_model') as extras, local_server(create_app(catalog)) as port):
            self.assertEqual(request(port, ROUTE)[0], 404)
            extras.assert_not_called()


if __name__ == '__main__':
    unittest.main()
