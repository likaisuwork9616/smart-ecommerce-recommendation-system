from collections import Counter
import unittest

from scripts.audit_product_page_catalog_coverage import ProductOpportunities, head
from scripts.score_product_page_category_development import CATEGORY, DIRECT, GLOBAL


class ProductOpportunityTests(unittest.TestCase):
    def test_cutoff_counts_one_tied_item_and_sums_do_not_depend_on_identity(self):
        a = head(Counter({'x': 5, 'y': 3, 'z': 3}), 2)
        b = head(Counter({'z': 3, 'y': 3, 'x': 5}), 2)
        self.assertEqual(a, b)
        self.assertEqual((a['slot_occurrences'], a['cutoff_occurrences_per_item'], a['items_tied_at_cutoff']), (8, 3, 2))
        self.assertIsNone(head(Counter(), 10)['share_of_slots'])

    def test_product_scope_differs_from_input_seed_scope_and_source_sets_overlap(self):
        audit = ProductOpportunities()
        for warm, last in [(False, '20'), (True, '21')]:
            baseline = [(str(i), DIRECT if i == 1 and warm else GLOBAL) for i in range(1, 11)]
            candidate = [(str(i), DIRECT if i == 1 and warm else CATEGORY) for i in range(1, 10)] + [(last, GLOBAL)]
            audit.observe({'seed': '100' if warm else '101', 'temperature': 'warm' if warm else 'cold',
                           'baseline': baseline, 'candidate': candidate})
        result = audit.report(25)
        self.assertEqual(result['distinct_input_seeds'], 2)
        self.assertEqual(result['distinct_product_overlap'], {'G_only': 1, 'W_only': 2, 'both': 9, 'union': 12})
        baseline, candidate = result['arms']['G'], result['arms']['W']
        self.assertEqual((baseline['top_10']['slot_occurrences'], candidate['top_10']['slot_occurrences']), (20, 19))
        self.assertEqual((candidate['fraction_of_training_catalog_ever_ranked'], candidate['top_100']['share_of_slots']), (11/25, 1))
        self.assertEqual(candidate['by_source'][DIRECT], baseline['by_source'][DIRECT])
        self.assertEqual(sum(v['slot_occurrences'] for v in candidate['by_source'].values()), 20)
