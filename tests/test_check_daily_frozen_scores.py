from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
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

    def make_delivery(self, count, *, revision="2"):
        self.approval = ApprovalPacket(self.root, orders=count)
        self.approval.day["revision"] = revision
        for receipt in (self.approval.upstream, self.approval.local):
            receipt["day"]["revision"] = revision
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
        self.assertTrue(all(row["boundary_tie"] == {"selected": 1, "unselected": 9} for row in report["runs"]))
        self.assertNotIn("private-order", json.dumps(report))
        self.assertEqual(report["model_applicability"], "not_checked")
        self.assertEqual(report["score_timing"], {"status": "not_declared"})

    def test_boundary_tie_only_counts_the_group_split_by_the_last_slot(self):
        self.make_delivery(30)
        for row in self.rows:
            if row["rank"] == 1:
                row["score"] = 1.0
            elif row["rank"] > 5:
                row["score"] = 0.5
        report = self.check()
        for run in report["runs"]:
            self.assertEqual(run["boundary_tie"], {"selected": 2, "unselected": 2})
        for row in self.rows:
            if row["rank"] in (4, 5):
                row["score"] = 0.5
        for run in self.check()["runs"]:
            self.assertFalse(run["tie_at_budget_boundary"])
            self.assertNotIn("boundary_tie", run)
        self.make_delivery(9)
        self.assertNotIn("boundary_tie", self.check()["runs"][0])

    def test_score_receipt_uses_the_later_of_roster_freeze_and_queryable_scores(self):
        self.write()
        manifest = json.loads(self.manifest.read_bytes())
        manifest["score_ingestion"] = {
            "receipt_ref": "private-score-clock-proof",
            "received_at": "2026-03-09T00:07:00-04:00", "persisted_at": "2026-03-09T04:07:20Z",
        }
        for queryable, ready, limiting, seconds in (("04:08:00", "04:10:00", "roster_freeze", 0),
                                                    ("04:10:00", "04:10:00", "simultaneous", 0),
                                                    ("04:12:30.500000", "04:12:30.500000", "scores_queryable", 150.5)):
            with self.subTest(limiting=limiting):
                manifest["score_ingestion"]["queryable_at"] = f"2026-03-09T{queryable}Z"
                self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
                report = check_delivery(self.manifest)
                timing = report["score_timing"]
                self.assertEqual(timing["status"], "receipt_clocks_checked")
                self.assertEqual(timing["roster_and_scores_ready_at_utc"], f"2026-03-09T{ready}+00:00")
                self.assertEqual(timing["last_prerequisite"], limiting)
                self.assertEqual(timing["day_end_to_roster_and_scores_ready_seconds"], 600 + seconds)
                self.assertEqual(timing["roster_freeze_to_ready_seconds"], seconds)
                self.assertNotIn("private-score-clock-proof", json.dumps(report))

    def test_incomplete_and_reversed_score_receipt_clocks_are_flagged(self):
        self.write()
        manifest = json.loads(self.manifest.read_bytes())
        manifest["score_ingestion"] = {
            "receipt_ref": "test", "received_at": "2026-03-09T04:07:00Z", "persisted_at": "2026-03-09T04:08:00Z",
        }
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(PendingData, "score_ingestion.queryable_at"):
            check_delivery(self.manifest)
        manifest["score_ingestion"]["queryable_at"] = "2026-03-09T04:07:59Z"
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(HandoffError, "out of order for score_ingestion"):
            check_delivery(self.manifest)

    def test_only_selected_orders_contribute_to_approval_to_ready_wait(self):
        for count in (20, 9):
            with self.subTest(count=count):
                self.make_delivery(count)
                clocks = {self.rows[0]["order_id"]: "2026-03-08T06:30:00Z",
                          self.rows[1]["order_id"]: "2026-03-08T07:30:00Z"}
                for row in self.approval.rows + self.approval.local_rows:
                    if row["order_id"] in clocks:
                        row["occurred_at"] = clocks[row["order_id"]]
                self.approval.write()
                for row in self.rows:
                    if row["order_id"] in clocks:
                        row["prediction_time"] = clocks[row["order_id"]]
                self.write()
                manifest = json.loads(self.manifest.read_bytes())
                manifest["score_ingestion"] = {"receipt_ref": "fixture", "received_at": "2026-03-09T04:11:00Z",
                                                "persisted_at": "2026-03-09T04:12:00Z",
                                                "queryable_at": "2026-03-09T04:12:30.500000Z"}
                self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
                report = check_delivery(self.manifest)
                expected = ({"selected_orders": 2, "minimum": 74550.5, "median": 76350.5, "maximum": 78150.5}
                            if count == 20 else {"selected_orders": 0, "minimum": None, "median": None, "maximum": None})
                self.assertTrue(all(run["selected_approval_to_ready_seconds"] == expected for run in report["runs"]))
                self.assertNotIn("private-order", json.dumps(report))

    def test_cap_reuses_one_full_day_for_zero_nine_ten_nineteen_twenty(self):
        for count, capacity in ((0, 0), (9, 0), (10, 1), (19, 1), (20, 2)):
            with self.subTest(count=count):
                self.make_delivery(count)
                report = self.check()
                self.assertEqual((report["daily_capacity_per_run"], report["score_rows"]), (capacity, count * 20))

    def test_compare_score_revisions_reports_selection_changes_without_order_ids(self):
        self.make_delivery(19)
        self.write()
        previous = self.manifest
        self.root = self.root / "updated"
        self.root.mkdir()
        self.manifest = self.root / previous.name
        self.ledger = self.root / self.ledger.name
        self.make_delivery(20, revision="3")
        first_run = self.rows[:20]
        first_run[0]["score"] = 0.01
        self.runs[0]["model_sha256"] = "a" * 64
        for rank, row in enumerate(sorted(first_run, key=lambda row: (-row["score"], row["order_id"])), 1):
            row.update(rank=rank, alert=rank <= 2, model_sha256="a" * 64)
        self.write()

        args = [sys.executable, "-B", "-m", "scripts.check_daily_frozen_scores", "--compare-revisions",
                str(previous), str(self.manifest)]
        result = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report["status"], report["run_count"]), ("score_revisions_compared", 20))
        self.assertEqual(report["approval_changes"]["daily_capacity_if_accepted"], {"previous": 1, "updated": 2, "change": 1})
        first, *remaining = report["runs"]
        self.assertEqual((first["model_identity_matches"], first["kept"], first["added"], first["removed"]),
                         (False, 0, 2, 1))
        self.assertTrue(all((r["model_identity_matches"], r["kept"], r["added"], r["removed"]) == (True, 1, 1, 0)
                            for r in remaining))
        self.assertNotIn("private-order", result.stdout)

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
        malformed = "Malformed JSON in frozen_scores row"
        bad_score = "finite and within"
        for invalid, reason in ((float("inf"), malformed), (float("nan"), malformed),
                                (-0.1, bad_score), (1.0001, bad_score), (True, bad_score)):
            with self.subTest(invalid=invalid):
                self.rows[0]["score"] = invalid
                with self.assertRaisesRegex(HandoffError, reason):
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
