from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from api.main import AS_OF, Catalog, RebuiltCatalog, create_app, create_rebuilt_app
from scripts.c1_demo_model import SUPPORT
from scripts.evaluate_cart_recommendations import ROOT
from scripts.export_home_popularity import CASES, OUTPUT as POPULAR_SNAPSHOT
from scripts.export_popular_product_recommendations import ALIAS_DIGEST, SOURCE_RECEIPT
from tests.http_fixture import local_server, request


class BrowseFixture:
    def __len__(self):
        return 1

    def search(self, item, limit):
        return [{'item_id': '123'}] if '123'.startswith(item) else []

    def recommend(self, item):
        if item != '123':
            raise KeyError(item)
        return {'recommendations': [{'item_id': str(i), 'rank': i, 'source': 'cooccurrence'} for i in range(1, 11)]}


class BasketFixture:
    item_ids = {'456'}

    def recommend(self, scenario, item):
        source = {'cart': 'coadd', 'purchase': 'cobuy'}[scenario]
        return {'recommendations': [{'item_id': str(i), 'rank': i, 'source': source if i == 1 else 'popular'}
                                    for i in range(1, 11)]}


class LocalApiTests(unittest.TestCase):
    def test_no_wait_signal_for_uncontended_requests_or_cache_hits(self):
        index = SimpleNamespace(browse=BrowseFixture())
        with (patch('api.main.load_rebuilt_index', return_value=index),
              patch('api.main.Event', wraps=Event) as signal):
            catalog = RebuiltCatalog()
            for item in ('123', '123', 'unknown'):
                if item == 'unknown':
                    with self.assertRaises(HTTPException):
                        catalog.for_product('browse', item, 1)
                else:
                    self.assertEqual(len(catalog.for_product('browse', item, 1)), 1)
            signal.assert_not_called()

    def test_simultaneous_cold_requests_share_one_ranking_without_blocking_other_products(self):
        entered, release, waiting = Event(), Event(), Event()

        def create_signal():
            waiting.set()
            return Event()

        def recommend(item):
            if item == '123':
                entered.set()
                if not release.wait(10):
                    raise TimeoutError('test did not release browse ranking')
            return BrowseFixture().recommend('123')

        browse = BrowseFixture()
        with (patch('api.main.load_rebuilt_index', return_value=SimpleNamespace(browse=browse)),
              patch.object(browse, 'recommend', side_effect=recommend) as lookup,
              patch('api.main.Event', side_effect=create_signal) as signal,
              ThreadPoolExecutor(max_workers=5) as workers):
            catalog = RebuiltCatalog()
            first = workers.submit(catalog.for_product, 'browse', '123', 1)
            try:
                self.assertTrue(entered.wait(5))
                others = [workers.submit(catalog.for_product, 'browse', '123', k) for k in (2, 3, 10)]
                self.assertTrue(waiting.wait(5))
                unrelated = workers.submit(catalog.for_product, 'browse', '456', 2)
                self.assertEqual(len(unrelated.result(timeout=5)), 2)
                self.assertFalse(first.done())
            finally:
                release.set()
            first.result(timeout=5)[0]['item_id'] = 'changed'
            for job, k in zip(others, (2, 3, 10), strict=True):
                rows = job.result(timeout=5)
                self.assertEqual(len(rows), k)
                self.assertEqual(rows[0]['item_id'], '1')
            self.assertEqual([call.args for call in lookup.call_args_list], [('123',), ('456',)])
            signal.assert_called_once_with()

    def test_rebuilt_browse_reuses_rankings_but_not_mutable_responses_or_another_catalog(self):
        browse = BrowseFixture()
        with (patch('api.main.load_rebuilt_index', return_value=SimpleNamespace(browse=browse)),
              patch.object(browse, 'recommend', wraps=browse.recommend) as recommend):
            first = RebuiltCatalog()
            short = first.for_product('browse', '123', 1)
            short[0]['item_id'] = 'edited'
            full = first.for_product('browse', '123', 10)
            self.assertEqual(len(full), 10)
            self.assertEqual(full[0]['item_id'], '1')
            recommend.assert_called_once_with('123')
            self.assertEqual(RebuiltCatalog().for_product('browse', '123', 10), full)
            self.assertEqual(recommend.call_count, 2)

    def test_waiting_browse_request_retries_after_a_failed_first_read(self):
        entered, release = Event(), Event()
        browse = BrowseFixture()
        original = browse.recommend

        def read(item):
            if not entered.is_set():
                entered.set()
                if not release.wait(10):
                    raise TimeoutError('test did not release failed read')
                raise OSError('transient')
            return original(item)

        with (patch('api.main.load_rebuilt_index', return_value=SimpleNamespace(browse=browse)),
              patch.object(browse, 'recommend', side_effect=read) as lookup,
              ThreadPoolExecutor(max_workers=2) as workers):
            catalog = RebuiltCatalog()
            first = workers.submit(catalog.for_product, 'browse', '123', 1)
            try:
                self.assertTrue(entered.wait(5))
                waiting = workers.submit(catalog.for_product, 'browse', '123', 1)
            finally:
                release.set()
            with self.assertRaises(HTTPException) as caught:
                first.result(timeout=5)
            self.assertEqual(caught.exception.status_code, 503)
            self.assertEqual(waiting.result(timeout=5), catalog.for_product('browse', '123', 1))
            self.assertEqual(lookup.call_count, 2)

    def test_rebuilt_browse_does_not_cache_errors(self):
        browse = BrowseFixture()
        with (patch('api.main.load_rebuilt_index', return_value=SimpleNamespace(browse=browse)),
              patch.object(browse, 'recommend', side_effect=[OSError(), KeyError('123'), browse.recommend('123')])):
            catalog = RebuiltCatalog()
            for code in (503, 404):
                with self.assertRaises(HTTPException) as caught:
                    catalog.for_product('browse', '123', 1)
                self.assertEqual(caught.exception.status_code, code)
            self.assertEqual(catalog.for_product('browse', '123', 1)[0]['item_id'], '1')

    def test_rebuilt_browse_cache_evicts_old_items(self):
        browse = BrowseFixture()
        with (patch('api.main.load_rebuilt_index', return_value=SimpleNamespace(browse=browse)),
              patch.object(browse, 'recommend', return_value=browse.recommend('123')) as recommend):
            catalog = RebuiltCatalog()
            for item in range(513):
                catalog.for_product('browse', str(item), 1)
            catalog.for_product('browse', '512', 1)
            self.assertEqual(recommend.call_count, 513)
            catalog.for_product('browse', '0', 1)
            self.assertEqual(recommend.call_count, 514)

    def test_rebuilt_cache_hit_refreshes_recency_and_failed_misses_do_not_evict(self):
        browse = BrowseFixture()
        ranking = browse.recommend('123')
        with (patch('api.main.load_rebuilt_index', return_value=SimpleNamespace(browse=browse)),
              patch.object(browse, 'recommend', return_value=ranking) as recommend):
            catalog = RebuiltCatalog()
            for item in range(512):
                catalog.for_product('browse', str(item), 1)
            catalog.for_product('browse', '0', 1)
            recommend.side_effect = KeyError('missing')
            with self.assertRaises(HTTPException):
                catalog.for_product('browse', 'missing', 1)
            recommend.side_effect = None
            catalog.for_product('browse', '1', 1)
            catalog.for_product('browse', '512', 1)
            catalog.for_product('browse', '0', 1)
            self.assertEqual(recommend.call_count, 514)
            catalog.for_product('browse', '2', 1)
            self.assertEqual(recommend.call_count, 515)

    def test_rebuilt_mode_serves_the_training_catalog_and_cached_rankings(self):
        index = SimpleNamespace(browse=BrowseFixture(), baskets=BasketFixture(),
                                popularity={mode: [('123', 70)] for mode in ('browse', 'cart', 'purchase')})
        with (TemporaryDirectory() as empty_root,
              patch('api.main.load_rebuilt_index', return_value=index) as load,
              local_server(create_rebuilt_app(RebuiltCatalog(Path(empty_root)))) as port):
            status, info = request(port, '/api/catalog-info')
            self.assertEqual((status, info['product_count'], info['historical_lookup']), (200, 1, False))
            for route in ('also-viewed', 'also-added', 'also-bought'):
                status, data = request(port, f'/api/recommendations/{route}/123?top_k=2')
                self.assertEqual((status, len(data['recommendations'])), (200, 2))
            self.assertEqual(request(port, '/api/popular-products?scenario=purchase')[0], 200)
            self.assertEqual(request(port, '/api/recommendations/also-viewed/999')[0], 404)
            load.assert_called_once()
            self.assertTrue(load.call_args.kwargs['packed_browse'])

    def test_cold_category_requests_share_one_load_without_blocking_popularity(self):
        index = SimpleNamespace(browse=BrowseFixture(), baskets=BasketFixture(),
                                popularity={mode: [('123', 70)] for mode in ('browse', 'cart', 'purchase')})
        entered = Event()
        release = Event()

        def load_category(_root):
            entered.set()
            if not release.wait(20):
                raise RuntimeError('Category loader was never released')
            return SimpleNamespace(rank=lambda *_args, **_kwargs: (None, [], []))

        category = '/api/recommendations/also-bought/123/compare-cross-category'
        popularity = '/api/popular-products'
        with (TemporaryDirectory() as empty_root,
              patch('api.main.load_rebuilt_index', return_value=index),
              patch('api.main.rebuilt_categories.load', side_effect=load_category) as load,
              local_server(create_rebuilt_app(RebuiltCatalog(Path(empty_root)))) as port,
              ThreadPoolExecutor(max_workers=3) as workers):
            original = request(port, popularity)
            first = workers.submit(request, port, category)
            second = workers.submit(request, port, category + '?basis=current')
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(workers.submit(request, port, popularity).result(timeout=5), original)
            finally:
                release.set()
            self.assertEqual([first.result(timeout=5)[0], second.result(timeout=5)[0]], [200, 200])
            load.assert_called_once()

    def test_rankings_validation_openapi_and_catalog_boundaries_over_http(self):
        fake_popular = {s: [('123', 70), ('456', 29)] for s in ('browse', 'cart', 'purchase')}
        with (TemporaryDirectory() as empty_root,
              patch('api.main.C1DemoModel.load', return_value=BrowseFixture()) as browse,
              patch('api.main.BasketDemoModel.load', return_value=BasketFixture()) as baskets,
              patch('api.main.verified_rankings', return_value=fake_popular) as popularity,
              local_server(create_app(Catalog(Path(empty_root)))) as port):
            status, spec = request(port, '/openapi.json')
            self.assertEqual(status, 200)
            self.assertIn('/api/recommendations/user/{visitor_id}', spec['paths'])
            self.assertIn('/api/recommendations/also-bought/{item_id}/compare-coadd', spec['paths'])
            self.assertIn('/api/recommendations/also-bought/{item_id}/compare-cross-category', spec['paths'])
            self.assertEqual(len(spec['paths']), 8)
            self.assertIn('404', spec['paths']['/api/recommendations/also-viewed/{item_id}']['get']['responses'])
            self.assertEqual(request(port, '/docs')[0], 200)
            status, info = request(port, '/api/catalog-info')
            self.assertEqual((status, info['mode'], info['product_count'], info['product_ids']), (200, 'training', None, None))
            self.assertIn('數字', info['description'])
            self.assertEqual((browse.call_count, baskets.call_count, popularity.call_count), (0, 0, 0))
            for route, item, scenario, strategy, first_source in [
                ('also-viewed', '123', 'browse', 'also_viewed', 'cooccurrence'),
                ('also-added', '123', 'cart', 'also_added', 'coadd'),
                ('also-bought', '456', 'purchase', 'also_bought', 'cobuy'),
            ]:
                status, data = request(port, f'/api/recommendations/{route}/{item}?top_k=2')
                self.assertEqual((status, data['as_of'], data['strategy'], data['scenario'], data['item_id']),
                                 (200, AS_OF, strategy, scenario, item))
                self.assertEqual(len(data['recommendations']), 2)
                self.assertEqual(data['recommendations'][0], {'rank': 1, 'item_id': '1', 'source': first_source})
            for scenario, source in [('browse', 'popularity'), ('cart', 'popular'), ('purchase', 'popular')]:
                status, data = request(port, f'/api/popular-products?scenario={scenario}&top_k=1')
                self.assertEqual((status, data['item_id']), (200, None))
                self.assertEqual(data['recommendations'], [{'rank': 1, 'item_id': '123', 'source': source, 'count': 70}])
            for path in ('/api/popular-products?top_k=0', '/api/popular-products?top_k=11',
                         '/api/popular-products?scenario=unknown', '/api/recommendations/also-added/nonnumeric',
                         '/api/recommendations/also-viewed/pub-06'):
                self.assertEqual(request(port, path)[0], 422)
            self.assertEqual(request(port, '/api/recommendations/also-added/12')[0], 404)  # prefix isn't an item
            self.assertEqual(request(port, '/api/recommendations/also-viewed/456')[0], 404)
            self.assertEqual((browse.call_count, baskets.call_count, popularity.call_count), (1, 1, 1))

    def test_missing_models_return_503_and_loading_can_be_retried(self):
        with (patch('api.main.C1DemoModel.load', side_effect=[FileNotFoundError(), BrowseFixture()]),
              local_server(create_app()) as port):
            status, body = request(port, '/api/recommendations/also-viewed/123')
            self.assertEqual(status, 503)
            self.assertIn('detail', body)
            self.assertEqual(request(port, '/api/recommendations/also-viewed/123')[0], 200)


@unittest.skipUnless(SOURCE_RECEIPT.is_file() and (ROOT / SUPPORT).is_file(), 'Requires the local frozen training artifacts')
class FrozenLocalApiTests(unittest.TestCase):
    def test_thirty_popular_slots_and_sixty_product_slots_match_published_snapshots(self):
        aliases = json.loads(SOURCE_RECEIPT.read_bytes())['aliases']
        self.assertEqual(hashlib.sha256(json.dumps(aliases, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest(), ALIAS_DIGEST)
        original = {alias: item for item, alias in aliases.items()}
        popular = json.loads(POPULAR_SNAPSHOT.read_bytes())['rankings']
        cases = json.loads(CASES.read_bytes())
        routes = {'browse': 'also-viewed', 'cart': 'also-added', 'purchase': 'also-bought'}
        with local_server(create_app()) as port:
            for scenario, route in routes.items():
                status, body = request(port, f'/api/popular-products?scenario={scenario}')
                self.assertEqual(status, 200)
                rows = body['recommendations']
                self.assertEqual([(aliases[row['item_id']], row['count']) for row in rows],
                                 [(row['item'], row['count']) for row in popular[scenario]])
                for case in cases.values():
                    status, body = request(port, f'/api/recommendations/{route}/{original[case["item"]]}')
                    self.assertEqual(status, 200)
                    rows = body['recommendations']
                    self.assertEqual([row['rank'] for row in rows], list(range(1, 11)))
                    # The static showcase uses one label for both models' popularity fallback.
                    public_sources = {'popularity': 'popular'}
                    self.assertEqual([[aliases[row['item_id']], public_sources.get(row['source'], row['source'])]
                                      for row in rows], case['rankings'][scenario])


if __name__ == '__main__':
    unittest.main()
