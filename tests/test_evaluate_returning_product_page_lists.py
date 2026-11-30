import unittest

from scripts.evaluate_returning_product_page_lists import summarize, visit


class FixedHomepageProductTests(unittest.TestCase):
    def test_same_observed_product_with_out_of_catalog_and_self_exclusion(self):
        popularity = list("abcdefghijk")
        candidate = ["z", *popularity[:9]]
        def shared(_):
            return {"z"}

        visits = [
            visit("1", "b", {"z"}, 1, candidate, popularity, shared),
            visit("2", "j", {"j"}, 7, candidate, popularity, shared),
            visit("3", "c", {"c", "z"}, None, candidate, popularity, shared),
            visit("4", "j", {"k"}, 1, candidate, popularity, shared),
            visit("5", "absent", {"a"}, 1, (), popularity, shared),
        ]
        self.assertEqual(visits[0].candidate_hit_source, "co_browse")
        self.assertTrue(visits[2].popular_hit)
        self.assertEqual(visits[2].candidate_hit_source, "co_browse")
        self.assertFalse(visits[1].other_popular_hit)
        self.assertTrue(visits[3].other_popular_hit)
        self.assertFalse(visits[4].popular_hit)

        all_visitors = summarize(visits, None)
        self.assertEqual((all_visitors["popular_hits"], all_visitors["co_browse_hits"]), (2, 2))
        self.assertEqual(all_visitors["candidate_only_first_matching_seat_source"],
                         {"co_browse": 1, "popularity_fill": 0})
        home_top_ten = summarize(visits, 10)
        self.assertEqual(home_top_ten["paired_changes"],
                         {"both": 0, "candidate_only_gained": 1, "baseline_only_lost": 1, "neither": 3, "net": 0})
        first = summarize(visits, 1)
        self.assertEqual(first["all_eligible_hit_rates"]["co_browse"], 1/5)
        self.assertEqual(first["conditional_product_hit_rates"], {"denominator": 3, "popular": 0, "co_browse": 1/3})
        self.assertEqual(first["all_eligible_paired_interval"]["visitors"], 5)
        self.assertEqual(first["popularity_excluding_current_item"]["paired_changes"]["baseline_only_lost"], 1)

    def test_highest_matching_seat_marks_popular_fill_and_preserves_multi_item_target(self):
        popularity = list("abcdefghijk")
        row = visit("1", "p", {"z", "a"}, None, popularity[:10], popularity, lambda _: set())
        self.assertEqual(row.candidate_hit_source, "popularity_fill")
        first = summarize([row], 1)
        self.assertEqual(first["eligible_visitors"], 1)
        self.assertEqual(first["conditional_product_hit_rates"],
                         {"denominator": 0, "popular": None, "co_browse": None})
        self.assertEqual(first["all_eligible_hit_rates"]["co_browse"], 0)
        with self.assertRaisesRegex(ValueError, "training pair"):
            visit("2", "p", {"z"}, 1, ["z", *popularity[:9]], popularity, lambda _: set())


if __name__ == "__main__":
    unittest.main()
