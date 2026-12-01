import unittest

from scripts.compare_purchase_fallbacks import ARMS, Comparison, verify_archive


def slots(items, direct, extra_source):
    return [(str(item), 'cobuy' if index < direct else extra_source) for index, item in enumerate(items)]


class PurchaseFallbackComparisonTests(unittest.TestCase):
    def test_cross_candidate_comparison_keeps_the_actual_pairs(self):
        audit = Comparison()
        old = list(range(1, 11))
        cart = [21, 22, *old[:8]]
        category = [31, 32, *old[:8]]
        rankings = dict(zip(ARMS, [slots(old, 0, 'popular'), slots(cart, 0, 'coadd'),
                                   slots(category, 0, 'category')], strict=True))
        for key, truth in [((7, 11, 0), {'21', '99'}), ((7, 18, 0), {'32'}), ((8, 21, 0), {'2', '9'}),
                           ((8, 24, 0), None)]:
            audit.add(key, 20, truth, '48', 0, rankings)
        identical = {name: slots(old, 10, 'popular') for name in ARMS}
        audit.add((9, 21, 14), 19, {'3'}, None, 10, identical)
        result = audit.report()
        all_stats = result['by_original_direct_purchase_list']['all']
        self.assertEqual((result['all_opportunities'], all_stats['scorable_queries'],
                          all_stats['all_opportunity_visitors']), (5, 4, 3))
        cross = all_stats['paired']['category_fill_to_coadd_fill']
        self.assertEqual((cross['candidate_only_gained'], cross['baseline_only_lost'], cross['both_hit'],
                          cross['net_hits'], cross['distinct_visitors']), (1, 1, 2, 0, 3))
        self.assertEqual(cross['mrr_at_10_delta'], 0.125)
        self.assertEqual(cross['visitor_bootstrap']['hit_rate_delta_95_percentile'], [0.0, 0.0])
        self.assertEqual(all_stats['query_counts_by_hit_combination'],
                         {'category_fill': 1, 'coadd_fill': 1, 'purchase_popular+coadd_fill+category_fill': 2})
        self.assertEqual(result['by_original_direct_purchase_list']['empty']['all_opportunities'], 4)
        self.assertEqual(result['by_original_direct_purchase_list']['full']['paired']
                         ['category_fill_to_coadd_fill']['changed_rankings'], 0)
        self.assertIsNone(result['by_original_direct_purchase_list']['short']['paired']
                          ['category_fill_to_coadd_fill']['visitor_bootstrap'])

    def test_duplicate_query_is_rejected(self):
        audit = Comparison()
        rankings = {arm: slots(range(1, 11), 0, 'popular') for arm in ARMS}
        audit.add((1, 2, 0), 100, None, None, 0, rankings)
        with self.assertRaisesRegex(ValueError, 'twice'):
            audit.add((1, 2, 0), 100, {'9'}, None, 0, rankings)

    def test_rejects_archived_ranking_with_changed_source(self):
        audit = Comparison()
        rankings = {arm: slots(range(1, 11), 0, 'popular') for arm in ARMS}
        audit.add((1, 2, 0), 100, {'2'}, '4', 0, rankings)
        result = audit.report()
        category = {'development_roster': {'all_queries_targets_and_rankings_sha256': 'test-roster'},
                    'all_category_and_original_rankings_sha256': 'wrong-source-hash'}
        coadd = {'independent_raw_ledger_check': {'original_opportunities_targets_and_ranks_sha256': 'test-roster'},
                 'paired_query_targets_slots_sources_sha256': result['reconstructed_slot_fingerprints']['coadd_fill']}
        with self.assertRaisesRegex(ValueError, 'archived roster'):
            verify_archive(result, 'test-roster', coadd, category)


if __name__ == '__main__':
    unittest.main()
