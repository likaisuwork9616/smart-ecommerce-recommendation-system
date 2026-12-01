from contextlib import closing
import sqlite3
import unittest

from scripts.audit_development_item_funnel import DAY, GAP_MS, check_sql, elapsed_actions, summarize


class DevelopmentItemFunnelTests(unittest.TestCase):
    def test_sql_returns_both_empty_horizons_for_a_month_without_views(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE qualified(v, i, t, e, role)")
            db.execute("INSERT INTO qualified VALUES ('a', 'b', 1435708800001, 'addtocart', 'train')")
            check_sql(db, "2015-07", summarize([], 1438387200000))

    def test_only_strictly_ordered_events_count_even_with_timestamp_ties(self):
        for simultaneous in (["transaction", "addtocart"], ["addtocart", "transaction"]):
            events = [(1, "transaction"), (2, "view"), (2, "addtocart"), (2, "transaction")]
            events += [(3, action) for action in simultaneous]
            self.assertEqual(elapsed_actions(events), (2, 1, 1, None))
            self.assertEqual(elapsed_actions(events + [(4, "transaction")]), (2, 1, 1, 2))

    def test_equal_horizon_included_and_complete_day_required_for_both_horizons(self):
        end = 3 * DAY
        anchor = end - DAY - 1
        rows = [
            ("u", "a", anchor, "view"), ("u", "a", anchor + GAP_MS, "addtocart"),
            ("u", "a", anchor + DAY, "transaction"), ("u", "b", end - DAY, "view"),
            ("v", "b", 0, "view"), ("v", "b", DAY + 1, "transaction"),
        ]
        report = summarize(rows, end)
        self.assertEqual(report["eligible_visitor_item_pairs"], 2)
        self.assertEqual(report["excluded_incomplete_24_hour_followup"], 1)
        short, long = (report["horizons"][period]["visitor_item_pairs"] for period in ("30_minutes", "24_hours"))
        self.assertEqual((short["cart_after_view"], short["purchase_after_view"]), (1, 0))
        self.assertEqual((long["purchase_after_cart"], long["purchase_after_view"]), (1, 1))

    def test_items_visitors_repeated_views_and_missing_cart_are_counted_separately(self):
        rows = [
            ("a", "11", 1, "view"), ("a", "11", 2, "view"), ("a", "11", 3, "transaction"),
            ("a", "12", 1, "view"), ("a", "12", 4, "addtocart"), ("a", "12", 5, "transaction"),
            ("a", "13", 3, "addtocart"), ("b", "12", 6, "transaction"),
        ]
        report = summarize(rows, 2 * DAY)["horizons"]["24_hours"]
        pairs, people = report["visitor_item_pairs"], report["distinct_visitors"]
        self.assertEqual([pairs[k] for k in ("view", "cart_after_view", "purchase_after_view",
                                             "purchase_after_cart", "purchase_without_ordered_cart")],
                         [2, 1, 2, 1, 1])
        self.assertEqual(set(people.values()), {1})


if __name__ == "__main__":
    unittest.main()
