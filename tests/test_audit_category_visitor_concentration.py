from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import numpy as np

from scripts.audit_category_visitor_concentration import current_manifest, equal_visitor_interval, summarize
from scripts.score_product_page_category_development import load_freeze, manifest_header, score_packet


def archived(groups):
    return {"scored_queries": sum(row[0] for row in groups.values()), "distinct_visitors": len(groups),
            "net_hits": sum(row[1] for row in groups.values()),
            "visitor_bootstrap": {"hit_rate_delta_95_percentile": [-1.0, 1.0]} if groups else None}


class VisitorConcentrationTests(unittest.TestCase):
    def test_heavy_visitor_can_lose_hits_while_lighter_visitors_gain(self):
        groups = {"0": [100, -1], **{str(i): [1, 1] for i in range(1, 100)}}
        score = summarize(groups, archived(groups))
        self.assertEqual((score["visitors_gained"], score["visitors_lost"], score["visitors_tied"]), (99, 1, 0))
        self.assertAlmostEqual(score["equal_visitor_hr_delta"], (99 - 0.01) / 100)
        self.assertAlmostEqual(score["query_weighted_hr_delta"], 98 / 199)
        top = score["activity_top_one_percent"]
        self.assertEqual((top["visitors"], top["inclusive_query_count_cutoff"], top["net_hits"]), (1, 100, -1))
        self.assertAlmostEqual(top["signed_share_of_net_hits"], -1 / 98)
        self.assertEqual(score["other_visitors"]["net_hits"], 99)

    def test_all_ties_at_the_top_percent_boundary_are_retained_and_zero_net_has_no_share(self):
        groups = {"1": [10, 1], "2": [5, -1], "3": [5, 0], **{str(i): [1, 0] for i in range(4, 102)}}
        score = summarize(groups, archived(groups))
        heavy = score["activity_top_one_percent"]
        self.assertEqual((heavy["nominal_visitors_rounded_up"], heavy["visitors"], heavy["visitors_tied_at_cutoff"]),
                         (2, 3, 2))
        self.assertEqual(heavy["queries"] + score["other_visitors"]["queries"], score["queries"])
        self.assertIsNone(heavy["signed_share_of_net_hits"])
        self.assertLess(score["equal_visitor_hr_delta"], 0)

    def test_empty_single_and_visitor_bootstrap_draws(self):
        empty = summarize({}, archived({}))
        self.assertIsNone(empty["equal_visitor_hit_rate_95"])
        self.assertIsNone(empty["activity_top_one_percent"]["inclusive_query_count_cutoff"])
        single = {"5": [4, -1]}
        self.assertEqual(summarize(single, archived(single))["equal_visitor_hit_rate_95"], [-0.25, -0.25])
        settings = {"seed": 17, "replicates": 19, "percentiles": [2.5, 97.5], "quantile_method": "linear"}
        rng = np.random.Generator(np.random.PCG64(17))
        rates = np.array([1.0, -0.25, 0.0])
        expected = [sum(rates[i] for i in rng.integers(3, size=3)) / 3 for _ in range(19)]
        np.testing.assert_allclose(equal_visitor_interval(rates, settings), np.percentile(expected, [2.5, 97.5]))
        with self.assertRaises(ValueError):
            summarize(single, {**archived(single), "net_hits": 12})

    def test_unverified_packet_never_reaches_the_cluster_observer(self):
        freeze = load_freeze()
        observe = Mock()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "manifest.json"
            (path.parent / "pairs.jsonl").write_bytes(b"")
            descriptor = {"file": "pairs.jsonl", "sha256": sha256(b"").hexdigest()}
            path.write_text(json.dumps({**manifest_header("2015-08", freeze), "pairs": descriptor}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "denominators"):
                score_packet(path, freeze, observe_verified_clusters=observe)
        observe.assert_not_called()

    def test_select_current_contract_when_an_older_export_shares_the_month(self):
        freeze = load_freeze()
        header = manifest_header("2015-07", freeze)
        with TemporaryDirectory() as folder:
            parent = Path(folder)
            older, current = [parent / ("2015-07-" + key) / "manifest.json" for key in ("a", "b")]
            for file in (older, current):
                file.parent.mkdir()
            older.write_text(json.dumps({**header, "frozen_source": {}}), encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                current_manifest(parent, "2015-07", freeze)
            current.write_text(json.dumps({**header, "pairs": {}}), encoding="utf-8")
            self.assertEqual(current_manifest(parent, "2015-07", freeze), current)


if __name__ == "__main__":
    unittest.main()
