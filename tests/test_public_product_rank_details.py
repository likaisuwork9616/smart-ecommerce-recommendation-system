from copy import deepcopy
import json
import unittest

from scripts import export_public_product_rank_details as ranks


class ProductRankDetailsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = ranks.load_snapshots(ranks.SNAPSHOTS)[1]
        cls.alternatives = json.loads(ranks.purchase.OUTPUT.read_bytes())
        cls.details = json.loads(ranks.OUTPUT.read_bytes())

    def test_public_artifact_resolves_every_unique_destination(self):
        receipt = ranks.public_receipt(self.details, self.cards, self.alternatives)
        self.assertEqual(receipt, json.loads(ranks.REPORT.read_bytes()))
        self.assertEqual(receipt['distinct_linked_products'],
                         receipt['existing_primary_destinations'] + receipt['additional_detail_cards'])

    def test_reject_missing_card_or_unpublished_source_fields(self):
        for name in ('missing', 'extra_field', 'self', 'short'):
            details = deepcopy(self.details)
            alias, card = next(iter(details['cards'].items()))
            rows = card['rankings']['purchase']
            if name == 'missing':
                del details['cards'][alias]
            elif name == 'extra_field':
                rows[0].append('unpublished')
            elif name == 'self':
                rows[0][0] = alias
            else:
                rows.pop()
            with self.subTest(change=name), self.assertRaises(ValueError):
                ranks.public_receipt(details, self.cards, self.alternatives)
