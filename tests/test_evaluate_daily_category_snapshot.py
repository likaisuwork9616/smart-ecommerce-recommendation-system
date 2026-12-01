from contextlib import closing
import sqlite3
import unittest

from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_daily_category_snapshot import DAY_MS, DailyAudit, DailyGroup, utc_midnight
from scripts.evaluate_single_product_category_fill import PairedQueries


class DailyCategorySnapshotTests(unittest.TestCase):
    def test_utc_day_uses_only_versions_before_midnight_and_reuses_even_unknown_values(self):
        self.assertEqual([utc_midnight(t) for t in (DAY_MS - 1, DAY_MS, DAY_MS + 1)], [0, DAY_MS, DAY_MS])
        popular = tuple(str(i) for i in range(1, 12))
        categories = {"X": ("21",), "Y": ("22",)}
        query_list = ("22", *popular[:9])
        calls = []
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER)")
            db.executemany("INSERT INTO versions VALUES ('90','categoryid',?,?,?,?)", [
                (DAY_MS - 1, "known", "X", 0), (DAY_MS, "known", "Y", 0),
                (2 * DAY_MS - 1, "known", "Y", 1),
            ])

            def daily_lookup(seed, cutoff):
                calls.append((seed, cutoff))
                return category_as_of(db, seed, cutoff)[0]

            audit = DailyAudit(popular, categories, daily_lookup)
            midnight_list = ("21", *popular[:9])
            audit.observe("v1", DAY_MS, "90", ("21",), (),
                          (0, None, "X", midnight_list, popular[:10], 1, None))
            audit.observe("v1", DAY_MS + 1, "90", ("21",), (),
                          (0, None, "Y", query_list, popular[:10], None, None))
            for visitor in ("v2", "v3"):
                audit.observe(visitor, 2 * DAY_MS, "90", ("21",), (),
                              (0, None, None, popular[:10], popular[:10], None, None))
            # Full directly supported lists use no category when serving, even if the metadata differs.
            audit.observe("v4", DAY_MS, "80", ("1",), popular[:10],
                          (10, "X", "Y", popular[:10], popular[:10], 1, 1))
        self.assertEqual(calls, [("90", DAY_MS), ("90", 2 * DAY_MS), ("80", DAY_MS)])
        self.assertEqual(len(audit.groups["cold"].day_keys), 2)
        self.assertEqual(len(audit.groups["warm"].day_keys), 0)
        pair = audit.groups["all"].against_query.report()
        self.assertEqual((pair["scored_queries"], pair["distinct_visitors"], pair["net_hits"]), (5, 4, 1))
        self.assertEqual(pair["changed_rankings"], 1)

    def test_recovered_monthly_losses_differ_from_net_hit_change_and_keep_repeat_queries(self):
        group = DailyGroup()
        reference = PairedQueries()
        # All eight combinations of (query time, month start, day start) hits are represented.
        for index in range(8):
            a, m, d = tuple(1 if index & flag else None for flag in (4, 2, 1))
            visitor = str(index // 2)
            lists = tuple(("1",) if rank else ("2",) for rank in (a, m, d))
            reference.add(visitor, a, m, lists[0] != lists[1])
            group.add(visitor, "90", DAY_MS, True, "X", "Y", "Z", *lists, a, m, d)
        result = group.report({"snapshot_vs_query_time": reference.report(), "queries_where_ranking_consults_category": 8})
        self.assertEqual(result["monthly_losses_relative_to_query_time"], {
            "total": 2, "recovered_by_daily": 1, "still_lost_in_daily": 1, "recovered_share": 0.5,
            "new_losses_among_previous_shared_hits": 1,
        })
        self.assertEqual(result["monthly_gains_relative_to_query_time"], {
            "total": 2, "retained_by_daily": 1, "dropped_in_daily": 1, "new_daily_only_hits": 1,
        })
        self.assertEqual(result["daily_vs_month_start"]["net_hits"], 0)
        self.assertEqual(result["day_list_agreement_rate"], 0.5)
        self.assertEqual(result["distinct_visitors"], 4)
        self.assertEqual(result["cache_keys_where_category_is_used"]["repeated_daily_lookups_avoided"], 7)

    def test_empty_scope_has_no_agreement_or_confidence_interval(self):
        empty = DailyGroup().report({
            "snapshot_vs_query_time": PairedQueries().report(), "queries_where_ranking_consults_category": 0,
        })
        self.assertIsNone(empty["day_list_agreement_rate"])
        self.assertIsNone(empty["daily_vs_query_time"]["visitor_bootstrap"])
        self.assertIsNone(empty["monthly_losses_relative_to_query_time"]["recovered_share"])


if __name__ == "__main__":
    unittest.main()
