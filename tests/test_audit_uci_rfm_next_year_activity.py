from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from scripts.audit_uci_rfm_next_year_activity import AXES, frozen_bytes, score_cohort


CUTS = {axis: {"unit": axis, "cutpoints": [1, 2, 3, 6]} for axis in AXES}


def customer(key, period, state="active_complete", value=1):
    usable = state == "active_complete"
    row = {"customer_key": key, "arm": "main", "T_id": period, "state": state,
           "rfm_usable": "true" if usable else "false"}
    for axis, field in AXES.items():
        row[field] = str(value)
        row[axis + "_score"] = str(6 - value if axis == "R" else value)
    return row


class NextYearActivityTests(unittest.TestCase):
    def test_only_first_year_complete_cohort_and_all_three_denominators(self):
        first = [customer(key, "T1") for key in "abcd"]
        first += [customer("e", "T1", value=2), customer("f", "T1", "inactive_complete")]
        second = [customer(key, "T2", state) for key, state in zip("abcdefg", (
            "active_complete", "inactive_complete", "active_with_quarantine", "inactive_with_quarantine",
            "active_with_quarantine", "active_complete", "observed_no_eligible_history"), strict=True)]
        outcome, _ = score_cohort(first, second, CUTS)
        self.assertEqual((outcome["t1_main_roster_customers"], outcome["t2_main_roster_customers"]), (6, 7))
        summary = outcome["t1_complete_active_by_t2_outcome"]
        self.assertEqual((summary["customers"], summary["complete_active"], summary["clean_zero_activity"],
                          summary["quality_quarantine"]), (5, 1, 1, 3))
        f1, f2 = outcome["axes"]["F"]["levels"][:2]
        self.assertEqual((f1["customers"], f1["complete_active_rate"], f1["quality_quarantine_rate"]), (4, 0.25, 0.5))
        self.assertEqual(f1["complete_active_rate_among_complete_or_clean_zero"], 0.5)
        self.assertEqual(f1["quality_quarantine_with_partial_activity"], 1)
        self.assertEqual(f2["customers"], 1)
        self.assertIsNone(f2["complete_active_rate_among_complete_or_clean_zero"])
        self.assertEqual(outcome["axes"]["R"]["levels"][-1]["customers"], 4)
        self.assertIsNone(outcome["axes"]["F"]["levels"][-1]["complete_active_rate"])

    def test_duplicate_missing_wrong_score_and_inconsistent_history_are_rejected(self):
        row = customer("a", "T1")
        next_year = customer("a", "T2")
        for first, second in (
            ([row, row], [next_year]), ([row], [next_year, next_year]), ([row], []),
            ([{**row, "F_score": "2"}], [next_year]), ([row], [customer("a", "T2", "observed_no_eligible_history")]),
        ):
            with self.subTest(first=first, second=second), self.assertRaises(ValueError):
                score_cohort(first, second, CUTS)

    def test_missing_frozen_file_can_be_read_from_archive_but_changed_bytes_fail(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            payload = b"frozen"
            descriptor = {"bytes": len(payload), "sha256": sha256(payload).hexdigest()}
            with ZipFile(root / "archive.zip", "w") as archive:
                archive.writestr("scores.csv", payload)
            self.assertEqual(frozen_bytes(root, "scores.csv", descriptor, "archive.zip"), payload)
            (root / "scores.csv").write_bytes(b"other!")
            with self.assertRaisesRegex(ValueError, "differs"):
                frozen_bytes(root, "scores.csv", descriptor, "archive.zip")


if __name__ == "__main__":
    unittest.main()
