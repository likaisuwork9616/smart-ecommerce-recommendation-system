import unittest

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_cart_recommendations import CartModel
from scripts.evaluate_product_view_next_cart import first_view_and_next_cart, score


class ProductViewNextCartTests(unittest.TestCase):
    def test_first_cart_timestamp_is_strict_and_does_not_skip_seed_only_cart(self):
        events = [('a', 1, 'addtocart', '7'), ('a', 5, 'view', '1'), ('a', 5, 'addtocart', '8'),
                  ('a', 5, 'view', '1'), ('a', 7, 'view', '3'), ('a', 7, 'addtocart', '1'),
                  ('a', 9, 'addtocart', '2')]
        self.assertEqual(first_view_and_next_cart(events), (5, {'1'}, 7, {'1'}))

    def test_inclusive_window_and_simultaneous_targets(self):
        events = [('a', 0, 'view', '1'), ('a', GAP_MS, 'addtocart', '3'),
                  ('a', GAP_MS, 'addtocart', '2'), ('a', GAP_MS, 'addtocart', '2')]
        self.assertEqual(first_view_and_next_cart(events), (0, {'1'}, GAP_MS, {'2', '3'}))
        self.assertEqual(first_view_and_next_cart([events[0], ('a', GAP_MS + 1, 'addtocart', '2')]),
                         (0, {'1'}, None, set()))

    def test_partitions_cold_catalogs_and_paired_denominators(self):
        end = GAP_MS + 100
        rows = [
            ('a', 1, 'view', '10'), ('a', 2, 'addtocart', '20'),  # browse-only hit
            ('b', 1, 'view', '11'), ('b', 2, 'addtocart', '100'),  # store-only seed, cart hit
            ('c', 1, 'view', '12'), ('c', 2, 'addtocart', '900'),  # unknown seed and target
            ('d', 1, 'view', '10'), ('d', 2, 'addtocart', '10'), ('d', 3, 'addtocart', '20'),
            ('e', 1, 'view', '10'), ('e', 1, 'addtocart', '20'),
            ('f', 100, 'view', '10'), ('f', 100, 'view', '11'),  # first-view exclusion takes priority
            ('g', 100, 'view', '10'),  # exactly 30 minutes before half-open month end
            ('h', 1, 'addtocart', '10'),  # no monthly view
            ('i', 1, 'view', '10'), ('i', 2, 'addtocart', '10'), ('i', 2, 'addtocart', '30'),
        ]
        browse_items = ['10', '20', '30', *map(str, range(40, 47))]
        popular = list(map(str, range(100, 111)))
        cart = CartModel({'10': ['30']}, popular, set(popular) | {'10', '30'}, {})
        browse_catalog = set(browse_items)
        store_catalog = browse_catalog | cart.cart_items | {'11'}
        result = score(rows, end, browse_catalog, store_catalog, lambda seed: browse_items, cart)
        visitors = result['visitors']
        self.assertEqual((visitors['with_qualified_view'], visitors['multiple_first_view_items'],
                          visitors['incomplete_follow_up'], visitors['eligible']), (8, 1, 1, 6))
        self.assertEqual((visitors['no_observed_next_cart'], visitors['next_cart_only_seed'],
                          visitors['next_cart_contains_other_items'], visitors['next_cart_contains_seed_and_other_items']),
                         (1, 1, 4, 1))
        scored = result['with_other_cart_items']
        self.assertEqual((scored['seed_outside_store_catalog'], scored['seed_outside_browse_catalog'],
                          scored['all_targets_outside_store_catalog']), (1, 2, 1))
        arms = scored['arms']
        self.assertEqual([arms[name]['hits'] for name in ('browse', 'cart_fill', 'cart_popular')], [2, 2, 1])
        self.assertEqual((arms['browse']['coverage'], arms['cart_fill']['coverage']), (2/4, 3/4))
        self.assertEqual(arms['browse']['mrr_at_10'], (1/2 + 1/3)/4)
        self.assertEqual(result['all_eligible']['arms']['cart_fill']['observed_matches_per_eligible_anchor'], 2/6)
        pair = scored['cart_fill_vs_browse']
        self.assertEqual((pair['candidate_only_gained'], pair['baseline_only_lost'], pair['net_hits']), (1, 1, 0))
        self.assertEqual(pair['visitor_bootstrap']['visitors'], 4)

    def test_no_labeled_visitors_has_undefined_rates(self):
        cart = CartModel({}, [], set(), {})
        captured = []
        timed = []
        result = score([('a', 0, 'view', '1')], GAP_MS + 1, set(), set(), lambda seed: (), cart,
                       observe_anchor=lambda visitor, seed, targets, lists: captured.append(
                           (visitor, seed, targets, lists(seed))),
                       observe_timed_anchor=lambda visitor, first, seed, targets, lists: timed.append(
                           (visitor, first, seed, targets, lists(seed))))
        self.assertEqual(captured, [('a', '1', set(), ((), (), ()))])
        self.assertEqual(timed, [('a', 0, '1', set(), ((), (), ()))])
        self.assertEqual(result['visitors']['no_observed_next_cart'], 1)
        self.assertIsNone(result['with_other_cart_items']['arms']['browse']['hr_at_10'])
        self.assertIsNone(result['with_other_cart_items']['cart_fill_vs_browse']['visitor_bootstrap'])


if __name__ == '__main__':
    unittest.main()
