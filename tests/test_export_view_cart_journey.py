import unittest

from scripts.export_view_cart_journey import encode_case, select_cases


class PublicViewCartExamplesTests(unittest.TestCase):
    def test_cases_prefer_first_direct_hit_and_use_only_case_local_aliases(self):
        samples = {'browse_only': [], 'cart_only': []}
        provenance = {}
        for seed, kind, winner, source in [
            ('70001', 'browse_only', 'browse', 'popular_browse'),
            ('70002', 'browse_only', 'browse', 'co_browse'),
            ('70003', 'browse_only', 'browse', 'co_browse'),
            ('70004', 'cart_only', 'cart_fill', 'popular_cart'),
            ('70005', 'cart_only', 'cart_fill', 'co_add'),
        ]:
            browse = [('81001', 'popular_browse'), ('81002', 'co_browse')]
            cart = [('82001', 'co_add'), ('82002', 'popular_cart')]
            slots = browse if winner == 'browse' else cart
            slots[1] = ('80000', source)
            samples[kind].append((seed, {'80000'}, tuple(i for i, _ in browse), tuple(i for i, _ in cart)))
            provenance[seed] = {'browse': browse, 'cart_fill': cart}
        inspected = []

        def annotate(seed):
            inspected.append(seed)
            return provenance[seed]

        cases = select_cases(samples, annotate)
        self.assertEqual(inspected, ['70001', '70002', '70004', '70005'])
        for label, winner, other, prefix, source in [('browse_only', 'browse', 'cart_fill', 'A', 'co_browse'),
                                                     ('cart_only', 'cart_fill', 'browse', 'B', 'co_add')]:
            case = cases[label]
            self.assertEqual(case['seed'], prefix + '01')
            self.assertEqual(case['targets'], [prefix + '02'])
            self.assertEqual(case[winner]['hit_rank'], 2)
            self.assertIsNone(case[other]['hit_rank'])
            self.assertEqual(case[winner]['slots'][1], {'rank': 2, 'item': prefix + '02', 'source': source})
            self.assertNotIn('80000', str(case))

    def test_multiple_truth_items_and_shared_items_keep_aliases_and_ranks(self):
        case = encode_case('A', '10', {'11', '12'}, {
            'browse': [('10', 'popular_browse'), ('12', 'co_browse'), ('11', 'popular_browse')],
            'cart_fill': [('11', 'co_add'), ('20', 'popular_cart')],
        })
        self.assertEqual(case['targets'], ['A02', 'A03'])
        self.assertEqual(case['browse']['slots'][0]['item'], case['seed'])
        self.assertEqual(case['browse']['slots'][2]['item'], case['cart_fill']['slots'][0]['item'])
        self.assertEqual((case['browse']['hit_rank'], case['cart_fill']['hit_rank']), (2, 1))

    def test_uses_first_popular_cart_hit_when_no_direct_cart_hit_exists(self):
        annotations = {
            '1': {'browse': [('2', 'co_browse')], 'cart_fill': [('3', 'popular_cart')]},
            '4': {'browse': [('3', 'popular_browse')], 'cart_fill': [('2', 'popular_cart')]},
            '5': {'browse': [('5', 'popular_browse')], 'cart_fill': [('2', 'popular_cart')]},
        }
        examples = {'browse_only': [('1', {'2'}, ('2',), ('3',))],
                    'cart_only': [('4', {'2'}, ('3',), ('2',)), ('5', {'2'}, ('5',), ('2',))]}
        case = select_cases(examples, annotations.__getitem__)['cart_only']
        self.assertNotEqual(case['browse']['slots'][0]['item'], case['seed'])
        self.assertEqual(case['cart_fill']['slots'][0]['source'], 'popular_cart')
        examples['cart_only'][0] = ('4', {'2'}, ('3',), ('9',))
        with self.assertRaisesRegex(ValueError, 'annotated product lists'):
            select_cases(examples, annotations.__getitem__)


if __name__ == '__main__':
    unittest.main()
