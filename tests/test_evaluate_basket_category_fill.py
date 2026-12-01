import unittest

from scripts.evaluate_basket_category_fill import category_ranking, evaluate
from scripts.evaluate_cart_popular_fill import popular_fill


class BasketCategoryFillTests(unittest.TestCase):
    def test_keep_direct_ranks_and_remove_seed_and_overlap_before_global_fill(self):
        popular = list(map(str, range(10, 21)))
        original = popular_fill(['31', '10'], [item for item in popular if item != '14'][:10], original='cobuy')
        ranks, direct = category_ranking('14', original, 'cobuy', popular, ['14', '10', '30', '31', '12'])
        self.assertEqual(direct, 2)
        self.assertEqual(ranks[:4], [('31', 'cobuy'), ('10', 'cobuy'), ('30', 'category'), ('12', 'category')])
        self.assertNotIn('14', [item for item, _ in ranks])
        self.assertEqual(len(set(item for item, _ in ranks)), 10)
        with self.assertRaisesRegex(ValueError, 'differs from the archived ranking'):
            category_ranking('14', list(reversed(original)), 'cobuy', popular, [])

    def test_multiple_anchors_per_visitor_and_unlabelled_opportunities(self):
        popular = list(map(str, range(10, 21)))
        original = popular_fill([], popular[:10], original='coadd')
        full = [(str(n), 'coadd') for n in range(40, 50)]
        queries = [
            ((10, 50, 1), {'30'}, original, []), ((10, 60, 2), {'10'}, original, []),
            ((20, 65, 1), None, original, []), ((20, 70, 3), {'45'}, full, []),
        ]
        calls = []

        def category(seed, t):
            calls.append((seed, t))
            return 'c'

        result = evaluate(iter(queries), 'coadd', popular, {'c': list(map(str, range(30, 40)))}, lambda k: k[1], category)
        self.assertEqual(calls, [('1', 50), ('2', 60), ('1', 65)])
        self.assertEqual((result['all_opportunities'], result['scorable_queries']), (4, 3))
        pair = result['paired_by_original_direct_list']['all']
        self.assertEqual((pair['candidate_only_gained'], pair['baseline_only_lost'], pair['distinct_visitors']), (1, 1, 2))
        change = result['rank_changes']
        self.assertEqual(change['all_opportunities']['changed_ordered_lists'], 3)
        self.assertEqual(change['scorable']['changed_ordered_lists'], 2)
        self.assertEqual(change['scorable']['protected_direct_slots'], 10)
        self.assertEqual(result['arms']['category_fill']['first_hits_by_source'], {'category': 1, 'coadd': 1})


if __name__ == '__main__':
    unittest.main()
