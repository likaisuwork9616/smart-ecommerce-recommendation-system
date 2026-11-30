import sqlite3
import unittest
from contextlib import closing

from scripts.evaluate_august_returning_home_product_journey import (
    BASE, FRONT, SLOT, GAP_MS, WINDOWS, next_august_view, product_top_ten, score,
)


class ProductModel:
    def search(self, seed, limit):
        # A longer prefix match must not be mistaken for an exact catalog hit.
        return [{"item_id": "99999" if seed == "999" else seed}]

    def recommend(self, seed):
        if seed == "999":
            raise KeyError(seed)
        rankings = [str(n) for n in range(70, 80)]
        if seed == "90":
            return {"recommendations": [{"item_id": "11", "source": "cooccurrence"}] +
                    [{"item_id": item, "source": "popularity"} for item in rankings[:9]]}
        return {"recommendations": [{"item_id": item, "source": "cooccurrence"} for item in rankings]}


class TwoViewJourneyTests(unittest.TestCase):
    def test_next_view_includes_all_tied_targets_and_stops_at_month_end(self):
        start, end = WINDOWS["validation"]
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE qualified (v TEXT, t INTEGER, i TEXT, e TEXT, role TEXT)")
            db.executemany("INSERT INTO qualified VALUES ('a',?,?,?,?)", [
                (start, "1", "view", "validation"), (start, "1", "view", "validation"),
                (start+1, "2", "addtocart", "validation"), (start+1, "3", "view", "other"),
                (start+2, "1", "view", "validation"), (start+2, "4", "view", "validation"),
                (start+2, "4", "view", "validation"), (end, "5", "view", "validation"),
            ])
            self.assertEqual(next_august_view(db, "a", start), (start+2, {"1", "4"}))
            self.assertIsNone(next_august_view(db, "a", start+2))
            with self.assertRaises(ValueError):
                next_august_view(db, "a", end)

    def test_partition_common_product_page_and_paired_rank_one_and_ten(self):
        popular = list(map(str, range(1, 11)))
        first = {name: {item} for name, item in (
            ("gained", "90"), ("lost", "10"), ("old_first", "11"), ("both", "1"),
            ("unknown", "999"), ("repeat", "10"), ("single", "1"), ("late", "1"))}
        first["ambiguous"] = {"1", "2"}
        visitors = [(v, "returning", "90", 100, targets) for v, targets in sorted(first.items())]
        def successor(v, t):
            self.assertNotEqual(v, "ambiguous")
            if v == "single":
                return None
            if v == "late":
                return t + GAP_MS + 1, {"70"}
            if v == "repeat":
                return t + 1, {"10"}
            return t + GAP_MS, {"70", "81"}
        result = score(visitors, popular, ProductModel(), successor)
        self.assertEqual(result["cohort_partition"], {"multiple_first_items": 1, "no_later_august_view": 1,
                         "next_view_after_30_minutes": 1, "eligible_two_view_visitors": 6})
        detail = result["product_page"]
        self.assertEqual([detail[k] for k in ("with_top_ten","outside_training_catalog","hits_at_10",
                                              "multiple_next_items","repeat_only_next_view")], [5,1,4,5,1])
        base, slot, front = (result["homepage_arms"][arm] for arm in (BASE, SLOT, FRONT))
        self.assertEqual((base["first_hits_at_10"], base["both_hits_at_10"]), (3, 2))
        self.assertEqual((front["first_hits_at_10"], front["both_hits_at_10"]), (3, 3))
        self.assertEqual((base["second_hit_rate_given_first_hit_at_10"], front["both_hit_rate_at_10"]), (2/3, 3/6))
        self.assertEqual((slot["first_at_1_and_second_at_10"], front["first_at_1_and_second_at_10"]), (1,1))
        self.assertEqual(result["joint_top_ten_candidate_vs_original_popularity"],
                         {"both":1, "candidate_only_gained":2, "baseline_only_lost":1, "neither":2, "net":1})
        self.assertEqual(result["first_at_one_and_second_at_ten_promotion_vs_original_co_browse_slot"],
                         {"both":0, "candidate_only_gained":1, "baseline_only_lost":1, "neither":4, "net":0})

    def test_trained_product_model_failure_is_not_a_catalog_miss(self):
        class BrokenModel(ProductModel):
            def recommend(self, seed):
                raise KeyError("broken model field")
        with self.assertRaisesRegex(KeyError, "broken model field"):
            product_top_ten(BrokenModel(), "2")
        self.assertEqual(product_top_ten(BrokenModel(), "999"), ())

    def test_return_to_untrained_prior_counts_as_home_hit_and_product_miss(self):
        visitors = [("a", "returning", "999", 100, {"999"})]
        result = score(visitors, list(map(str, range(1, 11))), ProductModel(), lambda v, t: (t+1, {"70"}))
        self.assertEqual(result["cohort_partition"]["eligible_two_view_visitors"], 1)
        self.assertEqual(result["product_page"]["outside_training_catalog"], 1)
        self.assertEqual(result["product_page"]["hits_at_10"], 0)
        self.assertEqual(result["homepage_arms"][FRONT]["first_hits_at_1"], 1)
        self.assertEqual(result["homepage_arms"][FRONT]["both_hits_at_10"], 0)
        self.assertEqual(result["homepage_arms"][FRONT]["second_hit_rate_given_first_hit_at_10"], 0)
        self.assertIsNone(result["homepage_arms"][BASE]["second_hit_rate_given_first_hit_at_10"])


if __name__ == "__main__":
    unittest.main()
