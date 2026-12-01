from copy import deepcopy
import json
import unittest

from scripts.export_first_cart_purchase_summary import OUTPUT, REPORT, export


class PublicCartPurchaseTests(unittest.TestCase):
    def setUp(self):
        self.report = json.loads(REPORT.read_bytes())

    def test_public_summary_matches_only_aggregate_report_and_displayed_contrast(self):
        public = export(self.report)
        self.assertEqual(public, json.loads(OUTPUT.read_bytes()))
        self.assertEqual(list(public["months"]), ["2015-07", "2015-08"])
        for month, data in public["months"].items():
            original = self.report["months"][month]
            self.assertEqual(data["scored"], sum(data["outcomes"][k] for k in ("seed_and_other", "other_only")))
            self.assertEqual(sum(data["outcomes"].values()), data["first_carts"])
            self.assertEqual(set(data["arms"]["cart_fill"]), {"hits", "mrr"})
            contrast = data["cart_vs_purchase"]
            old = original["paired"]["purchase_fill_vs_cart_fill"]
            for name, source_key in (("hit_rate_ci_pp", "hit_rate_delta_95_percentage_points"),
                                     ("mrr_ci", "mrr_at_10_delta_95_percentile")):
                lo, hi = old["visitor_bootstrap"][source_key]
                self.assertEqual(contrast[name], [-hi, -lo])
            self.assertAlmostEqual(contrast["mrr_delta"], data["arms"]["cart_fill"]["mrr"] - data["arms"]["purchase_fill"]["mrr"])
        aug = public["months"]["2015-08"]
        self.assertEqual((aug["cart_vs_purchase"]["gained"], aug["cart_vs_purchase"]["lost"]), (7, 6))

    def test_refuse_other_months_and_inconsistent_denominators_or_coverage(self):
        for kind in ("reserved", "months", "eligible", "gain", "coverage", "interval"):
            bad = deepcopy(self.report)
            aug = bad["months"]["2015-08"]
            if kind == "reserved":
                bad["reserved_test_ranked_queries"] = 1
            elif kind == "months":
                bad["months"]["2015-09"] = aug
            elif kind == "eligible":
                aug["eligible_first_carts"] -= 1
            elif kind == "gain":
                aug["paired"]["purchase_fill_vs_cart_fill"]["baseline_only_lost"] += 1
            elif kind == "coverage":
                aug["arms"]["purchase_fill"]["all_eligible_with_ten"] -= 1
            else:
                aug["paired"]["purchase_fill_vs_cart_fill"]["visitor_bootstrap"]["mrr_at_10_delta_95_percentile"] = [1, -1]
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                export(bad)


if __name__ == "__main__":
    unittest.main()
