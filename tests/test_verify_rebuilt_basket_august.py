from contextlib import closing
import csv
from io import BytesIO, StringIO
import sqlite3
import unittest
from zipfile import ZipFile

from api.rebuilt_index import EVENT_HEADER
from scripts.evaluate_cart_recommendations import GAP_MS, WINDOWS
from scripts.verify_rebuilt_basket_august import cart_queries, load_august, purchase_queries


START, END = WINDOWS["validation"]


def archive(rows):
    csv_data = StringIO(newline="")
    csv.writer(csv_data).writerows([EVENT_HEADER, *rows])
    data = BytesIO()
    with ZipFile(data, "w") as package:
        package.writestr("events.csv", csv_data.getvalue())
    return data


class TestRebuiltAugustBasketEvents(unittest.TestCase):
    def test_only_canonical_august_events_enter_validation(self):
        outside = [(START - 1, "ignored", "future", "ignored", ""), (END, "ignored", "future", "ignored", "")]
        view = (START, "1", "view", "2", "")
        transaction = (END - 1, "1", "transaction", "2", "6")
        with closing(sqlite3.connect(":memory:")) as db:
            self.assertEqual(load_august(db, archive([*outside, view, transaction, view])), 2)
            self.assertEqual(db.execute("SELECT t,e,role FROM qualified ORDER BY t").fetchall(), [
                (START, "view", "validation"), (END - 1, "transaction", "validation"),
            ])

    def test_malformed_event_in_august_is_refused(self):
        with closing(sqlite3.connect(":memory:")) as db:
            with self.assertRaisesRegex(ValueError, "Invalid August event"):
                load_august(db, archive([(START, "1", "transaction", "2", "")]))

    def test_cart_uses_strictly_later_timestamp_and_view_activity_can_bridge(self):
        next_add = START + GAP_MS + 1
        after_gap = next_add + GAP_MS + 1
        records = [
            ("2", START, "addtocart", "2"), ("2", START, "addtocart", "9"),
            ("2", START + GAP_MS, "view", "1"),
            ("2", next_add, "addtocart", "2"), ("2", next_add, "addtocart", "3"),
            ("2", after_gap, "addtocart", "10"),
        ]
        result = list(cart_queries(records))
        self.assertEqual([row["key"] for row in result], [
            [2, START, 2], [2, START, 9], [2, next_add, 2], [2, next_add, 3], [2, after_gap, 10],
        ])
        self.assertEqual([row["targets"] for row in result], [[3], [2, 3], None, None, None])
        self.assertEqual([row["through_ms"] for row in result], [next_add, next_add, next_add, next_add, after_gap])

    def test_purchase_uses_the_whole_transaction_period_with_items_counted_once(self):
        result = list(purchase_queries([
            ("1", "9", "10", START + 2), ("1", "9", "10", START + 9), ("1", "9", "2", START + 3),
            ("2", "9", "8", START + 5),
        ]))
        self.assertEqual(result, [
            {"key": [1, 9, 2], "query_ms": START + 2, "through_ms": START + 9, "targets": [10]},
            {"key": [1, 9, 10], "query_ms": START + 2, "through_ms": START + 9, "targets": [2]},
            {"key": [2, 9, 8], "query_ms": START + 5, "through_ms": START + 5, "targets": None},
        ])


if __name__ == "__main__":
    unittest.main()
