import unittest

from scripts.benchmark_visitor_interval import capture, legacy_interval
from scripts.evaluate_august_returning_home_slot import hit_rate_interval
from scripts.score_home_first_view_acceptance import BOOTSTRAP
from scripts.score_recommendation_acceptance import visitor_interval


class VisitorBootstrapEquivalenceTests(unittest.TestCase):
    def test_single_cluster_negative_or_zero_keeps_every_draw(self):
        for delta in (0, -1):
            group = {"one": (3, delta)}
            expected = capture(legacy_interval, group, BOOTSTRAP)
            self.assertEqual(capture(visitor_interval, group, BOOTSTRAP), expected)
            self.assertEqual(expected["interval"]["hit_rate_delta_95_percentile"], [delta / 3, delta / 3])

    def test_uneven_clusters_and_seeds_match_ordered_draws_and_percentiles(self):
        clusters = {"9": (3, -2), "10": (7, 1), "1": (19, 0), "2": (1, 1), "30": (2, -1)}
        for settings in (BOOTSTRAP, {**BOOTSTRAP, "seed": 7, "replicates": 33},
                         {**BOOTSTRAP, "quantile_method": "lower"}):
            expected = capture(legacy_interval, clusters, settings)
            self.assertEqual(capture(visitor_interval, dict(reversed(clusters.items())), settings), expected)

    def test_empty_scoring_population_has_no_interval(self):
        self.assertIsNone(hit_rate_interval({}))
        for kernel in (legacy_interval, visitor_interval):
            with self.assertRaises(TypeError):
                kernel({}, BOOTSTRAP)


if __name__ == "__main__":
    unittest.main()
