from types import SimpleNamespace
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.cart_preview import WINDOW, CartPreviewQuery, compare_recent_views, mount_cart_preview
from api.main import AS_OF, ItemId


class CatalogFixture:
    def __init__(self, direct=2):
        self.direct = direct

    def for_product(self, scenario, item, top_k):
        return [{'rank': rank, 'item_id': str(rank), 'source': 'cobuy' if rank <= self.direct else 'popular'}
                for rank in range(1, top_k + 1)]

    def browse_model(self):
        return SimpleNamespace(search=lambda product, limit: [] if product == '999' else [{'item_id': product}])


AT = 2_000_000


def query(*events):
    return {'added_at_ms': AT,
            'views': [{'item_id': item, 'viewed_at_ms': timestamp} for item, timestamp in events]}


class CartPreviewTests(unittest.TestCase):
    def compare(self, *events, direct=2):
        return compare_recent_views(CatalogFixture(direct), '25', CartPreviewQuery.model_validate(query(*events)))

    def test_recent_item_replaces_tenth_and_moves_behind_two_direct_pairs(self):
        result = self.compare(('42', AT - WINDOW), ('25', AT - 1), ('53', AT), ('999', AT - 2))
        self.assertEqual((result['reason'], result['inserted_rank'], result['replaced_item_id']), ('replaced', 3, '10'))
        self.assertEqual(result['candidate'][2], {'rank': 3, 'item_id': '42', 'source': 'recent_view'})
        self.assertEqual(result['candidate'][:2], result['baseline'][:2])
        self.assertEqual(len(result['candidate']), 10)

    def test_ties_existing_items_and_direct_tenth_leave_the_same_items(self):
        for events, direct, reason in [
            ((('42', AT - 1), ('43', AT - 1)), 2, 'simultaneous_last_views'),
            ((('42', AT - 2), ('3', AT - 1)), 2, 'already_ranked'),
            ((('42', AT - 1),), 10, 'protected_tenth'),
            ((('42', AT - WINDOW - 1), ('43', AT)), 2, 'no_qualifying_view'),
        ]:
            with self.subTest(reason=reason):
                result = self.compare(*events, direct=direct)
                self.assertEqual((result['reason'], result['candidate']), (reason, result['baseline']))

    def test_http_response_and_body_validation(self):
        service = FastAPI()
        mount_cart_preview(service, CatalogFixture(), as_of=AS_OF, item_id_type=ItemId)
        with TestClient(service) as client:
            url = '/api/recommendations/also-bought/25/compare-recent-views'
            valid = client.post(url, json=query(('42', AT - 1)))
            self.assertEqual((valid.status_code, valid.json()['candidate'][2]['source']), (200, 'recent_view'))
            self.assertEqual(client.post(url, json=query(('not-an-id', AT - 1))).status_code, 422)
            self.assertEqual(client.post(url, json=query(*(('42', AT - 1),) * 101)).status_code, 422)
