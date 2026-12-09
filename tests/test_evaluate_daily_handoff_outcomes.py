from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts.check_daily_approval_handoff import HandoffError, PendingData
from scripts.check_daily_frozen_scores import RUNS, SCHEMA as SCORE_SCHEMA
from scripts.delay_daily_delivery_acceptance import VERSION_SOURCE
from scripts.evaluate_daily_handoff_outcomes import SCHEMA, evaluate_outcomes
from tests.test_check_daily_approval_handoff import ApprovalPacket


class TestDailyHandoffOutcomes(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.path = self.folder / "outcome-manifest.json"
        self.write_day(20)

    @staticmethod
    def descriptor(path):
        return {"file": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}

    def write_rows(self, name, rows):
        path = self.folder / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return self.descriptor(path)

    def write_day(self, count):
        approval = ApprovalPacket(self.folder, orders=count)
        approval.write()
        orders = sorted(row["order_id"] for row in approval.rows)
        models, scores = [], []
        for version, seed in RUNS:
            colsample, candidate = VERSION_SOURCE[version]
            model = {"version": version, "seed": seed, "model_version": "fixture-fit", "model_sha256": "a" * 64}
            models.append(dict(model, colsample_bytree=colsample, candidate=candidate))
            ranked = orders
            if (version, seed) == ("age08", 11) and len(orders) >= 5:
                ranked = [orders[2], orders[4], *orders[:2], orders[3], *orders[5:]]
            for rank, order in enumerate(ranked, 1):
                scores.append(dict(model, order_id=order, prediction_time="2026-03-08T06:30:00.123456Z",
                                   score=1 / rank, rank=rank, alert=rank <= count // 10))
        self.scores = self.folder / "score-delivery.json"
        self.scores.write_text(json.dumps({
            "schema": SCORE_SCHEMA, "score_source_ref": "fixture", "model_receipts_ref": "fixture",
            "check_saved_ranks": True, "runs": models,
            "files": {"approval_manifest": self.descriptor(approval.path),
                      "frozen_scores": self.write_rows("scores.jsonl", scores)},
        }), encoding="utf-8")
        self.cutoff = "2026-03-12T00:00:00Z"
        self.rows = [{"order_id": order, "prediction_time": "2026-03-08T01:30:00.123456-05:00",
                      "known_at": "2026-03-10T00:00:00Z", "delayed": 0} for order in orders]

    def write_outcomes(self):
        self.path.write_text(json.dumps({
            "schema": SCHEMA, "outcome_source_ref": "private-source-reference", "label_rule_ref": "fixture-label-rule",
            "evaluation_cutoff": self.cutoff,
            "files": {"score_delivery": self.descriptor(self.scores),
                      "outcomes": self.write_rows("outcomes.jsonl", reversed(self.rows))},
        }), encoding="utf-8")

    def evaluate(self):
        self.write_outcomes()
        return evaluate_outcomes(self.path)

    def test_known_and_unknown_orders_keep_the_same_fixed_capacity(self):
        for index in (0, 2):
            self.rows[index]["delayed"] = 1
        for index in (1, 3):
            self.rows[index].update(delayed=None, known_at=None)
        report = self.evaluate()
        self.assertEqual(report["eligible_orders"], 20)
        self.assertEqual(report["daily_capacity_per_run"], 2)
        self.assertEqual(report["outcomes"], {"late": 2, "on_time": 16, "unknown": 2})
        self.assertEqual(len(report["runs"]), 20)
        self.assertTrue(all(run["selected_orders"] == 2 for run in report["runs"]))
        runs = {(run["version"], run["seed"]): run for run in report["runs"]}
        self.assertEqual(runs["base08", 11], {
            "version": "base08", "seed": 11, "selected_orders": 2, "selected_outcomes_unknown": 1,
            "true_positives": 1, "false_positives": 0, "true_negatives": 16, "false_negatives": 1,
            "precision_on_known": 1, "recall_on_known": 0.5,
        })
        self.assertEqual(runs["age08", 11]["false_positives"], 1)
        self.assertEqual(runs["age08", 11]["precision_on_known"], 0.5)
        self.assertNotIn("private-", json.dumps(report))

    def test_missing_outcomes_do_not_become_unknown_rows(self):
        self.rows.pop()
        with self.assertRaisesRegex(PendingData, "1 eligible orders"):
            self.evaluate()

    def test_same_seed_comparison_keeps_offsetting_late_gains_and_losses_visible(self):
        for index in (0, 2):
            self.rows[index]["delayed"] = 1
        self.rows[1].update(delayed=None, known_at=None)
        pairs = self.evaluate()["paired_comparisons"]
        self.assertEqual(len(pairs), 10)
        self.assertEqual(pairs[0], {
            "baseline": "base08", "candidate": "age08", "seed": 11, "kept": 0,
            "added": {"late": 1, "on_time": 1, "unknown": 0},
            "removed": {"late": 1, "on_time": 0, "unknown": 1},
            "net_change": {"late": 0, "on_time": 1, "unknown": -1},
        })
        for pair in pairs[1:]:
            self.assertEqual(pair["kept"], 2)
            self.assertEqual(pair["added"], pair["removed"])
            self.assertEqual(sum(pair["added"].values()), 0)

    def test_swapped_or_duplicate_ids_fail_even_with_the_original_row_count(self):
        for order in ("other-order", self.rows[1]["order_id"]):
            with self.subTest(order=order):
                self.rows[0]["order_id"] = order
                with self.assertRaisesRegex(HandoffError, "Unexpected or duplicate order"):
                    self.evaluate()

    def test_early_outcome_and_exact_cutoff_outcome_are_rejected(self):
        for clock in ("2026-03-08T06:30:00.123455Z", self.cutoff):
            with self.subTest(clock=clock):
                self.rows[0]["known_at"] = clock
                with self.assertRaisesRegex(HandoffError, "outside approval and evaluation cutoff"):
                    self.evaluate()

    def test_wrong_approval_time_and_non_binary_labels_are_rejected(self):
        self.rows[0]["delayed"] = True
        with self.assertRaisesRegex(HandoffError, "Expected 0, 1 or null"):
            self.evaluate()
        self.rows[0].update(delayed=1, prediction_time="2026-03-08T06:30:00.123455Z")
        with self.assertRaisesRegex(HandoffError, "Prediction time differs"):
            self.evaluate()

    def test_absent_label_clock_and_cutoff_are_reported(self):
        self.rows[0].pop("delayed")
        with self.assertRaisesRegex(PendingData, "use null"):
            self.evaluate()
        self.rows[0].update(delayed=1, known_at=None)
        with self.assertRaisesRegex(PendingData, "known_at"):
            self.evaluate()
        self.cutoff = "2026-03-09T03:59:59Z"
        with self.assertRaisesRegex(HandoffError, "precedes the end of the business day"):
            self.evaluate()

    def test_unknown_and_zero_slot_days_preserve_undefined_rates(self):
        for count in (0, 9, 20):
            with self.subTest(count=count):
                self.write_day(count)
                for row in self.rows:
                    row.update(delayed=None, known_at=None)
                report = self.evaluate()
                self.assertEqual(report["outcomes"]["unknown"], count)
                for run in report["runs"]:
                    self.assertEqual(run["selected_outcomes_unknown"], count // 10)
                    self.assertIsNone(run["precision_on_known"])
                    self.assertIsNone(run["recall_on_known"])

    def test_bytes_of_the_frozen_score_manifest_and_outcomes_are_bound(self):
        self.write_outcomes()
        self.scores.write_bytes(self.scores.read_bytes() + b" ")
        with self.assertRaisesRegex(HandoffError, "SHA-256 mismatch in score delivery manifest"):
            evaluate_outcomes(self.path)
        self.write_outcomes()
        ledger = self.folder / "outcomes.jsonl"
        ledger.write_bytes(b" " + ledger.read_bytes())
        with self.assertRaisesRegex(HandoffError, "SHA-256 mismatch in outcomes"):
            evaluate_outcomes(self.path)

    def test_cli_outputs_aggregates_for_a_complete_delivery(self):
        self.write_outcomes()
        result = subprocess.run([sys.executable, "-B", "-m", "scripts.evaluate_daily_handoff_outcomes",
                                 "--manifest", str(self.path)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["status"], "outcomes_evaluated")
        self.assertNotIn("private-", result.stdout)
