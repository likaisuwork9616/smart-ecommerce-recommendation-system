import unittest

from scripts.verify_public_purchase_comparison import public_rankings, summarize


class PublicPurchaseComparisonTests(unittest.TestCase):
    def test_only_direct_adds_displace_purchase_popularity_and_shared_items_keep_their_first_source(self):
        purchase = [[str(i), 'cobuy' if i <= 2 else 'popular'] for i in range(1, 11)]
        cart = [['2', 'coadd'], ['4', 'coadd'], ['20', 'coadd'], ['30', 'popular']]
        pairs = public_rankings({'A': {'rankings': {'cart': cart, 'purchase': purchase}},
                                 'B': {'rankings': {'cart': [['30', 'popular']], 'purchase': purchase}}})
        self.assertEqual(pairs['A'][1], [('1', 'cobuy'), ('2', 'cobuy'), ('4', 'coadd'), ('20', 'coadd'),
                                          *[(i, 'popular') for i in ['3', '5', '6', '7', '8', '9']]])
        self.assertEqual(pairs['B'][0], pairs['B'][1])
        summary = summarize(pairs)
        self.assertEqual(summary['checked_seats_with_rank_and_source'], 40)
        self.assertEqual(summary['card_outcomes']['item_membership_changed'], 1)
        self.assertEqual(summary['card_outcomes']['identical_items_order_sources'], 1)

    def test_order_only_and_source_only_are_distinct_from_new_items(self):
        base = [('1', 'popular'), ('2', 'popular')]
        pairs = {'A': [base, [('2', 'coadd'), ('1', 'popular')]],
                 'B': [base, [('1', 'coadd'), ('2', 'popular')]]}
        self.assertEqual(summarize(pairs)['card_outcomes'], {'item_membership_changed': 0, 'order_only_changed': 1,
                                                            'sources_only_changed': 1, 'identical_items_order_sources': 0})


if __name__ == '__main__':
    unittest.main()
