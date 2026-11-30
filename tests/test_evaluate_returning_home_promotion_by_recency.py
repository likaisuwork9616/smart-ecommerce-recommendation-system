from contextlib import closing
import sqlite3
import unittest

from scripts.evaluate_returning_home_promotion_by_recency import (
    last_view_before_month, recency_band, score_by_recency,
)


DAY_MS = 86_400_000
MONTH_START = 100 * DAY_MS


class OneNeighbor:
    def recommend(self, seed):
        return {"recommendations": [{"item_id": "20", "source": "cooccurrence"}]}


class PromotionByRecencyTests(unittest.TestCase):
    def test_utc_elapsed_bands_include_exact_seven_and_thirty_days(self):
        for elapsed, expected in [
            (1, "within_7_days"), (7 * DAY_MS, "within_7_days"),
            (7 * DAY_MS + 1, "over_7_to_30_days"), (30 * DAY_MS, "over_7_to_30_days"),
            (30 * DAY_MS + 1, "over_30_days"),
        ]:
            with self.subTest(elapsed=elapsed):
                self.assertEqual(recency_band(MONTH_START, MONTH_START - elapsed), expected)
        self.assertEqual(recency_band(MONTH_START, None), "no_prior_view")
        for invalid in (MONTH_START, MONTH_START + 1):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                recency_band(MONTH_START, invalid)

    def test_last_observed_view_uses_only_bounded_warmup_and_train_views(self):
        windows = {"warmup": (0, 10), "train": (10, 20), "validation": (20, 30)}
        rows = [
            ("a", 8, "view", "11", "warmup"),
            ("a", 16, "view", "19", "train"), ("a", 16, "view", "2", "train"),
            ("a", 17, "transaction", "5", "train"), ("a", 18, "addtocart", "6", "train"),
            ("a", 19, "view", "3", "warmup"), ("a", 19, "view", "4", "validation"),
            ("a", 20, "view", "1", "train"), ("a", 21, "view", "8", "validation"),
            ("b", 1, "view", "7", "warmup"), ("b", 17, "addtocart", "4", "train"),
            ("c", 14, "addtocart", "8", "train"), ("c", 16, "transaction", "9", "train"),
        ]
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE qualified (v TEXT,t INTEGER,e TEXT,i TEXT,role TEXT)")
            db.executemany("INSERT INTO qualified VALUES (?,?,?,?,?)", rows)
            self.assertEqual(last_view_before_month(db, "a", windows), ("2", 16))
            self.assertEqual(last_view_before_month(db, "b", windows), ("7", 1))
            self.assertEqual(last_view_before_month(db, "c", windows), (None, None))

    def test_group_scores_once_per_visitor_with_misses_and_tied_first_views(self):
        near, mid, far = (MONTH_START - gap * DAY_MS for gap in (7, 30, 31))
        cases = [
            ("30", near, {"30"}), ("30", near, {"1"}), ("30", near, {"20"}),
            ("30", near, {"1", "30"}), ("30", near, {"99"}), ("1", mid, {"1"}),
            ("9", far, {"9"}), (None, None, {"1"}),
        ]
        # Late-in-month first views must still be grouped relative to the start of the month.
        visitors = [(str(i), "seen_in_train", seed, MONTH_START + 20 * DAY_MS, targets)
                    for i, (seed, _, targets) in enumerate(cases)]
        priors = {str(i): (seed, when) for i, (seed, when, _) in enumerate(cases)}
        groups = score_by_recency(visitors, [str(i) for i in range(1, 11)],
                                  OneNeighbor(), MONTH_START, priors.__getitem__)["groups"]
        self.assertEqual({name: row["scored_visitors"] for name, row in groups.items()}, {
            "within_7_days": 5, "over_7_to_30_days": 1, "over_30_days": 1, "no_prior_view": 1,
        })
        near_arms = groups["within_7_days"]["arms"]
        for arm, expected_hits, old_mrr, new_mrr in [
            ("baseline", (2, 2, 1, 1, 0), (0.1 + 1 + 1) / 5, (1 + 0.5 + 1) / 5),
            ("candidate", (1, 2, 2, 1, 1), (0.1 + 0.5 + 1 + 0.5) / 5, (1 + 1/3 + 0.5 + 1) / 5),
        ]:
            with self.subTest(arm=arm):
                summary = near_arms[arm]
                hits = summary["hits_at_1"]
                self.assertEqual(tuple(hits[key] for key in ("before", "after", "gained", "lost", "net")),
                                 expected_hits)
                self.assertAlmostEqual(summary["mrr_at_10"]["before"], old_mrr)
                self.assertAlmostEqual(summary["mrr_at_10"]["after"], new_mrr)
                self.assertAlmostEqual(summary["mrr_at_10"]["delta"], new_mrr - old_mrr)

        far_arms = groups["over_30_days"]["arms"]
        # Item 9 is naturally ninth in popularity, tenth in co-browse.
        self.assertEqual(far_arms["baseline"]["promoted_visitors"], 0)
        self.assertEqual(far_arms["candidate"]["promoted_visitors"], 1)
        self.assertEqual(far_arms["candidate"]["hits_at_1"]["net"], 1)
        for arm in groups["no_prior_view"]["arms"].values():
            self.assertEqual(arm["promoted_visitors"], 0)
            self.assertEqual((arm["hits_at_1"]["net"], arm["mrr_at_10"]["delta"]), (0, 0))

    def test_recency_lookup_must_match_the_seed_used_for_ranking(self):
        visitors = [("1", "seen_in_train", "30", MONTH_START, {"30"})]
        popular = [str(i) for i in range(1, 11)]
        with self.assertRaises(ValueError):
            score_by_recency(visitors, popular, OneNeighbor(), MONTH_START,
                             lambda visitor: ("31", MONTH_START - DAY_MS))


if __name__ == "__main__":
    unittest.main()
