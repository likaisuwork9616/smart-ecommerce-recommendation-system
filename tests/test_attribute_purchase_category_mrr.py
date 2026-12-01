import unittest

from scripts.attribute_purchase_category_mrr import PurchaseAttribution, weight_concentration


class PurchaseRankAttributionTests(unittest.TestCase):
    def test_units_sum_exactly_and_transaction_codes_are_scoped_to_visitors(self):
        audit = PurchaseAttribution()
        for key, before, after in [
            ((1, 100, 2), None, 2), ((1, 100, 3), None, 4), ((2, 101, 2), 1, None),
            ((3, 100, 7), 2, 1), ((3, 100, 8), 1, 2),
        ]:
            audit.observe(key, (), (), (), before, after)
        source = {
            'scorable_queries': 5,
            'rank_changes': {'paired_first_hit_changes': dict(gain=2, loss=1, earlier=1, later=1, same=0, both_miss=0)},
            'arms': {'popular_fill': {'first_hit_counts_rank_1_to_10': [2, 1] + [0]*8},
                     'category_fill': {'first_hit_counts_rank_1_to_10': [1, 2, 0, 1] + [0]*6}},
        }
        report = audit.report(source)
        self.assertEqual((report['net_reciprocal_units'], report['common_mrr_denominator']), (-630, 12600))
        self.assertEqual(report['by_outcome']['gained']['net_reciprocal_units'], 1890)
        self.assertEqual(report['by_outcome']['later']['net_reciprocal_units'], -1260)
        transaction = report['concentration']['visitor_transaction']
        self.assertEqual(transaction['entities'], 3)
        self.assertEqual(transaction['entities_whose_removal_reverses_net_sign'], 1)
        self.assertEqual(transaction['positive_reciprocal_units']['top']['1'], {'weight': 1890, 'share': .6})
        self.assertEqual(transaction['positive_reciprocal_units']['contributors_covering_half'], 1)

    def test_empty_concentration_has_undefined_share(self):
        result = weight_concentration([0, 0])
        self.assertEqual(result['contributors'], 0)
        self.assertIsNone(result['contributors_covering_half'])
        self.assertIsNone(result['top']['3']['share'])


if __name__ == '__main__':
    unittest.main()
