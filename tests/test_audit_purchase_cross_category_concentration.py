import unittest
from collections import Counter

from scripts.audit_purchase_cross_category_concentration import Month, concentration, remove_one


class PurchaseConcentrationTests(unittest.TestCase):
    def test_first_target_once_and_unchanged_visitors_remain_in_denominator(self):
        audit = Month()
        categories = {'1': '7', '2': None, '3': '8'}
        def add(key, targets, before, after, old, new):
            audit.observe(key=key, targets=targets, training_categories=categories, training_popular=['1','2','3'],
                          baseline=before, candidate=after, old=old, new=new)
        add((1,1,9), {'1','3'}, [('2','popular')], [('3','cross_category'),('1','cross_category')], None, 1)
        add((1,2,9), {'2'}, [('2','popular')], [('1','cross_category')], 1, None)
        add((2,3,9), {'1'}, [('2','popular')], [('1','cross_category')], None, 1)
        add((3,4,9), {'2'}, [('2','popular')], [('2','popular')], 1, 1)
        add((4,5,9), {'1'}, [('2','popular')], [('2','popular')], None, None)
        archive = {'all_opportunity_visitors': 6, 'scorable_visitors': 4, 'scorable_queries': 5,
                   'paired': {'candidate_only_gained': 2, 'baseline_only_lost': 1, 'both_hit': 1, 'both_missed': 1},
                   'cross_category_usage': {'gains_by_first_candidate_hit_source': {'cross_category': 2},
                                            'losses_by_first_baseline_hit_source': {'popular': 1}},
                   'frozen_purchase_counts_and_categories_sha256': 'catalog',
                   'category_baseline_and_cross_candidate_slots_sources_targets_sha256': 'pairs'}
        result = audit.report(archive)
        self.assertEqual(result['visitor_net_hit_outcomes'], {
            'more_hits': 1, 'fewer_hits': 0, 'same_hits_among_scorable': 3,
            'same_hits_with_gains_and_losses': 1, 'coverage_only_visitors_without_other_items': 2,
            'zero_observed_difference_including_coverage_only': 5})
        self.assertEqual(result['attribution']['loss']['unknown_category_queries'], 1)
        self.assertEqual(result['attribution']['gain']['first_hit_product']['distinct_groups'], 2)
        self.assertEqual(result['remove_one_max_gain_group']['visitor']['remaining_net_range_over_gross_gain_ties'], [0,1])
        with self.assertRaises(ValueError):
            add((4,5,9), {'1'}, [], [], None, None)

    def test_cutoff_ties_empty_groups_and_gain_leaders_own_losses(self):
        gained, lost = Counter(a=5, b=5, c=2, d=1), Counter(a=2, b=1, c=1)
        removed = remove_one(gained, lost)
        self.assertEqual((removed['remaining_gains'], removed['remaining_losses'], removed['remaining_net']), (8,3,5))
        self.assertEqual(removed['remaining_net_range_over_gross_gain_ties'], [5,6])
        self.assertEqual(concentration(Counter(a=2,b=1,c=1,d=1))['top_3'],
                         {'groups_counted': 3, 'queries': 4, 'share': .8, 'groups_tied_at_last_included_count': 3})
        self.assertIsNone(concentration(Counter())['top_1']['share'])
        self.assertIsNone(remove_one(Counter(), lost))


if __name__ == '__main__':
    unittest.main()
