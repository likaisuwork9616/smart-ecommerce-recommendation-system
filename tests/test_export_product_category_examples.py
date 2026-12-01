import unittest

from scripts.export_product_category_examples import AugustCases, encode_case


class PublicCategoryCasesTests(unittest.TestCase):
    def test_selects_first_gain_and_loss_with_the_required_slot_sources(self):
        popular = tuple(str(i) for i in range(101, 112))
        categories = {'31': tuple(str(i) for i in range(201, 211))}
        direct = {'700': 0, '701': 2, '702': 5, '703': 2}
        snapshots = []

        def at_query(seed, at):
            snapshots.append((seed, at))
            return '31'

        cases = AugustCases(popular, categories, at_query, direct.__getitem__)
        cases.observe('visitor1', 100, '900', {'202'}, (), ())
        cases.observe('visitor2', 110, '700', {'202'}, (), popular[:10])
        cases.observe('visitor3', 120, '701', {'202', '999'}, (), popular[:10])
        cases.observe('visitor4', 130, '702', {'110'}, (), popular[:10])
        original = cases.cases['warm_gain']
        cases.observe('visitor5', 140, '703', {'201'}, (), popular[:10])
        self.assertIs(cases.cases['warm_gain'], original)
        self.assertEqual(snapshots, [('900', 100), ('700', 110), ('701', 120), ('702', 130), ('703', 140)])
        self.assertEqual(set(cases.cases), {'cold_gain', 'warm_gain', 'warm_loss'})
        for kind, source, protected, before, after, targets in (
            ('cold_gain', 'global_on_cold', 0, None, 2, ['A02']),
            ('warm_gain', 'original_c1', 2, None, 4, ['B02', 'B03']),
            ('warm_loss', 'original_c1', 5, 10, None, ['C02']),
        ):
            example = cases.cases[kind]
            base, candidate = example['baseline'], example['candidate']
            self.assertEqual((base['kind'], base['hit_rank'], candidate['hit_rank']), (source, before, after))
            self.assertEqual(example['targets'], targets)
            self.assertTrue(example['category_known_at_query'])
            self.assertEqual((example['protected_direct_count'], example['category_seats']), (protected, 10 - protected))
            self.assertEqual(base['slots'][:protected], candidate['slots'][:protected])
            self.assertEqual([s['source'] for s in base['slots']], ['direct_co_view'] * protected +
                             ['global_popularity'] * (10 - protected))
            self.assertEqual([s['source'] for s in candidate['slots']], ['direct_co_view'] * protected +
                             ['category_popularity'] * (10 - protected))
            for listing in (base, candidate):
                self.assertEqual([slot['rank'] for slot in listing['slots']], list(range(1, 11)))
                self.assertEqual(len({slot['item'] for slot in listing['slots']}), 10)
                for slot in listing['slots']:
                    self.assertEqual(slot['is_target'], slot['item'] in targets)
                    self.assertRegex(slot['item'], r'^[ABC][0-9]{2}$')

    def test_unavailable_categories_and_full_direct_lists_cannot_supply_examples(self):
        popular = tuple(map(str, range(1, 12)))
        lookups = []
        cases = AugustCases(popular, {}, lambda seed, at: lookups.append(at), lambda seed: 10)
        cases.observe('1', 100, '20', {'1'}, (), popular[:10])
        cases.observe('2', 110, '21', {'12'}, (), ())
        self.assertEqual(lookups, [110])
        self.assertFalse(cases.cases)

    def test_aliases_match_across_lists_and_keep_global_fill_after_category_seats(self):
        baseline = ('30', '31', '32', '33')
        candidate = ('30', '77', '31', '32')
        example = encode_case('warm_gain', '32', {'77'}, baseline, candidate, 1, 1)
        new_slots = example['candidate']['slots']
        self.assertEqual(new_slots[1]['item'], example['targets'][0])
        self.assertEqual(new_slots[3]['item'], example['seed'])
        self.assertEqual(new_slots[2]['item'], example['baseline']['slots'][1]['item'])
        self.assertEqual(new_slots[2]['source'], 'global_popularity')


if __name__ == '__main__':
    unittest.main()
