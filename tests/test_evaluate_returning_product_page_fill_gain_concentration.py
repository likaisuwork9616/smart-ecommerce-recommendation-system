import unittest
from collections import Counter

from scripts.evaluate_returning_product_page_fill_gain_concentration import MONTHS, describe


class GainConcentrationTests(unittest.TestCase):
    def test_shared_target_aliases_repeated_seed_pairs_and_tied_leaders(self):
        july, august = MONTHS
        stats = describe({july: Counter({("2", "12"): 2, ("3", "12"): 1, ("12", "30"): 3}),
                          august: Counter({("2", "12"): 1, ("2", "30"): 1,
                                           ("3", "40"): 1, ("3", "50"): 1})})
        j = stats["months"][july]
        self.assertEqual(j["number_of_targets_by_gain_count"], {"3": 2})
        self.assertEqual(j["largest_target_share"], 0.5)
        self.assertEqual(j["leading_targets"], ["P03", "P04"])
        self.assertEqual(stats["targets_present_in_both_months"], j["leading_targets"])
        first = stats["targets"][0]
        self.assertEqual(first, {"target": "P03", "gains_by_month": {july: 3, august: 1},
                                 "seed_gain_counts_by_month": {july: {"P01": 2, "P02": 1}, august: {"P01": 1}}})
        a = stats["months"][august]
        self.assertEqual(len(a["leading_targets"]), 4)
        self.assertEqual(a["top_three_target_gains"], 3)
        self.assertEqual(a["top_three_target_share"], 0.75)
        both = stats["pooled_visitor_months"]
        self.assertEqual(both["number_of_targets_by_gain_count"], {"1": 2, "4": 2})
        self.assertEqual((both["gains"], both["distinct_seed_items"], both["distinct_seed_target_pairs"],
                          both["largest_pair_gains"]), (10, 3, 6, 3))

    def test_empty_month_reports_undefined_shares_and_no_overlap(self):
        july, august = MONTHS
        stats = describe({july: Counter({("20", "100"): 2}), august: Counter()})
        empty = stats["months"][august]
        self.assertIsNone(empty["largest_target_share"])
        self.assertIsNone(empty["top_three_target_share"])
        self.assertEqual(empty["leading_targets"], [])
        self.assertEqual(empty["largest_pair_gains"], 0)
        self.assertEqual(stats["targets_present_in_both_months"], [])
        self.assertEqual(stats["months"][july]["top_three_target_share"], 1.0)


if __name__ == "__main__":
    unittest.main()
