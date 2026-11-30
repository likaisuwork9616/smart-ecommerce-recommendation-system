import unittest

from scripts.evaluate_returning_product_page_indirect_pairs import (
    best_bridge_count, indirect_candidate_count, pool_summary, scoped_targets,
)


class IndirectProductPairTests(unittest.TestCase):
    def setUp(self):
        # a/b form a triangle with s; t has two distinct bridges and u has one.
        self.graph = {
            "s": {"a", "b"}, "a": {"s", "b", "t", "u"}, "b": {"s", "a", "t"},
            "t": {"a", "b"}, "u": {"a"}, "isolated": set(),
        }

    def test_pool_excludes_seed_and_direct_neighbors_and_deduplicates_paths(self):
        self.assertEqual(indirect_candidate_count("s", self.graph.__getitem__), 2)
        self.assertEqual(indirect_candidate_count("isolated", self.graph.__getitem__), 0)

    def test_bridges_for_timestamp_ties_use_best_single_target(self):
        neighbors = self.graph.__getitem__
        self.assertEqual(best_bridge_count("s", {"u", "t", "isolated"}, neighbors), 2)
        self.assertEqual(best_bridge_count("s", {"u", "isolated"}, neighbors), 1)
        self.assertEqual(best_bridge_count("s", {"isolated"}, neighbors), 0)
        # Equal counts from disjoint intermediates cannot be added across two targets.
        self.graph["z"] = {"b"}
        self.assertEqual(best_bridge_count("s", {"u", "z"}, neighbors), 1)

    def test_scope_excludes_original_hits_direct_pairs_repeats_and_unknowns(self):
        def scoped(targets, original=("popular",)):
            return scoped_targets("s", targets, original, self.graph.__getitem__, self.graph.__contains__)

        self.assertEqual(scoped({"s", "t", "unknown"}), {"t"})
        self.assertEqual(scoped({"t", "popular"}), set())
        self.assertEqual(scoped({"t", "a"}), set())
        self.assertEqual(scoped({"s"}), set())
        self.assertEqual(scoped({"unknown"}), set())
        self.assertEqual(scoped({"t"}, ()), set())
        self.assertEqual(scoped({"isolated"}), {"isolated"})

    def test_breadth_weights_each_visitor_and_counts_zeroes(self):
        sizes = [0, 0, 1, 1, 2, 2, 5, 5, 10, 100]
        self.assertEqual(pool_summary(sizes), {
            "visitors": 10, "median": 2.0, "p90_nearest_rank": 10, "at_most_ten": 9,
        })
        self.assertEqual(pool_summary([0, 13])["median"], 6.5)
        self.assertIsNone(pool_summary([])["p90_nearest_rank"])


if __name__ == "__main__":
    unittest.main()
