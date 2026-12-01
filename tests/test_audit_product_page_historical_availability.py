from contextlib import closing
import sqlite3
import unittest

from scripts.audit_product_page_historical_availability import ARMS, ENDS, AvailabilityAudit, availability_lookup, available_value
from scripts.evaluate_single_product_category_fill import MonthAudit


class HistoricalAvailabilityTests(unittest.TestCase):
    def test_strictly_earlier_version_and_unknown_latest_never_reverts(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER)")
            db.executemany("INSERT INTO versions VALUES ('7','available',?,?,?,0)", [
                (1, "known", "1"), (2, "known", "0"), (4, "conflict", None), (6, "known", "invalid"),
                (7, "known", "1"), (10, "known", "0"),
            ])
            db.execute("INSERT INTO versions VALUES ('7','categoryid',8,'known','7',1)")
            at = availability_lookup(db, 10)
            self.assertEqual([at("7", t) for t in (1, 2, 3, 4, 5, 7, 8, 9)], [None, 1, 0, 0, None, None, 1, 1])
            self.assertIsNone(at("8", 9))
            with self.assertRaises(ValueError):
                at("7", 10)
            with self.assertRaises(ValueError):
                availability_lookup(db, ENDS["2015-08"] + 1)
            with self.assertRaises(ValueError):
                available_value("known", "1", 1)

    def test_removed_first_target_can_be_saved_by_another_item_and_empty_lists_remain_in_scope(self):
        popular = tuple(str(i) for i in range(1, 12))
        categories = {"X": ("20", "21")}
        warm = ("40", *popular[:9])

        def available(item, t):
            if t == 3 or item in ("1", "20"):
                return 0
            return None if item == "21" else 1

        audit = AvailabilityAudit(popular, categories, available)
        prior = MonthAudit(popular, categories, lambda *_: "X", lambda _: 1)
        queries = [
            ("a", 1, "99", ("20", "21"), ()),       # Category seat 1 is deleted, the second target is unknown and retained.
            ("a", 2, "99", ("1",), ()),              # A known-zero global target is lost in both arms.
            ("b", 3, "98", ("3",), ()),              # Both lists become empty and the query is still scored.
            ("c", 4, "97", ("40",), warm),           # A directly supported known-one hit remains first.
        ]
        for visitor, t, seed, targets, c1 in queries:
            rankings, ranks = prior.observe(visitor, t, seed, targets, (), c1)
            audit.observe(visitor, t, seed, targets, c1,
                          (1 if c1 else 0, None, "X", rankings[-1], (), ranks[-1], None))
        reference = {"scopes": {key: group.report() for key, group in prior.scopes.items()},
                     "single_page_roster_sha256": "fixture", "fallback_rankings_first_hits_and_sources_sha256": "fixture"}
        report = audit.report(reference)["scopes"]
        g, w = [report["all"][key] for key in ARMS]
        self.assertEqual(g["queries"], 4)
        self.assertEqual(g["coverage_after_any"], 3)
        self.assertEqual(g["removed_known_zero_vs_original"]["baseline_only_lost"], 2)
        self.assertEqual(w["removed_known_zero_vs_original"]["candidate"]["hits_at_10"], 2)
        self.assertEqual(w["removed_known_zero_vs_original"]["candidate_only_gained"], 0)
        self.assertEqual(w["original_zero_first_hits_preserved_by_other_target"], 1)
        self.assertEqual(w["first_hits_after"]["category_popularity"]["unknown"], 1)
        self.assertEqual(w["first_hits_after"]["direct_co_view"]["known_one"], 1)
        self.assertEqual(w["coverage_after_ten"], 0)
        self.assertLess(w["mean_known_one_seats"], w["mean_remaining_seats"])
        self.assertEqual(report["cold"][ARMS[1]]["remaining_seats_histogram_zero_to_ten"][0], 1)


if __name__ == "__main__":
    unittest.main()
