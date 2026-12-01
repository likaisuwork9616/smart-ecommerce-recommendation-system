from copy import deepcopy
import json
import unittest

from scripts import export_public_cross_purchase_cards as cards


class PublicCrossCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = json.loads(cards.OUTPUT.read_bytes())
        cls.original = cards.load_snapshots(cards.SNAPSHOTS)[1]

    def test_receipt_matches_all_three_ranks(self):
        self.assertEqual(cards.public_receipt(self.snapshot, self.original), json.loads(cards.REPORT.read_bytes()))

    def test_rejects_private_fields_invalid_support_and_displaced_direct_seat(self):
        for change in ('extra', 'support', 'category', 'direct'):
            snapshot = deepcopy(self.snapshot)
            card = snapshot['cards']['21']
            first_cross = next(slot for slot in card['cross'] if slot[1] == 'cross_category')
            if change == 'extra':
                card['raw_item_id'] = 'unexpected'
            elif change == 'support':
                first_cross[3] = True
            elif change == 'category':
                first_cross[2] = card['seed_category']
            else:
                card['cross'][0], card['cross'][1] = card['cross'][1], card['cross'][0]
            with self.subTest(change=change), self.assertRaises(ValueError):
                cards.public_receipt(snapshot, self.original)
