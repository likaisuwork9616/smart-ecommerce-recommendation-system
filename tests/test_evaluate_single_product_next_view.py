import unittest

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_single_product_next_view import FrozenProductPage, score, transitions


class SingleProductViewTests(unittest.TestCase):
    def test_group_distinct_millisecond_baskets_without_dropping_last_views(self):
        rows = [('a', 1, '2'), ('a', 1, '2'), ('a', 2, '12'), ('a', 2, '3'), ('b', 9, '2')]
        self.assertEqual(list(transitions(rows)), [
            ('a', 1, ('2',), 2, ('3', '12')), ('a', 2, ('3', '12'), None, ()),
            ('b', 9, ('2',), None, ()),
        ])

    def test_boundary_repeat_multiple_outcomes_and_same_cold_coverage(self):
        end = 3 * GAP_MS
        popular = tuple(map(str, range(20, 30)))
        c1 = ('1', '42', *popular[:8])
        get_ranked = lambda item: c1 if item in {'1', '3'} else ()
        training = FrozenProductPage({'1', '3'}, popular, get_ranked)
        # At end-GAP the anchor is mature. At end-GAP+1 it is censored even with an observed next view.
        rows = [('a', 1, '1'), ('a', 1 + GAP_MS, '1'), ('a', 1 + GAP_MS, '42'),
                ('a', 2 + GAP_MS, '3'), ('a', end - GAP_MS, '1'), ('a', end - GAP_MS + 1, '42'),
                ('a', end - GAP_MS + 2, '1'), ('b', 0, '99'), ('b', 1, '21'),
                ('c', 2, '3'), ('c', GAP_MS + 3, '21')]
        seen = []
        result = score(rows, end, training, on_query=lambda *args: seen.append(args))
        self.assertEqual(result['all_labelled']['queries'], 5)
        self.assertEqual(result['all_labelled']['distinct_visitors'], 2)
        self.assertEqual(result['current_baskets']['multiple']['labelled'], 1)
        self.assertEqual(result['current_baskets']['single']['right_censored'], 2)
        self.assertEqual(result['current_baskets']['single']['next_monthly_view_beyond_horizon'], 1)
        single = result['single_product_pages']
        self.assertEqual((single['queries'], single['distinct_visitors'], single['with_top_ten'],
                          single['multiple_target_items'], single['target_includes_seed']), (4, 2, 3, 1, 1))
        self.assertEqual(single['paired']['net_hits'], 3)
        self.assertEqual(single['paired']['visitor_bootstrap']['visitors'], 2)
        self.assertEqual(len(seen), 4)
        self.assertEqual(seen[-1][-2:], ((), ()))

    def test_real_page_only_matches_historical_rankings_on_warm_single_history(self):
        pop = tuple(map(str, range(10, 20)))
        c1 = ('2', *pop[:9])
        training = FrozenProductPage({'1', '2'}, pop, lambda seed: c1)
        rows = [('a', 0, '1'), ('a', 1, '2'), ('a', 2, '3')]
        archive = [
            {'key': ['a', 0, 0], 'history': ['1'], 'targets': ['2'], 'slices': {'current_basket': 'single'},
             'predictions': {'C1': {'ids': list(c1)}, 'P0': {'ids': list(pop)}}},
            {'key': ['a', 0, 1], 'history': ['1', '2'], 'targets': ['3'], 'slices': {'current_basket': 'single'}},
        ]
        checks = score(rows, GAP_MS + 3, training, archived=iter(archive))['august_archive_checks']
        self.assertEqual(checks, {'single_current_with_multiple_session_history_items': 1,
                                  'warm_single_history_matched_archived_two_rankings': 1})
        wrong_target = {**archive[1], 'targets': ['9']}
        with self.assertRaisesRegex(ValueError, 'next target differs'):
            score(rows, GAP_MS + 3, training, archived=iter([archive[0], wrong_target]))
