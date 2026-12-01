import json
import unittest

from scripts.export_purchase_cross_category_examples import Selection


class CrossCategoryExportTests(unittest.TestCase):
    def setUp(self):
        self.old = [(str(6000 + i), 'category') for i in range(10)]
        self.new = [('8100', 'cross_category'), ('8200', 'cross_category'), *self.old[:8]]
        self.context = dict(category='1100', training_categories={'8100': '1200', '8200': '1200'},
                            cross_support={('1100', '8100'): 4, ('1100', '8200'): 2},
                            original=self.old, coadd=self.old, baseline=self.old, candidate=self.new)

    def test_eligibility_fewest_targets_then_time_then_numeric_key(self):
        selector = Selection()
        def add(key, when, truth, **updates):
            selector.observe(key=key, when=when, targets=truth, **(self.context | updates))
        add((11, 20, 4001), 100, {'8100', '8200'}, old=None, new=1)
        add((10, 23, 4002), 102, {'8200'}, old=None, new=2)
        add((10, 21, 4003), 101, {'8100'}, old=None, new=1)
        add((9, 27, 4004), 101, {'8200'}, old=None, new=2)
        add((1, 2, 4005), 1, {'8100'}, old=None, new=1, coadd=self.new)
        add((1, 7, 4006), 120, {'6009'}, old=10, new=None)
        self.assertEqual(selector.eligible, {'cross-gain': 4, 'cross-loss': 1})
        self.assertEqual(selector.priorities['cross-gain'], (1, 101, (9, 27, 4004)))
        chosen = selector.examples['cross-gain']
        self.assertEqual(chosen['seed'], 'X01')
        self.assertEqual(chosen['transaction_targets'], ['X02'])
        self.assertEqual(chosen['seed_query_category'], 'C01')
        cross = chosen['candidate']['slots'][:2]
        self.assertEqual([s['supporting_training_visitors'] for s in cross], [4, 2])
        self.assertEqual([s['target_training_category'] for s in cross], ['C02', 'C02'])
        self.assertTrue(cross[1]['in_transaction_targets'])
        self.assertEqual(selector.examples['cross-loss']['seed'], 'Y01')
        for value in ('8100', '8200', '4004', '1100', '1200'):
            self.assertNotIn(value, json.dumps(chosen))

    def test_unknown_or_same_target_category_and_one_visitor_are_rejected(self):
        for category, support in ((None, 2), ('1100', 3), ('1200', 1)):
            with self.subTest(category=category, support=support), self.assertRaisesRegex(ValueError, 'training evidence'):
                Selection().observe(key=(5, 6, 9), when=20, targets={'8100'}, old=None, new=1,
                                    **(self.context | {'training_categories': {'8100': category, '8200': '1200'},
                                        'cross_support': {('1100', '8100'): support, ('1100', '8200'): 2}}))


if __name__ == '__main__':
    unittest.main()
