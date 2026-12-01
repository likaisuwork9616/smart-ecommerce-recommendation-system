from collections import Counter
import sqlite3
import unittest

from scripts.evaluate_purchase_category_to_item import (
    CROSS, Comparison, category_as_of, fit_directions, insert_cross_category,
)


class CrossCategoryPurchaseTests(unittest.TestCase):
    def test_direction_requires_two_visitors_and_uses_purchase_count_then_numeric_id(self):
        baskets = [
            ('v1', 'a', ('1', '2', '10', '11', '12', '13', '15')), ('v1', 'b', ('2', '10', '11', '13')),
            ('v2', 'c', ('1', '10', '11', '12', '13')), ('v3', 'd', ('2', '10')), ('v3', 'e', ('2', '14')),
        ]
        categories = {'1': '8', '2': '8', **{str(i): '9' for i in range(10, 15)}, '15': None}
        counts = Counter(item for _, _, items in baskets for item in items)
        directions, fit = fit_directions(baskets, categories, counts)
        self.assertEqual(directions['8'], ['10', '11', '13', '12'])
        self.assertEqual(directions['9'], ['2', '1'])
        self.assertEqual(fit['qualified_directions'], 6)
        self.assertEqual(fit['observed_directions'], 7)
        single, _ = fit_directions(baskets[:2], categories, counts)
        self.assertFalse(single)

    def test_protected_direct_prefix_seed_duplicates_and_four_source_order(self):
        baseline = [('10', 'cobuy'), ('12', 'cobuy'), ('20', 'category'), ('21', 'category')]
        baseline += [(str(i), 'popular') for i in range(30, 36)]
        candidate = insert_cross_category('0', baseline, 2, ['10', '0', '31', '41', '31'])
        expected = baseline[:2] + [('31', CROSS), ('41', CROSS)] + baseline[2:5] + baseline[6:9]
        self.assertEqual(candidate, expected)
        self.assertEqual(insert_cross_category('0', baseline, 2, []), baseline)
        self.assertEqual(insert_cross_category('0', baseline, 2, ['0', '10', '12']), baseline)
        direct = [(str(i), 'cobuy') for i in range(1, 11)]
        self.assertEqual(insert_cross_category('0', direct, 10, ['31']), direct)
        many = insert_cross_category('0', baseline, 2, [str(i) for i in range(50, 75)])
        self.assertEqual(many, baseline[:2] + [(str(i), CROSS) for i in range(50, 58)])

    def test_seed_category_strictly_precedes_query_target_category_stays_frozen(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER)')
            db.executemany("INSERT INTO versions VALUES (?,'categoryid',?,?,?,?)", [
                ('5', 2, 'known', '8', 0), ('5', 15, 'known', '9', 0),
                ('5', 20, 'unknown', None, 0), ('5', 30, 'known', '8', 1),
                ('9', 2, 'known', '9', 0), ('9', 12, 'known', '8', 0),
            ])
            frozen = {item: category_as_of(db, item, 10)[0] for item in ('5', '9')}
            baskets = [('1', 'a', ('5', '9')), ('2', 'b', ('5', '9'))]
            directions, _ = fit_directions(baskets, frozen, {'5': 2, '9': 2})
            self.assertEqual(directions[category_as_of(db, '5', 15)[0]], ['9'])
            self.assertEqual(directions[category_as_of(db, '5', 20)[0]], ['5'])
            self.assertIsNone(category_as_of(db, '5', 21)[0])
            self.assertIsNone(category_as_of(db, '5', 31)[0])

    def test_singletons_only_count_coverage_and_three_list_rescue_requires_all_to_miss(self):
        audit = Comparison()
        baseline = [(str(i), 'popular') for i in range(1, 11)]
        candidate = insert_cross_category('0', baseline, 0, ['20', '21'])
        coadd = [('21', 'coadd'), *baseline[:9]]
        for transaction, targets in enumerate(({'20'}, {'21'}, {'9', '10'}, None)):
            audit.add((transaction % 2, transaction, 0), 10, targets, '7', baseline, coadd, baseline, candidate)
        digest = audit.original_sha.hexdigest()
        archive = {'joint_slots_sources_and_targets_sha256': digest, 'arms': {'category_fill': audit.old.summary(4)[0]}}
        expected = {'joint_slots_sources_and_targets_sha256': digest, 'all_opportunities': 4, 'all_opportunity_visitors': 2,
                    'scorable_queries': 3, 'scorable_visitors': 2, 'triple_miss_queries': 1}
        report = audit.report(archive, expected)
        self.assertEqual(report['arms']['cross_category_candidate']['with_ten'], 4)
        self.assertEqual(report['cross_category_usage'], {
            'all_queries_with_cross_seats': 4, 'all_cross_seats': 8, 'scorable_queries_with_cross_seats': 3,
            'scorable_cross_seats': 6, 'gains_by_first_candidate_hit_source': {CROSS: 2},
            'losses_by_first_baseline_hit_source': {'popular': 1},
        })
        self.assertEqual(report['previous_three_list_misses'], {
            'queries': 1, 'rescued': 1, 'still_missed': 0, 'rescued_by_first_candidate_hit_source': {CROSS: 1},
        })
        self.assertEqual(report['paired']['visitor_bootstrap']['visitors'], 2)
        with self.assertRaisesRegex(ValueError, 'frozen'):
            audit.report(archive, {**expected, 'triple_miss_queries': 2})


if __name__ == '__main__':
    unittest.main()
