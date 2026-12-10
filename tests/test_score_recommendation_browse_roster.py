from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts.score_recommendation_acceptance import FREEZE, SESSION_GAP_MS, window_ms
from scripts.score_recommendation_browse_roster import SCHEMA, check_roster, check_training, evaluate_roster


START = 1443657600000
PREVIOUS_PERIOD_START = 1441065600000


class TestBrowseRosterEvaluation(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "manifest.json"
        self.policy = json.loads(FREEZE.read_bytes())
        self.when = START + 20
        self.key = [1, START, self.when]
        self.roster = [{"key": self.key.copy(), "query_ms": self.when, "through_ms": self.when + 1, "targets": [2]}]
        self.historical = [{"key": self.key.copy(), "baskets": [[START, [12, 3]], [self.when, [91, 12]]]}]
        self.catalog = [[91, self.when]]
        self.manifest = {
            "schema": SCHEMA, "scenario": "browse", "role": "synthetic",
            "window_utc_ms": [START, START + SESSION_GAP_MS + 200],
            "frozen_training_commit": self.policy["frozen_git_commit"], "coverage_queries": 1, "scorable_queries": 1,
        }
        self.rankers = Mock()
        self.rankers.rank.return_value = (
            [[item, "knn"] for item in range(1, 11)], [[item, "cooccurrence"] for item in range(2, 12)],
        )
        self.loader = Mock(side_effect=self.make_rankers)

    def make_rankers(self, extension):
        self.rankers.first_seen = {item: 1430697600000 for item in range(1, 13)} | extension
        return self.rankers, self.policy["scenarios"]["browse"]["training_fingerprint"] | {
            "fit_id": self.policy["scenarios"]["browse"]["training_fingerprint"]["k1_fit_id"],
        }

    def write(self):
        for label, rows in (("roster", self.roster), ("history", self.historical), ("catalog_extension", self.catalog)):
            raw = "".join(json.dumps(row) + "\n" for row in rows).encode()
            name = f"{label}.jsonl"
            (self.path.parent / name).write_bytes(raw)
            self.manifest[label] = {"file": name, "sha256": sha256(raw).hexdigest()}
        self.path.write_text(json.dumps(self.manifest), encoding="utf-8")

    def check(self, approval=None):
        self.write()
        return evaluate_roster(self.path, self.policy, approval_ref=approval, load_training=self.loader)

    def test_builds_history_and_recent_slot_from_observed_baskets(self):
        report = self.check()
        self.loader.assert_called_once_with({91: self.when})
        self.rankers.rank.assert_called_once_with(1, START, self.when, [3, 12, 91], 12)
        self.assertEqual(report["scorable_queries"], 1)
        self.assertIsNone(report["adoption_gates_met"])

    def test_training_preflight_checks_frozen_fit_ids_without_a_roster_or_rankings(self):
        self.rankers.cooccurrence.model.fit_id = "b" * 64
        report = check_training(self.policy, load_training=self.loader)
        self.loader.assert_called_once_with({})
        self.rankers.rank.assert_not_called()
        self.assertEqual(report["status"], "training_checked")
        self.assertEqual(report["k1_fit_id"], self.policy["scenarios"]["browse"]["training_fingerprint"]["k1_fit_id"])
        self.assertEqual(report["c1_fit_id"], "b" * 64)
        self.assertEqual(report["catalog_items"], 12)
        self.assertEqual(report["reserved_test"], "locked")

        with self.assertRaisesRegex(ValueError, "Frozen K1 fit differs"):
            check_training(self.policy, load_training=lambda extension: (self.rankers, {"fit_id": "a" * 64}))

    def test_cli_preflights_browse_history_before_scoring(self):
        self.write()
        process = subprocess.run(
            [sys.executable, "-B", "-m", "scripts.score_recommendation_browse_roster",
             "--check-roster", str(self.path)], capture_output=True, text=True, check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result["status"], "roster_checked")
        self.assertEqual((result["coverage_queries"], result["scorable_queries"]), (1, 1))
        self.assertEqual((result["coverage_visitors"], result["scorable_visitors"]), (1, 1))
        self.assertEqual(result["queries_by_utc_day"], [
            {"utc_day_start_ms": START, "coverage_queries": 1, "scorable_queries": 1},
        ])
        self.assertEqual(result["catalog_extension_items"], 1)
        self.assertNotIn("arms", result)

    def test_scoring_cli_refuses_a_different_manifest_from_browse_preflight(self):
        self.write()
        digest = check_roster(self.path, self.policy)["manifest_sha256"]
        report = evaluate_roster(self.path, self.policy, expected_manifest_sha256=digest, load_training=self.loader)
        self.assertEqual(report["manifest_sha256"], digest)
        self.catalog.append([92, self.when])
        self.write()
        process = subprocess.run(
            [sys.executable, "-B", "-m", "scripts.score_recommendation_browse_roster",
             "--manifest", str(self.path), "--expect-manifest-sha256", digest],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertIn("Manifest SHA-256 differs", process.stderr)

    def test_preflight_rejects_history_alignment_first_views_and_changed_bytes(self):
        with patch("scripts.score_recommendation_browse_roster.load", side_effect=AssertionError("Loaded training")):
            self.historical[0]["key"][0] = 2
            self.write()
            with self.assertRaisesRegex(ValueError, "history and roster keys differ"):
                check_roster(self.path, self.policy)

            self.historical[0]["key"] = self.key.copy()
            self.catalog[0][1] += 1
            self.write()
            with self.assertRaisesRegex(ValueError, "precedes declared first-view evidence"):
                check_roster(self.path, self.policy)

            self.catalog[0][1] -= 1
            self.write()
            history = self.path.parent / "history.jsonl"
            history.write_bytes(history.read_bytes()[:-1] + b" \n")
            with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
                check_roster(self.path, self.policy)

    def test_current_first_view_can_be_a_seed_but_cannot_enter_the_ranking(self):
        self.rankers.rank.return_value[0][-1] = [91, "knn"]
        with self.assertRaisesRegex(ValueError, "Ranked item is ineligible"):
            self.check()

    def test_recent_uses_prior_basket_and_numeric_ties_when_current_is_all_new(self):
        self.historical[0]["baskets"][-1][1] = [91]
        self.check()
        self.rankers.rank.assert_called_once_with(1, START, self.when, [3, 12, 91], 3)

    def test_locked_window_refused_before_payload_and_fitting(self):
        self.manifest["window_utc_ms"][0] = PREVIOUS_PERIOD_START
        self.path.write_text(json.dumps(self.manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "locked September"):
            evaluate_roster(self.path, self.policy, load_training=self.loader)
        self.loader.assert_not_called()

    def test_locked_catalog_extension_and_history_refused(self):
        self.catalog[0][1] = PREVIOUS_PERIOD_START
        with self.assertRaisesRegex(ValueError, "excluded time"):
            self.check()
        self.loader.assert_not_called()
        _, end = window_ms(self.policy["reserved_test"]["window_utc_start_inclusive_end_exclusive"])
        when = end + 10
        self.manifest["window_utc_ms"] = [end, end + SESSION_GAP_MS + 100]
        self.catalog[0][1] = when
        self.roster[0].update(query_ms=when, through_ms=when + 1)
        for row in (self.roster[0], self.historical[0]):
            row["key"] = [1, end - 1, when]
        self.historical[0]["baskets"] = [[end - 1, [12, 3]], [when, [91, 12]]]
        with self.assertRaisesRegex(ValueError, "outside the observed prefix or inside the locked period"):
            self.check()
        self.rankers.rank.assert_not_called()

    def test_history_cannot_be_missing_or_matched_to_another_query(self):
        self.historical[0]["key"][0] = True
        with self.assertRaisesRegex(ValueError, "history and roster keys differ"):
            self.check()
        self.historical.clear()
        with self.assertRaisesRegex(ValueError, "Roster and history lengths differ"):
            self.check()
        self.rankers.rank.assert_not_called()

    def test_only_prior_and_current_baskets_can_be_used(self):
        self.historical[0]["baskets"].append([self.when + 1, [2]])
        with self.assertRaisesRegex(ValueError, "outside the observed prefix"):
            self.check()
        self.rankers.rank.assert_not_called()

    def test_new_catalog_receipt_required_for_observed_item(self):
        self.catalog[0][1] += 1
        with self.assertRaisesRegex(ValueError, "without a first-view receipt"):
            self.check()
        self.rankers.rank.assert_not_called()

    def test_gap_and_maturity_require_frozen_rules(self):
        self.historical[0]["baskets"].insert(1, [START, [12]])
        with self.assertRaisesRegex(ValueError, "repeated time or session gap"):
            self.check()
        self.historical[0]["baskets"].pop(1)
        self.manifest["window_utc_ms"][1] = self.when + SESSION_GAP_MS - 1
        with self.assertRaisesRegex(ValueError, "mature"):
            self.check()
        self.rankers.rank.assert_not_called()

    def test_retained_needs_matching_scope_and_source_receipts(self):
        self.manifest.update(role="retained", source_version="fixture", approval_ref="scope-approved", item_mapping_ref="map")
        with self.assertRaisesRegex(ValueError, "recorded approval reference"):
            self.check("wrong")
        with self.assertRaisesRegex(ValueError, "history_export_ref"):
            self.check("scope-approved")
        self.loader.assert_not_called()
        self.manifest.update(history_export_ref="history-receipt", first_view_export_ref="catalog-receipt")
        report = self.check("scope-approved")
        self.assertIsInstance(report["adoption_gates_met"], bool)


if __name__ == "__main__":
    unittest.main()
