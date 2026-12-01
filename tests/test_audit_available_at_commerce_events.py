import sqlite3
import unittest

from scripts.audit_available_at_commerce_events import DAY, MONTHS, age_summary, earlier_version, score_action


class AvailabilityActionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE qualified(v TEXT,t INTEGER,i TEXT,x TEXT,role TEXT,e TEXT);
            CREATE TABLE raw(v TEXT,t INTEGER,i TEXT,x TEXT,role TEXT,e TEXT,bad TEXT);
            CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER);
        """)
        self.start, self.end = MONTHS["2015-08"][1:]

    def event(self, visitor, t, item, order, action, duplicates=0, role="validation"):
        row = (visitor, t, item, order, role, action)
        self.db.execute("INSERT INTO qualified VALUES(?,?,?,?,?,?)", row)
        self.db.executemany("INSERT INTO raw VALUES(?,?,?,?,?,?,?)", [(*row, "")] * (duplicates + 1))

    def version(self, item, t, value, state="known", orphan=0):
        self.db.execute("INSERT INTO versions VALUES(?,?,?,?,?,?)", (item, "available", t, state, value, orphan))

    def test_latest_strict_version_and_unknown_cannot_recover_older_value(self):
        t = self.start
        self.version("12", t - 2, "0")
        self.version("12", t - 1, None, "conflict")
        self.version("12", t, "1")
        self.assertEqual(earlier_version(self.db, "12", t - 2), ("unknown", None, "no_prior_version"))
        self.assertEqual(earlier_version(self.db, "12", t - 1), ("known_zero", t - 2, None))
        self.assertEqual(earlier_version(self.db, "12", t), ("unknown", t - 1, "conflict"))
        self.assertEqual(earlier_version(self.db, "12", t + 1), ("known_one", t, None))
        self.version("14", t, "unexpected")
        self.assertEqual(earlier_version(self.db, "14", t + 1), ("unknown", t, "invalid_value"))

    def test_purchase_grouping_and_sales_state_denominators(self):
        t = self.start
        self.version("12", t - 3, "0")
        self.version("13", t + 1, "1")
        self.event("8", t, "12", "3", "transaction", duplicates=1)
        self.event("8", t, "12", "4", "transaction")
        self.event("8", t, "13", "3", "transaction")
        self.event("8", t + 2, "13", "5", "transaction")
        self.event("9", t, "12", "3", "transaction")
        self.event("9", self.end, "14", "8", "transaction", role="test")
        stats = score_action(self.db, "2015-08", "transaction")
        self.assertEqual((stats["raw_events_with_valid_keys"], stats["qualified_events"],
                          stats["visitor_time_item_anchors"]), (6, 5, 4))
        self.assertEqual((stats["distinct_visitors"], stats["distinct_items"],
                          stats["distinct_visitor_transaction_pairs"], stats["anchors_with_multiple_transaction_keys"]),
                         (2, 2, 4, 1))
        self.assertEqual(stats["zero_share_of_all_anchors"], 0.5)
        self.assertEqual(stats["zero_share_of_known_anchors"], 2 / 3)
        self.assertEqual(stats["by_available"]["known_zero"]["share_of_visitors_with_this_state"], 1)
        self.assertEqual(stats["by_available"]["known_zero"]["share_of_items_with_this_state"], 0.5)
        self.assertEqual(stats["by_available"]["unknown"]["last_version_age"]["with_prior_version"], 0)
        self.assertIsNone(stats["by_available"]["unknown"]["last_version_age"]["median_days"])

    def test_cart_repeats_in_another_millisecond_and_exact_duplicates(self):
        self.event("7", self.start, "12", "", "addtocart", duplicates=2)
        self.event("7", self.start + 1, "12", "", "addtocart")
        stats = score_action(self.db, "2015-08", "addtocart")
        self.assertEqual((stats["raw_events_with_valid_keys"], stats["qualified_events"],
                          stats["visitor_time_item_anchors"]), (4, 2, 2))
        self.assertEqual(stats["unknown_reasons"], {"no_prior_version": 2})
        self.assertIsNone(stats["zero_share_of_known_anchors"])
        self.assertIsNone(stats["distinct_visitor_transaction_pairs"])

    def test_age_boundaries_and_even_median(self):
        values = age_summary([DAY, DAY + 1, 7 * DAY, 7 * DAY + 1, 30 * DAY, 30 * DAY + 1])
        self.assertEqual(list(values["buckets"].values()), [1, 2, 2, 1])
        self.assertEqual(values["median_ms"], 7 * DAY + 0.5)
        self.assertIsNone(age_summary([])["median_ms"])
        with self.assertRaises(ValueError):
            age_summary([0])

    def test_no_september_or_unexpected_action_and_raw_reconciliation(self):
        for month, action in (("2015-09", "transaction"), ("2015-08", "view")):
            with self.assertRaises(ValueError):
                score_action(None, month, action)
        self.event("7", self.start, "12", "", "addtocart")
        self.db.execute("DELETE FROM raw")
        with self.assertRaisesRegex(ValueError, "raw events"):
            score_action(self.db, "2015-08", "addtocart")


if __name__ == "__main__":
    unittest.main()
