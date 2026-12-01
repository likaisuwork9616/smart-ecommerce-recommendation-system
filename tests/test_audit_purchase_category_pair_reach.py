from collections import Counter
import unittest

from scripts.audit_purchase_category_pair_reach import CategoryReach, category_votes


class CategoryPairReachTests(unittest.TestCase):
    def test_one_vote_per_visitor_and_self_edges_need_distinct_products(self):
        catalog = {'1':'2','2':'2','3':'10','4':None}
        baskets = [('1','8',['1','1','3']), ('1','9',['1','2','3','4']), ('2','6',['1','3','4']),
                   ('2','7',['1','1','4']), ('3','10',['1','2'])]
        self.assertEqual(category_votes(baskets,catalog), {('2','10'):2, ('2','2'):2})

    def test_disjoint_queries_and_overlapping_same_and_cross_targets(self):
        study = CategoryReach({'2':'3','4':'7','5':None,'6':'9'}, Counter({('3','7'):2,('3','3'):1,('3','9'):1}))
        for j,(seed,targets) in enumerate([(None,{'2'}), ('3',{'99'}), ('3',{'5'}), ('3',{'2','4','99'}),
                                           ('3',{'2'}), ('3',{'4'}), ('3',{'6'})]):
            study.add((j%2,j,1),500,seed,targets)
        result=study.report()
        self.assertEqual((result['triple_miss_queries'],result['distinct_triple_miss_visitors']), (7,2))
        self.assertEqual(set(r['queries'] for r in result['exclusive_reasons'].values()), {1})
        self.assertEqual(result['eligibility_query_counts'], {'known_seed_category':6,'has_training_purchase_target':6,
                          'has_eligible_target_regardless_of_seed':5,'known_seed_and_eligible_target':4})
        self.assertEqual(result['links']['same_category_without_support_requirement']['queries'],2)
        self.assertEqual(result['links']['same_category_with_two_visitor_self_pair']['queries'],0)
        self.assertEqual(result['links']['at_least_same_or_supported_cross']['queries'],3)
        self.assertEqual(result['links']['supported_cross_without_same']['share_among_known_seed_and_eligible_target'],0.25)
        self.assertEqual(result['links']['same_and_supported_cross']['queries'],1)

    def test_supported_self_and_cross_overlap_once_in_query(self):
        study=CategoryReach({'3':'2','4':'4','5':'2'}, Counter({('2','2'):2, ('2','4'):3}))
        study.add((7,1,2),50,'2',{'3','4','5'})
        links=study.report()['links']
        self.assertEqual(links['supported_same_and_supported_cross']['queries'],1)
        self.assertEqual(links['supported_same_or_supported_cross']['queries'],1)

    def test_none_eligible_yields_no_conditional_percentage(self):
        study=CategoryReach({'3':None}, Counter())
        study.add((9,1,2),50,'2',{'3'})
        self.assertIsNone(study.report()['links']['supported_cross_without_same']['share_among_known_seed_and_eligible_target'])
        with self.assertRaises(ValueError):
            study.add((9,2,2),50,'2',set())


if __name__=='__main__':
    unittest.main()
