from contextlib import closing
import sqlite3
import unittest

from scripts.c1_demo_replay import utc_time
from scripts.rebuild_browse_acceptance_inputs import AUGUST
from scripts.rebuild_browse_replays import recency_time


class TestOriginalRecencyClock(unittest.TestCase):
    def test_uses_newest_legal_basket_with_numeric_item_tie_break(self):
        start, when = AUGUST[0], AUGUST[0] + 100
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE history(v TEXT,t INTEGER,items TEXT)")
            db.executemany("INSERT INTO history VALUES (?,?,?)", [
                ("1", start, "[8]"), ("1", when - 2, "[10,2]"), ("1", when, "[77]"),
                ("1", when + 1, "[4]"), ("2", when, "[8]"),
            ])
            first_seen = {2: start - 1, 4: start - 1, 8: start - 1, 10: start - 1, 77: when}
            self.assertEqual(recency_time(db, first_seen, 1, start, when, 2), utc_time(when - 2))
            with self.assertRaisesRegex(ValueError, "observed history"):
                recency_time(db, first_seen, 1, start, when, 10)


if __name__ == "__main__":
    unittest.main()
