import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts.compare_research_regression import compare_logs, main, parse_log


class RegressionLogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.old = Path(folder.name) / "old.log"
        self.new = Path(folder.name) / "new.log"

    @staticmethod
    def make_log(cases, *, skipped=0):
        class Example(unittest.TestCase):
            def test_cases(self):
                for case, error in cases:
                    with self.subTest(case=case):
                        if error:
                            raise error("private directory\nmessage")

            def test_extra(self):
                if skipped:
                    self.skipTest("offline")

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Example)
        stream = io.StringIO()
        unittest.TextTestRunner(stream=stream, verbosity=0).run(suite)
        return stream.getvalue()

    def test_unchanged_problems_keep_the_failure_status_across_windows_encodings(self):
        original = self.make_log([("first", KeyError), ("again", AssertionError)], skipped=1)
        self.old.write_bytes(original.replace("\n", "\r\n").encode("utf-16"))
        self.new.write_bytes(original.replace("private directory", "new location").encode("utf-8-sig"))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(self.old), str(self.new)]), 1)
        result = json.loads(output.getvalue())
        self.assertTrue(result["same_problems"])
        self.assertEqual(result["current"]["errors"], 1)
        self.assertEqual(result["current"]["failures"], 1)
        self.assertEqual(result["skip_count_change"], 0)
        self.assertNotIn("private directory", output.getvalue())

    def test_same_total_cannot_hide_different_subtests_exceptions_or_repetitions(self):
        self.old.write_text(self.make_log([("a", ValueError)] * 2 + [("b", RuntimeError)]), encoding="utf-8")
        self.new.write_text(self.make_log([("a", ValueError), ("b", KeyError), ("c", RuntimeError)]), encoding="utf-8")
        result = compare_logs(self.old, self.new)
        self.assertFalse(result["same_problems"])
        self.assertEqual([r["exception"] for r in result["added"]], ["KeyError", "RuntimeError"])
        self.assertEqual([r["exception"] for r in result["removed"]], ["ValueError", "RuntimeError"])
        self.assertEqual(result["removed"][0]["count"], 1)
        self.assertIn("case='a'", result["removed"][0]["case"])

    def test_resolved_failure_and_changed_skip_count(self):
        self.old.write_text(self.make_log([("first", RuntimeError)], skipped=1), encoding="utf-8")
        self.new.write_text(self.make_log([]), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(self.old), str(self.new)]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["skip_count_change"], -1)
        self.assertFalse(result["added"])
        self.assertEqual(result["removed"][0]["exception"], "RuntimeError")

    def test_reject_empty_cutoff_merged_or_inconsistent_logs(self):
        log = self.make_log([("x", KeyError)])
        for bad in ("", log[:-15], log + log, log + "extra", log.replace("errors=1", "errors=2"),
                    log.replace("Traceback", "Incomplete"), log.replace("Ran 2", "Ran 0")):
            with self.subTest(sample=bad[-45:]):
                self.old.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    parse_log(self.old)


if __name__ == "__main__":
    unittest.main()
