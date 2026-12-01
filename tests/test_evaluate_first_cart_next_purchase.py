import sqlite3
import unittest

from scripts.evaluate_first_cart_next_purchase import (
    ARMS, GAP_MS, MONTHS, Observation, frozen_lists, observations, raw_roster, score,
)


class FirstCartNextTransactionTests(unittest.TestCase):
    def setUp(self):
        self.start, self.end = MONTHS["2015-08"][1:]

    def test_strictly_later_order_and_complete_multi_item_targets(self):
        t = self.start + 5
        rows = [("1", t - 1, "transaction", "90", "10"),
                ("1", t, "addtocart", "5", ""), ("1", t, "addtocart", "5", ""),
                ("1", t, "transaction", "91", "11"), ("1", t + 1, "transaction", "91", "10"),
                ("1", t + 2, "transaction", "93", "11"), ("1", t + 3, "addtocart", "6", ""),
                ("1", t + 4, "transaction", "21", "12"), ("1", t + 6, "transaction", "5", "12"),
                ("1", t + 7, "transaction", "9", "12"), ("1", t + 7, "transaction", "21", "12"),
                ("1", t + 10, "transaction", "50", "13")]
        [r] = list(observations(rows, self.end))
        self.assertEqual(r, Observation("1", t, ("5",), "seed_and_other", t + 4, ("12",), t + 7, ("5", "9", "21")))

    def test_maturity_first_basket_and_order_boundary(self):
        t = self.start
        rows = [("1", t, "addtocart", "5", ""), ("1", t, "addtocart", "6", ""),
                ("1", t + 1, "addtocart", "7", ""),
                ("2", self.end - GAP_MS, "addtocart", "4", ""),
                ("3", t, "addtocart", "8", ""), ("3", t + GAP_MS, "transaction", "9", "4"),
                ("4", t, "addtocart", "8", ""), ("4", t + GAP_MS + 1, "transaction", "9", "2"),
                ("5", self.end - GAP_MS - 1, "addtocart", "1", ""),
                ("5", self.end - 1, "transaction", "1", "7")]
        self.assertEqual([o.outcome for o in observations(rows, self.end)],
                         ["multiple_first_cart_items", "incomplete_follow_up", "other_only",
                          "no_next_transaction", "only_seed"])

    def test_neither_tied_nor_partial_transactions_are_combined_or_skipped_in_favor_of_a_later_order(self):
        t = self.start
        rows = [("1", t, "addtocart", "4", ""), ("1", t + 1, "transaction", "8", "10"),
                ("1", t + 1, "transaction", "9", "11"), ("1", t + 2, "transaction", "6", "12"),
                ("2", t, "addtocart", "4", ""), ("2", t + 1, "transaction", "8", "20"),
                ("2", t + 2, "transaction", "5", "21"), ("2", t + GAP_MS + 1, "transaction", "9", "20")]
        a, b = observations(rows, self.end)
        self.assertEqual((a.outcome, a.orders, a.purchased), ("tied_first_transactions", ("10", "11"), ()))
        self.assertEqual((b.outcome, b.orders, b.last_line_time, b.purchased),
                         ("transaction_extends_past_horizon", ("20",), t + GAP_MS + 1, ()))

    def test_three_arms_score_all_other_items_and_keep_unserved_seeds_in_the_denominator(self):
        t = self.start
        records = [
            Observation("1", t, ("99",), "seed_and_other", t + 2, ("50",), t + 3, ("2", "12", "99")),
            Observation("2", t, ("99",), "other_only", t + 1, ("51",), t + 1, ("10",)),
            Observation("3", t, ("90",), "other_only", t + 3, ("52",), t + 3, ("12",)),
            Observation("4", t, ("99",), "only_seed", t + 1, ("53",), t + 1, ("99",)),
            Observation("5", t, ("99",), "no_next_transaction"),
        ]
        pop = tuple(map(str, range(1, 11)))
        buy = ("12", *pop[:-1])
        cart = ("20", *pop[:-1])
        rankings = lambda seed: (pop, buy, cart) if seed == "99" else ((), (), ())
        data = score(records, rankings, purchase_items={"10", "12"}, cart_items={"12"})
        self.assertEqual((data["eligible_first_carts"], data["with_other_purchased_items"]), (5, 3))
        self.assertEqual([(data["arms"][arm]["all_eligible_with_ten"], data["arms"][arm]["scorable_with_ten"])
                          for arm in ARMS], [(4, 2)] * 3)
        self.assertEqual([data["arms"][arm]["hits_at_10"] for arm in ARMS], [2, 1, 1])
        self.assertEqual(data["arms"]["purchase_fill"]["first_hit_counts"][0], 1)
        self.assertEqual(data["paired"]["purchase_fill_vs_popular_purchase"]["baseline_only_lost"], 1)
        self.assertEqual(data["target_reach"]["no_other_target_in_cart_training"], 1)
        self.assertEqual(data["composition"]["seed_and_other"]["queries"], 1)

    def test_no_labeled_visitors_null_metrics_and_reject_invalid_rankings(self):
        no_order = Observation("1", self.start, ("99",), "no_next_transaction")
        data = score([no_order], lambda _: ((), (), ()), purchase_items=set(), cart_items=set())
        self.assertIsNone(data["arms"]["cart_fill"]["hr_at_10"])
        self.assertIsNone(data["paired"]["cart_fill_vs_popular_purchase"]["visitor_bootstrap"])
        for arms in (((), ("1",), ()), (("2",) * 10,) * 3, (tuple(map(str, range(90, 100))),) * 3):
            with self.assertRaises(ValueError):
                score([no_order], lambda _: arms, purchase_items=set(), cart_items=set())

    def test_sql_roster_reconstructs_independently_deduplicated_first_baskets_and_month_scope(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE raw(v TEXT,t INTEGER,e TEXT,i TEXT,x TEXT,role TEXT,bad TEXT)")
        t = self.start
        rows = [("1", t, "addtocart", "3", ""), ("1", t, "addtocart", "3", ""),
                ("1", t + 2, "transaction", "3", "4"), ("1", t + 2, "transaction", "11", "4"),
                ("2", t, "addtocart", "3", ""), ("2", t, "addtocart", "4", ""),
                ("3", t, "addtocart", "5", ""), ("3", t + 1, "transaction", "3", "7"),
                ("3", t + 1, "transaction", "5", "8"), ("4", self.end - GAP_MS, "addtocart", "7", "")]
        db.executemany("INSERT INTO raw VALUES(?,?,?,?,?,?,?)", [(*r, "validation", "") for r in rows])
        db.execute("INSERT INTO raw VALUES(?,?,?,?,?,?,?)", ("5", self.end, "addtocart", "1", "", "test", ""))
        db.execute("INSERT INTO raw VALUES(?,?,?,?,?,?,?)", ("5", t, "addtocart", "1", "", "validation", "invalid"))
        observed = score(observations(rows, self.end), lambda _: ((), (), ()), purchase_items=set(), cart_items=set())
        self.assertEqual(raw_roster(db, MONTHS["2015-08"]), observed["roster"])
        with self.assertRaisesRegex(ValueError, "July or August"):
            raw_roster(None, ("test", self.end, self.end + GAP_MS))
        with self.assertRaisesRegex(ValueError, "July or August"):
            frozen_lists(None, "2015-08", self.end)


if __name__ == "__main__":
    unittest.main()
