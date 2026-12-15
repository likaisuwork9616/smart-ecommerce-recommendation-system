from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.check_daily_approval_handoff import HandoffError, PendingData, compare_revisions, reconcile


class ApprovalPacket:
    def __init__(self, root, orders=10):
        self.root = root
        self.path = root / "manifest.json"
        # This fixture uses the spring clock change and an explicit zero-event shard.
        self.day = {
            "date": "2026-03-08", "timezone": "America/New_York",
            "start": "2026-03-08T00:00:00-05:00", "end": "2026-03-09T00:00:00-04:00",
            "batch": "fixture-batch", "revision": "2",
        }
        self.source = {
            "system": "fixture", "scope": "fixture-approvals", "schema_version": "test-v1",
            "snapshot": "fixture-snapshot", "eligibility_rule": "fixture-rule", "identity_mapping": "fixture-id",
        }
        partitions = [
            {"partition": "a", "checkpoint": "offset-11", "event_revisions": orders, "eligible_orders": orders},
            {"partition": "b", "checkpoint": "empty-4", "event_revisions": 0, "eligible_orders": 0},
        ]
        self.upstream = {
            "day": deepcopy(self.day), "source": deepcopy(self.source),
            "closed_at": "2026-03-09T04:02:00Z", "status": "closed", "partitions": partitions,
        }
        self.local = {
            "day": deepcopy(self.day), "source": deepcopy(self.source), "frozen_at": "2026-03-09T04:10:00Z",
            "close_received_at": "2026-03-09T04:03:00Z", "close_persisted_at": "2026-03-09T04:04:00Z",
            "close_queryable_at": "2026-03-09T04:05:00Z",
            "partitions": [dict(row, received_at="2026-03-09T03:30:00Z", persisted_at="2026-03-09T03:31:00Z",
                                queryable_at="2026-03-09T03:32:00Z") for row in partitions],
        }
        self.rows = [
            {"partition": "a", "order_id": f"private-order-{index}", "approval_event_id": f"event-{index}",
             "approval_revision": "2", "occurred_at": "2026-03-08T01:30:00.123456-05:00", "disposition": "eligible"}
            for index in range(orders)
        ]
        self.local_rows = deepcopy(self.rows)[::-1]

    def write(self):
        files = {}
        for label, payload, suffix in (
            ("upstream_close", self.upstream, "json"), ("local_ingestion", self.local, "json"),
            ("upstream_approvals", self.rows, "jsonl"), ("local_approvals", self.local_rows, "jsonl"),
        ):
            path = self.root / f"{label}.{suffix}"
            data = (json.dumps(payload) if suffix == "json" else "".join(json.dumps(row) + "\n" for row in payload))
            raw = data.encode("utf-8")
            path.write_bytes(raw)
            files[label] = {"file": path.name, "sha256": sha256(raw).hexdigest()}
        self.manifest = {"schema": "daily_approval_handoff_v1", "source": self.source, "day": self.day, "files": files}
        self.write_manifest()

    def write_manifest(self):
        self.path.write_text(json.dumps(self.manifest), encoding="utf-8")


class TestApprovalReconciliation(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.packet = ApprovalPacket(self.root)

    def check(self):
        self.packet.write()
        return reconcile(self.packet.path)

    def test_reconciles_offsets_row_order_and_empty_partition(self):
        self.packet.local_rows[-1]["occurred_at"] = "2026-03-08T06:30:00.123456Z"
        summary = self.check().summary
        self.assertEqual(summary["status"], "reconciled")
        self.assertEqual(summary["eligible_orders"], 10)
        self.assertEqual(summary["daily_capacity_if_accepted"], 1)
        self.assertEqual(summary["explicit_empty_partitions"], 1)
        self.assertEqual(summary["roster_timing"]["approval_evidence_queryable_at_utc"], "2026-03-09T04:05:00+00:00")
        self.assertEqual(summary["model_applicability"], "not_checked")
        self.assertNotIn("private-order", json.dumps(summary))

    def test_zero_orders_with_explicit_upper_and_lower_receipts(self):
        self.packet = ApprovalPacket(self.root, orders=0)
        summary = self.check().summary
        self.assertEqual(summary["event_revisions"], 0)
        self.assertEqual(summary["daily_capacity_if_accepted"], 0)
        self.assertEqual(summary["explicit_empty_partitions"], 2)

    def test_revisions_and_source_dispositions_are_counted_before_capacity(self):
        for disposition in ("superseded", "ineligible"):
            row = dict(self.packet.rows[0], approval_revision=disposition, disposition=disposition)
            self.packet.rows.append(row)
            self.packet.local_rows.append(row)
        for receipt in (self.packet.upstream, self.packet.local):
            receipt["partitions"][0]["event_revisions"] = 12
        self.assertEqual(self.check().summary["approval_dispositions"], {
            "eligible": 10, "ineligible": 1, "superseded": 1, "quarantined": 0,
        })

    def test_same_counts_with_different_ids_fail(self):
        self.packet.local_rows[0]["order_id"] = "different-order"
        with self.assertRaisesRegex(HandoffError, "1 changed event revisions"):
            self.check()

    def test_same_counts_with_different_event_key_fail(self):
        self.packet.local_rows[0]["approval_event_id"] = "different-event"
        with self.assertRaisesRegex(HandoffError, "1 missing, 1 extra and 0 changed"):
            self.check()

    def test_dropping_empty_partition_fails(self):
        self.packet.local["partitions"].pop()
        with self.assertRaisesRegex(HandoffError, "partition sets"):
            self.check()

    def test_checkpoint_disagreement_fails(self):
        self.packet.local["partitions"][0]["checkpoint"] = "offset-10"
        with self.assertRaisesRegex(HandoffError, "checkpoints"):
            self.check()

    def test_missing_count_stays_pending_even_on_empty_partition(self):
        self.packet.local["partitions"][1]["event_revisions"] = None
        with self.assertRaisesRegex(PendingData, "event_revisions"):
            self.check()

    def test_upstream_reopened_revision_stays_pending(self):
        self.packet.upstream["status"] = "reopened"
        with self.assertRaisesRegex(PendingData, "still open"):
            self.check()

    def test_declared_count_compared_to_rows(self):
        self.packet.rows.pop()
        with self.assertRaisesRegex(HandoffError, "Partition counts differ"):
            self.check()

    def test_disagreeing_revision_fails(self):
        self.packet.local["day"]["revision"] = "1"
        with self.assertRaisesRegex(HandoffError, "batch or revision metadata differs"):
            self.check()

    def test_duplicate_event_revision_fails(self):
        self.packet.rows[-1]["approval_event_id"] = self.packet.rows[0]["approval_event_id"]
        with self.assertRaisesRegex(HandoffError, "Duplicate event revision"):
            self.check()

    def test_more_than_one_eligible_row_per_order_fails(self):
        self.packet.rows[-1]["order_id"] = self.packet.rows[0]["order_id"]
        with self.assertRaisesRegex(HandoffError, "Multiple eligible approvals"):
            self.check()

    def test_quarantined_rows_cannot_be_dropped_from_budget(self):
        self.packet.rows[0]["disposition"] = self.packet.local_rows[-1]["disposition"] = "quarantined"
        for receipt in (self.packet.upstream, self.packet.local):
            receipt["partitions"][0]["eligible_orders"] = 9
        with self.assertRaisesRegex(HandoffError, "1 quarantined approval rows"):
            self.check()

    def test_exclusive_day_end_fails(self):
        self.packet.rows[0]["occurred_at"] = self.packet.day["end"]
        with self.assertRaisesRegex(HandoffError, "approval outside the day"):
            self.check()

    def test_aware_time_requires_known_offset(self):
        for stamp in ("2026-03-08T01:30:00", "2026-03-08T01:30:00-00:00", "2026-03-08T01:30:00+00:99"):
            with self.subTest(stamp=stamp):
                self.packet.rows[0]["occurred_at"] = stamp
                with self.assertRaisesRegex(HandoffError, "known UTC offset"):
                    self.check()

    def test_partition_must_be_queryable_before_freeze(self):
        self.packet.local["partitions"][0]["queryable_at"] = "2026-03-09T04:10:01Z"
        with self.assertRaisesRegex(HandoffError, "after the local roster was frozen"):
            self.check()

    def test_partition_cannot_be_queryable_before_an_approval_it_contains(self):
        partition = self.packet.local["partitions"][0]
        partition.update(received_at="2026-03-08T06:29:59Z", persisted_at="2026-03-08T06:30:00Z",
                         queryable_at="2026-03-08T06:30:00.123455Z")
        with self.assertRaisesRegex(HandoffError, "before the approval occurred in local_approvals row 1"):
            self.check()
        partition["queryable_at"] = "2026-03-08T06:30:00.123456Z"
        self.assertEqual(self.check().summary["eligible_orders"], 10)

    def test_reports_wait_for_both_close_signal_and_the_last_partition(self):
        self.packet.local["partitions"][1]["queryable_at"] = "2026-03-09T00:07:00.500000-04:00"
        timing = self.check().summary["roster_timing"]
        self.assertEqual(timing, {
            "business_day_seconds": 23 * 60 * 60,
            "upstream_closed_at_utc": "2026-03-09T04:02:00+00:00",
            "close_queryable_at_utc": "2026-03-09T04:05:00+00:00",
            "last_partition_queryable_at_utc": "2026-03-09T04:07:00.500000+00:00",
            "approval_evidence_queryable_at_utc": "2026-03-09T04:07:00.500000+00:00",
            "roster_frozen_at_utc": "2026-03-09T04:10:00+00:00",
            "day_end_to_upstream_close_seconds": 120,
            "close_to_approval_evidence_seconds": 300.5,
            "approval_evidence_to_roster_freeze_seconds": 179.5,
            "day_end_to_roster_freeze_seconds": 600,
        })

    def test_local_close_signal_must_follow_upstream_clock(self):
        self.packet.local["close_received_at"] = "2026-03-09T04:01:00Z"
        with self.assertRaisesRegex(HandoffError, "Recorded close"):
            self.check()

    def test_missing_file_is_pending_and_changed_file_is_mismatch(self):
        self.packet.write()
        target = self.root / "local_approvals.jsonl"
        target.unlink()
        with self.assertRaisesRegex(PendingData, "Missing file for local_approvals"):
            reconcile(self.packet.path)
        target.write_bytes((self.root / "upstream_approvals.jsonl").read_bytes())
        with self.assertRaisesRegex(HandoffError, "SHA-256 mismatch in local_approvals"):
            reconcile(self.packet.path)

    def test_paths_stay_in_packet_and_roles_require_separate_files(self):
        self.packet.write()
        for path, message in (("../elsewhere.jsonl", "basename"), ("upstream_approvals.jsonl", "separate file")):
            with self.subTest(path=path):
                self.packet.manifest["files"]["local_approvals"]["file"] = path
                self.packet.write_manifest()
                with self.assertRaisesRegex(HandoffError, message):
                    reconcile(self.packet.path)

    def test_rejects_nonfinite_json_constants_in_manifest_and_signed_rows(self):
        for token in ("nan", "inf", "-inf"):
            with self.subTest(token=token):
                self.packet.write()
                self.packet.manifest["extra"] = float(token)
                self.packet.write_manifest()
                with self.assertRaisesRegex(HandoffError, "Malformed JSON in manifest"):
                    reconcile(self.packet.path)

                self.packet.rows[1]["extra"] = float(token)
                with self.assertRaisesRegex(HandoffError, "Malformed JSON in upstream_approvals row 2"):
                    self.check()
                del self.packet.rows[1]["extra"]

    def test_overflowing_exponents_are_refused_even_in_nested_metadata(self):
        self.packet.write()
        manifest = self.packet.path.read_bytes()
        self.packet.path.write_bytes(b'{"extra":[-1e308,1e308],' + manifest[1:])
        self.assertEqual(reconcile(self.packet.path).summary["status"], "reconciled")
        self.packet.path.write_bytes(b'{"extra":[-1e400],' + manifest[1:])
        with self.assertRaisesRegex(HandoffError, "Malformed JSON in manifest"):
            reconcile(self.packet.path)

        entry = self.packet.manifest["files"]["upstream_approvals"]
        path = self.root / entry["file"]
        raw = b'{"extra":{"number":1e400},' + path.read_bytes()[1:]
        path.write_bytes(raw)
        entry["sha256"] = sha256(raw).hexdigest()
        self.packet.write_manifest()
        with self.assertRaisesRegex(HandoffError, "Malformed JSON in upstream_approvals row 1"):
            reconcile(self.packet.path)

    def test_cli_produces_aggregate_success_pending_failure(self):
        self.packet.write()
        args = [sys.executable, "-B", "-m", "scripts.check_daily_approval_handoff", "--manifest"]
        for path, code, status in ((self.packet.path, 0, "reconciled"), (self.root / "missing.json", 2, "pending_data")):
            result = subprocess.run([*args, str(path)], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], status)
            self.assertNotIn("private-order", result.stdout)
        self.packet.path.write_text('{"schema":"duplicate", "schema":"duplicate"}', encoding="utf-8")
        result = subprocess.run([*args, str(self.packet.path)], capture_output=True, text=True, check=False)
        self.assertEqual((result.returncode, json.loads(result.stdout)["status"]), (1, "mismatch"))

    def test_compares_two_closed_revisions_through_the_cli(self):
        old = ApprovalPacket(self.root, orders=19)
        old.write()
        new_folder = self.root / "new"
        new_folder.mkdir()
        updated = ApprovalPacket(new_folder, orders=20)
        updated.day["revision"] = "3"
        updated.source["snapshot"] = "next-snapshot"
        for receipt in (updated.upstream, updated.local):
            receipt["day"].update(updated.day)
            receipt["source"].update(updated.source)
        for rows in (updated.rows, updated.local_rows):
            by_order = {row["order_id"]: row for row in rows}
            by_order["private-order-0"].update(order_id="new-order", approval_event_id="new-event")
            by_order["private-order-1"]["occurred_at"] = "2026-03-08T06:31:00.123456Z"
        updated.write()

        args = [sys.executable, "-B", "-m", "scripts.check_daily_approval_handoff", "--compare-revisions",
                str(old.path), str(updated.path)]
        result = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "revisions_compared")
        self.assertEqual(report["eligible_orders"], {"previous": 19, "updated": 20, "added": 2, "removed": 1,
                                                     "approval_time_changed": 1, "unchanged": 17})
        self.assertEqual(report["daily_capacity_if_accepted"], {"previous": 1, "updated": 2, "change": 1})
        self.assertNotIn("private-order", result.stdout)

        updated.upstream["status"] = "reopened"
        updated.write()
        pending = subprocess.run(args, capture_output=True, text=True, check=False)
        self.assertEqual(pending.returncode, 2, pending.stderr)
        self.assertIn("Updated revision", json.loads(pending.stdout)["reason"])

    def test_revision_comparison_rejects_reused_receipt_identity_and_different_scope(self):
        self.packet.write()
        self.assertTrue(compare_revisions([self.packet.path, self.packet.path])["identical_receipts"])
        new_folder = self.root / "new"
        new_folder.mkdir()
        updated = ApprovalPacket(new_folder, orders=11)
        updated.write()
        with self.assertRaisesRegex(HandoffError, "Different receipts claim the same batch revision"):
            compare_revisions([self.packet.path, updated.path])

        for source in (updated.source, updated.upstream["source"], updated.local["source"]):
            source["identity_mapping"] = "different-mapping"
        updated.write()
        with self.assertRaisesRegex(HandoffError, "same approval scope and identity mapping"):
            compare_revisions([self.packet.path, updated.path])


if __name__ == "__main__":
    unittest.main()
