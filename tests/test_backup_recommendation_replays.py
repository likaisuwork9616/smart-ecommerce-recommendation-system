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
        self.training_source = {"path": "fixture.zip", "bytes": 100, "sha256": "f" * 64}
        self.enterContext(patch.object(archive.rebuilt_index, "training_source", return_value=self.training_source))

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

    def backup_pair(self):
        training = archive.rebuilt_index
        folder = self.source / training.DIRECTORY
        folder.mkdir(parents=True)
        for name in training.FILES:
            (folder / name).write_bytes(name.encode("utf-8"))
        receipt = {"version": 1, "training_window_ms": [training.START, training.END], "source": self.training_source,
                   "files": {name: training.descriptor(folder / name) for name in training.FILES}}
        (folder / training.RECEIPT).write_bytes(training.canonical(receipt))
        index_package = self.package.with_name("index.zip")
        training.backup(index_package, self.source)
        archive.backup(self.package, self.source)
        return index_package

    def test_check_pair_verifies_both_packages_without_creating_runtime_files(self):
        index_package = self.backup_pair()
        summary = archive.verify_pair(index_package, self.package, self.target)
        self.assertEqual(summary, {"index_files": len(archive.rebuilt_index.FILES), "replay_files": 2,
                                   "category_preview_included": False, "source_sha256": self.training_source["sha256"]})
        self.assertFalse(self.target.exists())

        with ZipFile(self.package, "a") as replay:
            replay.writestr("unlisted.txt", b"unexpected")
        with self.assertRaisesRegex(ValueError, "Unexpected file in the replay backup"):
            archive.verify_pair(index_package, self.package, self.target)
        self.assertFalse(self.target.exists())

    def test_pair_rejects_a_replay_conflict_and_resumes_from_a_verified_partial_copy(self):
        index_package = self.backup_pair()
        existing = self.target / self.files[1]
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"conflicting content")
        index = self.target / archive.rebuilt_index.DIRECTORY
        with self.assertRaisesRegex(ValueError, "Existing file differs"):
            archive.restore(self.package, self.target, index_archive=index_package)
        self.assertEqual(existing.read_bytes(), b"conflicting content")
        self.assertFalse(index.exists())
        self.assertFalse((self.target / self.files[0]).exists())

        existing.write_bytes((self.source / self.files[1]).read_bytes())
        before = existing.stat()
        archive.restore(self.package, self.target, index_archive=index_package)
        self.assertTrue(index.is_dir())
        self.assertEqual(existing.stat().st_ino, before.st_ino)
        for path in self.files:
            self.assertEqual((self.target / path).read_bytes(), (self.source / path).read_bytes())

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
