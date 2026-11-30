import csv
import io
import unittest

from scripts.evaluate_returning_product_page_fill_selection_distribution import ItemCounts, MONTHS, make_tables, summarize


class FillSelectionTests(unittest.TestCase):
    def test_counts_distinguish_an_inserted_match_from_a_new_list_hit(self):
        counts = ItemCounts()
        for observation in [(True, None, 10), (True, 3, 3), (False, 10, None), (False, 2, 2)]:
            counts.add(*observation)
        self.assertEqual(counts, ItemCounts(4, 2, 1, 1))

    def test_shared_aliases_ties_and_scope_specific_zero_hits(self):
        july, august = MONTHS
        monthly = {july: {'3': ItemCounts(2), '10': ItemCounts(3, 1, 1), '15': ItemCounts(3), '7': ItemCounts(1)},
                   august: {'3': ItemCounts(2, 1, 1), '7': ItemCounts(1), '90': ItemCounts(2, 1)}}
        stats, detail, aliases = make_tables(monthly, {'2', '3', '10', '12'})
        self.assertEqual(aliases, {'2': 'P01', '3': 'P02', '10': 'P03', '12': 'P04',
                                   '7': 'S001', '15': 'S002', '90': 'S003'})
        j = stats['months'][july]
        self.assertEqual(j['most_selected_items'], ['P03', 'S002'])
        self.assertEqual(j['concentration']['3']['selected'], 8)
        self.assertEqual(j['repeat_selected_items_without_hits'], 2)
        self.assertEqual(j['repeat_selections_without_hits'], 5)
        self.assertEqual(stats['months'][august]['repeat_selections_without_hits'], 0)
        pooled = stats['pooled_visitor_months']
        self.assertEqual(stats['selected_items_in_both_months'], 2)
        self.assertEqual(pooled['selected'], 14)
        self.assertEqual(pooled['most_selected_items'], ['P02'])
        self.assertEqual(pooled['most_selected_items_without_hit'], ['S002'])
        self.assertEqual(pooled['repeat_selections_without_hits'], 5)
        self.assertEqual(pooled['concentration']['10']['share'], 1.0)
        rows = list(csv.DictReader(io.StringIO(detail.decode())))
        self.assertEqual([r['item'] for r in rows], ['P02','P03','S002','S001','S003'])
        self.assertEqual([rows[0][key] for key in ['july_selected','august_selected','pooled_inserted_hits']],
                         ['2','2','1'])

    def test_empty_scope_has_no_leaders_and_undefined_shares(self):
        empty = summarize({})
        self.assertEqual(empty['most_selected_items'], [])
        self.assertEqual(empty['most_selected_items_without_hit'], [])
        self.assertIsNone(empty['concentration']['1']['share'])
        self.assertIsNone(empty['inserted_hit_rate'])


if __name__ == '__main__':
    unittest.main()
