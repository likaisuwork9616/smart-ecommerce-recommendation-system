import sqlite3
import unittest
from contextlib import closing

from scripts.evaluate_august_returning_home_product_journey import JOURNEY_MONTHS, next_development_view
from scripts.evaluate_july_returning_home_product_journey import july_product_top_ten
from scripts.fit_july_returning_home import fit_model


class JulyTwoViewJourneyTests(unittest.TestCase):
    def test_next_view_reads_july_train_role_only(self):
        _, start, end = JOURNEY_MONTHS["july"]
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE qualified (v TEXT,t INTEGER,e TEXT,i TEXT,role TEXT)")
            db.executemany("INSERT INTO qualified VALUES ('a',?,?,?,?)", [
                (start, "view", "1", "train"), (start + 1, "view", "2", "validation"),
                (start + 2, "addtocart", "3", "train"), (start + 3, "view", "1", "train"),
                (start + 3, "view", "4", "train"), (end, "view", "5", "train"),
                (end, "view", "6", "validation"),
            ])
            self.assertEqual(next_development_view(db, "a", start, "july"), (start + 3, {"1", "4"}))
            self.assertIsNone(next_development_view(db, "a", start + 3, "july"))
            with self.assertRaises(ValueError):
                next_development_view(db, "a", end, "july")

    def test_pre_july_product_fills_short_and_empty_lists_and_keeps_unseen_seeds_empty(self):
        _, cutoff, _ = JOURNEY_MONTHS["july"]
        first = cutoff - 100
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE qualified (v TEXT,t INTEGER,e TEXT,i TEXT,role TEXT)")
            db.executemany("INSERT INTO qualified VALUES (?,?, 'view',?,'train')",
                           [(str(i), first, str(i)) for i in range(1, 14)] +
                           [("12", first + 1, "11"), ("12", first + 2, "3"),
                            ("later", cutoff, "90"), ("later", cutoff, "12")])
            popular, model, _ = fit_model(db, (first, cutoff))
        self.assertEqual(popular, ["3", "11", "1", "2", "4", "5", "6", "7", "8", "9"])
        self.assertEqual(july_product_top_ten(model, "11"),
                         ("3", "12", "11", "1", "2", "4", "5", "6", "7", "8"))
        self.assertEqual(july_product_top_ten(model, "1"), tuple(popular))
        self.assertEqual(july_product_top_ten(model, "90"), ())


if __name__ == "__main__":
    unittest.main()
