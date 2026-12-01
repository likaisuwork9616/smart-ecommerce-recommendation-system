from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.score_product_page_category_development import (
    CATEGORY, DIRECT, GAP_MS, GLOBAL, SEPTEMBER_START, DevelopmentPairs, load_freeze,
    manifest_header, result, score_packet,
)


class ProductCategoryDevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.freeze = load_freeze()
        self.spec = self.freeze["development_months"]["2015-08"]
        self.start, self.end = self.spec["development_ms"]
        items = list(map(str, range(1, 11)))
        self.row = {
            "visitor": "7", "timestamp": self.start, "seed": "98", "next_timestamp": self.start + GAP_MS,
            "targets": ["11", "20"], "temperature": "warm", "seed_category": "42",
            "baseline": [[v, DIRECT if i == 0 else GLOBAL] for i, v in enumerate(items)],
            "candidate": [["1", DIRECT], ["11", CATEGORY], *[[v, GLOBAL] for v in items[1:-1]]],
        }

    def test_repeated_visitor_multi_target_and_complete_horizon(self):
        audit = DevelopmentPairs(self.spec)
        audit.add(self.row)
        second = dict(self.row, timestamp=self.end - GAP_MS, next_timestamp=self.end - 1, targets=["10"])
        audit.add(second)
        stats = audit.summaries["warm"].report()
        self.assertEqual((stats["distinct_visitors"], stats["scored_queries"]), (1, 2))
        self.assertEqual((stats["candidate_only_gained"], stats["baseline_only_lost"]), (1, 1))
        self.assertEqual(stats["visitor_bootstrap"]["hit_rate_delta_95_percentile"], [0, 0])
        self.assertEqual(stats["gained_by_candidate_rank_1_to_10"][1], 1)
        self.assertEqual(stats["lost_by_baseline_rank_1_to_10"][-1], 1)

    def test_fixed_direct_ranks_and_sources(self):
        variants = []
        for field in ("baseline", "candidate"):
            row = deepcopy(self.row)
            row[field].pop()
            variants.append(row)
            row = deepcopy(self.row)
            row[field][-1] = row[field][1]
            variants.append(row)
        for index, slot in ((0, ["12", DIRECT]), (2, ["99", GLOBAL]), (1, ["98", CATEGORY]),
                            (2, ["2", DIRECT]), (1, ["11", "unverified"])):
            row = deepcopy(self.row)
            row["candidate"][index] = slot
            variants.append(row)
        variants += [dict(self.row, seed_category=None), dict(self.row, temperature="cold")]
        for row in variants:
            with self.subTest(row=row), self.assertRaises(ValueError):
                DevelopmentPairs(self.spec).add(row)

    def test_keep_seed_only_in_existing_warm_global_suffix(self):
        row = dict(self.row, seed="2", targets=["2"])
        audit = DevelopmentPairs(self.spec)
        audit.add(row)
        self.assertEqual(audit.summaries["warm"].ranks[2, 3], 1)
        cold = deepcopy(row)
        cold["temperature"] = "cold"
        cold["baseline"][0][1] = cold["candidate"][0][1] = GLOBAL
        cold["candidate"] = deepcopy(cold["baseline"])
        with self.assertRaisesRegex(ValueError, "exclude the seed"):
            DevelopmentPairs(self.spec).add(cold)

    def test_reject_duplicate_rows_targets_or_out_of_window_labels(self):
        audit = DevelopmentPairs(self.spec)
        audit.add(self.row)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit.add(self.row)
        for changes in ({"targets": []}, {"targets": ["20", "11"]}, {"targets": ["2", "2"]},
                        {"next_timestamp": self.start}, {"next_timestamp": self.start + GAP_MS + 1},
                        {"timestamp": self.end - GAP_MS + 1, "next_timestamp": self.end - 1},
                        {"timestamp": self.end - GAP_MS, "next_timestamp": SEPTEMBER_START},
                        {"visitor": 7}, {"visitor": "007"}, {"seed": "1.0"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                DevelopmentPairs(self.spec).add({**self.row, **changes})

    def test_no_formal_or_september_access_even_with_an_approval_reference(self):
        good = manifest_header("2015-08", self.freeze)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "manifest.json"
            for changes in ({"role": "independent", "approval_ref": "self-asserted"},
                            {"role": "synthetic"}, {"role": "retained"}, {"month": "2015-09"},
                            {"frozen_source": {**self.spec, "development_ms": [self.start, self.end + 1]}},
                            {"frozen_source": {**self.spec, "ledger_role": "test"}},
                            {"frozen_source": {**self.spec, "training_catalog_sha256": "0" * 64}}):
                path.write_text(json.dumps({**good, "pairs": {"file": "pairs.jsonl", "sha256": "0" * 64},
                                            **changes}), encoding="utf-8")
                with self.subTest(changes=changes), patch(
                    "scripts.score_product_page_category_development.packet_rows",
                    side_effect=AssertionError("Private data opened before authorization checks")):
                    with self.assertRaises(ValueError):
                        score_packet(path, self.freeze)

    def test_self_signed_aggregate_or_synthetic_rows_cannot_replace_the_development_roster(self):
        header = manifest_header("2015-08", self.freeze)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "manifest.json"
            data = (json.dumps(self.row) + "\n").encode("utf-8")
            (path.parent / "pairs.jsonl").write_bytes(data)
            for descriptor, reason in (({"file": "../pairs.jsonl", "sha256": "0" * 64}, "descriptor"),
                                       ({"file": "pairs.jsonl", "sha256": "0" * 64}, "SHA-256"),
                                       ({"file": "pairs.jsonl", "sha256": sha256(data).hexdigest()}, "denominators")):
                path.write_text(json.dumps({**header, "pairs": descriptor}), encoding="utf-8")
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                    score_packet(path, self.freeze)

    def test_identical_missed_rankings_cannot_hide_swapped_cold_warm_membership(self):
        baseline = [[str(i), GLOBAL] for i in range(1, 11)]
        row = dict(self.row, seed_category=None, targets=["800"], baseline=baseline, candidate=baseline)
        rows = [dict(row, temperature="cold"), dict(row, visitor="8", temperature="warm")]
        original = DevelopmentPairs(self.spec)
        for r in rows:
            original.add(r)
        spec = {**self.spec, "cold_queries": 1, "warm_queries": 1,
                "single_page_roster_sha256": original.roster.hexdigest(),
                "query_temperature_sha256": original.temperatures.hexdigest(),
                "fallback_rankings_first_hits_and_sources_sha256": original.rankings.hexdigest()}
        crossed = DevelopmentPairs(spec)
        for r in rows:
            crossed.add(dict(r, temperature="warm" if r["temperature"] == "cold" else "cold"))
        self.assertEqual(original.rankings.hexdigest(), crossed.rankings.hexdigest())
        with self.assertRaisesRegex(ValueError, "membership"):
            crossed.report({})

    def test_no_implicit_adoption_thresholds(self):
        output = result({}, self.freeze)
        self.assertIsNone(output["adoption_thresholds"])
        self.assertEqual(output["formal_scored_queries"], 0)
        self.assertEqual(output["reserved_test_ranked_queries"], 0)


if __name__ == "__main__":
    unittest.main()
