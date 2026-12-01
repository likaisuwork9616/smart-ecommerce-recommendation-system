import unittest

from scripts.purchase_cross_acceptance import ServedPurchaseComparison, decision, load_policy


class PurchaseAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.policy = load_policy()
        self.baseline = [(str(i), 'popular') for i in range(10, 20)]
        self.candidate = [('8', 'cross_category'), *self.baseline[:9]]

    def test_scope_singletons_and_target_sets(self):
        score = ServedPurchaseComparison({'2'})
        for visitor, targets in [(1, {'8', '199'}), (2, {'8'}), (3, None)]:
            score.add([visitor, 1, 2], 100, targets, self.baseline, self.candidate)
        score.add([2, 1, 199], 100, {'2'}, self.baseline, self.candidate)
        report = score.report(self.policy, role='development')
        group = report['inside_catalog']
        self.assertEqual((report['all_opportunities'], report['all_scorable_queries']), (4, 3))
        self.assertEqual((group['opportunities'], group['paired']['scored_queries']), (3, 2))
        self.assertEqual(group['paired']['candidate_only_gained'], 2)
        self.assertTrue(report['inside_catalog_checks']['all_gates_pass'])
        self.assertIsNone(report['independent_gates_met'])

    def test_exact_delta_and_strict_confidence_boundary(self):
        score = ServedPurchaseComparison({'2'})
        for i in range(100):
            score.add([i, 0, 2], 100, {'8'} if i == 0 else {'999'}, self.baseline, self.candidate)
        group = score.report(self.policy, role='synthetic')['inside_catalog']
        boundary = decision(group, self.policy)['gates']
        self.assertTrue(boundary['hit_at_10_gain'])
        self.assertTrue(boundary['mrr_gain'])
        self.assertEqual(group['paired']['visitor_bootstrap']['hit_rate_delta_95_percentile'][0], 0)
        self.assertFalse(boundary['positive_hit_interval'])
        score.add([100, 0, 2], 100, {'999'}, self.baseline, self.candidate)
        below = score.report(self.policy, role='synthetic')['inside_catalog_checks']['gates']
        self.assertFalse(below['hit_at_10_gain'])
        self.assertFalse(below['mrr_gain'])

    def test_coverage_and_first_rank_each_can_fail(self):
        score = ServedPurchaseComparison({'2'})
        for i in range(3):
            score.add([i, 0, 2], 100, {'10'}, self.baseline, self.candidate)
        score.add([3, 0, 2], 100, None, self.baseline[:-1], self.candidate)
        result = score.report(self.policy, role='synthetic')['inside_catalog_checks']
        self.assertFalse(result['gates']['both_arms_full_ten'])
        self.assertFalse(result['gates']['rank_one_noninferior'])

    def test_pending_for_empty_scope_or_one_cluster(self):
        score = ServedPurchaseComparison({'2'})
        self.assertIsNone(score.report(self.policy, role='synthetic')['inside_catalog_checks']['all_gates_pass'])
        for order in range(10):
            score.add([1, order, 2], 100, {'8'}, self.baseline, self.candidate)
        report = score.report(self.policy, role='synthetic')
        self.assertIsNone(report['inside_catalog']['paired']['visitor_bootstrap'])
        self.assertIsNone(report['inside_catalog_checks']['all_gates_pass'])

    def test_seed_duplicates_or_displaced_direct_seats_rejected(self):
        score = ServedPurchaseComparison({'2'})
        for invalid in ([('2', 'popular')], [*self.baseline[:1], *self.baseline[:1]],
                        [('10', 'popular'), ('11', 'category')], [('10', 'cobuy')]):
            with self.subTest(ranking=invalid), self.assertRaises(ValueError):
                score.add([1, 1, 2], 100, {'8'}, self.baseline, invalid)


if __name__ == '__main__':
    unittest.main()
