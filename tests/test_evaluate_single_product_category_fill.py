import unittest

from scripts.evaluate_single_product_category_fill import COLD, WARM, MonthAudit, PairedQueries, warm_fallback


class SingleProductCategoryFillTests(unittest.TestCase):
    def test_preserve_direct_prefix_filter_seed_from_category_and_keep_it_in_original_suffix(self):
        original = ("30", "31", "100", "1", "2", "3", "4", "5", "6", "7")
        mixed, count = warm_fallback("100", original, 2, ("100", "30", "31", "3", "20"))
        self.assertEqual(mixed, ("30", "31", "3", "20", "100", "1", "2", "4", "5", "6"))
        self.assertEqual(count, 2)
        self.assertEqual(warm_fallback("100", original, 10, ("20",)), (original, 0))
        self.assertEqual(warm_fallback("100", original, 2, ("100", "30")), (original, 0))
        self.assertEqual(warm_fallback("100", original, 2, ()), (original, 0))
        # Identical ranks can still have a frozen same-category reason at a fill position.
        self.assertEqual(warm_fallback("100", original, 3, ("1",)), (original, 1))

    def test_discordant_queries_from_the_same_visitor_remain_in_the_same_draw(self):
        paired = PairedQueries()
        paired.add("repeater", None, 2, True)
        paired.add("repeater", 4, None, True)
        paired.add("other", None, None, False)
        report = paired.report()
        self.assertEqual((report["scored_queries"], report["distinct_visitors"]), (3, 2))
        self.assertEqual((report["candidate_only_gained"], report["baseline_only_lost"]), (1, 1))
        self.assertEqual(report["visitor_bootstrap"]["hit_rate_delta_95_percentile"], [0.0, 0.0])
        self.assertAlmostEqual(report["mrr_at_10_delta"], (1 / 2 - 1 / 4) / 3)
        self.assertEqual(report["visitor_bootstrap"]["mrr_at_10_delta_95_percentile"], [0.0, 0.125])

    def test_warm_changes_and_cold_changes_land_in_separate_paired_comparisons(self):
        popular = tuple(map(str, range(1, 12)))
        original = ("40", "100", "1", "2", "3", "4", "5", "6", "7", "8")
        known_categories = {"100": "X", "200": "X"}
        calls = []

        def category_lookup(item, when):
            calls.append((item, when))
            return known_categories.get(item)

        audit = MonthAudit(popular, {"X": ("20", "25")}, category_lookup,
                           lambda seed: 10 if seed == "101" else 1)
        queries = [
            ("a", 1, "100", ("20",), original), ("a", 2, "100", ("8",), original),
            ("b", 3, "100", ("40",), original), ("c", 4, "200", ("20",), ()),
            ("c", 5, "200", ("10",), ()), ("d", 6, "101", ("1",), popular[:10]),
        ]
        for visitor, timestamp, seed, targets, c1 in queries:
            audit.observe(visitor, timestamp, seed, targets, popular[:10] if c1 else (), c1)
        reference = {"single_product_pages": {"queries": 6, "distinct_visitors": 4, "outside_training_view_catalog": 2,
                     "with_top_ten": 4, "paired": {"candidate": {"hits_at_10": 3}},
                     "roster_sha256": "fixture", "rankings_sha256": "fixture"}}
        data = audit.report(reference)
        self.assertNotIn(("101", 6), calls)
        self.assertEqual(data["scopes"]["all"]["known_query_category"], 5)
        for key, scope, n in ((COLD, "cold", 2), (WARM, "warm", 4)):
            contrast = data["comparisons"][key][scope]
            self.assertEqual(contrast["scored_queries"], n)
            self.assertEqual((contrast["candidate_only_gained"], contrast["baseline_only_lost"]), (1, 1))
            self.assertEqual(data["comparisons"][key]["all"]["scored_queries"], 6)
        sources = data["scopes"]["all"]["arms"]["category_on_cold_and_warm"]["first_hit_by_source"]
        self.assertEqual(sources, {"direct_co_view": 2, "category_popularity": 2, "global_popularity": 0})


if __name__ == "__main__":
    unittest.main()
