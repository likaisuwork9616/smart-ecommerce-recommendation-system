import json
import unittest

from scripts import verify_first_cart_purchase_replays as replay


class TestFirstCartPurchaseReplays(unittest.TestCase):
    def setUp(self):
        self.case = json.loads((replay.FOLDER / 'next-order-replays.json').read_bytes())['cases']['gain']

    def test_published(self):
        self.assertEqual(replay.verify()['ranked_seats'],80)

    def test_answer_cannot_be_later_than_the_window(self):
        self.case['last_line_after_ms'] = 1_800_001
        with self.assertRaisesRegex(ValueError,'transaction window'):
            replay.check_case('gain',self.case)

    def test_cross_seat_requires_two_training_visitors(self):
        self.case['rankings']['cross']['seats'][0]['supporting_visitors'] = 1
        with self.assertRaisesRegex(ValueError,'training support'):
            replay.check_case('gain',self.case)

    def test_hit_rank_must_be_reconstructed_from_the_basket(self):
        self.case['rankings']['cross']['first_hit'] = 2
        with self.assertRaisesRegex(ValueError,'First hit'):
            replay.check_case('gain',self.case)
