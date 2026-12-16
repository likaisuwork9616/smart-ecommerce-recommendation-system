import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.rehearse_daily_handoff import rehearse
from scripts.check_daily_approval_handoff import HandoffError
from scripts.verify_daily_delivery_calendar import verify_delivery_calendar


EXAMPLE_DIGEST = "ad406350cfe12a201c732de6ce31ec0cd34b17270c664b62a9d8b99560228776"


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name) / "first"

    def test_pinned_rehearsal_round_trip_across_directories(self):
        first = rehearse(self.folder)
        self.assertEqual(first["purpose"], "synthetic_rehearsal")
        self.assertEqual(first["evidence_sha256"], EXAMPLE_DIGEST)
        self.assertEqual(first["notifications_sent"], 0)
        other = self.folder.with_name("second")
        second = rehearse(other)
        self.assertEqual(second["evidence_sha256"], EXAMPLE_DIGEST)
        for name in ("calendar.json", "receipt.json"):
            self.assertEqual((self.folder / name).read_bytes(), (other / name).read_bytes())

        result = verify_delivery_calendar(other / "calendar.json", previous_receipt=self.folder / "receipt.json",
                                          verify_payloads=True)
        self.assertEqual(result["status"], "revisions_verified")
        self.assertEqual(result["verified_days"], 3)
        self.assertEqual(result["checks"]["inventory"]["file_references_verified_sha256"], 54)
        self.assertEqual(result["checks"]["handoff"]["totals"], {"eligible_orders": 69, "capacity_per_run": 6})
        totals = result["checks"]["notifications"]["totals"]
        self.assertEqual(totals["monthly_before_handoff"]["2024-02"]["receipts_before_handoff"], 1)
        self.assertEqual(totals["monthly_before_handoff"]["2024-03"]["receipts_before_handoff"], 0)
        self.assertEqual(totals["notification_outcomes"]["before_handoff_gap"]["selected_observed_misses"], 2)
        self.assertEqual(result["model_applicability"], "not_checked")

    def test_cli_refuses_to_replace_existing_files_or_directories(self):
        self.folder.mkdir()
        example = self.folder / "calendar.json"
        example.write_text("keep", encoding="utf-8")
        for path in (self.folder, example):
            run = subprocess.run([sys.executable, "-B", "-m", "scripts.rehearse_daily_handoff", "--output", str(path)],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 2)
            self.assertIn("already exists", run.stderr)
        self.assertEqual(list(self.folder.iterdir()), [example])
        self.assertEqual(example.read_text(encoding="utf-8"), "keep")

    def test_separately_pinned_digest_identifies_a_different_internally_consistent_receipt(self):
        rehearse(self.folder)
        path = self.folder / "calendar.json"
        receipt = self.folder / "receipt.json"
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--calendar", str(path),
                "--expect-evidence-sha256", EXAMPLE_DIGEST, "--verify-payloads", "--problems-only",
                "--expect-date-range", "2024-02-28", "2024-03-01", "--compare-with-receipt"]
        original = subprocess.run([*args, str(receipt)], text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(original.stdout)["status"], "revisions_verified")

        manifest = self.folder / "2024-02-29" / "notification-manifest.json"
        manifest.write_bytes(manifest.read_bytes() + b"\n")
        changed = subprocess.run([*args, str(receipt)], text=True, capture_output=True)
        self.assertEqual(changed.returncode, 1)
        comparison = json.loads(changed.stdout)["receipt_comparison"]
        self.assertEqual(comparison["changed_manifests"], {"2024-02-29": [manifest.name]})

        replacement = self.folder / "replacement.json"
        replacement.write_text(json.dumps(verify_delivery_calendar(path)), encoding="utf-8")
        self.assertEqual(verify_delivery_calendar(path, previous_receipt=replacement)["status"], "revisions_verified")
        with self.assertRaisesRegex(HandoffError, "Saved delivery receipt differs"):
            verify_delivery_calendar(path, previous_receipt=replacement, expected_evidence_sha256=EXAMPLE_DIGEST)
        rejected = subprocess.run([*args, str(replacement)], text=True, capture_output=True)
        self.assertEqual(rejected.returncode, 1)
        self.assertIn("Saved delivery receipt differs", json.loads(rejected.stdout)["reason"])

    def test_missing_or_changed_evidence_fails_even_with_the_example_receipt(self):
        result = rehearse(self.folder)
        day = self.folder / "2024-02-29"
        score = json.loads((day / "score-delivery.json").read_bytes())
        rows = day / score["files"]["frozen_scores"]["file"]
        rows.rename(rows.with_suffix(".missing"))
        for status in ("pending_data", "mismatch"):
            report = verify_delivery_calendar(self.folder / "calendar.json", verify_payloads=True,
                                              expected_evidence_sha256=result["evidence_sha256"])
            self.assertEqual(report["status"], status)
            self.assertEqual(report["verified_days"], 2)
            self.assertIsNone(report["evidence_sha256"])
            if status == "pending_data":
                rows.write_bytes(b"{}\n")


if __name__ == "__main__":
    unittest.main()
