from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.check_daily_approval_handoff import HandoffError, PendingData
from scripts.check_daily_frozen_scores import RUNS, SCHEMA as SCORE_SCHEMA
from scripts.check_daily_handoff import inventory_handoff
from scripts.check_daily_notifications import (
    SCHEMA as NOTIFICATION_SCHEMA, check_notification_calendar, check_notifications, compare_notification_revisions,
    compare_notified_to_updated_scores, delay_target_on_known, monthly_before_handoff, observed_receipt_recall_bounds,
)
from scripts.delay_daily_delivery_acceptance import VERSION_SOURCE
from scripts.evaluate_daily_handoff_outcomes import (
    SCHEMA, before_handoff_target, calendar_summary, compare_outcome_revisions, evaluate_calendar,
    evaluate_outcomes, monthly_recall, recall_target_sensitivity,
)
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

    def write_day(self, count, *, following_day=False, changed_model=None, revision="2", rekey=None):
        approval = ApprovalPacket(self.folder, orders=count)
        approval.day["revision"] = revision
        for receipt in (approval.upstream, approval.local):
            receipt["day"]["revision"] = revision
        if rekey is not None:
            original, replacement = rekey
            for row in approval.rows + approval.local_rows:
                if row["order_id"] == original:
                    row["order_id"] = replacement
        approval_time = "2026-03-08T01:30:00.123456-05:00"
        if following_day:
            approval_time = "2026-03-09T01:30:00.123456-04:00"
            approval.day.update(date="2026-03-09", start="2026-03-09T00:00:00-04:00", end="2026-03-10T00:00:00-04:00")
            for receipt in (approval.upstream, approval.local):
                receipt["day"].update(approval.day)
            approval.upstream["closed_at"] = "2026-03-10T04:02:00Z"
            for name in ("frozen_at", "close_received_at", "close_persisted_at", "close_queryable_at"):
                approval.local[name] = approval.local[name].replace("2026-03-09", "2026-03-10")
            for row in approval.rows + approval.local_rows:
                row["occurred_at"] = approval_time
            for part in approval.local["partitions"]:
                for name in ("received_at", "persisted_at", "queryable_at"):
                    part[name] = part[name].replace("2026-03-09", "2026-03-10")
        approval.write()
        orders = sorted(row["order_id"] for row in approval.rows)
        models, scores = [], []
        for version, seed in RUNS:
            colsample, candidate = VERSION_SOURCE[version]
            model = {"version": version, "seed": seed, "model_version": "fixture-fit", "model_sha256": "a" * 64}
            if (version, seed) == changed_model:
                model["model_version"] += "-updated"
            models.append(dict(model, colsample_bytree=colsample, candidate=candidate))
            ranked = orders
            if (version, seed) == ("age08", 11) and len(orders) >= 5:
                ranked = [orders[2], orders[4], *orders[:2], orders[3], *orders[5:]]
            for rank, order in enumerate(ranked, 1):
                scores.append(dict(model, order_id=order, prediction_time=approval_time,
                                   score=1 / rank, rank=rank, alert=rank <= count // 10))
        self.scores = self.folder / "score-delivery.json"
        self.scores.write_text(json.dumps({
            "schema": SCORE_SCHEMA, "score_source_ref": "fixture", "model_receipts_ref": "fixture",
            "check_saved_ranks": True, "runs": models,
            "files": {"approval_manifest": self.descriptor(approval.path),
                      "frozen_scores": self.write_rows("scores.jsonl", scores)},
        }), encoding="utf-8")
        self.cutoff = "2026-03-12T00:00:00Z"
        self.rows = [{"order_id": order, "prediction_time": approval_time,
                      "known_at": "2026-03-11T00:00:00Z", "delayed": 0} for order in orders]

    def write_outcomes(self, *, handoffs=False):
        self.path.write_text(json.dumps({
            "schema": SCHEMA, "outcome_source_ref": "private-source-reference", "label_rule_ref": "fixture-label-rule",
            **({"carrier_handoff_source_ref": "private-carrier-events"} if handoffs else {}),
            "evaluation_cutoff": self.cutoff,
            "files": {"score_delivery": self.descriptor(self.scores),
                      "outcomes": self.write_rows("outcomes.jsonl", reversed(self.rows))},
        }), encoding="utf-8")

    def evaluate(self):
        self.write_outcomes()
        return evaluate_outcomes(self.path)

    def write_score_clock(self):
        manifest = json.loads(self.scores.read_bytes())
        manifest["score_ingestion"] = {
            "receipt_ref": "private-receipt", "received_at": "2026-03-09T04:11:00Z",
            "persisted_at": "2026-03-09T04:12:00Z", "queryable_at": "2026-03-09T04:12:30Z",
        }
        self.scores.write_text(json.dumps(manifest), encoding="utf-8")

    def write_visibility(self, *, handoffs=True):
        self.write_outcomes(handoffs=handoffs)
        data = json.loads(self.path.read_bytes())
        data["carrier_visibility_source_ref"] = "private-visibility-source"
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def test_optional_carrier_visibility_distinguishes_scan_and_first_query_time(self):
        self.write_score_clock()
        for row, handoff in zip(self.rows, ("09:00", "09:30", "10:00", "10:10", "12:30", "12:29")):
            row["carrier_handoff_at"] = "2026-03-09T04:" + handoff + "Z"
        self.rows[0].update(delayed=None, known_at=None)
        self.write_outcomes(handoffs=True)
        old = evaluate_outcomes(self.path)
        self.assertNotIn("carrier_visibility", old)
        clocks = ("2026-03-09T04:09:00Z", "2026-03-09T04:10:00Z", "2026-03-09T12:10:30+08:00",
                  None, "2026-03-09T04:13:30Z", "2026-03-09T04:12:30Z")
        for row, clock in zip(self.rows, clocks):
            row["carrier_handoff_queryable_at"] = clock
        self.write_visibility()
        summary = evaluate_outcomes(self.path)
        self.assertEqual(summary["runs"], old["runs"])
        self.assertEqual(summary["paired_comparisons"], old["paired_comparisons"])
        data = summary["carrier_visibility"]
        self.assertEqual((data["eligible_orders"], data["without_recorded_handoff"]), (20, 14))
        self.assertEqual((data["recorded_handoffs"], data["known_query_times"], data["missing_query_times"]), (6, 5, 1))
        self.assertEqual(data["handoff_to_queryable_seconds"], dict(minimum=0, median=30, maximum=60))
        self.assertEqual(data["at_roster_freeze"], dict(status="checked", handoff_at_or_after=4, visible_before=1,
                                                       queryable_at_or_after=1, unknown_query_time=0))
        self.assertEqual(data["at_score_readiness"], dict(status="checked", handoff_at_or_after=1, visible_before=3,
                                                         queryable_at_or_after=1, unknown_query_time=1))
        self.assertFalse(data["selection_changed"])
        encoded = json.dumps(summary)
        self.assertNotIn("private-visibility", encoded)
        self.assertNotIn(self.rows[0]["order_id"], encoded)

    def test_carrier_visibility_without_score_or_outside_window_has_no_ready_estimate(self):
        self.rows[0].update(carrier_handoff_at="2026-03-09T04:00:00Z", carrier_handoff_queryable_at=None)
        self.write_visibility()
        data = evaluate_outcomes(self.path)["carrier_visibility"]
        self.assertIsNone(data["handoff_to_queryable_seconds"]["minimum"])
        self.assertEqual(data["at_score_readiness"], {"status": "missing_ready_clock"})
        self.assertEqual(data["at_roster_freeze"]["unknown_query_time"], 1)
        self.write_score_clock()
        self.cutoff = "2026-03-09T04:10:00Z"
        for row in self.rows:
            row.update(delayed=None, known_at=None)
        self.write_visibility()
        data = evaluate_outcomes(self.path)["carrier_visibility"]
        self.assertEqual(data["at_roster_freeze"]["status"], "checked")
        self.assertEqual(data["at_score_readiness"], {"status": "outside_evaluation_window"})

    def test_carrier_visibility_requires_both_sources_and_explicit_unknowns(self):
        row = self.rows[0]
        self.write_visibility(handoffs=False)
        with self.assertRaises(PendingData):
            evaluate_outcomes(self.path)
        row["carrier_handoff_at"] = "2026-03-09T04:09:00Z"
        self.write_visibility()
        with self.assertRaises(PendingData):
            evaluate_outcomes(self.path)
        row["carrier_handoff_queryable_at"] = row["carrier_handoff_at"]
        self.write_outcomes(handoffs=True)
        with self.assertRaises(PendingData):
            evaluate_outcomes(self.path)
        del row["carrier_handoff_at"]
        self.write_visibility()
        with self.assertRaises(HandoffError):
            evaluate_outcomes(self.path)

    def test_first_query_before_handoff_at_cutoff_or_missing_offset_is_rejected(self):
        for invalid in ("2026-03-09T04:08:59.999999Z", self.cutoff, "2026-03-09T04:09:00", False):
            self.rows[0].update(carrier_handoff_at="2026-03-09T04:09:00Z", carrier_handoff_queryable_at=invalid)
            self.write_visibility()
            with self.subTest(invalid=invalid), self.assertRaises(HandoffError):
                evaluate_outcomes(self.path)

    def notification(self, index, *, sent_at="2026-03-09T04:15:00Z"):
        row = self.rows[index]
        return {"order_id": row["order_id"], "notification_id": f"private-receipt-{index}",
                "prediction_time": row["prediction_time"], "sent_at": sent_at}

    def write_notifications(self, rows, *, version="base08", observed_through="2026-03-09T05:00:00Z", outcomes=None,
                            policy="fixture-dispatch-policy"):
        path = self.folder / "notification-manifest.json"
        files = {"score_delivery": self.descriptor(self.scores),
                 "successful_notifications": self.write_rows("notifications.jsonl", rows)}
        if outcomes is not None:
            files["outcome_manifest"] = self.descriptor(outcomes)
        path.write_text(json.dumps({
            "schema": NOTIFICATION_SCHEMA, "notification_source_ref": "private-log-ref",
            "dispatch_policy_ref": policy, "observed_through": observed_through,
            "run": {"version": version, "seed": 11}, "files": files,
        }), encoding="utf-8")
        return path

    def test_receipt_inventory_reports_stale_score_and_missing_notification_rows_together(self):
        self.write_outcomes()
        notification = self.write_notifications([self.notification(0)], outcomes=self.path)
        self.assertNotIn(notification.name, inventory_handoff(self.folder)["manifests"])
        manifests = inventory_handoff(self.folder, with_evidence=True)["manifests"]
        self.assertEqual(manifests[self.path.name]["status"], "present")
        self.assertEqual(manifests[notification.name]["status"], "present")

        self.write_score_clock()
        (self.folder / "notifications.jsonl").unlink()
        result = inventory_handoff(self.folder, with_evidence=True)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["manifests"][self.path.name]["files"]["score_delivery"]["status"], "mismatch")
        files = result["manifests"][notification.name]["files"]
        self.assertEqual(files["score_delivery"]["status"], "mismatch")
        self.assertEqual(files["successful_notifications"]["status"], "pending_data")
        self.assertEqual(files["outcome_manifest"]["status"], "present")

    def test_receipt_inventory_checks_optional_outcome_copy_when_declared(self):
        self.write_outcomes()
        notification = self.write_notifications([])
        result = inventory_handoff(self.folder, with_evidence=True)
        self.assertNotIn("outcome_manifest", result["manifests"][notification.name]["files"])

        copy = self.folder / "outcome-copy.json"
        copy.write_bytes(self.path.read_bytes())
        self.write_notifications([], outcomes=copy)
        copy.write_bytes(b"{}")
        result = inventory_handoff(self.folder, with_evidence=True)
        files = result["manifests"][notification.name]["files"]
        self.assertEqual(files["outcome_manifest"]["status"], "mismatch")
        self.assertEqual(files["score_delivery"]["status"], "present")

    def test_inventory_can_hash_received_payloads_while_other_evidence_is_missing(self):
        self.write_outcomes()
        notification = self.write_notifications([self.notification(0)], outcomes=self.path)
        with (self.folder / "notifications.jsonl").open("ab") as stream:
            stream.write(b"changed receipt bytes")
        self.path.unlink()

        baseline = inventory_handoff(self.folder, with_evidence=True)
        self.assertEqual(baseline["status"], "pending_data")
        self.assertEqual(baseline["manifests"][notification.name]["files"]["successful_notifications"],
                         {"status": "present"})
        args = [sys.executable, "-B", "-m", "scripts.check_daily_handoff", "--directory", str(self.folder),
                "--inventory", "--with-evidence", "--verify-payloads"]
        run = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 1, run.stderr)
        result = json.loads(run.stdout)
        revision = result["manifests"][notification.name]["files"]
        self.assertEqual(revision["successful_notifications"]["status"], "mismatch")
        self.assertIn("SHA-256 mismatch", revision["successful_notifications"]["reason"])
        self.assertEqual(revision["outcome_manifest"]["status"], "pending_data")
        self.assertEqual(revision["score_delivery"], {"status": "present", "sha256_verified": True})
        self.assertGreater(result["file_references_verified_sha256"], 0)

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
            "version": "base08", "seed": 11, "model_identity_sha256": sha256(
                json.dumps(("fixture-fit", "a" * 64), separators=(",", ":")).encode("ascii")
            ).hexdigest(), "selected_orders": 2, "selected_outcomes_unknown": 1, "unselected_outcomes_unknown": 1,
            "true_positives": 1, "false_positives": 0, "true_negatives": 16, "false_negatives": 1,
            "selected_late_at_readiness": {
                "before_handoff": 0, "already_handed_off": 0, "missing_handoff": 1, "missing_ready_after_freeze": 0,
                "minimum_recall_on_known": 0, "maximum_recall_on_known": 0.5,
            },
            "known_late_hits_by_tie_break": {"minimum": 1, "maximum": 1},
            "recall_bounds_with_ties_and_unknowns": {
                "minimum": 1 / 3, "maximum": 2 / 3,
                "selected_unknown_for_minimum": 1, "selected_unknown_for_maximum": 1,
            },
            "precision_on_known": 1, "recall_on_known": 0.5,
            "outcome_bounds": {"precision": {"minimum": 0.5, "maximum": 1.0},
                               "recall": {"minimum": 1 / 3, "maximum": 2 / 3},
                               "false_positives": {"minimum": 0, "maximum": 1}},
        })
        self.assertEqual(runs["age08", 11]["false_positives"], 1)
        self.assertEqual(runs["age08", 11]["precision_on_known"], 0.5)
        self.assertNotIn("private-", json.dumps(report))

    def test_twenty_selections_use_the_same_readiness_cutoff_and_all_known_late_orders(self):
        self.write_score_clock()
        for index, clock in ((0, "04:12:30"), (1, "04:12:30.000001"), (2, "04:13:00"), (4, None)):
            self.rows[index].update(delayed=1, carrier_handoff_at=f"2026-03-09T{clock}Z" if clock else None)
        self.write_outcomes(handoffs=True)
        report = evaluate_outcomes(self.path)
        self.assertEqual(len(report["runs"]), 20)
        for run in report["runs"]:
            with self.subTest(version=run["version"], seed=run["seed"]):
                special = (run["version"], run["seed"]) == ("age08", 11)
                self.assertEqual(run["selected_late_at_readiness"], {
                    "before_handoff": 1, "already_handed_off": int(not special), "missing_handoff": int(special),
                    "missing_ready_after_freeze": 0, "minimum_recall_on_known": 0.25,
                    "maximum_recall_on_known": 0.5 if special else 0.25,
                })
        self.assertEqual(report["notification_delivery"], "not_checked")
        self.assertNotIn("private-", json.dumps(report))

    def test_freeze_alone_excludes_early_handoffs_without_claiming_readiness(self):
        self.rows[0].update(delayed=1, carrier_handoff_at="2026-03-09T04:10:00Z")
        self.rows[1].update(delayed=1, carrier_handoff_at="2026-03-09T04:10:00.000001Z")
        self.write_outcomes(handoffs=True)
        day = evaluate_outcomes(self.path)
        runs = {(row["version"], row["seed"]): row for row in day["runs"]}
        self.assertEqual(runs["base08", 11]["selected_late_at_readiness"], {
            "before_handoff": 0, "already_handed_off": 1, "missing_handoff": 0, "missing_ready_after_freeze": 1,
            "minimum_recall_on_known": 0, "maximum_recall_on_known": 0.5,
        })
        self.write_score_clock()
        self.rows[0].update(carrier_handoff_at="2026-03-09T04:20:00Z")
        self.rows[1]["delayed"] = 0
        self.write_outcomes(handoffs=True)
        other = evaluate_outcomes(self.path)
        month = monthly_recall({"2026-03-08": day, "2026-03-09": other})["2026-03"]
        run = next(r for r in month["runs"] if (r["version"], r["seed"]) == ("base08", 11))
        self.assertEqual(run["selected_late_at_readiness"]["minimum_recall_on_known"], 1 / 3)
        self.assertEqual(run["selected_late_at_readiness"]["maximum_recall_on_known"], 2 / 3)

    def test_only_tied_slots_can_change_known_late_hits(self):
        self.write_day(40)
        scores = [json.loads(line) for line in (self.folder / "scores.jsonl").read_bytes().splitlines()]
        for row in scores:
            if (row["version"], row["seed"]) == ("base08", 11) and 2 <= row["rank"] <= 6:
                row["score"] = 0.5
        manifest = json.loads(self.scores.read_bytes())
        manifest["files"]["frozen_scores"] = self.write_rows("scores.jsonl", scores)
        self.scores.write_text(json.dumps(manifest), encoding="utf-8")
        for index in (0, 1, 2, 4):
            self.rows[index]["delayed"] = 1
        self.rows[5].update(delayed=None, known_at=None)
        report = self.evaluate()
        run = next(r for r in report["runs"] if (r["version"], r["seed"]) == ("base08", 11))
        self.assertEqual(run["true_positives"], 3)
        self.assertEqual(run["known_late_hits_by_tie_break"], {"minimum": 2, "maximum": 4})
        self.assertEqual(run["recall_bounds_with_ties_and_unknowns"], {
            "minimum": 2 / 4, "maximum": 4 / 4,
            "selected_unknown_for_minimum": 1, "selected_unknown_for_maximum": 0,
        })
        # The unknown cannot simultaneously be selected and enlarge the minimum's denominator.
        self.assertNotEqual(run["recall_bounds_with_ties_and_unknowns"]["minimum"], 2 / 5)
        self.assertNotIn("private-", json.dumps(report))

    def test_joint_bounds_recompute_after_combining_days_even_with_no_known_late_orders(self):
        no_late = self.evaluate()
        self.rows[0].update(delayed=None, known_at=None)
        inside = self.evaluate()
        self.rows[0].update(delayed=0, known_at="2026-03-11T00:00:00Z")
        self.rows[2].update(delayed=None, known_at=None)
        outside = self.evaluate()
        self.rows[0].update(delayed=1)
        known = self.evaluate()

        def bounds(*days):
            month = monthly_recall({f"2026-03-{i:02}": day for i, day in enumerate(days, 1)})["2026-03"]
            run = next(row for row in month["runs"] if (row["version"], row["seed"]) == ("base08", 11))
            result = run["recall_bounds_with_ties_and_unknowns"]
            return result["minimum"], result["maximum"]

        self.assertEqual(bounds(no_late), (None, None))
        self.assertEqual(bounds(inside), (1, 1))
        self.assertEqual(bounds(outside), (0, 0))
        self.assertEqual(bounds(inside, outside), (0, 1))
        self.assertEqual(bounds(inside, outside, known), (1 / 3, 1))

    def test_missing_outcomes_do_not_become_unknown_rows(self):
        self.rows.pop()
        with self.assertRaisesRegex(PendingData, "1 eligible orders"):
            self.evaluate()

    def test_outcome_revision_cli_counts_maturity_corrections_and_withdrawals(self):
        for index in (0, 4, 7):
            self.rows[index]["delayed"] = 1
        for index in (2, 3, 6):
            self.rows[index].update(delayed=None, known_at=None)
        for index in (0, 1, 2):
            self.rows[index]["carrier_handoff_at"] = "2026-03-10T12:00:00Z"
        self.write_outcomes(handoffs=True)
        previous = self.path
        self.folder = self.folder / "updated"
        self.folder.mkdir()
        self.path = self.folder / previous.name
        self.write_day(20)
        self.cutoff = "2026-03-13T00:00:00Z"
        for index in (0, 1, 2):
            self.rows[index]["delayed"] = 1
        for index in (4, 5, 6):
            self.rows[index].update(delayed=None, known_at=None)
        self.rows[0]["known_at"] = "2026-03-10T23:59:59.999999Z"
        self.rows[1]["known_at"] = "2026-03-11T00:00:00.000001Z"
        self.rows[7]["known_at"] = "2026-03-10T20:00:00-04:00"
        for index, clock in ((0, "2026-03-10T12:01:00Z"), (1, "2026-03-10T08:00:00-04:00"),
                             (3, "2026-03-10T12:00:00Z")):
            self.rows[index]["carrier_handoff_at"] = clock
        self.write_outcomes(handoffs=True)

        run = subprocess.run([sys.executable, "-B", "-m", "scripts.evaluate_daily_handoff_outcomes",
                              "--compare-revisions", str(previous), str(self.path)],
                             capture_output=True, text=True, check=True)
        result = json.loads(run.stdout)
        self.assertEqual(result["status"], "outcome_revisions_compared")
        self.assertNotIn("carrier_visibility_changes", result)
        self.assertEqual(result["previous"]["outcomes"], result["updated"]["outcomes"])
        self.assertEqual(result["outcome_clock_changes"], {
            "previous_clock_count": 17, "updated_clock_count": 17, "source_ref_matches": True,
            "added": 2, "removed": 2, "moved_earlier": 1, "moved_later": 1, "unchanged": 13,
        })
        self.assertEqual(result["carrier_clock_changes"], {
            "status": "compared", "previous_clock_count": 3, "updated_clock_count": 3,
            "source_ref_matches": True, "added": 1, "removed": 1, "changed": 1, "unchanged": 1,
        })
        self.assertEqual(result["outcome_transitions"], {
            "late": {"late": 1, "on_time": 1, "unknown": 1},
            "on_time": {"late": 1, "on_time": 12, "unknown": 1},
            "unknown": {"late": 1, "on_time": 1, "unknown": 1},
        })
        selections = {(row["version"], row["seed"]): row for row in result["selected_order_transitions"]}
        self.assertEqual(selections.keys(), set(RUNS))
        self.assertEqual(selections["base08", 11]["outcome_transitions"], {
            "late": {"late": 1, "on_time": 0, "unknown": 0},
            "on_time": {"late": 1, "on_time": 0, "unknown": 0},
            "unknown": {"late": 0, "on_time": 0, "unknown": 0},
        })
        self.assertEqual(selections["age08", 11]["outcome_transitions"], {
            "late": {"late": 0, "on_time": 0, "unknown": 1},
            "on_time": {"late": 0, "on_time": 0, "unknown": 0},
            "unknown": {"late": 1, "on_time": 0, "unknown": 0},
        })
        for row in selections.values():
            self.assertEqual(row["selected_orders"], 2)
            self.assertEqual(sum(sum(counts.values()) for counts in row["outcome_transitions"].values()), 2)
        self.assertNotIn("private-", run.stdout)
        with self.assertRaisesRegex(HandoffError, "cutoff precedes the previous cutoff"):
            compare_outcome_revisions((self.path, previous))

        for row in self.rows:
            row.pop("carrier_handoff_at", None)
        self.write_outcomes()
        manifest = json.loads(self.path.read_bytes())
        manifest["outcome_source_ref"] = "private-updated-source"
        self.path.write_text(json.dumps(manifest), encoding="utf-8")
        comparison = compare_outcome_revisions((previous, self.path))
        self.assertFalse(comparison["outcome_clock_changes"]["source_ref_matches"])
        self.assertEqual(comparison["carrier_clock_changes"], {
            "status": "missing_carrier_source", "previous_clock_count": 3, "updated_clock_count": None,
        })

    def test_compare_visibility_distinguishes_added_events_backfill_and_revised_waits(self):
        def save(rows):
            for index, (event, query) in enumerate(rows):
                self.rows[index].update(carrier_handoff_at=event, carrier_handoff_queryable_at=query)
            self.write_visibility()

        t0, t1, t2 = ("2026-03-09T04:" + x + "Z" for x in ("08:00", "09:00", "10:00"))
        save([(t0, t1), (t0, t1), (t0, t2), (t0, t1), (t0, None), (t0, t1), (t0, None), (t0, t1)])
        previous = self.path
        self.folder = self.folder / "revision"
        self.folder.mkdir()
        self.path = self.folder / previous.name
        self.write_day(20)
        save([(t1, t2), (t0, t2), (t0, t1), (t1, "2026-03-09T12:09:00+08:00"),
              (t0, t1), (t0, None), (t0, None), (None, None), (t0, t1)])
        manifest = json.loads(self.path.read_bytes())
        manifest["carrier_visibility_source_ref"] = "private-revised-query-source"
        self.path.write_text(json.dumps(manifest), encoding="utf-8")
        report = compare_outcome_revisions((previous, self.path))
        self.assertEqual(report["carrier_visibility_changes"], {
            "status": "compared", "previous_clock_count": 6, "updated_clock_count": 6,
            "source_ref_matches": False, "added_with_handoff": 1, "removed_with_handoff": 1,
            "on_shared_handoffs": dict(total=7, newly_known=1, no_longer_known=1, still_unknown=1, known_in_both=4),
            "query_time": dict(moved_earlier=1, moved_later=2, unchanged=1),
            "wait": dict(shorter=2, longer=1, unchanged=1),
        })
        self.assertNotIn("private-", json.dumps(report))

    def test_compare_visibility_does_not_treat_missing_source_as_zero_observations(self):
        self.write_outcomes(handoffs=True)
        previous = self.path
        self.folder = self.folder / "revision"
        self.folder.mkdir()
        self.path = self.folder / previous.name
        self.write_day(20)
        self.rows[1].update(carrier_handoff_at="2026-03-09T04:10:00Z", carrier_handoff_queryable_at=None)
        self.write_visibility()
        for paths, old, new in [((previous, self.path), None, 0), ((self.path, previous), 0, None)]:
            self.assertEqual(compare_outcome_revisions(paths)["carrier_visibility_changes"], {
                "status": "missing_visibility_source", "previous_clock_count": old, "updated_clock_count": new,
            })
        identical = compare_outcome_revisions((self.path, self.path))["carrier_visibility_changes"]
        self.assertTrue(identical["source_ref_matches"])
        self.assertEqual(identical["on_shared_handoffs"]["still_unknown"], 1)
        self.assertEqual(sum(identical["wait"].values()), 0)

    def test_outcome_revision_rejects_a_different_frozen_selection_or_label_rule(self):
        self.write_outcomes()
        previous = self.path
        self.folder = self.folder / "updated"
        self.folder.mkdir()
        self.path = self.folder / previous.name
        self.write_day(20, changed_model=("base08", 11))
        self.write_outcomes()
        with self.assertRaisesRegex(HandoffError, "same frozen scores and approval roster"):
            compare_outcome_revisions((previous, self.path))

        self.write_day(20)
        self.write_outcomes()
        manifest = json.loads(self.path.read_bytes())
        manifest["label_rule_ref"] = "different-label-rule"
        self.path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(HandoffError, "same label rule"):
            compare_outcome_revisions((previous, self.path))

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
            "before_handoff_change": {
                "added": {"confirmed": 0, "timing_unknown": 1},
                "removed": {"confirmed": 0, "timing_unknown": 1},
                "late_hits": {"minimum": -1, "maximum": 1},
                "recall_difference_on_known": {"minimum": -0.5, "maximum": 0.5},
            },
            "outcome_difference_bounds": {"late_hits": {"minimum": -1, "maximum": 0},
                                           "recall_difference": {"minimum": -1 / 3, "maximum": 0}},
        })
        for pair in pairs[1:]:
            self.assertEqual(pair["kept"], 2)
            self.assertEqual(pair["added"], pair["removed"])
            self.assertEqual(sum(pair["added"].values()), 0)
            self.assertEqual(pair["before_handoff_change"]["late_hits"], {"minimum": 0, "maximum": 0})

    def test_handoff_changes_keep_shared_uncertainty_out_of_the_difference(self):
        self.write_score_clock()
        for index, clock in ((0, "04:12:30"), (1, None), (2, "04:12:30.000001"), (4, None)):
            self.rows[index].update(delayed=1, carrier_handoff_at=f"2026-03-09T{clock}Z" if clock else None)
        self.write_outcomes(handoffs=True)
        first = evaluate_outcomes(self.path)
        pairs = first["paired_comparisons"]
        self.assertEqual(pairs[0]["before_handoff_change"], {
            "added": {"confirmed": 1, "timing_unknown": 1},
            "removed": {"confirmed": 0, "timing_unknown": 1},
            "late_hits": {"minimum": 0, "maximum": 2},
            "recall_difference_on_known": {"minimum": 0, "maximum": 0.5},
        })
        for pair in pairs[1:]:
            self.assertEqual(pair["before_handoff_change"]["recall_difference_on_known"], {"minimum": 0, "maximum": 0})
        for index in (0, 2, 4):
            self.rows[index]["delayed"] = 0
        self.rows[1]["carrier_handoff_at"] = "2026-03-09T04:13:00Z"
        self.write_outcomes(handoffs=True)
        second = evaluate_outcomes(self.path)
        month = monthly_recall({"2026-03-08": first, "2026-03-09": second})["2026-03"]
        change = month["paired_comparisons"][0]["before_handoff_change"]
        self.assertEqual(change["late_hits"], {"minimum": -1, "maximum": 1})
        self.assertEqual(change["recall_difference_on_known"], {"minimum": -0.2, "maximum": 0.2})

    def test_unselected_unknown_can_change_the_shared_recall_denominator(self):
        self.rows[2]["delayed"] = 1
        self.rows[3].update(delayed=None, known_at=None)
        pair = self.evaluate()["paired_comparisons"][0]
        self.assertEqual(pair["outcome_difference_bounds"], {
            "late_hits": {"minimum": 1, "maximum": 1},
            "recall_difference": {"minimum": 0.5, "maximum": 1.0},
        })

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
                    chance = run["outcome_bounds"]
                    self.assertEqual(chance["precision"], {"minimum": 0.0, "maximum": 1.0} if count == 20 else None)
                    recall = {"minimum": 0.0, "maximum": float(count == 20)} if count else None
                    self.assertEqual(chance["recall"], recall)
                change = report["paired_comparisons"][0]["outcome_difference_bounds"]["recall_difference"]
                expected_change = {"minimum": -1.0, "maximum": 1.0} if count == 20 else None
                if count == 9:
                    expected_change = {"minimum": 0.0, "maximum": 0.0}
                self.assertEqual(change, expected_change)

    def test_recall_bounds_when_every_possible_late_order_was_selected(self):
        self.rows[0].update(delayed=None, known_at=None)
        planned = self.evaluate()["runs"][0]
        self.assertIsNone(planned["recall_on_known"])
        self.assertEqual(planned["unselected_outcomes_unknown"], 0)
        self.assertEqual(planned["outcome_bounds"]["recall"], {"minimum": 1.0, "maximum": 1.0})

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

    def test_successful_receipt_wait_and_missing_send_are_reported_without_ids(self):
        self.write_score_clock()
        path = self.write_notifications([self.notification(0)])
        report = check_notifications(path)
        self.assertEqual(report["daily_capacity"], 2)
        self.assertEqual(report["successful_receipts"], 1)
        self.assertEqual(report["selected_without_success_receipt"], 1)
        self.assertEqual(report["approval_to_sent_seconds"]["median"], 78299.876544)
        self.assertEqual(report["ready_to_sent_seconds"], {"minimum": 150.0, "median": 150.0, "maximum": 150.0})
        self.assertEqual(report["observation"], {
            "roster_frozen_to_observation_end_seconds": 3000, "ready_to_observation_end_seconds": 2850,
        })
        self.assertEqual(report["notification_outcomes"], {"status": "not_declared"})
        self.assertNotIn("private-", json.dumps(report))

    def test_notification_for_another_run_or_wrong_approval_is_rejected(self):
        path = self.write_notifications([self.notification(0)], version="age08")
        with self.assertRaisesRegex(HandoffError, "outside the declared run"):
            check_notifications(path)
        row = dict(self.notification(0), prediction_time="2026-03-08T06:30:00.123455Z")
        with self.assertRaisesRegex(HandoffError, "approval time differs"):
            check_notifications(self.write_notifications([row]))

    def test_duplicate_notification_ids_and_duplicate_orders_are_rejected(self):
        first = self.notification(0)
        for wrong in (dict(self.notification(1), notification_id=first["notification_id"]),
                      dict(first, notification_id="second-success-for-the-same-order")):
            with self.subTest(wrong=wrong):
                path = self.write_notifications([first, wrong])
                with self.assertRaisesRegex(HandoffError, "Duplicate order or notification receipt"):
                    check_notifications(path)

    def test_notification_window_enforces_readiness_and_export_end(self):
        self.write_score_clock()
        for clock in ("2026-03-09T04:12:29.999999Z", "2026-03-09T05:00:00.000001Z"):
            with self.subTest(clock=clock):
                path = self.write_notifications([self.notification(0, sent_at=clock)])
                with self.assertRaisesRegex(HandoffError, "outside the checked delivery window"):
                    check_notifications(path)
        path = self.write_notifications([self.notification(0, sent_at="2026-03-09T05:00:00Z")])
        self.assertEqual(check_notifications(path)["successful_receipts"], 1)

    def test_empty_delivery_and_missing_score_clock_keep_time_unknown(self):
        self.write_day(9)
        report = check_notifications(self.write_notifications([]))
        self.assertEqual(report["eligible_orders"], 9)
        self.assertEqual(report["daily_capacity"], 0)
        self.assertEqual(report["successful_receipts"], 0)
        self.assertIsNone(report["approval_to_sent_seconds"]["median"])
        self.assertIsNone(report["roster_and_scores_ready_at_utc"])
        self.assertIsNone(report["ready_to_sent_seconds"])
        self.write_day(20)
        row = self.notification(0, sent_at="2026-03-09T04:09:59Z")
        with self.assertRaisesRegex(HandoffError, "outside the checked delivery window"):
            check_notifications(self.write_notifications([row]))

    def test_cli_exposes_notification_aggregate(self):
        manifest = self.write_notifications([self.notification(0)])
        result = subprocess.run([sys.executable, "-B", "-m", "scripts.check_daily_notifications",
                                 "--manifest", str(manifest)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["status"], "notification_receipts_checked")

    def test_compare_previous_notifications_to_the_updated_selection(self):
        self.write_day(40)
        previous = self.write_notifications([self.notification(index) for index in (0, 2, 4)], version="age08")
        self.folder = self.folder / "updated"
        self.folder.mkdir()
        self.write_day(40, revision="3", rekey=("private-order-10", "private-order-updated"),
                       changed_model=("age08", 11))

        result = subprocess.run([
            sys.executable, "-B", "-m", "scripts.check_daily_notifications", "--compare-updated-scores",
            str(previous), str(self.scores),
        ], capture_output=True, text=True, check=True)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "notified_orders_compared")
        self.assertEqual(report["run"], {"version": "age08", "seed": 11})
        self.assertFalse(report["model_identity_matches"])
        self.assertEqual(report["previous_successful_receipts"], 3)
        self.assertEqual(report["previous_success_still_selected"], 1)
        self.assertEqual(report["previous_success_eligible_not_selected"], 1)
        self.assertEqual(report["previous_success_no_longer_eligible"], 1)
        self.assertEqual(report["updated_selected_without_previous_success"], 3)
        self.assertEqual(report["same_day_budget_if_prior_successes_count"], {
            "updated_capacity": 4, "remaining_after_previous_successes": 1,
            "previous_successes_above_capacity": 0, "additional_orders": 3,
            "additional_orders_above_remaining": 2,
        })
        self.assertEqual(report["updated_selected_without_previous_success_breakdown"], {
            "retained_from_previous_selection": 1, "newly_selected": 2,
        })
        self.assertEqual(report["dispatch_policy_review"], "required")
        self.assertNotIn("private-", result.stdout)

    def test_reopened_day_can_shrink_to_zero_capacity_with_prior_successes(self):
        previous = self.write_notifications([self.notification(0), self.notification(1)])
        self.folder = self.folder / "updated"
        self.folder.mkdir()
        self.write_day(9, revision="3")
        report = compare_notified_to_updated_scores((previous, self.scores))
        self.assertEqual(report["same_day_budget_if_prior_successes_count"], {
            "updated_capacity": 0, "remaining_after_previous_successes": 0,
            "previous_successes_above_capacity": 2, "additional_orders": 0,
            "additional_orders_above_remaining": 0,
        })

    def test_compare_previous_notifications_reuses_the_approval_day_and_revision_guards(self):
        previous = self.write_notifications([self.notification(0)])
        self.folder = self.folder / "updated"
        self.folder.mkdir()
        self.write_day(21)
        with self.assertRaisesRegex(HandoffError, "claim the same batch revision"):
            compare_notified_to_updated_scores((previous, self.scores))
        self.write_day(20, following_day=True)
        with self.assertRaisesRegex(HandoffError, "same business day"):
            compare_notified_to_updated_scores((previous, self.scores))

    def test_notification_revision_comparison_separates_reused_ids_from_identical_receipts(self):
        self.write_day(30)
        previous = self.write_notifications([self.notification(index) for index in (0, 2, 4)], version="age08")
        self.folder = self.folder / "updated"
        self.folder.mkdir()
        self.write_day(30, revision="3", rekey=("private-order-10", "private-order-updated"))
        updated_rows = [self.notification(0), self.notification(2),
                        dict(self.notification(4), notification_id="private-new-receipt")]
        updated = self.write_notifications(updated_rows, version="age08", policy="updated-policy")

        run = subprocess.run([
            sys.executable, "-B", "-m", "scripts.check_daily_notifications", "--compare-revisions",
            str(previous), str(updated),
        ], capture_output=True, text=True, check=True)
        report = json.loads(run.stdout)
        self.assertEqual(report["status"], "notification_revisions_compared")
        self.assertEqual(report["previous"]["successful_receipts"], 3)
        self.assertEqual(report["updated"]["successful_receipts"], 3)
        self.assertEqual(report["unique_notified_orders"], 5)
        self.assertEqual(report["same_day_budget_if_prior_successes_count"], {
            "updated_capacity": 3, "remaining_after_previous_successes": 0,
            "previous_successes_above_capacity": 0, "additional_orders": 2,
            "additional_orders_above_remaining": 2,
        })
        self.assertEqual(report["orders_reported_in_both_revisions"], 1)
        self.assertEqual(report["identical_receipt_records"], 1)
        self.assertEqual(report["shared_receipt_ids_with_conflicting_details"], 1)
        self.assertEqual(report["orders_with_distinct_receipt_ids"], 0)
        self.assertEqual(report["receipt_ids_by_revision"], {
            "previous_only": 1, "updated_only": 1, "updated_only_sent_by_previous_cutoff": 1,
        })
        self.assertFalse(report["dispatch_policy_ref_matches"])
        self.assertNotIn("private-", run.stdout)

    def test_notification_revision_comparison_reports_a_second_receipt_for_the_same_order(self):
        previous = self.write_notifications([self.notification(0), self.notification(1)])
        self.folder = self.folder / "updated"
        self.folder.mkdir()
        self.write_day(20, revision="3")
        updated = self.write_notifications([
            dict(self.notification(0, sent_at="2026-03-09T05:01:00Z"), notification_id="private-later-receipt"),
            self.notification(1, sent_at="2026-03-09T04:17:00Z"),
        ], observed_through="2026-03-09T06:00:00Z")
        report = compare_notification_revisions((previous, updated))
        self.assertEqual(report["orders_reported_in_both_revisions"], 2)
        self.assertEqual(report["orders_with_distinct_receipt_ids"], 1)
        self.assertEqual(report["identical_receipt_records"], 0)
        self.assertEqual(report["shared_receipt_ids_with_conflicting_details"], 1)
        self.assertEqual(report["receipt_ids_by_revision"], {
            "previous_only": 1, "updated_only": 1, "updated_only_sent_by_previous_cutoff": 0,
        })
        self.assertTrue(report["dispatch_policy_ref_matches"])

    def test_receipt_comparison_includes_both_window_boundaries_and_keeps_outside_records(self):
        self.write_day(50)
        times = ("04:12:29.999999Z", "04:12:30Z", "04:14:00Z", "04:15:00Z", "04:15:00.000001Z")
        earlier = self.write_notifications([self.notification(index, sent_at="2026-03-09T" + clock)
                                            for index, clock in enumerate(times)])
        self.folder = self.folder / "revised"
        self.folder.mkdir()
        self.write_day(50, revision="3")
        self.write_score_clock()
        later = self.write_notifications([dict(self.notification(0), notification_id="new-receipt")],
                                         observed_through="2026-03-09T00:15:00-04:00")
        result = compare_notification_revisions((earlier, later))["receipt_window_comparison"]
        self.assertEqual(result["previous_start_utc"], "2026-03-09T04:10:00+00:00")
        self.assertEqual(result["updated_start_utc"], "2026-03-09T04:12:30+00:00")
        self.assertEqual(result["previous_only"], {
            "before_other_window": 1, "within_both_windows": 3, "after_other_window": 1,
        })
        self.assertEqual(result["updated_only"], {
            "before_other_window": 0, "within_both_windows": 1, "after_other_window": 0,
        })
        inverse = compare_notification_revisions((later, earlier))
        self.assertEqual(inverse["receipt_window_comparison"]["updated_only"], result["previous_only"])
        self.assertEqual(inverse["receipt_ids_by_revision"]["updated_only_sent_by_previous_cutoff"], 4)

    def test_notification_outcomes_compare_planned_recall_with_successful_sends(self):
        self.rows[0]["delayed"] = 1
        self.rows[2]["delayed"] = 1
        self.write_outcomes()
        manifest = self.write_notifications([self.notification(1)], outcomes=self.path)
        with patch("scripts.evaluate_daily_handoff_outcomes.verify_delivery", side_effect=AssertionError):
            report = check_notifications(manifest)
        outcomes = report["notification_outcomes"]
        self.assertEqual(outcomes["status"], "outcomes_matched")
        self.assertEqual(outcomes["outcomes"], {"late": 2, "on_time": 18, "unknown": 0})
        self.assertEqual(outcomes["planned"]["recall_on_known"], 0.5)
        self.assertEqual(outcomes["successful_receipts"]["recall_on_known"], 0)
        self.assertEqual(outcomes["successful_receipts"]["false_positives"], 1)
        self.assertEqual(outcomes["carrier_handoff"], {"status": "not_declared"})
        self.assertNotIn("private-", json.dumps(report))

    def test_notification_outcomes_reject_a_different_frozen_score_revision(self):
        self.write_outcomes()
        self.write_score_clock()
        manifest = self.write_notifications([self.notification(0)], outcomes=self.path)
        with self.assertRaisesRegex(HandoffError, "different score revision"):
            check_notifications(manifest)

    def test_notification_outcomes_require_a_cutoff_covering_the_observation_end(self):
        self.write_outcomes()
        manifest = self.write_notifications([], outcomes=self.path, observed_through="2026-03-12T00:00:01Z")
        with self.assertRaisesRegex(HandoffError, "cutoff precedes the notification observation end"):
            check_notifications(manifest)

    def test_notification_handoff_reports_early_equal_late_and_unknown_clocks(self):
        self.write_day(40)
        for index, handoff in enumerate(("04:20:00Z", "04:15:00Z", "04:14:00Z", None)):
            self.rows[index].update(delayed=int(index < 3),
                                    carrier_handoff_at=f"2026-03-09T{handoff}" if handoff else None)
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([self.notification(index) for index in range(4)], outcomes=self.path)
        summary = check_notifications(path)["notification_outcomes"]["carrier_handoff"]
        self.assertEqual(summary["status"], "handoff_clocks_checked")
        self.assertEqual(summary["all_successful_receipts"], {
            "before_handoff": 1, "at_or_after_handoff": 2, "handoff_unknown": 1,
            "lead_time_seconds": {"minimum": 300.0, "median": 300.0, "maximum": 300.0},
        })
        self.assertEqual(summary["known_late_receipts"]["handoff_unknown"], 0)
        self.assertEqual(summary["known_late_receipts"]["before_handoff"], 1)
        self.assertEqual(summary["known_late_before_handoff_recall"], {
            "known_late_orders": 3, "confirmed_recall": 1 / 3, "recall_if_unknown_handoffs_were_early": 1 / 3,
        })

    def test_before_handoff_recall_is_undefined_when_no_orders_are_known_late(self):
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([], outcomes=self.path)
        carrier = check_notifications(path)["notification_outcomes"]["carrier_handoff"]
        self.assertEqual(carrier["known_late_before_handoff_recall"], {
            "known_late_orders": 0, "confirmed_recall": None, "recall_if_unknown_handoffs_were_early": None,
        })

    def test_notification_outcomes_compare_readiness_to_all_and_selected_late_orders(self):
        self.write_day(30)
        self.write_score_clock()
        times = ("04:12:29Z", "04:12:30Z", "04:20:00Z", None, "04:12:00Z")
        for row, handoff in zip(self.rows[:5], times, strict=True):
            row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{handoff}" if handoff else None)
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([], outcomes=self.path)
        result = check_notifications(path)["notification_outcomes"]
        self.assertEqual(result["before_handoff_capacity_ceiling"], {
            "daily_slots": 3, "known_late_orders": 5, "possible_hits_with_confirmed_clocks": 1,
            "possible_hits_if_unknown_clocks_were_early": 2,
            "recall_ceiling_with_confirmed_clocks": 1 / 5, "recall_ceiling_if_unknown_clocks_were_early": 2 / 5,
        })
        self.assertEqual(result["readiness_lead_time"], {
            group: {"measured_orders": 1, "lead_time_seconds": {"minimum": 450, "median": 450, "maximum": 450}}
            for group in ("all_known_late_orders", "selected_known_late_orders")
        })
        readiness = result["readiness_vs_handoff"]
        self.assertEqual(readiness["all_known_late_orders"], {
            "ready_before_handoff": 1, "ready_at_or_after_handoff": 3, "missing_ready_clock": 0,
            "missing_handoff_clock": 1, "missing_both_clocks": 0,
        })
        self.assertEqual(readiness["selected_known_late_orders"], {
            "ready_before_handoff": 1, "ready_at_or_after_handoff": 2, "missing_ready_clock": 0,
            "missing_handoff_clock": 0, "missing_both_clocks": 0,
        })

    def test_carrier_handoff_clocks_require_a_source_and_a_valid_time(self):
        self.rows[0]["carrier_handoff_at"] = "2026-03-09T04:30:00Z"
        with self.assertRaisesRegex(PendingData, "carrier_handoff_source_ref"):
            self.evaluate()
        for clock in ("2026-03-08T06:30:00.123455Z", self.cutoff):
            with self.subTest(clock=clock):
                self.rows[0]["carrier_handoff_at"] = clock
                self.write_outcomes(handoffs=True)
                with self.assertRaisesRegex(HandoffError, "Carrier handoff falls outside"):
                    evaluate_outcomes(self.path)

    def test_handoffs_at_each_boundary_do_not_always_reduce_the_daily_ceiling(self):
        self.write_day(30)
        self.write_score_clock()
        for row, clock in zip(self.rows, ("04:00:00", "04:02:00", "04:05:00", "04:10:00",
                                          "04:12:30", "04:12:30.000001", None)):
            row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{clock}Z" if clock else None)
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([], outcomes=self.path)
        stage = check_notifications(path)["notification_outcomes"]["handoff_by_stage"]
        self.assertEqual(stage["all_known_late_orders"], {
            "by_day_end": 1, "waiting_for_close": 1, "waiting_for_approval_evidence": 1,
            "waiting_for_freeze": 1, "waiting_for_scores": 1, "after_ready": 1,
            "after_freeze_missing_ready": 0, "missing_handoff": 1,
        })
        self.assertEqual(sum(stage["selected_known_late_orders"].values()), 3)
        self.assertEqual(stage["daily_slot_ceiling_changes"], {
            "at_day_end": 3, "waiting_for_close": 0, "waiting_for_approval_evidence": 0,
            "waiting_for_freeze": 1, "waiting_for_scores": 1, "at_ready": 1, "missing_ready_clock": 0,
        })

    def test_missing_score_clock_does_not_hide_handoffs_before_freeze(self):
        for row, clock in zip(self.rows, ("04:07:00", "04:12:31", "04:14:00", "04:20:00")):
            row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{clock}Z")
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([], outcomes=self.path)
        stage = check_notifications(path)["notification_outcomes"]["handoff_by_stage"]
        self.assertEqual(stage["all_known_late_orders"]["waiting_for_freeze"], 1)
        self.assertEqual(stage["all_known_late_orders"]["after_freeze_missing_ready"], 3)
        self.assertEqual(stage["daily_slot_ceiling_changes"]["missing_ready_clock"], 2)
        self.assertEqual(stage["daily_slot_ceiling_changes"]["at_ready"], 0)

    def test_missing_scores_cannot_restore_capacity_for_handoffs_at_or_before_freeze(self):
        self.write_day(50)
        clocks = ("04:07:00", "04:10:00", "04:10:00.000001", None)
        for row, clock in zip(self.rows, clocks):
            row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{clock}Z" if clock else None)
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([], outcomes=self.path)
        result = check_notifications(path)["notification_outcomes"]
        capacity = result["before_handoff_capacity_ceiling"]
        self.assertEqual(capacity["possible_hits_with_confirmed_clocks"], 0)
        self.assertEqual(capacity["possible_hits_if_unknown_clocks_were_early"], 2)
        self.assertEqual(capacity["recall_ceiling_if_unknown_clocks_were_early"], 0.5)
        self.assertEqual(result["readiness_vs_handoff"]["all_known_late_orders"]["missing_ready_clock"], 3)

    def test_dispatch_delay_cli_uses_confirmed_clocks_and_strict_handoff_boundary(self):
        self.write_day(30)
        self.write_score_clock()
        for row, clock in zip(self.rows, ("04:17:30Z", "04:17:30.000001Z", None, "04:40:00Z")):
            row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{clock}" if clock else None)
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([], outcomes=self.path)
        command = [sys.executable, "-B", "-m", "scripts.check_daily_notifications", "--manifest", str(path)]
        process = subprocess.run([*command, "--delay-minutes", "5", "0", "5"], text=True,
                                 capture_output=True, check=True)
        result = json.loads(process.stdout)
        points = result["notification_outcomes"].pop("dispatch_delay_scenarios")
        coverage = result["notification_outcomes"].pop("dispatch_delay_coverage")
        self.assertEqual(coverage["all_known_late_orders"], {
            "status": "partial", "comparable_orders": 3, "orders_missing_clocks": 1,
        })
        self.assertEqual(coverage["selected_known_late_orders"], {
            "status": "partial", "comparable_orders": 2, "orders_missing_clocks": 1,
        })
        self.assertEqual(result, check_notifications(path))
        self.assertEqual(points, [
            {"minutes_after_ready": 0, "known_late_before_handoff": 3, "daily_slot_ceiling": 3,
             "optimistic_daily_slot_ceiling": 3, "optimistic_selected_before_handoff": 3,
             "selected_before_handoff": 2, "selected_lost_since_ready": 0},
            {"minutes_after_ready": 5, "known_late_before_handoff": 2, "daily_slot_ceiling": 2,
             "optimistic_daily_slot_ceiling": 3, "optimistic_selected_before_handoff": 2,
             "selected_before_handoff": 1, "selected_lost_since_ready": 1},
        ])
        self.assertNotIn("private-", process.stdout)
        invalid = subprocess.run([*command, "--delay-minutes", "-1"], text=True, capture_output=True)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("nonnegative", invalid.stderr)

    def test_delay_coverage_distinguishes_missing_clocks_from_zero_opportunities(self):
        self.rows[3]["delayed"] = 1
        self.write_outcomes()
        path = self.write_notifications([], outcomes=self.path)
        result = check_notifications(path, delay_minutes=(0,))["notification_outcomes"]
        coverage = result["dispatch_delay_coverage"]
        self.assertEqual(coverage["all_known_late_orders"], {
            "status": "no_comparable_clocks", "comparable_orders": 0, "orders_missing_clocks": 1,
        })
        self.assertEqual(coverage["selected_known_late_orders"]["status"], "no_known_late_orders")
        self.write_score_clock()
        self.rows[3]["carrier_handoff_at"] = "2026-03-09T04:12:30Z"
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([], outcomes=self.path)
        result = check_notifications(path, delay_minutes=(0,))["notification_outcomes"]
        self.assertEqual(result["dispatch_delay_scenarios"][0]["known_late_before_handoff"], 0)
        self.assertEqual(result["dispatch_delay_coverage"]["all_known_late_orders"], {
            "status": "complete", "comparable_orders": 1, "orders_missing_clocks": 0,
        })

    def test_delay_ceiling_with_missing_scores_still_respects_freeze_and_wait(self):
        self.write_day(40)
        for row, clock in zip(self.rows, ("04:10:00Z", "04:15:00Z", "04:15:00.000001Z", None, "04:25:00Z")):
            row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{clock}" if clock else None)
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([], outcomes=self.path)
        outcome = check_notifications(path, delay_minutes=(15, 0, 5))["notification_outcomes"]
        points = outcome["dispatch_delay_scenarios"]
        self.assertEqual([row["daily_slot_ceiling"] for row in points], [0, 0, 0])
        self.assertEqual([row["selected_before_handoff"] for row in points], [0, 0, 0])
        self.assertEqual([row["optimistic_daily_slot_ceiling"] for row in points], [4, 3, 1])
        self.assertEqual([row["optimistic_selected_before_handoff"] for row in points], [3, 2, 1])
        self.assertEqual(outcome["before_handoff_capacity_ceiling"]["possible_hits_if_unknown_clocks_were_early"],
                         points[0]["optimistic_daily_slot_ceiling"])

    def test_delay_ceiling_never_borrows_slots_for_missing_handoffs(self):
        self.write_day(9)
        self.rows[0]["delayed"] = 1
        self.write_outcomes()
        path = self.write_notifications([], outcomes=self.path)
        result = check_notifications(path, delay_minutes=(0, 30))["notification_outcomes"]
        for row in result["dispatch_delay_scenarios"]:
            self.assertEqual(row["optimistic_daily_slot_ceiling"], 0)
            self.assertEqual(row["optimistic_selected_before_handoff"], 0)

    def test_delay_target_reports_only_tested_minutes_separately_for_ceiling_and_actual_list(self):
        points = [
            {"minutes_after_ready": minutes, "daily_slot_ceiling": confirmed,
             "optimistic_daily_slot_ceiling": possible, "selected_before_handoff": retained,
             "optimistic_selected_before_handoff": potential}
            for minutes, confirmed, possible, retained, potential in (
                (0, 4, 5, 3, 4), (5, 3, 4, 2, 2), (25, 2, 3, 0, 1), (60, 1, 2, 0, 0)
            )
        ]
        target = delay_target_on_known(points, 3)
        self.assertEqual(target["daily_slot_ceiling"], {
            "last_tested_meeting_with_confirmed_clocks": 5, "first_tested_depending_on_clocks": 25,
            "first_tested_below_even_if_favorable": 60,
        })
        self.assertEqual(target["selected_before_handoff"], {
            "last_tested_meeting_with_confirmed_clocks": 0, "first_tested_depending_on_clocks": None,
            "first_tested_below_even_if_favorable": 5,
        })
        self.assertEqual(delay_target_on_known(points, None), {"status": "no_known_late"})
        self.assertIsNone(delay_target_on_known(points, 1)["daily_slot_ceiling"]["first_tested_below_even_if_favorable"])

    def test_before_handoff_capacity_ceiling_applies_the_budget_within_each_day(self):
        root = self.folder
        for directory, following in (("first", False), ("second", True)):
            self.folder = root / directory
            self.folder.mkdir()
            self.path = self.folder / "outcome-manifest.json"
            self.write_day(19, following_day=following)
            if not following:
                self.write_score_clock()
                for row, carrier in zip(self.rows[:2], ("04:20:00Z", "04:25:00Z"), strict=True):
                    row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{carrier}")
            self.write_outcomes(handoffs=not following)
            observed = "2026-03-10T05:00:00Z" if following else "2026-03-09T05:00:00Z"
            self.write_notifications([], observed_through=observed, outcomes=self.path)
        calendar = root / "calendar.json"
        calendar.write_text(json.dumps({"days": [{"date": "2026-03-08", "directory": "first"},
                                                 {"date": "2026-03-09", "directory": "second"}]}), encoding="utf-8")
        summary = check_notification_calendar(calendar, delay_minutes=(0, 8))["totals"]
        totals = summary["notification_outcomes"]
        monthly = summary["monthly_before_handoff"]["2026-03"]
        self.assertEqual(monthly["dispatch_delay_coverage"], totals["dispatch_delay_coverage"])
        self.assertEqual(monthly["dispatch_delay_scenarios"], totals["dispatch_delay_scenarios"])
        target = monthly["dispatch_delay_target_on_known"]
        self.assertEqual(target["daily_slot_ceiling"]["last_tested_meeting_with_confirmed_clocks"], 8)
        self.assertEqual(target["selected_before_handoff"]["first_tested_below_even_if_favorable"], 8)
        self.assertNotIn("dispatch_delay_target_on_known", totals)
        self.assertEqual(totals["dispatch_delay_coverage"]["all_known_late_orders"], {
            "status": "complete", "comparable_orders": 2, "orders_missing_clocks": 0,
        })
        self.assertEqual(totals["dispatch_delay_scenarios"], [
            {"minutes_after_ready": 0, "known_late_before_handoff": 2, "daily_slot_ceiling": 1,
             "optimistic_daily_slot_ceiling": 1, "optimistic_selected_before_handoff": 1,
             "selected_before_handoff": 1, "selected_lost_since_ready": 0},
            {"minutes_after_ready": 8, "known_late_before_handoff": 1, "daily_slot_ceiling": 1,
             "optimistic_daily_slot_ceiling": 1, "optimistic_selected_before_handoff": 0,
             "selected_before_handoff": 0, "selected_lost_since_ready": 1},
        ])
        self.assertEqual(totals["readiness_vs_handoff"]["all_known_late_orders"]["ready_before_handoff"], 2)
        self.assertEqual(totals["handoff_by_stage"]["daily_slot_ceiling_changes"]["at_ready"], 1)
        self.assertEqual(totals["before_handoff_capacity_ceiling"], {
            "daily_slots": 2, "known_late_orders": 2, "possible_hits_with_confirmed_clocks": 1,
            "possible_hits_if_unknown_clocks_were_early": 1,
            "recall_ceiling_with_confirmed_clocks": 0.5, "recall_ceiling_if_unknown_clocks_were_early": 0.5,
        })
        self.assertEqual(totals["before_handoff_gap"], {
            "selection_shortfall": 0, "selected_observed_misses": 1, "selected_observation_incomplete": 0,
        })
        self.assertEqual(totals["readiness_lead_time"], {
            "all_known_late_orders": {"measured_orders": 2,
                                      "lead_time_seconds": {"minimum": 450, "median": 600, "maximum": 750}},
            "selected_known_late_orders": {"measured_orders": 1,
                                           "lead_time_seconds": {"minimum": 450, "median": 450, "maximum": 450}},
        })

    def test_ready_selected_orders_distinguish_no_receipt_after_handoff_from_observation_ending_early(self):
        self.write_day(60)
        self.write_score_clock()
        handoffs = ("04:20:00Z", "04:15:00Z", "05:00:00Z", "05:00:01Z", "04:12:30Z", None)
        for row, handoff in zip(self.rows[:6], handoffs, strict=True):
            row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{handoff}" if handoff else None)
        self.rows[6].update(delayed=1, carrier_handoff_at="2026-03-09T04:20:00Z")
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([self.notification(0), self.notification(1)], outcomes=self.path)
        outcomes = check_notifications(path)["notification_outcomes"]
        self.assertEqual(outcomes["before_handoff_gap"], {
            "selection_shortfall": 1, "selected_observed_misses": 2, "selected_observation_incomplete": 1,
        })
        readiness = outcomes["readiness_vs_handoff"]
        self.assertEqual(readiness["selected_known_late_orders"]["ready_before_handoff"], 4)
        self.assertEqual(readiness["dispatch_for_selected_ready_before_handoff"], {
            "sent_before_handoff": 1, "sent_at_or_after_handoff": 1,
            "no_success_observed_through_handoff": 1, "no_success_observation_ends_before_handoff": 1,
        })
        self.assertEqual(outcomes["selected_late_delivery"], {
            "sent_before_handoff": 1, "sent_at_or_after_handoff": 1, "sent_missing_handoff": 0,
            "no_success_observed_through_handoff": 2, "no_success_observation_ends_before_handoff": 1,
            "no_success_missing_handoff": 1,
        })

    def test_observed_recall_varies_both_unknown_labels_and_missing_clocks_without_inventing_receipts(self):
        self.write_day(60)
        clocks = ("04:15:01", None, "04:15:01", None, "04:15:00", "04:30:00")
        for i, clock in enumerate(clocks):
            row = self.rows[i]
            row["carrier_handoff_at"] = f"2026-03-09T{clock}Z" if clock else None
            if i < 2:
                row["delayed"] = 1
            else:
                row.update(delayed=None, known_at=None)
        self.rows[9]["delayed"] = 1
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([self.notification(i) for i in range(5)], outcomes=self.path)
        result = check_notifications(path)["notification_outcomes"]["observed_receipt_recall_bounds"]
        self.assertEqual(result, {
            "unknown_outcomes_sent_before_handoff": 1, "unknown_outcomes_sent_missing_handoff": 1,
            "unknown_outcomes_without_possible_early_receipt": 2, "minimum": 1 / 6, "maximum": 4 / 5,
            "target_30_percent": "depends_on_unknowns",
        })

    def test_receipt_bounds_use_exact_threshold_and_skip_zero_denominators(self):
        for unknown, early, missing, bounds in ((0, 0, 0, (None, None)), (2, 0, 0, (0, 0)),
                                                 (2, 2, 0, (1, 1)), (2, 0, 2, (0, 1))):
            result = observed_receipt_recall_bounds(0, 0, 0, unknown, early, missing)
            self.assertEqual((result["minimum"], result["maximum"]), bounds)
            self.assertEqual(result["target_30_percent"], "no_known_late")
        for args, status in (((10, 3, 0, 1, 1, 0), "meets_even_worst_case"),
                             ((9, 1, 1, 2, 0, 1), "depends_on_unknowns"),
                             ((10, 1, 1, 1, 0, 1), "below_even_best_case")):
            self.assertEqual(observed_receipt_recall_bounds(*args)["target_30_percent"], status)

    def test_selected_late_receipts_do_not_require_score_clocks_or_carrier_source(self):
        self.rows[0]["delayed"] = self.rows[1]["delayed"] = 1
        self.write_outcomes()
        path = self.write_notifications([self.notification(0)], outcomes=self.path)
        result = check_notifications(path)["notification_outcomes"]
        delivery = result["selected_late_delivery"]
        self.assertEqual(delivery["sent_missing_handoff"], 1)
        self.assertEqual(delivery["no_success_missing_handoff"], 1)
        self.assertEqual(sum(delivery.values()), 2)
        self.rows[0]["carrier_handoff_at"] = "2026-03-09T04:15:00.000001Z"
        self.rows[1]["carrier_handoff_at"] = "2026-03-09T05:00:00.000001Z"
        self.write_outcomes(handoffs=True)
        path = self.write_notifications([self.notification(0)], outcomes=self.path)
        delivery = check_notifications(path)["notification_outcomes"]["selected_late_delivery"]
        self.assertEqual(delivery["sent_before_handoff"], 1)
        self.assertEqual(delivery["no_success_observation_ends_before_handoff"], 1)
        self.assertEqual(sum(delivery.values()), 2)

    def write_two_day_calendar(self, *, changed_model=None, with_notifications=False, handoff_times=(None, None)):
        root = self.folder
        first_handoff, second_handoff = handoff_times
        self.write_day(19)
        self.rows[0]["delayed"] = 1
        self.rows[0]["carrier_handoff_at"] = first_handoff
        if with_notifications:
            self.write_score_clock()
        self.write_outcomes(handoffs=first_handoff is not None)
        if with_notifications:
            self.write_notifications([self.notification(0)], outcomes=self.path)
        self.folder = root / "following-day"
        self.folder.mkdir()
        self.path = self.folder / self.path.name
        self.write_day(19, following_day=True, changed_model=changed_model)
        for index in (2, 3, 4):
            self.rows[index]["delayed"] = 1
        self.rows[0]["carrier_handoff_at"] = second_handoff
        self.write_outcomes(handoffs=second_handoff is not None)
        if with_notifications:
            self.write_notifications([self.notification(0, sent_at="2026-03-10T04:30:00Z")],
                                     observed_through="2026-03-10T05:00:00Z", outcomes=self.path)
        calendar = root / "calendar.json"
        calendar.write_text(json.dumps({"days": [
            {"date": "2026-03-09", "directory": "following-day"}, {"date": "2026-03-08", "directory": "."},
        ]}), encoding="utf-8")
        return calendar

    def test_monthly_target_varies_only_missing_clocks_of_selected_known_late(self):
        counts = dict(before_handoff=2, missing_ready_after_freeze=2, missing_handoff=1, already_handed_off=8)
        for required, status, low, high in (
            (None, "no_known_late", None, None), (2, "meets_on_known", 0, 0),
            (5, "depends_on_timing", 0, 3), (6, "below_even_if_timing_favorable", 1, 4),
        ):
            with self.subTest(required=required):
                self.assertEqual(before_handoff_target(counts, required), {
                    "status": status, "minimum_shortfall": low, "maximum_shortfall": high,
                })

    def test_calendar_summary_keeps_all_runs_and_omits_order_and_model_details(self):
        calendar = self.write_two_day_calendar(changed_model=("age08", 11))
        command = [sys.executable, "-B", "-m", "scripts.evaluate_daily_handoff_outcomes", "--summary"]
        result = subprocess.run([*command, "--calendar", str(calendar)], capture_output=True, text=True, check=True)
        report = json.loads(result.stdout)
        self.assertEqual(report["unchecked_days"], {})
        self.assertNotIn("days", report)
        self.assertNotIn("private-", result.stdout)
        self.assertNotIn("model_identity_sha256", result.stdout)
        self.assertEqual(report["notification_delivery"], "not_checked")
        month = report["monthly_recall"]["2026-03"]
        self.assertEqual((month["checked_days"], month["calendar_days"]), (2, 31))
        self.assertEqual(month["models_changed"], ["age08/11"])
        groups = month["before_handoff_target_on_known"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(set(groups[0]["runs"]), {f"{v}/{s}" for v, s in RUNS} - {"age08/11"})
        self.assertEqual(groups[0]["status"], "below_even_if_timing_favorable")
        self.assertEqual((groups[0]["minimum_shortfall"], groups[0]["maximum_shortfall"]), (1, 2))
        invalid = subprocess.run([*command, "--manifest", str(self.path)], capture_output=True, text=True)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("--summary requires --calendar", invalid.stderr)

    def test_calendar_sums_rounded_slots_and_recomputes_recall_from_counts(self):
        report = evaluate_calendar(self.write_two_day_calendar(changed_model=("age08", 11)))
        self.assertEqual(report["totals_status"], "complete")
        self.assertEqual(list(report["days"]), ["2026-03-08", "2026-03-09"])
        self.assertEqual(report["totals"]["eligible_order_days"], 38)
        self.assertEqual(report["totals"]["capacity_per_run"], 2)
        self.assertEqual(report["totals"]["outcome_order_days"], {"late": 4, "on_time": 34, "unknown": 0})
        runs = {(row["version"], row["seed"]): row for row in report["totals"]["runs"]}
        self.assertEqual(runs["base08", 11]["true_positives"], 1)
        self.assertEqual(runs["base08", 11]["recall_on_known"], 0.25)
        month = report["totals"]["monthly_recall"]["2026-03"]
        self.assertEqual((month["checked_days"], month["calendar_days"]), (2, 31))
        self.assertEqual(month["hits_needed_for_30_percent_on_known"], 2)
        self.assertEqual(month["daily_slot_ceiling_on_known"], 2)
        by_run = {(row["version"], row["seed"]): row for row in month["runs"]}
        self.assertEqual(by_run["base08", 11]["shortfall_for_30_percent_on_known"], 1)
        self.assertEqual(by_run["base08", 11]["target_30_percent_sensitivity"]["status"], "below_even_best_case")
        self.assertEqual(by_run["base08", 11]["recall_bounds"], {"minimum": 0.25, "maximum": 0.25})
        self.assertEqual(by_run["age08", 11], runs["age08", 11])
        self.assertEqual(runs["age08", 11], {"version": "age08", "seed": 11, "status": "models_changed",
                                            "distinct_models": 2})
        comparisons = report["totals"]["paired_comparisons"]
        self.assertEqual(comparisons[0], {"baseline": "base08", "candidate": "age08", "seed": 11,
                                          "status": "models_changed", "changed_versions": ["age08"]})
        self.assertTrue(all(pair["status"] == "summarized" for pair in comparisons[1:]))
        self.assertEqual(month["paired_comparisons"], comparisons)
        self.assertEqual(report["days"]["2026-03-09"]["paired_comparisons"][0]["added"]["late"], 1)

    def test_monthly_recall_keeps_days_separate_and_never_borrows_slots(self):
        self.write_day(9)
        for row in self.rows:
            row["delayed"] = 1
        below_capacity = self.evaluate()
        self.write_day(30)
        self.rows[0].update(delayed=None, known_at=None)
        no_known_late = self.evaluate()
        self.write_day(20, changed_model=("base08", 11))
        for row in self.rows[:10]:
            row["delayed"] = 1
        next_month = self.evaluate()
        months = monthly_recall({"2024-02-28": below_capacity, "2024-02-29": no_known_late,
                                 "2024-03-01": next_month, "2024-04-01": no_known_late})
        feb = months["2024-02"]
        self.assertEqual(feb["calendar_days"], 29)
        self.assertEqual(feb["daily_slot_ceiling_on_known"], 0)
        self.assertEqual(feb["hits_needed_for_30_percent_on_known"], 3)
        self.assertEqual(feb["unknown_outcomes"], 1)
        march = months["2024-03"]
        self.assertEqual(march["hits_needed_for_30_percent_on_known"], 3)
        self.assertTrue(all(run["shortfall_for_30_percent_on_known"] == 1 for run in march["runs"]))
        april = months["2024-04"]
        self.assertIsNone(april["paired_comparisons"][0]["before_handoff_change"]["recall_difference_on_known"])
        self.assertIsNone(april["hits_needed_for_30_percent_on_known"])
        self.assertTrue(all(run["shortfall_for_30_percent_on_known"] is None for run in april["runs"]))
        for run in april["runs"]:
            self.assertIsNone(run["selected_late_at_readiness"]["minimum_recall_on_known"])
            self.assertIsNone(run["selected_late_at_readiness"]["maximum_recall_on_known"])

        self.assertTrue(all(run["target_30_percent_sensitivity"]["status"] == "no_known_late"
                            for run in april["runs"]))

    def test_thirty_percent_target_counts_new_hits_in_the_denominator(self):
        for hits, late, inside, outside, best, worst, status in (
                (2, 10, 1, 0, 2, 2, "below_even_best_case"),
                (2, 10, 2, 2, 2, 3, "depends_on_unknowns"),
                (3, 10, 0, 1, 0, 1, "depends_on_unknowns"),
                (3, 9, 2, 1, 0, 0, "meets_even_worst_case"),
                (0, 7, 3, 0, 3, 3, "depends_on_unknowns")):
            with self.subTest(hits=hits, late=late, inside=inside, outside=outside):
                result = recall_target_sensitivity({
                    "true_positives": hits, "false_negatives": late - hits,
                    "selected_outcomes_unknown": inside, "unselected_outcomes_unknown": outside,
                })
                self.assertEqual(result, {
                    "selected_unknown": inside, "unselected_unknown": outside, "status": status,
                    "new_hits_needed_if_unselected_unknowns_on_time": best,
                    "new_hits_needed_if_unselected_unknowns_late": worst,
                })

    def test_calendar_keeps_paired_swaps_even_when_the_net_change_is_zero(self):
        report = evaluate_calendar(self.write_two_day_calendar())
        self.assertEqual(report["totals"]["outcome_order_days"]["late"], 4)
        comparisons = report["totals"]["paired_comparisons"]
        self.assertEqual(len(comparisons), 10)
        self.assertEqual(comparisons[0], {
            "baseline": "base08", "candidate": "age08", "seed": 11, "status": "summarized", "kept": 0,
            "added": {"late": 1, "on_time": 1, "unknown": 0},
            "removed": {"late": 1, "on_time": 1, "unknown": 0},
            "net_change": {"late": 0, "on_time": 0, "unknown": 0},
            "before_handoff_change": {
                "added": {"confirmed": 0, "timing_unknown": 1},
                "removed": {"confirmed": 0, "timing_unknown": 1},
                "late_hits": {"minimum": -1, "maximum": 1},
                "recall_difference_on_known": {"minimum": -0.25, "maximum": 0.25},
            },
            "outcome_difference_bounds": {"late_hits": {"minimum": 0, "maximum": 0},
                                           "recall_difference": {"minimum": 0.0, "maximum": 0.0}},
        })
        self.assertEqual(comparisons[1]["kept"], 2)

    def test_calendar_keeps_complete_days_when_other_outcomes_are_missing(self):
        calendar = self.write_two_day_calendar()
        self.path.unlink()
        result = subprocess.run([sys.executable, "-B", "-m", "scripts.evaluate_daily_handoff_outcomes",
                                 "--calendar", str(calendar)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "pending_data")
        self.assertEqual(report["days"]["2026-03-08"]["status"], "outcomes_evaluated")
        self.assertEqual(report["days"]["2026-03-09"]["status"], "pending_data")
        self.assertIsNone(report["totals"])
        summary = calendar_summary(report)
        self.assertIsNone(summary["monthly_recall"])
        self.assertEqual(summary["unchecked_days"], {"2026-03-09": "pending_data"})

    def test_calendar_never_combines_different_label_rules_or_mismatched_dates(self):
        calendar = self.write_two_day_calendar()
        manifest = json.loads(self.path.read_bytes())
        manifest["label_rule_ref"] = "later-label-rule"
        self.path.write_text(json.dumps(manifest), encoding="utf-8")
        report = evaluate_calendar(calendar)
        self.assertEqual(report["totals_status"], "different_label_rules")
        self.assertEqual(calendar_summary(report)["scope_conflicts"], report["scope_conflicts"])
        self.assertIsNone(calendar_summary(report)["monthly_recall"])
        self.assertIsNone(report["totals"])
        self.assertEqual(report["scope_conflicts"], {"label_rule_date_groups": [["2026-03-08"], ["2026-03-09"]]})
        plan = json.loads(calendar.read_bytes())
        plan["days"][0]["date"] = "2026-03-10"
        calendar.write_text(json.dumps(plan), encoding="utf-8")
        report = evaluate_calendar(calendar)
        self.assertEqual(report["status"], "mismatch")
        self.assertIn("received 2026-03-09", report["days"]["2026-03-10"]["reason"])

    def test_notification_calendar_counts_repeated_orders_and_measured_waits(self):
        calendar = self.write_two_day_calendar(with_notifications=True)
        result = subprocess.run([sys.executable, "-B", "-m", "scripts.check_daily_notifications",
                                 "--calendar", str(calendar)], capture_output=True, text=True, check=True)
        self.assertNotIn("private-", result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["totals_status"], "complete")
        totals = report["totals"]
        self.assertEqual((totals["daily_capacity"], totals["successful_receipts"],
                          totals["selected_without_success_receipt"]), (2, 2, 0))
        self.assertEqual(totals["unique_notified_orders"], 1)
        self.assertEqual(totals["orders_notified_on_multiple_days"], 1)
        self.assertEqual(totals["receipt_ids_reported_on_multiple_days"], 1)
        self.assertEqual(totals["repeated_notifications_by_day"], {
            day: {"repeated_orders": 1, "repeated_receipt_ids": 1} for day in ("2026-03-08", "2026-03-09")
        })
        self.assertAlmostEqual(totals["approval_to_sent_seconds"]["median"], 80549.876544)
        self.assertEqual((totals["ready_to_sent_days"], totals["ready_to_sent_receipts"]), (1, 1))
        self.assertEqual(totals["ready_to_sent_seconds"]["median"], 150)
        receipt = dict(self.notification(0, sent_at="2026-03-10T04:30:00Z"), notification_id="private-other-receipt")
        self.write_notifications([receipt], observed_through="2026-03-10T05:00:00Z", outcomes=self.path)
        later = check_notification_calendar(calendar)["totals"]
        self.assertEqual(later["repeated_notifications_by_day"], {
            day: {"repeated_orders": 1, "repeated_receipt_ids": 0} for day in ("2026-03-08", "2026-03-09")
        })

    def test_notification_calendar_reports_reused_receipt_ids_for_different_orders(self):
        calendar = self.write_two_day_calendar(with_notifications=True)
        self.write_day(19, following_day=True, rekey=("private-order-0", "private-order-replacement"))
        self.write_outcomes()
        self.write_notifications([self.notification(0, sent_at="2026-03-10T04:30:00Z")],
                                 observed_through="2026-03-10T05:00:00Z", outcomes=self.path)
        totals = check_notification_calendar(calendar)["totals"]
        self.assertEqual(totals["successful_receipts"], 2)
        self.assertEqual(totals["unique_notified_orders"], 2)
        self.assertEqual(totals["orders_notified_on_multiple_days"], 0)
        self.assertEqual(totals["receipt_ids_reported_on_multiple_days"], 1)
        self.assertEqual(totals["repeated_notifications_by_day"], {
            day: {"repeated_orders": 0, "repeated_receipt_ids": 1} for day in ("2026-03-08", "2026-03-09")
        })

    def test_notification_calendar_keeps_observation_lengths_for_days_without_successes(self):
        calendar = self.write_two_day_calendar(with_notifications=True)
        self.write_notifications([], observed_through="2026-03-10T04:10:00Z", outcomes=self.path)
        report = check_notification_calendar(calendar)
        day = report["days"]["2026-03-09"]
        self.assertEqual(day["selected_without_success_receipt"], 1)
        self.assertEqual(day["observation"], {
            "roster_frozen_to_observation_end_seconds": 0, "ready_to_observation_end_seconds": None,
        })
        self.assertEqual(report["totals"]["observation"], {
            "checked_days": 2, "days_with_ready_clock": 1,
            "roster_frozen_to_observation_end_seconds": {"minimum": 0, "median": 1500, "maximum": 3000},
            "ready_to_observation_end_seconds": {"minimum": 2850, "median": 2850, "maximum": 2850},
        })

    def test_monthly_target_shortfall_counts_each_lost_opportunity_only_once(self):
        calendar = self.folder / "calendar.json"
        calendar.write_text(json.dumps({"days": [{"date": "2026-03-08", "directory": "."}]}), encoding="utf-8")
        self.write_day(80)
        self.write_score_clock()
        clocks = ["04:20:00Z", None, "05:01:00Z", "04:30:00Z", "04:25:00Z", "04:11:00Z"]
        for i, row in enumerate(self.rows):
            if i < 6 or 8 <= i <= 28:
                clock = clocks[i] if i < 6 else ("04:22:00Z" if i < 10 else "04:10:00Z")
                row.update(delayed=1, carrier_handoff_at=f"2026-03-09T{clock}" if clock else None)
        self.write_outcomes(handoffs=True)
        self.write_notifications([self.notification(0), self.notification(1)], outcomes=self.path)
        month = check_notification_calendar(calendar)["totals"]["monthly_before_handoff"]["2026-03"]
        self.assertEqual((month["known_late"], month["hits_needed_for_30_percent_on_known"]), (27, 9))
        self.assertEqual(month["target_shortfall_breakdown"], {
            "daily_slots": 1, "readiness": 1, "selection": 1, "selected_timing": 1,
            "observed_dispatch_misses": 2, "incomplete_observation": 1, "sent_missing_handoff": 1,
        })
        self.assertEqual(sum(month["target_shortfall_breakdown"].values()), 9 - month["receipts_before_handoff"])

    def test_monthly_target_diagnoses_capacity_selection_timing_and_observed_receipts(self):
        calendar = self.folder / "calendar.json"
        calendar.write_text(json.dumps({"days": [{"date": "2026-03-08", "directory": "."}]}), encoding="utf-8")
        self.write_score_clock()

        def diagnostic(late, *, selected_clock=None, sent=False, declared=True):
            for i, row in enumerate(self.rows):
                clock = selected_clock if i == 0 else "2026-03-09T04:20:00Z"
                row.update(delayed=int(i in late), carrier_handoff_at=clock if declared else None)
            self.write_outcomes(handoffs=declared)
            self.write_notifications([self.notification(0)] if sent else [], outcomes=self.path)
            result = check_notification_calendar(calendar)["totals"]["monthly_before_handoff"]["2026-03"]
            self.assertEqual((result["checked_days"], result["calendar_days"]), (1, 31))
            losses = result["target_shortfall_breakdown"]
            if late:
                self.assertEqual(sum(losses.values()), max(0, result["hits_needed_for_30_percent_on_known"]
                                                           - result["receipts_before_handoff"]))
                self.assertTrue(all(value >= 0 for value in losses.values()))
            else:
                self.assertIsNone(losses)
            return result["target_30_percent_on_known"]

        self.assertEqual(diagnostic([]), "no_known_late")
        self.assertEqual(diagnostic(range(7)), "insufficient_daily_capacity_before_handoff")
        self.assertEqual(diagnostic([2, 3]), "insufficient_selected_late_orders")
        self.assertEqual(diagnostic([0, 2], selected_clock="2026-03-09T04:12:30Z"),
                         "insufficient_selected_before_handoff")
        self.assertEqual(diagnostic([0], selected_clock="2026-03-09T04:15:00Z", sent=True),
                         "insufficient_observed_receipts")
        self.assertEqual(diagnostic([0], sent=True, declared=False), "depends_on_missing_handoff_clocks")
        self.assertEqual(diagnostic([0], selected_clock="2026-03-09T04:15:00.000001Z", sent=True),
                         "met_on_observed_receipts")

    def test_notification_calendar_recomputes_recall_for_planned_and_successful_notifications(self):
        calendar = self.write_two_day_calendar(with_notifications=True)
        self.rows[0]["delayed"] = 1
        self.rows[1].update(delayed=None, known_at=None)
        self.write_outcomes()
        self.write_notifications([], observed_through="2026-03-10T05:00:00Z", outcomes=self.path)
        result = check_notification_calendar(calendar)["totals"]["notification_outcomes"]
        self.assertEqual(result["status"], "summarized")
        self.assertEqual((result["matched_days"], result["checked_days"]), (2, 2))
        self.assertEqual(result["outcome_order_days"], {"late": 5, "on_time": 32, "unknown": 1})
        self.assertEqual(result["planned"]["recall_on_known"], 2 / 5)
        self.assertEqual(result["successful_receipts"]["recall_on_known"], 1 / 5)
        self.assertEqual(result["successful_receipts"]["false_negatives"], 4)
        self.assertEqual(result["planned"]["outcome_bounds"]["recall"], {"minimum": 2 / 6, "maximum": 2 / 5})
        self.assertEqual(result["successful_receipts"]["outcome_bounds"]["recall"], {
            "minimum": 1 / 6, "maximum": 1 / 5,
        })

    def test_notification_calendar_preserves_receipt_totals_when_outcomes_cannot_be_combined(self):
        calendar = self.write_two_day_calendar(changed_model=("base08", 11), with_notifications=True)
        reports = check_notification_calendar(calendar, delay_minutes=(0, 10))
        totals = reports["totals"]
        self.assertEqual(totals["notification_outcomes"]["status"], "models_changed")
        month = totals["monthly_before_handoff"]["2026-03"]
        self.assertEqual(month["status"], "models_changed")
        self.assertNotIn("target_30_percent_on_known", month)
        self.assertNotIn("target_shortfall_breakdown", month)
        self.assertNotIn("dispatch_delay_scenarios", month)
        self.assertNotIn("dispatch_delay_target_on_known", month)
        self.assertNotIn("dispatch_delay_coverage", month)
        first, second = reports["days"].values()
        split = monthly_before_handoff({"2024-02-29": first, "2024-03-01": second}, {})
        self.assertEqual(split["2024-02"]["calendar_days"], 29)
        self.assertEqual(split["2024-03"]["status"], "summarized")
        for key, day in (("2024-02", first), ("2024-03", second)):
            for metric in ("dispatch_delay_coverage", "dispatch_delay_scenarios"):
                self.assertEqual(split[key][metric], day["notification_outcomes"][metric])
        self.assertNotEqual(split["2024-02"]["model_identity_sha256"], split["2024-03"]["model_identity_sha256"])
        self.assertEqual(totals["successful_receipts"], 2)
        self.assertEqual(reports["days"]["2026-03-08"]["notification_outcomes"]["status"], "outcomes_matched")

        self.write_notifications([], version="base10", observed_through="2026-03-10T05:00:00Z", outcomes=self.path)
        outcome_totals = check_notification_calendar(calendar)["totals"]["notification_outcomes"]
        self.assertEqual(outcome_totals["status"], "different_runs")

        manifest = json.loads(self.path.read_bytes())
        manifest["label_rule_ref"] = "different-label-rule"
        self.path.write_text(json.dumps(manifest), encoding="utf-8")
        self.write_notifications([], observed_through="2026-03-10T05:00:00Z", outcomes=self.path)
        report = check_notification_calendar(calendar)
        outcome_totals = report["totals"]["notification_outcomes"]
        self.assertEqual(outcome_totals["status"], "different_label_rules")
        self.assertEqual(report["totals"]["monthly_before_handoff"]["2026-03"]["status"], "different_label_rules")
        self.assertEqual(report["scope_conflicts"], {"label_rule_date_groups": [["2026-03-08"], ["2026-03-09"]]})

        self.write_notifications([], observed_through="2026-03-10T05:00:00Z")
        outcome_totals = check_notification_calendar(calendar)["totals"]["notification_outcomes"]
        self.assertEqual(outcome_totals, {"status": "missing_outcome_evidence", "matched_days": 1, "checked_days": 2})

    def test_notification_calendar_pools_early_lead_times_and_keeps_late_receipts_separate(self):
        calendar = self.write_two_day_calendar(
            with_notifications=True, handoff_times=("2026-03-09T04:20:00Z", "2026-03-10T04:32:00Z"),
        )
        report = check_notification_calendar(calendar)
        carrier = report["totals"]["notification_outcomes"]["carrier_handoff"]
        self.assertEqual(carrier["days_with_carrier_source"], 2)
        self.assertEqual(carrier["all_successful_receipts"], {
            "before_handoff": 2, "at_or_after_handoff": 0, "handoff_unknown": 0,
            "lead_time_seconds": {"minimum": 120, "median": 210, "maximum": 300},
        })
        self.assertEqual(carrier["known_late_receipts"]["before_handoff"], 1)
        self.assertEqual(carrier["known_late_receipts"]["lead_time_seconds"]["median"], 300)

    def test_notification_calendar_keeps_missing_carrier_source_in_the_unknown_count(self):
        calendar = self.write_two_day_calendar(with_notifications=True, handoff_times=("2026-03-09T04:15:00Z", None))
        report = check_notification_calendar(calendar)
        carrier = report["totals"]["notification_outcomes"]["carrier_handoff"]
        self.assertEqual((carrier["days_with_carrier_source"], carrier["checked_days"]), (1, 2))
        self.assertEqual(carrier["all_successful_receipts"], {
            "before_handoff": 0, "at_or_after_handoff": 1, "handoff_unknown": 1,
            "lead_time_seconds": {"minimum": None, "median": None, "maximum": None},
        })
        self.assertEqual(report["days"]["2026-03-09"]["notification_outcomes"]["carrier_handoff"]["status"],
                         "not_declared")

    def test_notification_calendar_bounds_before_handoff_recall_with_unknown_clocks(self):
        calendar = self.write_two_day_calendar(with_notifications=True, handoff_times=("2026-03-09T04:20:00Z", None))
        self.rows[0]["delayed"] = 1
        self.write_outcomes()
        self.write_notifications([self.notification(0, sent_at="2026-03-10T04:30:00Z")],
                                 observed_through="2026-03-10T05:00:00Z", outcomes=self.path)
        report = check_notification_calendar(calendar)
        carrier = report["totals"]["notification_outcomes"]["carrier_handoff"]
        self.assertEqual(carrier["known_late_receipts"]["handoff_unknown"], 1)
        self.assertEqual(carrier["known_late_before_handoff_recall"], {
            "known_late_orders": 5, "confirmed_recall": 1 / 5, "recall_if_unknown_handoffs_were_early": 2 / 5,
        })

    def test_notification_calendar_does_not_use_roster_freeze_as_score_readiness(self):
        calendar = self.write_two_day_calendar(
            with_notifications=True, handoff_times=("2026-03-09T04:20:00Z", "2026-03-10T04:32:00Z"),
        )
        self.rows[0]["delayed"] = 1
        self.write_outcomes(handoffs=True)
        self.write_notifications([self.notification(0, sent_at="2026-03-10T04:30:00Z")],
                                 observed_through="2026-03-10T05:00:00Z", outcomes=self.path)
        report = check_notification_calendar(calendar, delay_minutes=(0, 10))
        month = report["totals"]["monthly_before_handoff"]["2026-03"]
        self.assertEqual(month["dispatch_delay_coverage"]["selected_known_late_orders"], {
            "status": "partial", "comparable_orders": 1, "orders_missing_clocks": 1,
        })
        for point in month["dispatch_delay_scenarios"]:
            self.assertEqual(point["selected_before_handoff"] + point["selected_lost_since_ready"], 1)
        readiness = report["totals"]["notification_outcomes"]["readiness_vs_handoff"]
        self.assertEqual(readiness["all_known_late_orders"], {
            "ready_before_handoff": 1, "ready_at_or_after_handoff": 0, "missing_ready_clock": 1,
            "missing_handoff_clock": 0, "missing_both_clocks": 3,
        })
        self.assertEqual(readiness["selected_known_late_orders"], {
            "ready_before_handoff": 1, "ready_at_or_after_handoff": 0, "missing_ready_clock": 1,
            "missing_handoff_clock": 0, "missing_both_clocks": 0,
        })
        self.assertEqual(readiness["dispatch_for_selected_ready_before_handoff"], {
            "sent_before_handoff": 1, "sent_at_or_after_handoff": 0,
            "no_success_observed_through_handoff": 0, "no_success_observation_ends_before_handoff": 0,
        })

    def test_notification_calendar_keeps_daily_results_for_different_policies_or_missing_receipts(self):
        calendar = self.write_two_day_calendar(with_notifications=True)
        manifest = self.write_notifications([], policy="later-policy", observed_through="2026-03-10T05:00:00Z")
        report = check_notification_calendar(calendar)
        self.assertEqual(report["totals_status"], "different_dispatch_policies")
        self.assertIsNone(report["totals"])
        self.assertEqual(report["scope_conflicts"], {"dispatch_policy_date_groups": [["2026-03-08"], ["2026-03-09"]]})
        self.assertNotIn("later-policy", json.dumps(report))
        self.assertEqual(report["days"]["2026-03-09"]["selected_without_success_receipt"], 1)
        manifest.unlink()
        report = check_notification_calendar(calendar)
        self.assertEqual(report["status"], "pending_data")
        self.assertEqual(report["totals_status"], "incomplete_day_checks")
        self.assertEqual(report["days"]["2026-03-08"]["successful_receipts"], 1)
