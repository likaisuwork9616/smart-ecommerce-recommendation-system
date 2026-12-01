from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from fastapi import FastAPI, HTTPException

from api.visitor_history import FIRST_MS, mount_visitor_history, query_clock
from scripts.c1_demo_model import C1DemoModel, EDGES
from tests.test_local_recommendation_api import local_server, request


class VisitorHistoryTests(unittest.TestCase):
    def test_query_clock_accepts_equivalent_offsets_and_rejects_out_of_range_and_submillisecond_times(self):
        self.assertEqual(query_clock('2015-08-01T08:00:00+08:00'), (FIRST_MS, '2015-08-01T00:00:00.000Z'))
        for value in ('2015-08-01', '2015-08-01T00:00:00', '2015-07-31T23:59:59.999Z',
                      '2015-09-01T00:00:00Z', '2015-08-01T00:00:00.0000001Z'):
            with self.subTest(value=value), self.assertRaises(HTTPException) as exc:
                query_clock(value)
            self.assertEqual(exc.exception.status_code, 422)

    def test_http_uses_only_distinct_views_at_or_before_the_clock_and_falls_back_for_unknown(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / EDGES
            path.parent.mkdir(parents=True)
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE history(v,t,items,role)')
                db.execute('CREATE TABLE edges(a,b,n)')
                db.executemany('INSERT INTO edges VALUES (?,?,?)', [('1','4',1), ('1','5',1), ('2','5',2), ('3','6',5)])
                db.executemany('INSERT INTO history VALUES (?,?,?,?)', [
                    ('7', FIRST_MS-1000, '["1"]', 'train'), ('7', FIRST_MS, '["1","2"]', 'validation'),
                    ('7', FIRST_MS+1, '["3"]', 'validation'), ('8', FIRST_MS, '["3"]', 'validation')])
            db.close()
            ids = [str(n) for n in range(1, 13)]
            sessions = dict.fromkeys(ids, 5)
            views = {item: 20-i for i, item in enumerate(ids)}
            catalog = Mock(root=root)
            catalog.browse_model.return_value = C1DemoModel(path, sessions, views)
            app = FastAPI()
            mount_visitor_history(app, catalog)
            with local_server(app) as port:
                route = '/api/recommendations/user/'
                status, body = request(port, route + '7?as_of=2015-08-01T00:00:00Z&top_k=3')
                self.assertEqual((status, body['distinct_viewed_items'], body['history_items_with_pairs']), (200, 2, 2))
                self.assertEqual([(r['rank'], r['item_id'], r['source']) for r in body['recommendations']],
                                 [(1,'5','cooccurrence'), (2,'4','cooccurrence'), (3,'1','popularity')])
                later = request(port, route + '7?as_of=2015-08-01T00:00:00.001Z')[1]
                self.assertEqual((later['distinct_viewed_items'], later['recommendations'][0]['item_id']), (3,'6'))
                missing = request(port, route + '77?as_of=2015-08-01T00:00:00Z')[1]
                self.assertEqual(missing['distinct_viewed_items'], 0)
                self.assertEqual([r['item_id'] for r in missing['recommendations']], ids[:10])
                self.assertTrue(all(r['source'] == 'popularity' for r in missing['recommendations']))
                for suffix in ('7', '7?as_of=2015-09-01T00:00:00Z', '007?as_of=2015-08-01T00:00Z',
                               '7?as_of=2015-08-01T00:00Z&top_k=0'):
                    self.assertEqual(request(port, route + suffix)[0], 422)
