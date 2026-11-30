import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.c1_demo_model import C1DemoModel
from scripts.evaluate_returning_product_page_misses import (
    BELOW_TEN, NO_LIST, NO_PAIR, REPEAT, classify_miss,
)


class ProductPageMissTests(unittest.TestCase):
    def test_only_the_repeat_takes_precedence_over_unknown_seed(self):
        self.assertEqual(classify_miss("1", {"1"}, (), None, None), (REPEAT, None, None))
        self.assertEqual(classify_miss("1", {"1", "4"}, (), None, None), (NO_LIST, None, None))

    def test_best_of_tied_targets_with_pair_and_coverage_of_unpaired_targets(self):
        neighbors = [str(i) for i in range(2, 54)]
        ranks = {item: index for index, item in enumerate(neighbors, 1)}
        def classify(targets):
            return classify_miss("1", targets, neighbors[:10], lambda _: ranks, {"1", "60"}.__contains__)

        self.assertEqual(classify({"1", "99", "12", "53"}), (BELOW_TEN, None, 11))
        self.assertEqual(classify({"1", "60", "99"}), (NO_PAIR, "at_least_one_target_in_catalog", None))
        self.assertEqual(classify({"1", "99"}), (NO_PAIR, "all_targets_outside_catalog", None))
        with self.assertRaisesRegex(ValueError, "first ten"):
            classify({"11"})
        with self.assertRaisesRegex(ValueError, "disagrees"):
            classify_miss("1", {"53"}, neighbors[1:11], lambda _: ranks, None)

    def test_positive_training_ranks_include_both_edge_directions_and_numeric_ties(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "edges.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE edges (a TEXT, b TEXT, n INTEGER)")
                db.executemany("INSERT INTO edges VALUES (?,?,?)",
                               [("1","5",2), ("5","12",2), ("5","3",2), ("5","4",3)])
                db.commit()
            views = {"1":10, "5":4, "12":30, "3":30, "4":5}
            model = C1DemoModel(path, dict.fromkeys(views, 4), views)
            self.assertEqual(model.ranked_pairs("5"), [("4",3), ("3",2), ("12",2), ("1",2)])
            items = [r["item_id"] for r in model.recommend("5")["recommendations"]]
            self.assertEqual(items[:4], ["4","3","12","1"])


if __name__ == "__main__":
    unittest.main()
