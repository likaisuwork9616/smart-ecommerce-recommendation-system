from contextlib import closing, redirect_stderr, redirect_stdout
import csv
from io import BytesIO, StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from api.rebuilt_index import EVENT_HEADER
from scripts import verify_rebuilt_basket_august, verify_rebuilt_browse_august
from scripts.evaluate_cart_recommendations import GAP_MS, WINDOWS
from scripts.verify_rebuilt_basket_august import cart_queries, load_august, purchase_queries


START, END = WINDOWS["validation"]


def archive(rows):
    csv_data = StringIO(newline="")
    csv.writer(csv_data).writerows([EVENT_HEADER, *rows])
    data = BytesIO()
    with ZipFile(data, "w") as package:
        package.writestr("events.csv", csv_data.getvalue())
    return data


class TestRebuiltAugustBasketEvents(unittest.TestCase):
    def test_only_canonical_august_events_enter_validation(self):
        outside = [(START - 1, "ignored", "future", "ignored", ""), (END, "ignored", "future", "ignored", "")]
        view = (START, "1", "view", "2", "")
        transaction = (END - 1, "1", "transaction", "2", "6")
        with closing(sqlite3.connect(":memory:")) as db:
            self.assertEqual(load_august(db, archive([*outside, view, transaction, view])), 2)
            self.assertEqual(db.execute("SELECT t,e,role FROM qualified ORDER BY t").fetchall(), [
                (START, "view", "validation"), (END - 1, "transaction", "validation"),
            ])

    def test_malformed_event_in_august_is_refused(self):
        with closing(sqlite3.connect(":memory:")) as db:
            with self.assertRaisesRegex(ValueError, "Invalid August event"):
                load_august(db, archive([(START, "1", "transaction", "2", "")]))

    def test_cart_uses_strictly_later_timestamp_and_view_activity_can_bridge(self):
        next_add = START + GAP_MS + 1
        after_gap = next_add + GAP_MS + 1
        records = [
            ("2", START, "addtocart", "2"), ("2", START, "addtocart", "9"),
            ("2", START + GAP_MS, "view", "1"),
            ("2", next_add, "addtocart", "2"), ("2", next_add, "addtocart", "3"),
            ("2", after_gap, "addtocart", "10"),
        ]
        result = list(cart_queries(records))
        self.assertEqual([row["key"] for row in result], [
            [2, START, 2], [2, START, 9], [2, next_add, 2], [2, next_add, 3], [2, after_gap, 10],
        ])
        self.assertEqual([row["targets"] for row in result], [[3], [2, 3], None, None, None])
        self.assertEqual([row["through_ms"] for row in result], [next_add, next_add, next_add, next_add, after_gap])

    def test_purchase_uses_the_whole_transaction_period_with_items_counted_once(self):
        result = list(purchase_queries([
            ("1", "9", "10", START + 2), ("1", "9", "10", START + 9), ("1", "9", "2", START + 3),
            ("2", "9", "8", START + 5),
        ]))
        self.assertEqual(result, [
            {"key": [1, 9, 2], "query_ms": START + 2, "through_ms": START + 9, "targets": [10]},
            {"key": [1, 9, 10], "query_ms": START + 2, "through_ms": START + 9, "targets": [2]},
            {"key": [2, 9, 8], "query_ms": START + 5, "through_ms": START + 5, "targets": None},
        ])


class TestAugustVerificationCLI(unittest.TestCase):
    commands = (verify_rebuilt_basket_august, verify_rebuilt_browse_august)

    def test_input_only_checks_do_not_rank_or_require_the_zip_for_browsing(self):
        module = verify_rebuilt_basket_august
        with (patch.object(module.rebuilt_index, "manifest") as check_index,
              patch.object(module, "check_archive") as archive_check,
              patch("scripts.rebuild_browse_acceptance_inputs.load") as browse_check):
            for command, expected in zip(self.commands, ("retailrocket_zip", "browse_inputs"), strict=True):
                with patch.object(command, "verify") as verify, redirect_stdout(StringIO()) as out:
                    command.main(["--check-inputs"])
                    verify.assert_not_called()
                report = json.loads(out.getvalue())
                self.assertEqual(report["checks"], {"training_index": "verified", expected: "verified"})
                self.assertEqual(report["status"], "inputs_checked")
                self.assertEqual(report["development_queries_ranked"], 0)
                self.assertEqual(report["formal_scored_queries"], 0)
                self.assertEqual(report["reserved_test_ranked_queries"], 0)
                self.assertEqual(report["reserved_test"], "locked")
                self.assertNotIn("published_results_match", report)
            self.assertEqual(check_index.call_count, 2)
            archive_check.assert_called_once()
            browse_check.assert_called_once()

    def test_missing_invalid_and_unreadable_inputs_are_reported_independently(self):
        module = verify_rebuilt_basket_august
        for failure, label, code in ((FileNotFoundError, "missing", 2), (PermissionError, "unreadable", 1),
                                     (ValueError, "invalid", 1), (KeyError, "invalid", 1)):
            with (self.subTest(label=label), patch.object(module, "verify") as run,
                  patch.object(module.rebuilt_index, "manifest", side_effect=FileNotFoundError("private-folder")),
                  patch.object(module, "check_archive", side_effect=failure("private-file")),
                  redirect_stdout(StringIO()) as out, self.assertRaises(SystemExit) as stop):
                module.main(["--check-inputs"])
            self.assertEqual(stop.exception.code, code)
            self.assertNotIn("private-", out.getvalue())
            self.assertEqual(json.loads(out.getvalue())["checks"], {"training_index": "missing", "retailrocket_zip": label})
            run.assert_not_called()

    def test_missing_archive_does_not_start_training_and_wrong_archive_never_passes(self):
        module = verify_rebuilt_basket_august
        with TemporaryDirectory() as temp, patch.object(module, "frozen_training") as training:
            archive_path = Path(temp) / "archive.zip"
            with patch.object(module, "ARCHIVE", archive_path), self.assertRaises(FileNotFoundError):
                module.verify()
            training.assert_not_called()
            archive_path.write_bytes(b"invalid")
            with (patch.object(module, "training_source", return_value={"bytes": 7, "sha256": "0" * 64}),
                  patch.object(module, "ARCHIVE", archive_path), patch.object(module.rebuilt_index, "manifest")):
                self.assertEqual(module.check_inputs()["checks"]["retailrocket_zip"], "invalid")

    def test_missing_files_give_actionable_error_without_private_paths(self):
        for command, hint in zip(self.commands, ("原始 ZIP", "瀏覽名冊"), strict=True):
            with (patch.object(command, "verify", side_effect=FileNotFoundError("private-path")),
                  redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err,
                  self.assertRaises(SystemExit) as stop):
                command.main(["--summary"])
            self.assertEqual(stop.exception.code, 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn(hint, err.getvalue())
            self.assertIn("--check-inputs", err.getvalue())
            self.assertNotIn("private-path", err.getvalue())
            with (patch.object(command, "verify") as run, redirect_stderr(StringIO()),
                  self.assertRaises(SystemExit)):
                command.main(["--summary", "--check-inputs"])
            run.assert_not_called()

    def test_help_and_bad_flags_do_not_start_the_full_replay(self):
        for command in self.commands:
            for flag, code in (("--help", 0), ("--sum", 2), ("--unknown", 2)):
                with self.subTest(script=command.__name__, flag=flag), patch.object(command, "verify") as verify:
                    with redirect_stdout(StringIO()), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as stop:
                        command.main([flag])
                    self.assertEqual(stop.exception.code, code)
                    verify.assert_not_called()

    def test_summary_preserves_scope_and_paired_counts_after_full_verification(self):
        scope = dict(role="development", window_utc_ms=[START, END], formal_scored_queries=0, reserved_test="locked",
                     reserved_test_ranked_queries=0, published_results_match=True)
        row = dict(coverage_queries=23, scorable_queries=21, all_gates_pass=False,
                   arms={"candidate": {"hit_queries": 10}, "baseline": {"hit_queries": 12}},
                   paired_first_hit_changes={"gain": 1, "loss": 3})
        for command in self.commands:
            if command is verify_rebuilt_basket_august:
                full = dict(scope, canonical_august_events=42, published_query_signatures_match=True,
                            scenarios={"cart": row, "purchase": row})
            else:
                full = dict(scope, scenario="browse", frozen_training_commit="demo", **row)
            for flags in ([], ["--summary"]):
                with patch.object(command, "verify", return_value=full) as verify, redirect_stdout(StringIO()) as out:
                    command.main(flags)
                verify.assert_called_once()
                result = json.loads(out.getvalue())
                if not flags:
                    self.assertEqual(result, full)
                    continue
                self.assertEqual({k: result[k] for k in scope}, scope)
                self.assertEqual(set(result["scenarios"]), set(full.get("scenarios", {"browse"})))
                for scenario in result["scenarios"].values():
                    self.assertEqual(scenario, {
                        "coverage_queries": 23, "scorable_queries": 21, "candidate_hits": 10, "baseline_hits": 12,
                        "net_hits": -2, "gained_hits": 1, "lost_hits": 3, "all_gates_pass": False,
                    })

    def test_august_markdown_shows_scorable_denominators_counts_and_visitor_intervals(self):
        module = verify_rebuilt_basket_august
        report = json.loads((module.ROOT / module.PUBLISHED).read_bytes())
        scope = dict(window_utc_ms=report["window_utc_ms"], published_results_match=True,
                     formal_scored_queries=0, reserved_test="locked", reserved_test_ranked_queries=0)
        rows = report["scenarios"]
        basket = dict(scope, scenarios={name: rows[name] for name in ("cart", "purchase")})
        browse = dict(scope, scenario="browse", **rows["browse"])
        for command, full in zip(self.commands, (basket, browse), strict=True):
            with patch.object(command, "verify", return_value=full) as verify, redirect_stdout(StringIO()) as out:
                command.main(["--markdown"])
            verify.assert_called_once()
            text = out.getvalue()
            self.assertIn("正式計分 0 筆，9 月保留測試維持封存，排名 0 筆", text)
            if command is module:
                self.assertIn("| 加購 | 14,725 | 4,266 | 10,459 | 126 | 130 | +4 |", text)
                self.assertIn("| 購買 | 4 | 0 | 109 | 1,364 | 0 | 109 | 0 |", text)
                self.assertIn("| 7.380% | 7.651% | +0.271 | 383 | 2,000 | +0.062 至 +0.562 |", text)
                self.assertNotIn("| 瀏覽 |", text)
            else:
                self.assertIn("| 瀏覽 | 14,677 | 6,376 | 63,015 | 82,829 | 44,175 | 3,364 | 15,476 |", text)
                self.assertIn("| 41.577% | 46.551% | +4.974 | 62,235 | 2,000 | +4.618 至 +5.312 |", text)
                self.assertNotIn("| 購買 |", text)
            with patch.object(command, "verify") as verify, redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                command.main(["--markdown", "--summary"])
            verify.assert_not_called()

    def test_markdown_refuses_inconsistent_scopes_and_paired_counts_before_printing(self):
        module = verify_rebuilt_basket_august
        report = json.loads((module.ROOT / module.PUBLISHED).read_bytes())
        report.update(published_results_match=True, formal_scored_queries=0, reserved_test="locked",
                      reserved_test_ranked_queries=0)
        for field, value in (("formal_scored_queries", 1), ("reserved_test", "open"),
                             ("reserved_test_ranked_queries", 1), ("published_results_match", False),
                             ("window_utc_ms", [START, END + 1])):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "scope"):
                module.verification_markdown({**report, field: value})
        report["scenarios"]["purchase"]["paired_first_hit_changes"]["both_miss"] += 1
        with patch.object(module, "verify", return_value=report), redirect_stdout(StringIO()) as out:
            with self.assertRaisesRegex(ValueError, "paired"):
                module.main(["--markdown"])
            self.assertEqual(out.getvalue(), "")

    def test_summary_checks_window_holdout_scope_and_aggregate_totals_before_emitting_json(self):
        module = verify_rebuilt_basket_august
        for field, value in (("formal_scored_queries", 1), ("reserved_test", "open"),
                             ("reserved_test_ranked_queries", False), ("formal_scored_queries", 0.0),
                             ("window_utc_ms", [START, END - 1]), ("published_results_match", False),
                             ("published_query_signatures_match", False)):
            raw = json.loads((module.ROOT / module.PUBLISHED).read_bytes())
            raw.update(published_results_match=True)
            raw[field] = value
            with (self.subTest(field=field, value=value), patch.object(module, "verify", return_value=raw),
                  redirect_stdout(StringIO()) as out, self.assertRaisesRegex(ValueError, "scope")):
                module.main(["--summary"])
            self.assertEqual(out.getvalue(), "")

    def test_both_formats_reject_impossible_pairs_rank_histograms_and_gate_flags(self):
        module = verify_rebuilt_basket_august
        for case in ("gain", "negative", "boolean", "union", "histogram", "first", "flags", "gate_type"):
            data = json.loads((module.ROOT / module.PUBLISHED).read_bytes())
            result = data["scenarios"]["purchase"]
            data.update(published_results_match=True)
            pair = result["paired_first_hit_changes"]
            arm = result["arms"]["candidate"]
            if case == "gain":
                pair["gain"] += 1
            elif case == "negative":
                pair.update(earlier=-1, later=1)
            elif case == "boolean":
                pair["loss"] = False
            elif case == "union":
                result.update(scorable_queries=113, paired_first_hit_changes={"gain": 5, "loss": 1})
            elif case == "histogram":
                arm["first_hit_counts_rank_1_to_10"][-1] += 1
            elif case == "first":
                arm["rank_one_hits"] += 1
            elif case == "flags":
                result["all_gates_pass"] = False
            else:
                result["gates"]["full_ten"] = 1
            for view in (module.summarize_verification, module.verification_markdown):
                with self.subTest(case=case, view=view.__name__), self.assertRaises(ValueError):
                    view(data)

    def test_markdown_rejects_invalid_visitor_counts_and_unordered_or_nonfinite_intervals(self):
        module = verify_rebuilt_basket_august
        data = json.loads((module.ROOT / module.PUBLISHED).read_bytes())
        data.update(published_results_match=True)
        sample = data["scenarios"]["browse"]["visitor_bootstrap"]
        for key, bad in (("visitors", True), ("replicates", -1), ("visitors", 166898),
                         ("hit_rate_delta_95_percentile", [0.1, 0.01]),
                         ("hit_rate_delta_95_percentile", [float("nan"), 0.01])):
            with (self.subTest(key=key, bad=bad), patch.dict(sample, {key: bad}),
                  self.assertRaisesRegex(ValueError, "bootstrap")):
                module.verification_markdown(data)

    def test_summary_does_not_mask_verification_errors(self):
        for command in self.commands:
            with patch.object(command, "verify", side_effect=ValueError("mismatch")), redirect_stdout(StringIO()) as out:
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    command.main(["--summary"])
                self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
