from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import check_daily_approval_handoff
from scripts.check_daily_feature_versions import SCHEMA as FEATURE_SCHEMA
from scripts.check_daily_frozen_scores import RUNS, SCHEMA as SCORE_SCHEMA, check_delivery
from scripts.check_daily_handoff import calendar_coverage, check_calendar, check_handoff, inventory_handoff
from scripts.check_daily_historical_events import SCHEMA as EVENT_SCHEMA
from scripts.check_daily_notifications import SCHEMA as NOTIFICATION_SCHEMA, check_notification_days
from scripts.delay_daily_delivery_acceptance import VERSION_SOURCE
from scripts.evaluate_daily_handoff_outcomes import SCHEMA as OUTCOME_SCHEMA
from scripts.verify_daily_delivery_calendar import verify_delivery_calendar
from tests.test_check_daily_approval_handoff import ApprovalPacket


class TestDailyHandoffChecklist(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.approval = ApprovalPacket(self.folder, orders=0)

    def descriptor(self, path):
        return {"file": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}

    def save(self, manifest, schema, fields, inputs):
        files = {"approval_manifest": self.descriptor(self.approval.path)}
        for label, rows in inputs.items():
            path = self.folder / f"{label}.jsonl"
            path.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode("utf-8"))
            files[label] = self.descriptor(path)
        result = {"schema": schema, "files": files, **fields}
        path = self.folder / manifest
        path.write_text(json.dumps(result), encoding="utf-8")
        return path, result

    def write_complete_day(self, count=0, *, following_day=False, scope="fixture-approvals",
                           partition_queryable=None, frozen_at=None):
        self.approval = ApprovalPacket(self.folder, orders=count)
        self.approval.source["scope"] = scope
        for receipt in (self.approval.upstream, self.approval.local):
            receipt["source"]["scope"] = scope
        if following_day:
            self.approval.day.update(date="2026-03-09", start="2026-03-09T00:00:00-04:00",
                                     end="2026-03-10T00:00:00-04:00")
            for receipt in (self.approval.upstream, self.approval.local):
                receipt["day"].update(self.approval.day)
            self.approval.upstream["closed_at"] = "2026-03-10T04:02:00Z"
            for label in ("close_received_at", "close_persisted_at", "close_queryable_at", "frozen_at"):
                self.approval.local[label] = self.approval.local[label].replace("2026-03-09", "2026-03-10")
            for part in self.approval.local["partitions"]:
                for label in ("received_at", "persisted_at", "queryable_at"):
                    part[label] = part[label].replace("2026-03-09", "2026-03-10")
            for row in self.approval.rows + self.approval.local_rows:
                row["occurred_at"] = "2026-03-09T01:30:00.123456-04:00"
                row["approval_event_id"] += "-following-day"
        if partition_queryable:
            self.approval.local["partitions"][-1]["queryable_at"] = partition_queryable
        if frozen_at:
            self.approval.local["frozen_at"] = frozen_at
        self.approval.write()
        orders = sorted(self.approval.rows, key=lambda row: row["order_id"])
        use = [{"order_id": row["order_id"], "prediction_time": row["occurred_at"]} for row in orders]
        histories = [{"entity_type": "seller", "entity_key": "fixture-seller", "record_id": "s", "version_id": "old",
                      "effective_from": "2026-03-07T00:00:00Z", "effective_to": "open",
                      "available_from": "2026-03-07T00:00:01Z", "available_to": "open", "state": "active"}] if count else []
        self.feature, self.feature_manifest = self.save("feature-versions.json", FEATURE_SCHEMA, {
            "feature_dictionary_ref": "fixture", "interval_semantics_ref": "fixture",
            "join_mapping_ref": "fixture", "feature_usage_ref": "fixture",
            "dependencies": {"seller": {"entity_type": "seller", "min_entities": 1, "max_entities": 1}},
        }, {
            "version_history": histories,
            "required_joins": [{"order_id": row["order_id"], "joins": {"seller": ["fixture-seller"]}} for row in use],
            "used_versions": [dict(row, joins={"seller": {"fixture-seller": ["s", "old"]}}) for row in use],
        })
        events = [{"event_id": "fixture-event", "revision": "r1", "state": "active",
                   "occurred_at": "2026-03-06T06:00:00Z", "source_committed_at": "2026-03-06T06:00:01Z",
                   "received_at": "2026-03-06T06:00:02Z", "persisted_at": "2026-03-06T06:00:03Z",
                   "queryable_at": "2026-03-06T06:00:04Z", "available_to": "open"}] if count else []
        self.event, self.event_manifest = self.save("event-usage.json", EVENT_SCHEMA, {
            "event_source_ref": "fixture", "original_clock_ref": "fixture",
            "revision_semantics_ref": "fixture", "event_usage_ref": "fixture",
        }, {"event_revisions": events, "used_events": [
            dict(row, events=[["fixture-event", "r1"]] if index == 0 else []) for index, row in enumerate(use)
        ]})
        runs = []
        scores = []
        for model, seed in RUNS:
            sample, candidate = VERSION_SOURCE[model]
            identity = {"version": model, "seed": seed, "model_version": "fixture", "model_sha256": "a" * 64}
            runs.append(dict(identity, colsample_bytree=sample, candidate=candidate))
            scores.extend(dict(identity, **row, score=0.75, rank=rank, alert=rank <= count // 10)
                          for rank, row in enumerate(use, start=1))
        self.score, self.score_manifest = self.save("score-delivery.json", SCORE_SCHEMA, {
            "score_source_ref": "fixture", "model_receipts_ref": "fixture", "check_saved_ranks": True, "runs": runs,
        }, {"frozen_scores": reversed(scores)})

    def write_calendar(self, days):
        path = self.folder / "calendar.json"
        path.write_text(json.dumps({"days": [{"date": day, "directory": directory} for day, directory in days]}),
                        encoding="utf-8")
        return path

    def write_operational_calendar(self, *, link_outcomes=True, following_day=False, rule="fixture-label"):
        self.write_complete_day(10, following_day=following_day)
        score = self.descriptor(self.score)
        outcomes = self.folder / "outcomes.jsonl"
        rows = [{"order_id": row["order_id"], "prediction_time": row["occurred_at"], "delayed": 0,
                 "known_at": "2026-03-10T12:00:00Z"} for row in self.approval.rows]
        outcomes.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        outcome_manifest = self.folder / "outcome-manifest.json"
        outcome_manifest.write_text(json.dumps({
            "schema": OUTCOME_SCHEMA, "outcome_source_ref": "fixture-results", "label_rule_ref": rule,
            "evaluation_cutoff": "2026-03-11T12:00:00Z",
            "files": {"score_delivery": score, "outcomes": self.descriptor(outcomes)},
        }), encoding="utf-8")
        notifications = self.folder / "notifications.jsonl"
        notifications.write_bytes(b"")
        files = {"score_delivery": score, "successful_notifications": self.descriptor(notifications)}
        if link_outcomes:
            files["outcome_manifest"] = self.descriptor(outcome_manifest)
        receipt = self.folder / "notification-manifest.json"
        receipt.write_text(json.dumps({
            "schema": NOTIFICATION_SCHEMA, "notification_source_ref": "fixture-receipts",
            "dispatch_policy_ref": "fixture-policy",
            "observed_through": "2026-03-10T05:00:00Z" if following_day else "2026-03-09T05:00:00Z",
            "run": {"version": "base08", "seed": 11}, "files": files,
        }), encoding="utf-8")
        return self.write_calendar([(self.approval.day["date"], ".")]), receipt

    def test_operational_calendar_cli_binds_the_four_reports(self):
        calendar, _ = self.write_operational_calendar()
        run = subprocess.run([sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar",
                              "--calendar", str(calendar)], capture_output=True, text=True, check=True)
        result = json.loads(run.stdout)
        self.assertEqual(result["status"], "revisions_verified")
        self.assertEqual(result["verified_days"], 1)
        self.assertEqual(result["revision_binding"]["2026-03-08"], {"status": "revisions_matched"})
        self.assertNotIn(self.approval.rows[0]["order_id"], run.stdout)

    def test_operational_calendar_pins_the_evidence_across_calendar_formatting_but_rejects_new_receipts(self):
        calendar, notification = self.write_operational_calendar()
        approved = verify_delivery_calendar(calendar)
        self.assertEqual(approved["calendar_sha256"], self.descriptor(calendar)["sha256"])
        digest = approved["evidence_sha256"]
        self.assertRegex(digest, "^[0-9a-f]{64}$")

        plan = json.loads(calendar.read_bytes())
        calendar.write_text(json.dumps(plan, indent=2), encoding="utf-8")
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--calendar", str(calendar),
                "--expect-evidence-sha256", digest]
        accepted = subprocess.run(args, capture_output=True, text=True, check=True)
        self.assertNotEqual(json.loads(accepted.stdout)["calendar_sha256"], approved["calendar_sha256"])
        self.assertEqual(json.loads(accepted.stdout)["evidence_sha256"], digest)

        manifest = json.loads(notification.read_bytes())
        manifest["notification_source_ref"] = "replacement-receipt"
        notification.write_text(json.dumps(manifest), encoding="utf-8")
        rejected = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(rejected.returncode, 1, rejected.stderr)
        result = json.loads(rejected.stdout)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["verified_days"], 1)
        self.assertNotEqual(result["evidence_sha256"], digest)
        self.assertEqual(result["expected_evidence_sha256"], digest)

    def test_operational_calendar_identifies_changed_manifests_against_a_saved_receipt(self):
        calendar, notification = self.write_operational_calendar()
        saved_path = self.folder / "checked-receipt.json"
        saved = verify_delivery_calendar(calendar)
        saved_path.write_text(json.dumps(saved), encoding="utf-8")
        unchanged = verify_delivery_calendar(calendar, previous_receipt=saved_path)
        self.assertEqual(unchanged["receipt_comparison"], {
            "added_days": [], "removed_days": [], "changed_manifests": {},
        })

        manifest = json.loads(notification.read_bytes())
        manifest["notification_source_ref"] = "later-notification-source"
        notification.write_text(json.dumps(manifest), encoding="utf-8")
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--calendar", str(calendar),
                "--compare-with-receipt", str(saved_path)]
        comparison = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(comparison.returncode, 1, comparison.stderr)
        self.assertEqual(json.loads(comparison.stdout)["receipt_comparison"], {
            "added_days": [], "removed_days": [], "changed_manifests": {"2026-03-08": [notification.name]},
        })

        inventory = saved["checks"]["inventory"]["days"]["2026-03-08"]["manifests"]
        inventory[notification.name]["manifest_sha256"] = "0" * 64
        saved_path.write_text(json.dumps(saved), encoding="utf-8")
        altered = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(altered.returncode, 1, altered.stderr)
        self.assertIn("does not match its manifest inventory", json.loads(altered.stdout)["reason"])

    def test_operational_calendar_requires_the_notification_to_link_mature_outcomes(self):
        calendar, _ = self.write_operational_calendar(link_outcomes=False)
        result = verify_delivery_calendar(calendar)
        self.assertEqual(result["status"], "pending_data")
        self.assertEqual(result["checks"]["notifications"]["status"], "notification_receipts_checked")
        self.assertIn("Link the mature outcome manifest", result["revision_binding"]["2026-03-08"]["reason"])
        self.assertIsNone(result["evidence_sha256"])

    def test_required_date_range_is_independent_of_digest_and_month_boundaries(self):
        calendar, _ = self.write_operational_calendar()
        baseline = verify_delivery_calendar(calendar)
        self.assertNotIn("expected_date_range", baseline)
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--calendar", str(calendar),
                "--problems-only", "--expect-evidence-sha256", baseline["evidence_sha256"], "--expect-date-range"]
        matching = subprocess.run([*args, "2026-03-08", "2026-03-08"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(matching.stdout)["expected_date_range"]["status"], "matched")
        run = subprocess.run([*args, "2026-02-01", "2026-03-07"], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["status"], "mismatch")
        self.assertEqual(report["verified_days"], 1)
        self.assertEqual(report["evidence_sha256"], baseline["evidence_sha256"])
        self.assertEqual(report["expected_date_range"], {
            "status": "mismatch", "start": "2026-02-01", "end": "2026-03-07",
            "listed_days": 0, "unlisted_days": 35, "unexpected_days": 1,
            "unlisted_ranges": [{"start": "2026-02-01", "end": "2026-03-07", "days": 35}],
            "unexpected_ranges": [{"start": "2026-03-08", "end": "2026-03-08", "days": 1}],
        })
        for dates in (["2026-03-09", "2026-03-08"], ["2026-02-29", "2026-03-08"]):
            bad = subprocess.run([*args, *dates], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2, bad.stderr)
            self.assertIn("--expect-date-range", bad.stderr)

    def test_required_window_groups_unexpected_dates_and_finds_only_the_missing_leap_day(self):
        dates = [date(2024, 2, day) for day in (25, 26, 28)] + [date(2024, 3, day) for day in (1, 2)]
        window = calendar_coverage(reversed(dates), expected_range=(date(2024, 2, 28), date(2024, 3, 1)))
        self.assertEqual(window["listed_days"], 2)
        self.assertEqual(window["unlisted_ranges"], [{"start": "2024-02-29", "end": "2024-02-29", "days": 1}])
        self.assertEqual(window["unexpected_ranges"], [
            {"start": "2024-02-25", "end": "2024-02-26", "days": 2},
            {"start": "2024-03-02", "end": "2024-03-02", "days": 1},
        ])
        extreme = calendar_coverage([date.min, date.max], expected_range=(date.min, date.max))
        self.assertEqual(extreme["unlisted_days"], date.max.toordinal() - 2)

    def test_operational_calendar_cli_can_show_only_problems_after_full_checks(self):
        calendar, notification = self.write_operational_calendar()
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--calendar", str(calendar),
                "--verify-payloads", "--problems-only"]
        full = verify_delivery_calendar(calendar)
        good = json.loads(subprocess.run(args, capture_output=True, text=True, check=True).stdout)
        self.assertEqual(good["checked_days"], 1)
        self.assertEqual(good["verified_days"], 1)
        self.assertEqual(good["evidence_sha256"], full["evidence_sha256"])
        self.assertEqual(good["revision_binding"], {})
        self.assertEqual(good["calendar_coverage"]["unlisted_days"], 30)
        self.assertNotIn("aggregation_limits", good)

        manifest = json.loads(notification.read_bytes())
        manifest["observed_through"] = "2026-03-09T04:00:00Z"
        notification.write_text(json.dumps(manifest), encoding="utf-8")
        failed = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(failed.returncode, 1, failed.stderr)
        report = json.loads(failed.stdout)
        self.assertEqual(report["report_scope"], "problems_only")
        self.assertEqual(report["verified_days"], 0)
        self.assertNotIn("checks", report)
        self.assertEqual(set(report["revision_binding"]["2026-03-08"]["check_problems"]), {"notifications"})
        self.assertEqual(report["revision_binding"]["2026-03-08"]["check_problems"]["notifications"]["status"],
                         "mismatch")

    def test_problems_only_exposes_conflicting_label_rules_despite_verified_days(self):
        root = self.folder
        self.write_operational_calendar()
        self.folder = root / "second"
        self.folder.mkdir()
        self.write_operational_calendar(following_day=True, rule="private-revised-definition")
        self.folder = root
        calendar = self.write_calendar([("2026-03-08", "."), ("2026-03-09", "second")])
        run = subprocess.run([sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar",
                              "--calendar", str(calendar), "--problems-only"], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout)
        summary = json.loads(run.stdout)
        self.assertEqual(summary["status"], "revisions_verified")
        self.assertEqual(summary["revision_binding"], {})
        groups = [["2026-03-08"], ["2026-03-09"]]
        self.assertEqual(summary["aggregation_limits"], {
            "outcomes": {"totals_status": "different_label_rules", "label_rule_date_groups": groups},
            "notifications": {"totals_status": "complete", "label_rule_date_groups": groups},
            "notification_outcomes": "different_label_rules",
        })
        self.assertNotIn("private-", run.stdout)

    def test_receipt_comparison_reports_observed_changes_before_all_evidence_arrives(self):
        calendar, notification = self.write_operational_calendar()
        saved_receipt = self.folder / "checked-receipt.json"
        saved_receipt.write_text(json.dumps(verify_delivery_calendar(calendar)), encoding="utf-8")

        manifest = json.loads(notification.read_bytes())
        manifest["notification_source_ref"] = "later-notification-source"
        notification.write_text(json.dumps(manifest), encoding="utf-8")
        (self.folder / "feature-versions.json").unlink()
        calendar = self.write_calendar([("2026-03-08", "."), ("2026-03-09", "not-yet-delivered")])

        result = verify_delivery_calendar(calendar, previous_receipt=saved_receipt)
        self.assertEqual(result["status"], "pending_data")
        self.assertIsNone(result["evidence_sha256"])
        self.assertEqual(result["receipt_comparison"], {
            "scope": "inventory_only", "added_days": ["2026-03-09"], "removed_days": [],
            "changed_manifests": {"2026-03-08": [notification.name]},
            "uncompared_manifests": {"2026-03-08": ["feature-versions.json"]},
        })

    def test_operational_calendar_can_verify_received_payloads_while_the_roster_is_missing(self):
        calendar, _ = self.write_operational_calendar()
        saved_receipt = self.folder / "checked-receipt.json"
        approved = verify_delivery_calendar(calendar)
        saved_receipt.write_text(json.dumps(approved), encoding="utf-8")
        approval_raw = self.approval.path.read_bytes()
        self.approval.path.unlink()
        score = self.folder / "score-delivery.json"
        payload = self.folder / json.loads(score.read_bytes())["files"]["frozen_scores"]["file"]
        score_raw = payload.read_bytes()
        payload.write_bytes(score_raw + b"\n")

        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--calendar", str(calendar),
                "--compare-with-receipt", str(saved_receipt)]
        pending = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(pending.returncode, 2, pending.stderr)
        checked = subprocess.run([*args, "--verify-payloads"], capture_output=True, text=True)
        self.assertEqual(checked.returncode, 1, checked.stderr)
        report = json.loads(checked.stdout)
        day = report["checks"]["inventory"]["days"]["2026-03-08"]
        self.assertEqual(day["manifests"][self.approval.path.name]["status"], "pending_data")
        self.assertEqual(day["manifests"][score.name]["files"]["frozen_scores"], {
            "status": "mismatch", "reason": "SHA-256 mismatch in frozen_scores",
        })
        self.assertEqual(report["receipt_comparison"]["uncompared_manifests"], {
            "2026-03-08": [self.approval.path.name],
        })
        self.assertGreater(day["file_references_verified_sha256"], 0)

        self.approval.path.write_bytes(approval_raw)
        payload.write_bytes(score_raw)
        restored = subprocess.run([*args, "--verify-payloads"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(restored.stdout)["evidence_sha256"], approved["evidence_sha256"])

    def test_operational_calendar_rejects_a_valid_manifest_replaced_after_inventory(self):
        calendar, receipt = self.write_operational_calendar()

        def replace_receipt(folders, *, delay_minutes):
            manifest = json.loads(receipt.read_bytes())
            manifest["notification_source_ref"] = "fixture-later-receipt"
            receipt.write_text(json.dumps(manifest), encoding="utf-8")
            return check_notification_days(folders, delay_minutes=delay_minutes)

        with patch("scripts.verify_daily_delivery_calendar.check_notification_days", side_effect=replace_receipt):
            result = verify_delivery_calendar(calendar, delay_minutes=(0, 10))
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["checks"]["notifications"]["status"], "notification_receipts_checked")
        self.assertEqual(result["revision_binding"]["2026-03-08"]["conflicting_manifests"], [receipt.name])

    def test_missing_approval_stays_pending_without_running_dependents(self):
        result = check_handoff(self.folder)
        self.assertEqual(result["status"], "pending_data")
        self.assertEqual(result["checks"]["approval_roster"]["status"], "pending_data")
        self.assertEqual(result["checks"]["frozen_score_delivery"]["status"], "not_run")

    def test_inventory_lists_missing_evidence_even_when_the_roster_is_absent(self):
        self.write_complete_day()
        for path in (self.approval.path, self.score, self.folder / "required_joins.jsonl"):
            path.unlink()
        args = [sys.executable, "-B", "-m", "scripts.check_daily_handoff", "--directory", str(self.folder), "--inventory"]
        process = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(process.returncode, 2, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result["status"], "pending_data")
        manifests = result["manifests"]
        self.assertEqual(manifests["manifest.json"]["status"], "pending_data")
        self.assertEqual(manifests["score-delivery.json"]["status"], "pending_data")
        feature = manifests["feature-versions.json"]["files"]
        self.assertEqual(feature["approval_manifest"]["status"], "pending_data")
        self.assertEqual(feature["required_joins"]["status"], "pending_data")
        self.assertEqual(feature["used_versions"]["status"], "present")
        self.assertEqual(manifests["event-usage.json"]["files"]["used_events"]["status"], "present")

    def test_inventory_retains_invalid_file_types_alongside_missing_evidence(self):
        self.write_complete_day()
        path = self.folder / "required_joins.jsonl"
        path.unlink()
        path.mkdir()
        self.event.unlink()
        result = inventory_handoff(self.folder)
        self.assertEqual(result["status"], "mismatch")
        manifests = result["manifests"]
        self.assertEqual(manifests["event-usage.json"]["status"], "pending_data")
        self.assertEqual(manifests["feature-versions.json"]["files"]["required_joins"]["status"], "mismatch")

    def test_inventory_success_still_requires_the_digest_checks(self):
        self.write_complete_day()
        (self.folder / "used_events.jsonl").write_bytes(b"\n")
        self.assertEqual(inventory_handoff(self.folder)["status"], "inventory_complete")
        self.assertEqual(check_handoff(self.folder)["checks"]["historical_event_usage"]["status"], "mismatch")

    def test_inventory_checks_the_bytes_of_the_approval_copy_not_just_the_declared_binding(self):
        self.write_complete_day(19)
        original = self.approval.path.read_bytes()
        copy = self.folder / "approval-copy.json"
        copy.write_bytes(original + b"\n")
        self.feature_manifest["files"]["approval_manifest"]["file"] = copy.name
        self.feature.write_text(json.dumps(self.feature_manifest), encoding="utf-8")
        (self.folder / "required_joins.jsonl").unlink()
        report = inventory_handoff(self.folder)
        self.assertEqual(report["status"], "mismatch")
        files = report["manifests"][self.feature.name]["files"]
        self.assertIn("SHA-256 mismatch", files["approval_manifest"]["reason"])
        self.assertEqual(files["required_joins"]["status"], "pending_data")
        copy.write_bytes(original)
        report = inventory_handoff(self.folder)
        self.assertEqual(report["status"], "pending_data")
        self.assertEqual(report["manifests"][self.feature.name]["files"]["approval_manifest"]["status"], "present")

    def test_inventory_reports_shared_evidence_files_alongside_missing_inputs(self):
        self.write_complete_day()
        manifest = json.loads(self.approval.path.read_bytes())
        manifest["files"]["local_ingestion"] = manifest["files"]["upstream_close"]
        self.approval.path.write_text(json.dumps(manifest), encoding="utf-8")
        self.feature.unlink()
        for output, evidence in ((self.score, self.score_manifest), (self.event, self.event_manifest)):
            evidence["files"]["approval_manifest"] = self.descriptor(self.approval.path)
            output.write_text(json.dumps(evidence), encoding="utf-8")

        full = check_handoff(self.folder)
        self.assertIn("separate file", full["checks"]["approval_roster"]["reason"])
        inventory = inventory_handoff(self.folder)
        self.assertEqual(inventory["status"], "mismatch")
        manifests = inventory["manifests"]
        self.assertEqual(manifests[self.feature.name]["status"], "pending_data")
        roles = manifests[self.approval.path.name]["file_roles"]
        self.assertEqual(roles["status"], "mismatch")
        self.assertEqual(roles["conflicting_roles"], [["upstream_close", "local_ingestion"]])

    def test_linked_approval_files_cannot_supply_two_handoff_roles(self):
        approval = ApprovalPacket(self.folder)
        approval.local_rows = approval.rows.copy()
        approval.write()
        upstream = self.folder / "upstream_approvals.jsonl"
        local = self.folder / "local_approvals.jsonl"
        self.assertEqual(upstream.read_bytes(), local.read_bytes())
        self.assertEqual(check_handoff(self.folder)["checks"]["approval_roster"]["status"], "reconciled")

        local.unlink()
        local.hardlink_to(upstream)
        manifest = inventory_handoff(self.folder, verify_payloads=True)["manifests"]["manifest.json"]
        self.assertEqual(manifest["status"], "mismatch")
        self.assertEqual(manifest["file_roles"]["conflicting_roles"], [["upstream_approvals", "local_approvals"]])
        result = check_handoff(self.folder)["checks"]["approval_roster"]
        self.assertEqual(result["status"], "mismatch")
        self.assertIn("separate file", result["reason"])

    def test_zero_orders_require_explicit_receipts_and_can_complete_checks(self):
        self.write_complete_day()
        result = check_handoff(self.folder, expected_date=date(2026, 3, 8))
        self.assertEqual(result["status"], "checks_completed")
        roster = result["checks"]["approval_roster"]
        self.assertEqual(roster["day"], {"date": "2026-03-08", "timezone": "America/New_York",
                                         "start_utc": "2026-03-08T05:00:00+00:00",
                                         "end_utc": "2026-03-09T04:00:00+00:00"})
        self.assertEqual(roster["approval_manifest_sha256"], self.descriptor(self.approval.path)["sha256"])
        self.assertEqual(result["checks"]["feature_versions"]["eligible_orders"], 0)
        self.assertEqual(result["checks"]["historical_event_usage"]["checked_uses"], 0)
        self.assertEqual(result["checks"]["frozen_score_delivery"]["daily_capacity_per_run"], 0)
        self.assertEqual(result["checks"]["frozen_score_delivery"]["run_count"], 20)
        self.assertEqual(result["model_applicability"], "not_checked")
        self.assertEqual(result["source_review"], "required")

    def test_nonempty_day_checks_all_evidence_with_one_roster_reconciliation(self):
        self.write_complete_day(count=19)
        with patch.object(check_daily_approval_handoff, "read_approvals",
                          wraps=check_daily_approval_handoff.read_approvals) as read_approvals:
            result = check_handoff(self.folder, expected_date=date(2026, 3, 8))

        self.assertEqual(result["status"], "checks_completed")
        self.assertEqual(read_approvals.call_count, 2)  # One upstream and one local ledger read.
        checks = result["checks"]
        self.assertEqual(checks["approval_roster"]["eligible_orders"], 19)
        self.assertEqual(checks["feature_versions"]["verified_version_uses"], 19)
        self.assertEqual(checks["historical_event_usage"]["checked_uses"], 1)
        delivery = checks["frozen_score_delivery"]
        self.assertEqual((delivery["run_count"], delivery["score_rows"], delivery["daily_capacity_per_run"]), (20, 380, 1))
        self.assertEqual(delivery["input_manifest_binding"], "not_declared")
        self.assertTrue(all(run["research_selections"] == 1 and run["tie_at_budget_boundary"]
                            for run in delivery["runs"]))
        self.assertNotIn("private-order-", json.dumps(result))

    def test_score_delivery_can_bind_to_both_verified_input_manifest_revisions(self):
        self.write_complete_day(count=19)
        self.score_manifest["input_manifest_sha256"] = {
            "feature_versions": self.descriptor(self.feature)["sha256"],
            "historical_event_usage": self.descriptor(self.event)["sha256"],
        }
        self.score.write_text(json.dumps(self.score_manifest), encoding="utf-8")
        self.assertEqual(check_delivery(self.score)["input_manifest_binding"], "declared")

        linked = check_handoff(self.folder)
        self.assertEqual(linked["status"], "checks_completed")
        self.assertEqual(linked["checks"]["frozen_score_delivery"]["input_manifest_binding"], "verified")

        self.event.unlink()
        pending = check_handoff(self.folder)
        self.assertEqual(pending["status"], "pending_data")
        self.assertEqual(pending["checks"]["frozen_score_delivery"]["input_manifest_binding"], "pending_checks")

        self.feature.write_bytes(self.feature.read_bytes() + b"\n")
        mismatched = check_handoff(self.folder)
        self.assertEqual(mismatched["status"], "mismatch")
        self.assertEqual(mismatched["checks"]["feature_versions"]["status"], "versions_verified")
        self.assertIn("different feature_versions manifest", mismatched["checks"]["frozen_score_delivery"]["reason"])

        inventory = inventory_handoff(self.folder)
        self.assertEqual(inventory["status"], "mismatch")
        self.assertEqual(inventory["manifests"][self.event.name]["status"], "pending_data")
        score = inventory["manifests"][self.score.name]
        self.assertEqual(score["files"]["frozen_scores"]["status"], "present")
        self.assertEqual(score["input_manifest_binding"]["status"], "mismatch")
        self.assertIn("different feature_versions manifest", score["input_manifest_binding"]["reason"])

        self.feature.write_text(json.dumps(self.feature_manifest), encoding="utf-8")
        inventory = inventory_handoff(self.folder)
        self.assertEqual(inventory["status"], "pending_data")
        self.assertEqual(inventory["manifests"][self.score.name]["input_manifest_binding"]["status"], "pending_data")

        self.event.write_text(json.dumps(self.event_manifest), encoding="utf-8")
        (self.folder / "frozen_scores.jsonl").write_bytes(b"bytes checked by the full handoff only")
        inventory = inventory_handoff(self.folder)
        self.assertEqual(inventory["status"], "inventory_complete")
        self.assertEqual(inventory["manifests"][self.score.name]["input_manifest_binding"]["status"], "matched")

    def test_calendar_sums_daily_capacity_after_each_day_is_rounded_down(self):
        self.write_complete_day(count=19)
        plan = self.write_calendar([("2026-03-09", "following"), ("2026-03-08", ".")])
        self.folder = self.folder / "following"
        self.folder.mkdir()
        self.write_complete_day(count=19, following_day=True)
        args = [sys.executable, "-B", "-m", "scripts.check_daily_handoff", "--calendar", str(plan)]
        process = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(list(result["days"]), ["2026-03-08", "2026-03-09"])
        self.assertEqual((result["completed_days"], result["totals_status"]), (2, "complete"))
        self.assertEqual(result["totals"], {"eligible_orders": 38, "capacity_per_run": 2})
        self.assertEqual(result["order_overlap"], {"unique_eligible_orders": 19, "orders_eligible_on_multiple_days": 19})
        self.assertEqual(result["model_consistency"], {"status": "same_models", "checked_days": 2, "changed_runs": []})
        self.assertNotIn("private-order-", process.stdout)

    def test_calendar_detects_changed_model_versions_and_bytes_in_complete_deliveries(self):
        self.write_complete_day(count=19)
        plan = self.write_calendar([("2026-03-08", "."), ("2026-03-09", "following")])
        self.folder = self.folder / "following"
        self.folder.mkdir()
        self.write_complete_day(count=19, following_day=True)
        changes = {RUNS[0]: {"model_version": "private-updated-fit"}, RUNS[1]: {"model_sha256": "b" * 64}}
        for run in self.score_manifest["runs"]:
            run.update(changes.get((run["version"], run["seed"]), {}))
        scores = self.folder / "frozen_scores.jsonl"
        rows = [json.loads(line) for line in scores.read_bytes().splitlines()]
        for row in rows:
            row.update(changes.get((row["version"], row["seed"]), {}))
        scores.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode("utf-8"))
        self.score_manifest["files"]["frozen_scores"] = self.descriptor(scores)
        self.score.write_text(json.dumps(self.score_manifest), encoding="utf-8")

        report = check_calendar(plan)
        self.assertEqual(report["status"], "checks_completed")
        self.assertEqual(report["totals"]["capacity_per_run"], 2)
        self.assertEqual(report["model_consistency"], {
            "status": "models_changed", "checked_days": 2,
            "changed_runs": [{"version": version, "seed": seed, "distinct_models": 2,
                              "model_date_groups": [["2026-03-08"], ["2026-03-09"]]} for version, seed in changes],
        })
        self.assertNotIn("private-updated-fit", json.dumps(report))

    def test_calendar_summarizes_only_recorded_score_timing(self):
        def add_receipt_date(date_text, queryable):
            self.score_manifest["score_ingestion"] = {"receipt_ref": "fixture", "received_at": date_text + "T04:07:00Z",
                                                        "persisted_at": date_text + "T04:07:20Z",
                                                        "queryable_at": date_text + "T" + queryable + "Z"}
            self.score.write_text(json.dumps(self.score_manifest), encoding="utf-8")

        self.write_complete_day(count=19)
        add_receipt_date("2026-03-09", "04:12:30.500000")
        plan = self.write_calendar([("2026-03-08", "."), ("2026-03-09", "following")])
        self.folder = self.folder / "following"
        self.folder.mkdir()
        self.write_complete_day(count=19, following_day=True)
        result = check_calendar(plan)
        self.assertEqual(result["score_timing"]["checked_days"], 1)
        self.assertEqual(result["score_timing"]["verified_score_days"], 2)
        self.assertEqual(result["score_timing"]["missing_score_clock_dates"], ["2026-03-09"])
        self.assertEqual(result["score_timing"]["day_end_to_roster_and_scores_ready_seconds"]["median"], 750.5)

        add_receipt_date("2026-03-10", "04:08:00")
        self.feature.unlink()  # The second score delivery and its clock are still independently verified.
        result = check_calendar(plan)
        self.assertEqual((result["status"], result["completed_days"]), ("pending_data", 1))
        self.assertEqual(result["score_timing"], {
            "status": "summarized", "checked_days": 2, "verified_score_days": 2,
            "missing_score_clock_dates": [],
            "last_prerequisite_dates": {"roster_freeze": ["2026-03-09"], "scores_queryable": ["2026-03-08"],
                                        "simultaneous": []},
            "last_prerequisite": {"roster_freeze": 1, "scores_queryable": 1, "simultaneous": 0},
            "day_end_to_roster_and_scores_ready_seconds": {"minimum": 600, "median": 675.25, "maximum": 750.5},
            "roster_freeze_to_ready_seconds": {"minimum": 0, "median": 75.25, "maximum": 150.5},
        })

    def test_calendar_leaves_totals_blank_while_a_day_is_missing(self):
        self.write_complete_day(count=19)
        plan = self.write_calendar([("2026-03-08", "."), ("2026-03-09", "missing")])
        result = check_calendar(plan)
        self.assertEqual((result["status"], result["completed_days"]), ("pending_data", 1))
        self.assertEqual(result["days"]["2026-03-09"]["status"], "pending_data")
        known = result["days"]["2026-03-08"]["checks"]["frozen_score_delivery"]
        self.assertEqual(known["daily_capacity_per_run"], 1)
        self.assertIsNone(result["totals"])
        self.assertIsNone(result["order_overlap"])
        self.assertEqual(result["score_timing"]["verified_score_days"], 1)
        self.assertEqual(result["score_timing"]["missing_score_clock_dates"], ["2026-03-08"])
        self.assertEqual(result["approval_timing"]["checked_days"], 1)
        self.assertEqual(result["model_consistency"], {"status": "insufficient_days", "checked_days": 1})

    def test_calendar_times_include_reconciled_approvals_while_scores_are_missing(self):
        self.write_complete_day(count=19)
        plan = self.write_calendar([("2026-03-08", "."), ("2026-03-09", "following")])
        self.folder = self.folder / "following"
        self.folder.mkdir()
        self.write_complete_day(count=19, following_day=True, partition_queryable="2026-03-10T04:08:00.500000Z",
                                frozen_at="2026-03-10T04:12:00Z")
        self.score.unlink()
        result = check_calendar(plan)
        self.assertEqual((result["status"], result["completed_days"]), ("pending_data", 1))
        self.assertEqual(result["approval_timing"], {
            "status": "summarized", "checked_days": 2,
            "last_approval_evidence": {"close_signal": 1, "last_partition": 1, "simultaneous": 0},
            "day_end_to_roster_freeze_seconds": {"minimum": 600, "median": 660, "maximum": 720},
        })

    def test_calendar_inventory_lists_missing_manifests_and_files_per_day(self):
        self.write_complete_day()
        (self.folder / "used_events.jsonl").write_bytes(b"changed after the manifest\n")
        plan = self.write_calendar([("2026-03-09", "following"), ("2026-03-08", ".")])
        self.folder = self.folder / "following"
        self.folder.mkdir()
        self.write_complete_day(following_day=True)
        self.approval.path.unlink()
        (self.folder / "required_joins.jsonl").unlink()

        args = [sys.executable, "-B", "-m", "scripts.check_daily_handoff", "--calendar", str(plan), "--inventory"]
        process = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(process.returncode, 2, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual((result["status"], result["days_with_all_files"]), ("pending_data", 1))
        self.assertEqual(list(result["days"]), ["2026-03-08", "2026-03-09"])
        self.assertEqual(result["days"]["2026-03-08"]["status"], "inventory_complete")
        manifests = result["days"]["2026-03-09"]["manifests"]
        self.assertEqual(manifests["manifest.json"]["status"], "pending_data")
        self.assertEqual(manifests["feature-versions.json"]["files"]["required_joins"]["status"], "pending_data")
        self.assertEqual(manifests["event-usage.json"]["files"]["used_events"]["status"], "present")

        compact = subprocess.run([*args, "--problems-only"], capture_output=True, text=True, check=False)
        self.assertEqual(compact.returncode, 2, compact.stderr)
        problems = json.loads(compact.stdout)
        self.assertEqual((problems["checked_days"], problems["days_with_all_files"]), (2, 1))
        self.assertEqual(list(problems["days"]), ["2026-03-09"])
        followup = problems["days"]["2026-03-09"]["manifests"]
        self.assertEqual(set(followup), {"manifest.json", "feature-versions.json", "event-usage.json", "score-delivery.json"})
        self.assertEqual(set(followup["feature-versions.json"]["files"]), {"approval_manifest", "required_joins"})

    def test_inventory_rejects_approval_documents_for_a_different_day(self):
        self.write_complete_day()
        plan = self.write_calendar([("2026-03-08", "."), ("2026-03-09", ".")])
        result = check_calendar(plan, inventory=True)
        self.assertEqual((result["status"], result["days_with_all_files"]), ("mismatch", 1))
        wrong_day = result["days"]["2026-03-09"]["manifests"]["manifest.json"]
        self.assertEqual(wrong_day["business_date"], {
            "status": "mismatch", "reason": "Expected business date 2026-03-09, received 2026-03-08",
        })
        self.assertEqual(wrong_day["files"]["upstream_close"]["status"], "present")
        compact = subprocess.run([sys.executable, "-B", "-m", "scripts.check_daily_handoff", "--calendar", str(plan),
                                  "--inventory", "--problems-only"], capture_output=True, text=True, check=False)
        self.assertEqual(compact.returncode, 1, compact.stderr)
        problems = json.loads(compact.stdout)
        self.assertEqual(list(problems["days"]), ["2026-03-09"])
        manifest = problems["days"]["2026-03-09"]["manifests"]["manifest.json"]
        self.assertEqual(manifest["business_date"], wrong_day["business_date"])
        self.assertNotIn("files", manifest)

        (self.folder / "required_joins.jsonl").unlink()
        args = [sys.executable, "-B", "-m", "scripts.check_daily_handoff", "--directory", str(self.folder), "--inventory",
                "--date", "2026-03-09"]
        process = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(process.returncode, 1, process.stderr)
        manifests = json.loads(process.stdout)["manifests"]
        self.assertEqual(manifests["manifest.json"]["business_date"], wrong_day["business_date"])
        self.assertEqual(manifests["feature-versions.json"]["files"]["required_joins"]["status"], "pending_data")

    def test_calendar_keeps_verified_days_when_approval_scopes_differ(self):
        self.write_complete_day(count=19)
        plan = self.write_calendar([("2026-03-08", "."), ("2026-03-09", "different")])
        self.folder = self.folder / "different"
        self.folder.mkdir()
        self.write_complete_day(count=19, following_day=True, scope="other-approvals")
        result = check_calendar(plan)
        self.assertEqual((result["status"], result["completed_days"]), ("checks_completed", 2))
        self.assertEqual(result["totals_status"], "different_approval_scopes")
        self.assertIsNone(result["totals"])
        self.assertIsNone(result["order_overlap"])
        self.assertEqual(result["approval_timing"], {
            "status": "different_approval_scopes", "checked_days": 2,
            "approval_scope_date_groups": [["2026-03-08"], ["2026-03-09"]],
        })
        self.assertEqual(result["model_consistency"], {"status": "different_approval_scopes", "checked_days": 2})

    def test_calendar_cli_reports_a_null_character_in_the_directory(self):
        calendar = self.write_calendar([("2026-03-08", "unreadable\x00directory")])
        for module in ("check_daily_handoff", "verify_daily_delivery_calendar"):
            with self.subTest(module=module):
                run = subprocess.run([sys.executable, "-B", "-m", f"scripts.{module}", "--calendar", str(calendar)],
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 1)
                self.assertFalse(run.stderr)
                self.assertEqual(json.loads(run.stdout), {
                    "status": "mismatch", "reason": "calendar entry 1.directory must not contain a NUL character",
                })

    def test_unlisted_dates_are_separate_from_listed_days_with_missing_files(self):
        plan = self.write_calendar([("2024-03-01", "missing"), ("2024-01-31", "missing")])
        report = check_calendar(plan, inventory=True)
        self.assertEqual(report["status"], "pending_data")
        self.assertEqual(report["calendar_coverage"], {
            "start": "2024-01-01", "end": "2024-03-31", "listed_days": 2, "unlisted_days": 89,
            "unlisted_ranges": [
                {"start": "2024-01-01", "end": "2024-01-30", "days": 30},
                {"start": "2024-02-01", "end": "2024-02-29", "days": 29},
                {"start": "2024-03-02", "end": "2024-03-31", "days": 30},
            ],
        })

    def test_calendar_coverage_handles_sparse_dates_and_full_months(self):
        result = calendar_coverage([date.max, date.min])
        self.assertEqual(result["unlisted_days"], (date.max - date.min).days - 1)
        self.assertEqual(len(result["unlisted_ranges"]), 1)
        full = calendar_coverage([date(2024, 2, day) for day in range(1, 30)])
        self.assertEqual(full["unlisted_ranges"], [])

    def test_calendar_rejects_duplicate_dates_before_opening_either_handoff(self):
        plan = self.write_calendar([("2026-03-08", "older"), ("2026-03-08", "updated")])
        with patch("scripts.check_daily_handoff.inspect_handoff") as check:
            with self.assertRaisesRegex(ValueError, "Duplicate business date 2026-03-08"):
                check_calendar(plan)
        check.assert_not_called()

    def test_cli_rejects_a_complete_packet_from_the_wrong_business_day(self):
        self.write_complete_day()
        args = [sys.executable, "-B", "-m", "scripts.check_daily_handoff", "--directory", str(self.folder),
                "--date", "2026-03-09"]
        process = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(process.returncode, 1, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result["status"], "mismatch")
        self.assertIn("Expected business date 2026-03-09, received 2026-03-08",
                      result["checks"]["approval_roster"]["reason"])
        for label in ("feature_versions", "historical_event_usage", "frozen_score_delivery"):
            self.assertEqual(result["checks"][label]["status"], "not_run")

    def test_independent_checks_are_kept_when_score_delivery_is_missing(self):
        self.write_complete_day()
        self.score.unlink()
        summary = check_handoff(self.folder)
        self.assertEqual(summary["status"], "pending_data")
        self.assertEqual(summary["checks"]["feature_versions"]["status"], "versions_verified")
        self.assertEqual(summary["checks"]["historical_event_usage"]["status"], "event_uses_verified")
        self.assertEqual(summary["checks"]["frozen_score_delivery"]["status"], "pending_data")

    def test_otherwise_valid_checks_cannot_use_a_different_approval_manifest(self):
        self.write_complete_day()
        other = self.folder / "different-receipt.json"
        other.write_bytes(self.approval.path.read_bytes() + b"\n")
        self.feature_manifest["files"]["approval_manifest"] = self.descriptor(other)
        self.feature.write_text(json.dumps(self.feature_manifest), encoding="utf-8")
        result = check_handoff(self.folder)
        self.assertEqual(result["status"], "mismatch")
        self.assertIn("different approval revision", result["checks"]["feature_versions"]["reason"])
        self.assertEqual(result["checks"]["frozen_score_delivery"]["status"], "delivery_verified")

        (self.folder / "required_joins.jsonl").unlink()
        inventory = inventory_handoff(self.folder)
        self.assertEqual(inventory["status"], "mismatch")
        features = inventory["manifests"][self.feature.name]
        self.assertEqual(features["status"], "mismatch")
        reference = features["files"]["approval_manifest"]
        self.assertEqual(reference["status"], "mismatch")
        self.assertIn("different approval revision", reference["reason"])
        self.assertEqual(features["files"]["required_joins"]["status"], "pending_data")
        self.assertEqual(inventory["manifests"][self.score.name]["status"], "present")

        other.write_bytes(self.approval.path.read_bytes())
        self.feature_manifest["files"]["approval_manifest"] = self.descriptor(other)
        self.feature.write_text(json.dumps(self.feature_manifest), encoding="utf-8")
        inventory = inventory_handoff(self.folder)
        self.assertEqual(inventory["status"], "pending_data")
        features = inventory["manifests"][self.feature.name]
        self.assertEqual(features["files"]["approval_manifest"]["status"], "present")

    def test_missing_and_mismatched_inputs_are_visible_together(self):
        self.write_complete_day()
        self.score.unlink()
        (self.folder / "used_events.jsonl").write_bytes(b"\n")
        result = check_handoff(self.folder)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["checks"]["historical_event_usage"]["status"], "mismatch")
        self.assertEqual(result["checks"]["frozen_score_delivery"]["status"], "pending_data")

    def test_cli_exit_code_distinguishes_all_three_outcomes(self):
        args = [sys.executable, "-B", "-m", "scripts.check_daily_handoff", "--directory", str(self.folder)]
        for code, status in ((2, "pending_data"), (0, "checks_completed"), (1, "mismatch")):
            if code == 0:
                self.write_complete_day()
            if code == 1:
                self.approval.path.write_text("[]", encoding="utf-8")
            result = subprocess.run(args, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], status)


if __name__ == "__main__":
    unittest.main()
