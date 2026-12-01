import unittest
from unittest.mock import patch

from scripts.evaluate_cart_popular_fill import first_hit, summarize
from scripts.evaluate_returning_product_page_indirect_fill_slot import compare_month, fill_only_ranking


class PopularFillOnlySlotTests(unittest.TestCase):
    def test_source_controls_selection_even_if_original_tenth_is_popular(self):
        original = tuple(str(item) for item in range(1, 11))
        alternative = (*original[:-1], "11")
        self.assertEqual(fill_only_ranking("direct_co_browse", original, alternative), original)
        self.assertEqual(fill_only_ranking("popularity_fill", original, alternative), alternative)
        self.assertEqual(fill_only_ranking("popularity_fill", original, original), original)
        self.assertEqual(fill_only_ranking(None, (), ()), ())

    def test_paired_scoring_includes_losses_and_both_kinds_of_unchanged_seat(self):
        old = tuple(str(item) for item in range(1, 11))
        new = (*old[:-1], "11")
        visits = [
            ("direct_co_browse", old, new, {"10"}), ("direct_co_browse", old, new, {"11"}),
            ("popularity_fill", old, new, {"11", "99"}), ("popularity_fill", old, new, {"10"}),
            ("popularity_fill", old, new, {"3", "11"}), ("popularity_fill", old, old, {"10"}),
            ("direct_co_browse", old, old, {"4"}), (None, (), (), {"11"}),
        ]
        baseline = summarize([first_hit(a, targets) for _, a, _, targets in visits])
        unrestricted = summarize([first_hit(b, targets) for _, _, b, targets in visits])
        prior = {
            "eligible_visitors": len(visits), "slot_actions": {"outside_training_catalog": 1},
            "eligible_two_view_roster_sha256": "synthetic", "paired_rank_ten_and_first_hits_sha256": "synthetic",
            "utc_windows_start_inclusive_end_exclusive": {}, "baseline": baseline, "candidate": unrestricted,
            "changed_by_displaced_source": {
                "direct_co_browse": {"visitors": 2, "candidate_only_gained": 1, "baseline_only_lost": 1},
                "popularity_fill": {"visitors": 3, "candidate_only_gained": 1, "baseline_only_lost": 1},
            },
        }

        def replay(*args, observe_slots, inspect_fill_choice=None):
            self.assertIsNone(inspect_fill_choice)
            for i, (source, a, b, targets) in enumerate(visits):
                observe_slots(str(i), "20", targets, source, a, b, first_hit(a, targets), first_hit(b, targets))
            return prior

        gains = []
        changes = []
        with patch("scripts.evaluate_returning_product_page_indirect_fill_slot.replay_unrestricted", replay):
            result = compare_month("2015-07", None, None, {}, prior, on_gain=lambda *row: gains.append(row),
                                   on_change=lambda *row: changes.append(row))
        self.assertEqual(gains, [("2015-07", "20", "11")])
        self.assertEqual(changes, [
            ("2015-07", "20", "11", True, None, 10), ("2015-07", "20", "11", False, 10, None),
            ("2015-07", "20", "11", True, 3, 3),
        ])
        self.assertEqual(result["slot_actions"], {
            "kept_direct_tenth": 3, "replaced_popularity_fill": 3,
            "no_candidate_for_popularity_fill": 1, "outside_training_catalog": 1,
        })
        for key in ("paired_vs_baseline", "paired_vs_unrestricted"):
            self.assertEqual(result[key], {
                "both": 4, "candidate_only_gained": 1, "baseline_only_lost": 1, "neither": 2, "net": 0,
                "hit_rate_at_10_delta": 0.0, "mrr_at_10_delta": 0.0,
            })
        self.assertEqual(result["candidate"]["first_hit_counts_rank_1_to_10"], [0, 0, 1, 1, 0, 0, 0, 0, 0, 3])


if __name__ == "__main__":
    unittest.main()
