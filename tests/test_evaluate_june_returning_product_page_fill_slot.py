from contextlib import closing
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_august_returning_home_product_journey import JOURNEY_MONTHS, next_development_view
from scripts.evaluate_june_returning_product_page_fill_slot import check_raw_partition, score_month


class JuneFillSlotTests(unittest.TestCase):
    def test_june_query_and_independent_denominators_respect_clock_role_and_ties(self):
        _, start, end = JOURNEY_MONTHS["june"]
        warmup, train = (start - 2, start - 1), (start - 1, start)
        windows = {"warmup": warmup, "train": train, "validation": (start, end)}
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE raw (v TEXT,t INTEGER,i TEXT,e TEXT,role TEXT,bad TEXT)")
            history = [(v, warmup[0], "1", "addtocart", "warmup", "") for v in ("a", "b", "c", "d")]
            june = [(v, start, "1", "view", "train", "") for v in ("a", "b", "c", "d", "new")]
            rows = history + june + [
                ("a", start, "1", "view", "train", ""),  # duplicate item at the first time
                ("a", start, "2", "view", "train", ""),
                ("b", end, "2", "view", "train", ""),
                ("c", start + GAP_MS + 1, "2", "view", "train", ""),
                ("d", start + 1, "7", "view", "validation", ""),
                ("d", start + 2, "7", "view", "train", "bad"),
                ("d", start + GAP_MS, "2", "view", "train", ""),
                ("d", start + GAP_MS, "3", "view", "train", ""),
            ]
            db.executemany("INSERT INTO raw VALUES (?,?,?,?,?,?)", rows)
            db.execute("CREATE VIEW qualified AS SELECT DISTINCT * FROM raw WHERE bad=''")
            self.assertEqual(next_development_view(db, "d", start, "june"), (start + GAP_MS, {"2", "3"}))
            self.assertIsNone(next_development_view(db, "b", start, "june"))
            with self.assertRaises(ValueError):
                next_development_view(db, "b", end, "june")
            counts = dict.fromkeys(("multiple_first_items", "no_later_june_view", "next_view_after_30_minutes",
                                    "eligible_two_view_visitors"), 1)
            check_raw_partition(db, windows, counts)
            counts["eligible_two_view_visitors"] = 2
            with self.assertRaises(ValueError):
                check_raw_partition(db, windows, counts)

    def test_only_changed_fill_can_gain_or_lose_at_tenth(self):
        original = tuple(map(str, range(1, 11)))
        graph = {"100": [("2", 1)], "2": [("100", 1), ("20", 1)], "200": [("10", 1)]}
        model = SimpleNamespace(neighbors=graph, p0={"20": 1})
        cases = {
            "a": ("100", {"20"}), "b": ("100", {"10"}), "c": ("100", {"3", "20"}),
            "d": ("100", {"100"}), "e": ("200", {"10"}), "f": ("300", {"30"}), "g": ("999", {"4"}),
        }
        visitors = [(who, "seen_in_train", None, 0, {seed}) for who, (seed, _) in cases.items()]
        with patch("scripts.evaluate_june_returning_product_page_fill_slot.july_product_top_ten",
                   side_effect=lambda _, seed: () if seed == "999" else original):
            result = score_month(visitors, list(original), model, lambda who, first: (first + 1, cases[who][1]))
        self.assertEqual(result["slot_actions"], {
            "outside_training_catalog": 1, "kept_direct_tenth": 1,
            "replaced_popularity_fill": 4, "no_candidate_for_popularity_fill": 1,
        })
        self.assertEqual(result["with_top_ten_on_both_arms"], 6)
        self.assertEqual((result["baseline"]["hit_queries"], result["candidate"]["hit_queries"]), (3, 3))
        paired = result["paired_vs_baseline"]
        self.assertEqual((paired["candidate_only_gained"], paired["baseline_only_lost"], paired["net"]), (1, 1, 0))
        self.assertEqual(result["paired_hit_rate_interval"]["visitors"], 7)


if __name__ == "__main__":
    unittest.main()
