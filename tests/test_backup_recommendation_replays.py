from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts import backup_recommendation_replays as archive


class TestReplayBackup(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.source = root / "original"
        self.target = root / "restored"
        self.package = root / "backup.zip"
        self.files = (Path(".runtime/history/example.sqlite"), Path("shop-mysql-runtime/examples/cases.json"))
        for path, content in zip(self.files, (b"sample", b"[]"), strict=True):
            (self.source / path).parent.mkdir(parents=True)
            (self.source / path).write_bytes(content)
        self.enterContext(patch.object(archive, "CORE_FILES", self.files))
        self.enterContext(patch.object(archive, "CATEGORY_FILES", (Path("extra"), Path("optional.json"))))
        self.enterContext(patch.object(archive, "PUBLIC_EVIDENCE", ()))
        self.enterContext(patch.object(archive, "check_runtime"))
        self.enterContext(patch.object(archive.rebuilt_index, "training_source", return_value={"source": "fixture"}))

    def test_round_trip_and_reuse_preserve_exact_bytes(self):
        receipt = archive.backup(self.package, self.source)
        self.assertEqual(receipt, archive.backup(self.package, self.source))
        restored = archive.restore(self.package, self.target)
        self.assertEqual(restored, receipt)
        self.assertEqual(archive.restore(self.package, self.target), receipt)
        for path in self.files:
            self.assertEqual((self.target / path).read_bytes(), (self.source / path).read_bytes())

    def test_existing_conflict_is_rejected_before_other_paths_are_installed(self):
        archive.backup(self.package, self.source)
        original = self.target / self.files[1]
        original.parent.mkdir(parents=True)
        original.write_bytes(b"existing content")
        with self.assertRaisesRegex(ValueError, "Existing file differs"):
            archive.restore(self.package, self.target)
        self.assertEqual(original.read_bytes(), b"existing content")
        self.assertFalse((self.target / self.files[0]).exists())

    def test_unlisted_file_or_corrupted_member_is_not_restored(self):
        archive.backup(self.package, self.source)
        unlisted = self.package.with_name("unlisted.zip")
        corrupted = self.package.with_name("changed.zip")
        with ZipFile(self.package) as old, ZipFile(unlisted, "w") as extra, ZipFile(corrupted, "w") as changed:
            for name in old.namelist():
                raw = old.read(name)
                extra.writestr(name, raw)
                changed.writestr(name, raw[::-1] if name == self.files[0].as_posix() else raw)
            extra.writestr("unlisted.json", b"{}")
        for candidate, reason in ((unlisted, "Unexpected file"), (corrupted, "member SHA-256 differs")):
            with self.subTest(candidate=candidate.name), self.assertRaisesRegex(ValueError, reason):
                archive.restore(candidate, self.target)
        self.assertFalse((self.target / self.files[0]).exists())


if __name__ == "__main__":
    unittest.main()
