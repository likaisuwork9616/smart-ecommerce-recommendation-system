import unittest

from scripts.evaluate_first_cart_cross_purchase import compare, score_month
from scripts.evaluate_first_cart_next_purchase import Observation
from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph


class FirstCartCrossPurchaseTests(unittest.TestCase):
    def setUp(self):
        self.popular = tuple(str(i) for i in range(10, 21))
        self.graph = FrozenPurchaseGraph({'1'}, set(), {}, list(self.popular), {}, {'8': ['35']}, {}, {}, {})
        self.records = [
            Observation('1', 100, ('1',), 'seed_and_other', 101, ('1',), 102, ('1', '35')),
            Observation('2', 200, ('1',), 'other_only', 201, ('2',), 201, ('19',)),
            Observation('3', 300, ('9',), 'other_only', 301, ('3',), 301, ('10',)),
            Observation('4', 400, ('1',), 'only_seed', 404, ('4',), 404, ('1',)),
            Observation('5', 500, ('1', '9'), 'multiple_first_cart_items'),
        ]

    def reference(self, seed):
        if seed == '9':
            return (), (), ()
        purchase = self.popular[:10]
        return purchase, purchase, ('35', *purchase[:-1])

    def test_cart_clock_unserved_denominator_and_paired_hits(self):
        clocks = []
        def category(seed, first):
            clocks.append((seed, first))
            return '8', 'known', first - 1
        result = compare(self.records, self.graph, self.reference, category)
        self.assertEqual(clocks, [('1', 100), ('1', 200), ('1', 400)])
        self.assertEqual([result[k] for k in ('eligible_first_carts', 'eligible_inside_catalog', 'scored_visitors',
                                               'scored_inside_catalog', 'scored_outside_catalog')], [4, 3, 3, 2, 1])
        pair = result['paired']['all']['purchase_fill']
        self.assertEqual([pair[k] for k in ('candidate_only_gained', 'baseline_only_lost', 'both_missed')], [1, 1, 1])
        self.assertAlmostEqual(pair['mrr_at_10_delta'], (1 - 1/10) / 3)
        self.assertEqual(result['paired']['all']['cart_fill']['net_hits'], 0)
        self.assertEqual(result['candidate']['first_hits_by_source'], {'cross_category': 1})
        self.assertEqual(result['composition']['other_only']['visitors'], 2)

    def test_category_available_in_same_millisecond_and_unapproved_month_rejected(self):
        with self.assertRaisesRegex(ValueError, 'postdates'):
            compare(self.records, self.graph, self.reference, lambda _, first: ('8', 'known', first))
        with self.assertRaisesRegex(ValueError, 'July or August'):
            score_month(None, '2015-09', {})


if __name__ == '__main__':
    unittest.main()
