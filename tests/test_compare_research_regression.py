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

    def test_summary_detects_swapped_missing_files_even_when_counts_and_cases_match(self):
        example = self.make_log([("private-a", FileNotFoundError), ("private-b", FileNotFoundError)])

        def log(first, second):
            result = example
            for path in (first, second):
                result = result.replace("private directory\nmessage", f"[Errno 2] Missing: {path!r}", 1)
            return result

        self.old.write_text(log(r"C:\private\locked_scope.json", "/private/request.json"), encoding="utf-8")
        self.new.write_text(log("/new/request.json", "locked_scope.json"), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(self.old), str(self.new), "--summary"]), 1)
        self.assertNotIn("private", output.getvalue())
        result = json.loads(output.getvalue())
        self.assertTrue(result["same_problems"])
        self.assertFalse(result["same_problems_and_reasons"])
        self.assertEqual((result["added_count"], result["removed_count"]), (0, 0))
        reasons = {"missing_file:locked_scope.json": 1, "missing_file:request.json": 1}
        for field in ("previous_reasons", "current_reasons", "added_by_reason", "removed_by_reason"):
            self.assertEqual(result[field], reasons)
        with contextlib.redirect_stdout(io.StringIO()) as text:
            self.assertEqual(main([str(self.old), str(self.new), "--markdown"]), 1)
        self.assertIn("新增 0 次，消失 0 次", text.getvalue())
        self.assertIn("| 缺少封存檔案 | 2 | 2 | 2 | 2 |", text.getvalue())
        self.assertNotIn("private", text.getvalue())

    def test_summary_only_discloses_recognized_archive_reasons(self):
        log = self.make_log([("private", RuntimeError)] * 5)
        for message in ("KeyError: 'V77_METHOD_SEAL_SHA256'",
                        "lib.SourceAuthorityError: Previously sealed SHA anchor required: V80_FIXTURE_SEAL_SHA256",
                        "FileExistsError: Existing real request or result forbids another measurement",
                        "FileNotFoundError: [Errno 2] Missing: '/private/customer.json'",
                        "KeyError: 'private_key'"):
            log = log.replace("RuntimeError: private directory\nmessage", message, 1)
        self.old.write_text(log, encoding="utf-16")
        self.new.write_text(log.replace("private", "changed"), encoding="utf-8")
        result = compare_logs(self.old, self.new, summary=True)
        self.assertNotIn("private", json.dumps(result))
        self.assertNotIn("customer", json.dumps(result))
        self.assertEqual(result["current_reasons"], {
            "missing_key:V77_METHOD_SEAL_SHA256": 1, "required_anchor:V80_FIXTURE_SEAL_SHA256": 1,
            "repeat_measurement_blocked": 1, "unclassified": 2,
        })
        self.assertEqual((result["added_count"], result["removed_count"]), (5, 5))
        self.assertFalse(result["same_problems"])

    def test_markdown_keeps_failed_status_and_hides_unknown_error_contents(self):
        previous = self.make_log([("private-a", KeyError), ("private-b", AssertionError)], skipped=1)
        self.old.write_text(previous, encoding="utf-16")
        self.new.write_text(previous.replace("private directory", "secret text"), encoding="utf-8-sig")
        with contextlib.redirect_stdout(io.StringIO()) as text:
            self.assertEqual(main(["--markdown", str(self.old), str(self.new)]), 1)
        report = text.getvalue()
        self.assertIn("本次未通過", report)
        self.assertIn("| 本次 | 未通過 | 2 | 1 | 1 | 1 | 0 |", report)
        self.assertIn("| 未分類 | 2 | 2 | 0 | 0 |", report)
        self.assertIn("查閱原始紀錄", report)
        for word in ("secret", "private", "test_cases", "KeyError", str(self.new)):
            self.assertNotIn(word, report)

    def test_markdown_reports_resolved_errors_and_respects_current_success(self):
        self.old.write_text(self.make_log([("private", RuntimeError)]), encoding="utf-8")
        self.new.write_text(self.make_log([]), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as text:
            self.assertEqual(main([str(self.old), str(self.new), "--markdown"]), 0)
        self.assertIn("本次通過", text.getvalue())
        self.assertIn("| 本次 | 通過 | 2 | 0 | 0 | 0 | 0 |", text.getvalue())
        self.assertIn("新增 0 次，消失 1 次", text.getvalue())

    def test_markdown_rejects_missing_or_incomplete_logs_without_showing_the_path(self):
        for present in (False, True):
            if present:
                self.old.write_text("private unfinished case", encoding="utf8")
            with contextlib.redirect_stderr(io.StringIO()) as output, self.assertRaises(SystemExit) as raised:
                main(["--markdown", str(self.old), str(self.new)])
            self.assertEqual(raised.exception.code, 2)
            self.assertNotIn(str(self.old), output.getvalue())
            self.assertNotIn("private", output.getvalue())

    def test_summary_omits_missing_log_paths(self):
        with contextlib.redirect_stderr(io.StringIO()) as output, self.assertRaises(SystemExit) as raised:
            main(["--summary", str(self.old), str(self.new)])
        self.assertEqual(raised.exception.code, 2)
        self.assertNotIn(str(self.old), output.getvalue())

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
