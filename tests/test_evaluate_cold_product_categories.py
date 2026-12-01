from contextlib import closing
import sqlite3
import unittest

from scripts.evaluate_cold_product_categories import category_as_of, fallback_lists, score_cold, training_catalog


class ColdCategoryTests(unittest.TestCase):
    def test_strict_prior_snapshot_and_unknown_latest_never_revive_old_values(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER)")
            db.executemany("INSERT INTO versions VALUES ('10','categoryid',?,?,?,?)", [
                (2, "known", "11", 0), (3, "conflict", None, 0), (4, "known", "77", 1),
                (5, "invalid", None, 0), (6, "known", "9", 0),
            ])
            self.assertEqual(category_as_of(db, "10", 2), (None, "no_prior_version", None))
            self.assertEqual(category_as_of(db, "10", 3), ("11", "known", 2))
            self.assertEqual(category_as_of(db, "10", 4), (None, "conflict", 3))
            self.assertEqual(category_as_of(db, "10", 5), (None, "orphan", 4))
            self.assertEqual(category_as_of(db, "10", 6), (None, "invalid", 5))
            self.assertEqual(category_as_of(db, "10", 7), ("9", "known", 6))

    def test_only_training_views_count_and_candidate_categories_freeze_at_the_month_boundary(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER)")
            db.execute("CREATE TABLE qualified(i TEXT,t INTEGER,e TEXT,role TEXT)")
            db.executemany("INSERT INTO qualified VALUES (?,?,?,?)", [
                ("12", 1, "view", "train"), ("12", 3, "view", "train"), ("9", 1, "view", "train"),
                ("8", 1, "view", "train"), ("2", 10, "view", "train"), ("3", 1, "addtocart", "train"),
                ("7", 1, "view", "validation"), ("4", 0, "view", "train"),
            ])
            db.executemany("INSERT INTO versions VALUES (?,'categoryid',?,'known',?,0)", [
                ("8", 0, "3"), ("9", 9, "3"), ("9", 10, "7"), ("12", 10, "3"),
            ])
            items, popular, by_category, training = training_catalog(db, (1, 10))
        self.assertEqual(items, {"12": None, "8": "3", "9": "3"})
        self.assertEqual(popular, ["12", "8", "9"])
        self.assertEqual(by_category["3"], ["8", "9"])
        self.assertEqual(training["qualified_view_events"], 4)
        self.assertEqual(fallback_lists("8", "3", popular, by_category), (("12", "9"), ("9", "12"), 1))
        self.assertEqual(fallback_lists("90", None, popular, by_category), (tuple(popular), tuple(popular), 0))

    def test_all_cold_targets_remain_in_denominator_and_sources_and_pairing_reconcile(self):
        items = {str(i): ("X" if i > 12 else "Y") for i in range(1, 15)}
        popular = list(map(str, range(1, 12)))
        by_category = {"X": ["13", "14"], "Y": popular}
        rows = [
            ("a", 20, "90", {"13"}), ("b", 20, "91", {"10"}), ("c", 20, "92", {"2"}),
            ("d", 20, "93", {"93"}), ("e", 20, "94", {"999"}), ("f", 20, "95", {"13", "10"}),
            ("g", 20, "96", {"1"}),
        ]

        def query_category(seed, _):
            if seed in ("92", "94"):
                return None, "no_prior_version", None
            return ("Z" if seed == "96" else "X"), "known", 8

        data = score_cold(rows, items, popular, by_category, query_category)
        self.assertEqual((data["cold_visitors"], data["known_query_categories"], data["same_category_candidates_available"]),
                         (7, 5, 4))
        self.assertEqual(data["target_partition"], {
            "at_least_one_other_training_item": 5, "other_items_all_outside_training": 1, "repeat_only": 1,
        })
        self.assertEqual(data["with_reachable_same_category_target"], 2)
        self.assertEqual(data["category_first_hit_source"], {"same_category": 2, "global_fill": 2})
        self.assertEqual(data["coverages"]["category_then_global"], {"any": 7, "full_ten": 7})
        pair = data["comparisons"]["category_vs_global"]
        self.assertEqual((pair["candidate_only_gained"], pair["baseline_only_lost"], pair["net_hits"]), (1, 1, 0))
        self.assertEqual(pair["visitor_bootstrap"]["visitors"], 7)
        empty = score_cold([], {}, [], {}, query_category)
        self.assertIsNone(empty["comparisons"]["category_vs_global"]["visitor_bootstrap"])


if __name__ == "__main__":
    unittest.main()
