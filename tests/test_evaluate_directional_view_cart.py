import unittest

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_directional_view_cart import measure_policy, prefix_ranking, train_pairs


class DirectedViewCartTests(unittest.TestCase):
    def test_strict_first_cart_mixed_basket_and_one_vote_per_person(self):
        rows = []
        for visitor in ("a", "b"):
            events = [
                (0, "view", "90"), (0, "addtocart", "73"),
                (1, "addtocart", "90"), (2, "addtocart", "74"),  # First cart only repeats seed.
                (3, "view", "90"), (4, "addtocart", "90"), (4, "addtocart", "12"),
                (5, "view", "91"), (5, "view", "92"), (6, "addtocart", "79"),
                (7, "view", "93"), (8, "view", "94"),
                (7 + GAP_MS, "addtocart", "20"), (8 + GAP_MS, "addtocart", "77"),
            ]
            if visitor == "a":
                events += [(9 + GAP_MS, "view", "95"), (10 + GAP_MS, "addtocart", "88"),
                           (11 + GAP_MS, "view", "95"), (12 + GAP_MS, "addtocart", "88")]
            rows.extend((visitor, time, action, item) for time, action, item in events)
        model, stats = train_pairs(rows, 0, 3 * GAP_MS)
        self.assertEqual(model, {"90": ("12",), "93": ("20",), "94": ("20",)})
        self.assertEqual(stats["qualified_directed_pairs"], 3)
        self.assertEqual(stats["distinct_pairs_before_support_threshold"], 4)

    def test_ties_rank_by_training_cart_events_then_numeric_id_and_complete_followup(self):
        end = 2 * GAP_MS
        rows = []
        for visitor in ("a", "b", "c"):
            events = [(10, "view", "90"), (11, "addtocart", "100")]
            if visitor != "c":
                events += [(11, "addtocart", "12"), (11, "addtocart", "9"), (11, "addtocart", "8"),
                           (12, "addtocart", "12"), (GAP_MS, "view", "99"),
                           (GAP_MS + 1, "addtocart", "88")]
            rows.extend((visitor, t, e, i) for t, e, i in events)
        model, _ = train_pairs(rows, 0, end)
        self.assertEqual(model, {"90": ("100", "12", "8", "9")})
        with self.assertRaises(ValueError):
            train_pairs([("v", end, "view", "a")], 0, end)

    def test_same_roster_and_shared_baseline_ranks_keep_gains_losses_and_rank_changes_separate(self):
        original = tuple(map(str, range(100, 110)))
        prefix = ("104", "501")
        expected = ("104", "501", *original[:4], *original[5:9])
        self.assertEqual(prefix_ranking(original, prefix), expected)
        self.assertEqual(prefix_ranking((), prefix), ())
        self.assertEqual(prefix_ranking(original, ()), original)

        def replay(observe):
            cases = [("a", "1", {"501"}), ("b", "1", {"109"}), ("c", "1", {"104"}),
                     ("d", "1", {"100"}), ("e", "2", {"101"}), ("f", "9", {"101"}),
                     ("g", "1", set()), ("h", "2", set())]
            def lists(seed):
                return (original if seed != "9" else (), (), ())
            for visitor, seed, targets in cases:
                observe(visitor, seed, targets, lists)
            return {
                "all_eligible": {"visitors": 8}, "with_other_cart_items": {"visitors": 6, "arms": {
                    "browse": {"first_hit_counts_rank_1_to_10": [1, 1, 0, 0, 1, 0, 0, 0, 0, 1]}}},
                "eligible_anchor_and_first_cart_sha256": "fixture", "scored_targets_and_rankings_sha256": "fixture",
            }
        result = measure_policy({"1": prefix}, replay)
        self.assertEqual(result["all_eligible"]["ranking_changed"], 5)
        self.assertEqual(result["labeled"]["with_directed_prefix"], 4)
        pair = result["paired_vs_browse"]
        self.assertEqual((pair["candidate_only_gained"], pair["baseline_only_lost"], pair["net_hits"]), (1, 1, 0))
        self.assertEqual(pair["both_hit_rank_changes"], {"earlier": 1, "later": 1, "unchanged": 1})
        self.assertEqual(pair["visitor_bootstrap"]["visitors"], 6)


if __name__ == "__main__":
    unittest.main()
