import unittest

from scripts.evaluate_product_view_next_cart_category import CartOutcomeAudit


class CategoryCartOutcomeTests(unittest.TestCase):
    def test_queries_use_anchor_time_and_skip_unlabelled_and_full_direct_lookups(self):
        calls = []

        def category(seed, timestamp):
            calls.append((seed, timestamp))
            return 'bucket'

        popular = tuple(map(str, range(100, 111)))
        category_items = {'bucket': tuple(map(str, range(50, 61)))}
        original = ('20', *popular[:9])
        audit = CartOutcomeAudit({'1', '2'}, popular, category_items, category, lambda seed: {'1': 1, '2': 10}[seed])
        lists = lambda seed: ((original if seed in {'1', '2'} else ()), (), ())
        audit.observe('a', 3, '99', {'50'}, lists)
        audit.observe('b', 7, '1', {'100'}, lists)
        audit.observe('c', 11, '99', set(), lambda _: self.fail('Unlabelled anchors must not score rankings'))
        audit.observe('d', 15, '2', {'20'}, lists)
        reference = {
            'all_eligible': {'visitors': 4, 'seed_outside_browse_catalog': 2},
            'with_other_cart_items': {'visitors': 3, 'seed_outside_browse_catalog': 1,
                                      'arms': {'browse': {'hits': 2, 'with_recommendations': 2, 'mrr_at_10': 0.5}}},
            'eligible_anchor_and_first_cart_sha256': 'cohort', 'scored_targets_and_rankings_sha256': 'ranks',
            'visitors': {'eligible': 4, 'next_cart_contains_other_items': 3},
        }
        result = audit.report(reference)
        self.assertEqual(calls, [('99', 3), ('1', 7)])
        self.assertEqual(result['scopes']['cold']['anchors_without_other_cart_target'], 1)
        for comparison in result['comparisons'].values():
            self.assertEqual((comparison['all']['candidate_only_gained'], comparison['all']['baseline_only_lost']), (1, 1))
        self.assertEqual(result['scopes']['all']['arms']['category_on_cold_and_warm']['first_hit_by_source'],
                         {'direct_co_view': 1, 'category_popularity': 1, 'global_popularity': 0})


if __name__ == '__main__':
    unittest.main()
