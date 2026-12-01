import unittest

from scripts.evaluate_returning_product_page_fill_top_three_decisions import explain_choice, summarize
from scripts.evaluate_returning_product_page_indirect_slot import replace_tenth


class WinningDecisionTests(unittest.TestCase):
    def test_only_candidate_and_strict_bridge_lead(self):
        single = explain_choice('8', {'8': 1}, {'8': 3})
        self.assertEqual((single.rule, single.eligible_candidates, single.best_other_bridges),
                         ('only_candidate', 1, None))
        lead = explain_choice('8', {'8': 3, '4': 1, '9': 2}, {'8': 2, '4': 99, '9': 99})
        self.assertEqual((lead.rule, lead.top_bridge_candidates, lead.winner_train_views,
                          lead.winner_bridges, lead.best_other_bridges), ('bridge_count', 1, 2, 3, 2))

    def test_popularity_and_numeric_id_are_distinct_tie_stages(self):
        bridges = {'12': 2, '9': 2, '7': 1}
        popular = explain_choice('12', bridges, {'12': 51, '9': 50, '7': 100})
        self.assertEqual((popular.rule, popular.top_bridge_candidates, popular.best_other_bridges,
                          popular.top_popularity_finalists), ('popularity', 2, 2, 1))
        numeric = explain_choice('9', bridges, {'12': 50, '9': 50, '7': 100})
        self.assertEqual((numeric.rule, numeric.top_popularity_finalists), ('numeric_id', 2))
        with self.assertRaises(ValueError):
            explain_choice('12', bridges, {'12': 50, '9': 50, '7': 100})

    def test_observer_receives_only_eligible_candidates_for_a_fill_seat(self):
        original = tuple(map(str, range(1, 11)))
        graph = {'90': {'1', '2'}, '1': {'90', '2', '10', '20', '21'}, '2': {'90', '1', '10', '20'}}
        seen = []

        def inspect(seed, winner, bridges, views):
            seen.append((seed, winner, dict(bridges), explain_choice(winner, bridges, views).rule))

        views = {'20': 1, '21': 90}
        ranking = replace_tenth('90', original, graph.__getitem__, views, inspect_fill_choice=inspect)
        self.assertEqual(ranking, (*original[:9], '20'))
        self.assertEqual(seen, [('90', '20', {'20': 2, '21': 1}, 'bridge_count')])
        direct_last = (*original[1:], original[0])
        replace_tenth('90', direct_last, graph.__getitem__, views, inspect_fill_choice=inspect)
        self.assertEqual(len(seen), 1)

    def test_selections_weight_decisions_and_same_seed_is_counted_once_when_pooled(self):
        rows = [
            {'seed': 'R01', 'selections': 4, 'inserted_hits': 0, 'rule': 'popularity', 'winner_bridges': 1},
            {'seed': 'R01', 'selections': 1, 'inserted_hits': 1, 'rule': 'bridge_count', 'winner_bridges': 2},
            {'seed': 'R02', 'selections': 5, 'inserted_hits': 0, 'rule': 'only_candidate', 'winner_bridges': 1},
        ]
        result = summarize(rows)
        self.assertEqual((result['selections'], result['inserted_hits'], result['distinct_seeds']), (10, 1, 2))
        self.assertEqual(result['largest_seeds'], ['R01', 'R02'])
        self.assertEqual(result['winning_bridge_counts'], {'1': 9, '2': 1})
        self.assertEqual(result['deciding_rule_counts'], {
            'only_candidate': 5, 'bridge_count': 1, 'popularity': 4, 'numeric_id': 0,
        })


if __name__ == '__main__':
    unittest.main()
