import unittest
from dataclasses import asdict

from scripts.evaluate_returning_product_page_fill_decision_outcomes import count_by_rule, summarize
from scripts.evaluate_returning_product_page_fill_selection_distribution import ItemCounts
from scripts.evaluate_returning_product_page_fill_top_three_decisions import explain_choice


class RuleOutcomeTests(unittest.TestCase):
    def test_repeated_routes_are_weighted_and_original_hits_can_be_retained(self):
        popular = explain_choice('2', {'1': 2, '2': 2}, {'1': 3, '2': 5})
        numeric = explain_choice('2', {'2': 1, '10': 1}, {'2': 3, '10': 3})
        decisions = {('a', '2'): popular, ('b', '2'): popular, ('c', '2'): numeric}
        routes = {
            ('a', '2'): ItemCounts(selected=8, inserted_hits=3, gains=1, losses=1),
            ('b', '2'): ItemCounts(selected=1, inserted_hits=1, gains=1),
            ('c', '2'): ItemCounts(selected=1, inserted_hits=1, gains=1),
        }
        report = summarize(count_by_rule(decisions, routes), asdict(ItemCounts(10, 5, 3, 1)))
        self.assertEqual(report['total']['net'], 2)
        row = report['by_deciding_rule']['popularity']
        self.assertEqual((row['selected'], row['inserted_hits'], row['gains'], row['losses']), (9, 4, 2, 1))
        self.assertEqual((row['share_of_selections'], row['share_of_gains']), (9/10, 2/3))
        self.assertEqual((row['inserted_hit_rate'], row['gain_rate'], row['loss_rate']), (4/9, 2/9, 1/9))
        self.assertIsNone(report['by_deciding_rule']['bridge_count']['inserted_hit_rate'])

    def test_zero_denominators_and_reference_mismatch(self):
        grouped = count_by_rule({}, {})
        total = summarize(grouped, asdict(ItemCounts()))['total']
        self.assertIsNone(total['share_of_gains'])
        self.assertIsNone(total['share_of_selections'])
        with self.assertRaisesRegex(ValueError, 'archived selection outcomes'):
            summarize(grouped, asdict(ItemCounts(selected=1)))


if __name__ == '__main__':
    unittest.main()
