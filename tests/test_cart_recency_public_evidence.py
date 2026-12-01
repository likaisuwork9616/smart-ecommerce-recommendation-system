import json
import unittest

from scripts import verify_cart_recency_public_evidence as evidence


class PublicCartRecencyEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.records=[json.loads((evidence.REPORTS/f).read_bytes())['months']['2015-08'] for f in
                      ('first_cart_recent_view_20261201.json','first_cart_recent_view_reach_20261201.json',
                       'first_cart_recent_position_20261201.json')]

    def test_report_reconciles(self):
        self.assertEqual(evidence.verify()['2015-08']['tenth_seat_net_hits'],23)

    def test_earlier_view_ceiling(self):
        self.records[1]['misses_with_mutable_tenth_and_any_recent_target']+=1
        with self.assertRaisesRegex(ValueError,'target counts'):
            evidence.check_month(*self.records)

    def test_promotion_cannot_create_a_top_ten_hit(self):
        self.records[2]['hit_at_10_both_arms']+=1
        with self.assertRaisesRegex(ValueError,'Promoted'):
            evidence.check_month(*self.records)
