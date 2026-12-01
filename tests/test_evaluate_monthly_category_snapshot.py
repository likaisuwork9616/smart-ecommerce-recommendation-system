import unittest

from scripts.evaluate_monthly_category_snapshot import STATES, SnapshotAudit, transition
from scripts.evaluate_single_product_category_fill import MonthAudit


class MonthlyCategorySnapshotTests(unittest.TestCase):
    def test_transition_direction_is_chronological(self):
        self.assertEqual([transition(a, b) for a, b in ((None, None), (None, "x"), ("x", None), ("x", "y"), ("x", "x"))],
                         list(STATES))

    def test_cold_seed_can_have_a_month_start_category_and_direct_full_lists_ignore_updates(self):
        popular = tuple(map(str, range(1, 12)))
        by_category = {"X": ("20", "21"), "Y": ("30",)}
        then = {"90": None, "91": "X", "92": None, "100": "X", "101": "X", "102": "Y"}
        now = {"90": "X", "91": None, "92": None, "100": "Y", "101": "Y", "102": "Y"}
        direct = lambda seed: 10 if seed == "101" else 1
        lookup = lambda seed, time: now[seed]
        monthly = SnapshotAudit(popular, by_category, then.get, lookup, direct)
        previous = MonthAudit(popular, by_category, lookup, direct)
        warm = ("40", *popular[:9])
        queries = [
            ("a", 1, "90", ("20",), ()),   # New category at query time. Snapshot loses the hit.
            ("a", 2, "91", ("20",), ()),   # Cold seed already had a category. Snapshot gains the hit.
            ("b", 3, "92", ("1",), ()),    # Unknown at both clocks.
            ("c", 4, "100", ("20",), warm), # New known category. Snapshot still places item 20.
            ("d", 5, "101", ("1",), warm),  # Ten direct seats, category change is diagnostic only.
            ("e", 6, "102", ("40",), warm),
        ]
        for visitor, timestamp, seed, targets, c1 in queries:
            for audit in (monthly, previous):
                audit.observe(visitor, timestamp, seed, targets, popular[:10] if c1 else (), c1)
        prior = {
            "fallback_rankings_first_hits_and_sources_sha256": previous.digest.hexdigest(),
            "scopes": {group: counters.report() for group, counters in previous.scopes.items()},
            "single_page_roster_sha256": "fixture", "original_p0_c1_rankings_sha256": "fixture",
        }
        report = monthly.report(prior)
        all_pages = report["scopes"]["all"]
        changes = all_pages["category_transitions_from_month_start"]
        self.assertEqual([changes[key] for key in STATES], [1, 1, 1, 2, 1])
        self.assertEqual(all_pages["unchanged_protected_direct_rankings"], 1)
        self.assertEqual(all_pages["transitions_where_ranking_consults_category"]["changed_known_category"], 1)
        pair = all_pages["snapshot_vs_query_time"]
        self.assertEqual((pair["changed_rankings"], pair["candidate_only_gained"], pair["baseline_only_lost"]), (3, 2, 1))
        cold = report["scopes"]["cold"]["snapshot_vs_query_time"]
        self.assertEqual(cold["visitor_bootstrap"]["hit_rate_delta_95_percentile"], [0.0, 0.0])
        with self.assertRaises(ValueError):
            monthly.report({**prior, "fallback_rankings_first_hits_and_sources_sha256": "different"})


if __name__ == "__main__":
    unittest.main()
