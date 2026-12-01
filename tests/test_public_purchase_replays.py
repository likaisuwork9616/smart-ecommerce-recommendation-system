from copy import deepcopy
import unittest

from scripts.verify_public_portfolio import ROOT, read, verify_purchase_replay, verify_purchase_replays


class PublicPurchaseReplayTests(unittest.TestCase):
    def setUp(self):
        self.case = read(ROOT / 'docs/purchase-fallback/cross-gain.json')
        self.report = read(ROOT / 'reports/mainline/recommendation_purchase_category_to_item_20261201.json')['months']['2015-08']

    def verify(self, case):
        return verify_purchase_replay(case, 'cross-gain', '2015-08', self.report)

    def test_fingerprint_detects_plausible_support_or_order_edits(self):
        case = deepcopy(self.case)
        hit = case['candidate']['slots'][case['candidate']['first_hit_rank'] - 1]
        self.assertEqual((hit['item'], hit['supporting_training_visitors']), ('X02', 7))
        hit['supporting_training_visitors'] = 8
        with self.assertRaisesRegex(ValueError, 'frozen case fingerprint'):
            self.verify(case)

        case = deepcopy(self.case)
        # Reorder two non-hit same-category products consistently in both lists.
        first, second = [s['item'] for s in case['candidate']['slots']
                         if s['source'] == 'category' and not s['in_transaction_targets']][:2]
        replacements = {first: second, second: first}
        for arm in ('baseline', 'candidate'):
            for slot in case[arm]['slots']:
                slot['item'] = replacements.get(slot['item'], slot['item'])
        with self.assertRaisesRegex(ValueError, 'frozen case fingerprint'):
            self.verify(case)
        self.assertEqual(self.verify(dict(reversed(list(self.case.items())))), 20)

    def test_served_replay_checks_the_intermediate_ranking_and_both_comparisons(self):
        case = read(ROOT / 'docs/purchase-fallback/served-loss.json')
        report = read(ROOT / 'reports/mainline/purchase_served_hit_paths_20261201.json')['months']['2015-08']
        self.assertEqual(verify_purchase_replay(case, 'served-loss', '2015-08', report), 30)
        for key in ('same_category', 'same_to_cross'):
            changed = deepcopy(case)
            if key == 'same_category':
                changed[key]['first_hit_rank'] = 2
            else:
                changed['development_month'][key]['lost'] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_purchase_replay(changed, 'served-loss', '2015-08', report)

    def test_source_category_support_ranks_and_outcomes_are_verified(self):
        self.assertEqual(self.verify(self.case), 20)
        self.assertEqual(verify_purchase_replays(ROOT), {'cases': 6, 'ranked_lists': 14, 'ranked_seats': 140})
        def change(key, value):
            case = deepcopy(self.case)
            seat = next(s for s in case['candidate']['slots'] if s['source'] == 'cross_category')
            seat[key] = value
            return case
        gain = self.case['candidate']['first_hit_rank']
        for key, value in [('rank', 0), ('source', 'coadd'), ('supporting_training_visitors', 1),
                           ('supporting_training_visitors', True), ('target_training_category', self.case['seed_query_category']),
                           ('item', self.case['seed'])]:
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                self.verify(change(key, value))
        for corrupt in ('first_hit', 'target', 'duplicate', 'lost', 'denominator'):
            case = deepcopy(self.case)
            if corrupt == 'first_hit':
                case['candidate']['first_hit_rank'] = None
            elif corrupt == 'target':
                case['candidate']['slots'][gain-1]['in_transaction_targets'] = False
            elif corrupt == 'duplicate':
                case['baseline']['slots'][-1]['item'] = case['baseline']['slots'][0]['item']
            elif corrupt == 'lost':
                case['development_month']['lost'] += 1
            else:
                case['development_month']['scored_queries'] -= 1
            with self.subTest(corruption=corrupt), self.assertRaises(ValueError):
                self.verify(case)


if __name__ == '__main__':
    unittest.main()
