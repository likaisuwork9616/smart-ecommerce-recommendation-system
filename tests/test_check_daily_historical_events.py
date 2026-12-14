from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.check_daily_approval_handoff import HandoffError, PendingData
from scripts.check_daily_historical_events import SCHEMA, check_events
from tests.test_check_daily_approval_handoff import ApprovalPacket


class TestHistoricalEventUsage(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "event-usage.json"
        self.approval = ApprovalPacket(self.root, orders=2)
        self.approval.write()
        self.when = "2026-03-08T06:30:00.123456Z"
        self.receipts = [{
            "event_id": "private-event", "revision": "r1", "state": "active",
            "occurred_at": "2026-03-06T06:00:00Z", "source_committed_at": "2026-03-06T06:00:01Z",
            "received_at": "2026-03-06T06:00:02Z", "persisted_at": "2026-03-06T06:00:03Z",
            "queryable_at": "2026-03-06T06:00:04Z", "available_to": "open",
        }]
        self.usage = [
            {"order_id": self.approval.rows[0]["order_id"], "prediction_time": self.when, "events": [["private-event", "r1"]]},
            {"order_id": self.approval.rows[1]["order_id"], "prediction_time": self.when, "events": []},
        ]

    def check(self):
        files = {"approval_manifest": {"file": self.approval.path.name,
                                       "sha256": sha256(self.approval.path.read_bytes()).hexdigest()}}
        for name, rows in (("event_revisions", self.receipts), ("used_events", self.usage)):
            path = self.root / f"{name}.jsonl"
            raw = "".join(json.dumps(row) + "\n" for row in rows).encode()
            path.write_bytes(raw)
            files[name] = {"file": path.name, "sha256": sha256(raw).hexdigest()}
        self.path.write_text(json.dumps({
            "schema": SCHEMA, "event_source_ref": "fixture-source", "original_clock_ref": "fixture-clock-profile",
            "revision_semantics_ref": "fixture-revision-policy", "event_usage_ref": "fixture-usage",
            "files": files,
        }), encoding="utf-8")
        return check_events(self.path)

    def test_full_roster_includes_orders_with_no_recorded_uses(self):
        result = self.check()
        self.assertEqual((result["eligible_orders"], result["checked_uses"], result["distinct_revisions_used"]), (2, 1, 1))
        self.assertEqual(result["reported_event_usage"], {"orders_with_events": 1, "orders_without_events": 1})
        self.assertIsNone(result["actual_event_capture_rate"])
        self.assertNotIn("private-", json.dumps(result))

    def test_early_event_with_late_ingestion_is_refused(self):
        self.receipts[0]["queryable_at"] = "2026-03-08T06:30:00.123457Z"
        with self.assertRaisesRegex(HandoffError, "occurred and was queryable before approval"):
            self.check()

    def test_both_clocks_are_strictly_prior_to_approval(self):
        for field in ("occurred_at", "queryable_at"):
            with self.subTest(field=field):
                original = self.receipts[0][field]
                self.receipts[0][field] = self.when
                with self.assertRaisesRegex(HandoffError, "before approval"):
                    self.check()
                self.receipts[0][field] = original

    def test_clock_order_and_original_receipt_are_required(self):
        original = self.receipts[0]["persisted_at"]
        self.receipts[0]["persisted_at"] = "2026-03-06T06:00:05Z"
        with self.assertRaisesRegex(HandoffError, "clocks are out of order"):
            self.check()
        self.receipts[0]["persisted_at"] = original
        self.receipts[0]["source_committed_at"] = None
        with self.assertRaisesRegex(PendingData, "Missing .*source_committed_at"):
            self.check()

    def test_correction_at_approval_keeps_previous_revision_visible(self):
        self.receipts[0]["available_to"] = self.when
        correction = dict(self.receipts[0], revision="r2", queryable_at=self.when, available_to="open")
        self.receipts.append(correction)
        self.assertEqual(self.check()["checked_uses"], 1)
        self.usage[0]["events"][0][1] = "r2"
        with self.assertRaisesRegex(HandoffError, "unique active revision"):
            self.check()

    def test_prior_withdrawal_and_multiple_visible_revisions_fail(self):
        self.receipts[0]["state"] = "withdrawn"
        with self.assertRaisesRegex(HandoffError, "unique active revision"):
            self.check()
        self.receipts[0]["state"] = "active"
        self.receipts.append(dict(self.receipts[0], revision="r2"))
        with self.assertRaisesRegex(HandoffError, "unique active revision"):
            self.check()

    def test_no_silent_omissions_on_missing_revision_or_order(self):
        self.usage[0]["events"][0][1] = "missing"
        with self.assertRaisesRegex(PendingData, "Missing original historical revision receipt"):
            self.check()
        self.usage[0]["events"][0][1] = "r1"
        self.usage.pop()
        with self.assertRaisesRegex(PendingData, "does not cover every reconciled order"):
            self.check()

    def test_reimport_or_freeze_cannot_change_original_approval_time(self):
        self.usage[0]["prediction_time"] = self.approval.local["frozen_at"]
        with self.assertRaisesRegex(HandoffError, "different approval clock"):
            self.check()

    def test_single_event_can_be_used_once_per_order_and_across_orders(self):
        self.usage[1]["events"] = [["private-event", "r1"]]
        result = self.check()
        self.assertEqual((result["checked_uses"], result["distinct_revisions_used"]), (2, 1))
        self.assertEqual(result["reported_event_usage"], {"orders_with_events": 2, "orders_without_events": 0})
        self.usage[0]["events"].append(["private-event", "r1"])
        with self.assertRaisesRegex(HandoffError, "used more than once"):
            self.check()


if __name__ == "__main__":
    unittest.main()
