import unittest

from scripts.compare_purchase_cross_to_predecessors import CROSS, FourLists


def source_list(first, source='popular'):
    return [(str(first), source), *[(str(i), 'popular') for i in range(100,109)]]


class PurchaseFourListTests(unittest.TestCase):
    def test_two_comparators_use_the_exact_same_query_and_visit_clusters(self):
        groups = FourLists()
        rankings = {'purchase_popular':source_list(1), 'coadd_fill':source_list(2,'coadd'),
                    'category_fill':source_list(3,'category'), CROSS:source_list(4,'cross_category')}
        for key, truth in [([1,1,99],{'4','200'}), ([1,2,99],{'1'}), ([2,3,99],{'2'}),
                           ([2,4,99],{'100'}), ([3,5,99],None)]:
            groups.add(key, 80, truth, None, rankings)
        result=groups.report()
        self.assertEqual((result['all_opportunities'],result['all_opportunity_visitors'],result['scorable_queries']),
                         (5,3,4))
        self.assertEqual((result['previous_three_misses'],result['rescued_from_previous_three_misses']), (1,1))
        for key in ('purchase_popular','coadd_fill'):
            pair=result['candidate_minus'][key]
            self.assertEqual((pair['candidate_only_gained'],pair['baseline_only_lost'],pair['net_hits'],
                              pair['both_hit'],pair['distinct_visitors']), (1,1,0,1,2))
        self.assertEqual(result['candidate_minus']['purchase_popular']['visitor_bootstrap']['hit_rate_delta_95_percentile'],
                         [0.0,0.0])
        self.assertEqual(result['candidate_minus']['coadd_fill']['visitor_bootstrap']['hit_rate_delta_95_percentile'],
                         [-0.5,0.5])

    def test_provenance_only_change_is_not_an_item_order_change(self):
        groups=FourLists()
        arrays={k:source_list(1,'popular' if k!=CROSS else 'cross_category')
                for k in ('purchase_popular','coadd_fill','category_fill',CROSS)}
        groups.add([1,1,99],65,{'1'},None,arrays)
        res=groups.report()
        self.assertEqual(res['candidate_minus']['purchase_popular']['changed_rankings'],0)
        self.assertEqual(res['arms'][CROSS]['first_hits_by_source'],{'cross_category':1})
        self.assertEqual(res['rescued_from_previous_three_misses'],0)


if __name__ == '__main__':
    unittest.main()
