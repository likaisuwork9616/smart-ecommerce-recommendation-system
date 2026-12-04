from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from scripts.check_daily_approval_handoff import HandoffError, PendingData
from scripts.check_daily_frozen_scores import RUNS, check_delivery
from scripts.delay_daily_delivery_acceptance import VERSION_SOURCE, accept_day
from tests.test_check_daily_approval_handoff import ApprovalPacket


class TestFrozenDailyScoreEvidence(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.manifest = self.root / "scores.json"
        self.ledger = self.root / "scores.jsonl"
        self.saved_ranks = True
        self.make_delivery(10)

    def make_delivery(self, count):
        self.approval = ApprovalPacket(self.root, orders=count)
        self.approval.write()
        self.runs = []
        self.rows = []
        ids = sorted(row["order_id"] for row in self.approval.rows)
        for version, seed in RUNS:
            sample, candidate = VERSION_SOURCE[version]
            model = {"version": version, "seed": seed, "model_version": "fixture-fit",
                     "model_sha256": sha256(f"{version}/{seed}".encode()).hexdigest()}
            self.runs.append(dict(model, colsample_bytree=sample, candidate=candidate))
            for rank, order in enumerate(ids, start=1):
                self.rows.append(dict(model, order_id=order, prediction_time="2026-03-08T06:30:00.123456Z",
                                      score=0.75, rank=rank, alert=rank <= count // 10, outcome=None))

    def write(self):
        raw = "".join(json.dumps(row) + "\n" for row in reversed(self.rows)).encode()
        self.ledger.write_bytes(raw)
        self.manifest.write_text(json.dumps({
            "schema": "daily_frozen_score_delivery_v1", "score_source_ref": "fixture-score-receipt",
            "model_receipts_ref": "fixture-fit-receipts", "check_saved_ranks": self.saved_ranks, "runs": self.runs,
            "files": {
                "approval_manifest": {"file": self.approval.path.name,
                                      "sha256": sha256(self.approval.path.read_bytes()).hexdigest()},
                "frozen_scores": {"file": self.ledger.name, "sha256": sha256(raw).hexdigest()},
            },
        }), encoding="utf-8")

    def check(self):
        self.write()
        return check_delivery(self.manifest)

    def test_all_20_runs_and_ties_respect_daily_cap_and_privacy(self):
        report = self.check()
        self.assertEqual((report["eligible_orders"], report["daily_capacity_per_run"], report["score_rows"]), (10, 1, 200))
        self.assertEqual(report["run_count"], 20)
        self.assertTrue(all(row["tie_at_budget_boundary"] and row["research_selections"] == 1 for row in report["runs"]))
        self.assertNotIn("private-order", json.dumps(report))
        self.assertEqual(report["model_applicability"], "not_checked")

    def test_cap_reuses_one_full_day_for_zero_nine_ten_nineteen_twenty(self):
        for count, capacity in ((0, 0), (9, 0), (10, 1), (19, 1), (20, 2)):
            with self.subTest(count=count):
                self.make_delivery(count)
                report = self.check()
                self.assertEqual((report["daily_capacity_per_run"], report["score_rows"]), (capacity, count * 20))

    def test_labels_are_never_used_to_qualify_a_slot(self):
        expected = self.check()
        for row in self.rows:
            row["outcome"] = None if row["alert"] else 1
            row["route"] = "separate route"
        self.assertEqual(self.check(), expected)

    def test_missing_score_stays_pending_without_shrinking_roster(self):
        self.rows.pop()
        with self.assertRaisesRegex(PendingData, "Missing 1 scores in age10/101"):
            self.check()

    def test_order_substitution_fails_even_when_counts_equal(self):
        self.rows[0]["order_id"] = "substitute"
        with self.assertRaisesRegex(HandoffError, "exact approval clock, duplicate"):
            self.check()

    def test_additional_duplicate_fails(self):
        self.rows.append(dict(self.rows[0]))
        with self.assertRaisesRegex(HandoffError, "duplicate"):
            self.check()

    def test_missing_run_is_pending_and_wrong_setting_fails(self):
        self.runs.pop()
        with self.assertRaisesRegex(PendingData, "all 20"):
            self.check()
        self.make_delivery(10)
        self.runs[0]["colsample_bytree"] = 1.0
        with self.assertRaisesRegex(HandoffError, "different training setting"):
            self.check()

    def test_model_digest_must_match_receipt(self):
        self.rows[0]["model_sha256"] = "f" * 64
        with self.assertRaisesRegex(HandoffError, "Model identity"):
            self.check()

    def test_approval_timestamp_must_match_to_microsecond(self):
        self.rows[0]["prediction_time"] = "2026-03-08T06:30:00.123457Z"
        with self.assertRaisesRegex(HandoffError, "exact approval clock"):
            self.check()

    def test_non_finite_out_of_range_and_boolean_scores_fail(self):
        for invalid in (float("inf"), float("nan"), -0.1, 1.0001, True):
            with self.subTest(invalid=invalid):
                self.rows[0]["score"] = invalid
                with self.assertRaisesRegex(HandoffError, "finite and within"):
                    self.check()

    def test_tied_ranks_and_over_budget_alerts_fail(self):
        self.rows[0]["rank"], self.rows[1]["rank"] = 2, 1
        with self.assertRaisesRegex(HandoffError, "Saved rank or alert"):
            self.check()
        self.rows[0]["rank"], self.rows[1]["rank"] = 1, 2
        self.rows[1]["alert"] = True
        with self.assertRaisesRegex(HandoffError, "Saved rank or alert"):
            self.check()

    def test_score_order_has_priority_over_identity(self):
        self.rows[1]["score"] = 0.9
        self.rows[0].update(rank=2, alert=False)
        self.rows[1].update(rank=1, alert=True)
        self.assertEqual(self.check()["daily_capacity_per_run"], 1)

    def test_absent_legacy_rank_can_verify_flags_only(self):
        self.saved_ranks = False
        for row in self.rows:
            del row["rank"]
        run = self.check()["runs"][0]
        self.assertEqual((run["saved_alert_flags_checked"], run["saved_ranks_checked"]), (10, 0))

    def test_roster_and_score_bytes_must_match_exact_receipts(self):
        self.write()
        self.approval.path.write_bytes(self.approval.path.read_bytes() + b"\n")
        with self.assertRaisesRegex(HandoffError, "SHA-256 mismatch in manifest"):
            check_delivery(self.manifest)
        self.write()
        self.ledger.write_bytes(b"".join(self.ledger.read_bytes().splitlines(keepends=True)[1:]))
        with self.assertRaisesRegex(HandoffError, "SHA-256 mismatch in frozen_scores"):
            check_delivery(self.manifest)

    def test_rank_policy_matches_existing_historical_checker(self):
        self.make_delivery(19)
        report = self.check()
        clock = "2026-03-08 06:30:00.123456"
        roster = pd.DataFrame({"order_id": [row["order_id"] for row in self.approval.rows], "prediction_time": clock})
        ledger = []
        for row in self.rows:
            sample, candidate = VERSION_SOURCE[row["version"]]
            ledger.append(dict(row, prediction_time=clock, fold="2026-03", role="evaluation", model_version="2026-03",
                               candidate=candidate, colsample_bytree=sample, known_at_selection=False,
                               delay_score=row["score"], predicted_delayed=row["alert"]))
        historical, _ = accept_day(roster, pd.DataFrame(ledger), day="2026-03-08", fold="2026-03",
                                   model_version="2026-03", saved_rank_column="rank")
        self.assertEqual(report["daily_capacity_per_run"], historical["daily_capacity"])
        self.assertEqual(report["score_rows"], historical["score_rows"])
        self.assertEqual(sum(row["research_selections"] for row in report["runs"]), historical["alerts_across_runs"])


if __name__ == "__main__":
    unittest.main()
