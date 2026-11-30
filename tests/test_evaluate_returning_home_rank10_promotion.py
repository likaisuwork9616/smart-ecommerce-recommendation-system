import unittest

from scripts.evaluate_returning_home_rank10_promotion import promote_rank_ten, score_visitors


class SyntheticNeighbors:
    def recommend(self, seed):
        return {"recommendations": [
            {"item_id": item, "source": "cooccurrence"} for item in ("20", "21", "22")
        ]}


class RankTenPromotionTests(unittest.TestCase):
    def setUp(self):
        self.popular = [str(item) for item in range(1, 11)]

    def score(self, cases):
        visitors = [
            (str(i), "seen_in_train", seed, 100, targets)
            for i, (seed, targets) in enumerate(cases)
        ]
        return score_visitors(visitors, self.popular, SyntheticNeighbors())

    def test_only_a_last_view_already_in_tenth_place_moves(self):
        original = self.popular.copy()
        for seed in [None, *original[:9]]:
            with self.subTest(seed=seed):
                self.assertEqual(promote_rank_ten(self.popular, seed), original)
        self.assertEqual(promote_rank_ten(self.popular, "10"), ["10", *original[:9]])
        self.assertEqual(self.popular, original)

    def test_cutoffs_use_the_best_of_all_tied_targets_and_mrr_counts_every_visitor(self):
        # Popularity ranks before/after are 10→1, 1→2, 3→4, 2→1, 1→1,
        # miss→miss and 1→1. The fifth visitor's highest-ranked item changes
        # while the best rank stays at one. The last visitor has no prior view.
        cases = [("30", {"30"}), ("30", {"1"}), ("30", {"3"}), ("30", {"2", "30"}),
                 ("30", {"1", "30"}), ("30", {"81"}), (None, {"1"})]
        baseline = self.score(cases)["arms"]["baseline"]
        self.assertEqual(baseline["promoted_visitors"], 6)
        for cutoff, counts in {
            "1": (3, 4, 2, 1, 1), "3": (5, 5, 1, 1, 0), "10": (6, 6, 0, 0, 0),
        }.items():
            with self.subTest(cutoff=cutoff):
                row = baseline["hits_at_k"][cutoff]
                self.assertEqual(tuple(row[k] for k in ("before", "after", "gained", "lost", "net")), counts)
        movement = baseline["movement"]
        self.assertEqual(tuple(movement[k] for k in ("earlier", "later", "same_hit", "both_missed")), (2, 2, 2, 1))
        old_mrr = (1/10 + 1 + 1/3 + 1/2 + 1 + 0 + 1) / 7
        new_mrr = (1 + 1/2 + 1/4 + 1 + 1 + 0 + 1) / 7
        self.assertAlmostEqual(baseline["mrr_at_10"]["before"], old_mrr)
        self.assertAlmostEqual(baseline["mrr_at_10"]["after"], new_mrr)
        self.assertAlmostEqual(baseline["mrr_at_10"]["delta"], new_mrr - old_mrr)

    def test_each_arm_promotes_its_own_tenth_seat_including_an_original_tenth(self):
        # Seed 9 is naturally ninth in popularity, but needs a tenth seat in
        # co-browse. Seed 10 is naturally tenth in the popular list. The last
        # two visitors test a candidate-only hit and a baseline-only hit.
        result = self.score([("9", {"9"}), ("10", {"10"}), ("9", {"20"}), ("9", {"8"})])
        baseline = result["arms"]["baseline"]
        candidate = result["arms"]["candidate"]
        self.assertEqual((baseline["promoted_visitors"], candidate["promoted_visitors"]), (1, 4))
        self.assertEqual((baseline["hits_at_k"]["1"]["after"], candidate["hits_at_k"]["1"]["after"]), (1, 2))
        fair = result["promoted_candidate_vs_baseline"]["hits_at_k"]["10"]
        self.assertEqual(tuple(fair[k] for k in ("before", "after", "gained", "lost", "net")), (3, 3, 1, 1, 0))


if __name__ == "__main__":
    unittest.main()
