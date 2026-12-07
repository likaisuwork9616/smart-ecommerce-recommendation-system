from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import rebuild_basket_replays as replays


class TestBasketReplayReuse(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.payloads = {name: {"cases": [{"fixture": name}]} for name in replays.GROUPS}
        report = b'{"scorable": 1}\n'
        for name, files in replays.GROUPS.items():
            examples = replays.encode(self.payloads[name])
            receipt = replays.encode({"validation_report_sha256": sha256(report).hexdigest(),
                                      "local_examples_sha256": sha256(examples).hexdigest()})
            for relative, data in ((files.REPORT, report), (files.RECEIPT, receipt), (files.EXAMPLES, examples)):
                path = self.root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)

    def test_reuses_complete_verified_cases_without_reading_original_events(self):
        with patch.object(replays, "rebuild_payloads") as rebuild:
            self.assertEqual(replays.restore(self.root, reuse_verified=True), {name: 1 for name in replays.GROUPS})
        rebuild.assert_not_called()

    def test_restores_missing_cases_through_the_original_rebuild(self):
        missing = self.root / replays.GROUPS["purchase_fill"].EXAMPLES
        missing.unlink()
        with patch.object(replays, "rebuild_payloads", return_value=self.payloads) as rebuild:
            self.assertEqual(replays.restore(self.root, reuse_verified=True), {name: 1 for name in replays.GROUPS})
        rebuild.assert_called_once_with(self.root)
        self.assertEqual(missing.read_bytes(), replays.encode(self.payloads["purchase_fill"]))

    def test_an_existing_case_with_a_wrong_digest_fails_before_rebuild(self):
        bad = self.root / replays.GROUPS["cart_fill"].EXAMPLES
        bad.write_bytes(b"{}")
        with (patch.object(replays, "rebuild_payloads") as rebuild,
              self.assertRaisesRegex(ValueError, "本機加購案例與核對過的範例不符")):
            replays.restore(self.root, reuse_verified=True)
        rebuild.assert_not_called()
        self.assertEqual(bad.read_bytes(), b"{}")


if __name__ == "__main__":
    unittest.main()
