from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.basket_demo_model import BasketDemoModel
from scripts.check_daily_approval_handoff import HandoffError
from scripts.check_recommendation_handoff import (
    CHECKERS, check_plan, check_saved_preflight, check_training_artifacts, plan_summary,
)
from scripts.evaluate_cart_recommendations import CartModel
from scripts.recommendation_handoff_review import review_plan
from scripts.score_recommendation_acceptance import DAY_MS, FREEZE
from scripts.score_recommendation_basket_roster import BasketTraining, SCHEMA, check_roster, evaluate_roster, rank_query


TRAINING_START = 1430697600000
TRAINING_END = 1438387200000
QUERY_START = 1443657600000


class TestBasketRosterEvaluation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "manifest.json"
        self.policy = json.loads(FREEZE.read_bytes())
        ordered = [str(item) for item in range(1, 13)]
        cart = CartModel({"0": ["2"]}, ordered, set(ordered), {})
        model = BasketDemoModel(cart, {"0": ["4"]}, ordered)
        self.training = BasketTraining(model, {
            scenario: {item: TRAINING_START for item in range(1, 13)} for scenario in ("cart", "purchase")
        }, {"training_window_ms": [TRAINING_START, TRAINING_END]})
        self.manifest = {
            "schema": SCHEMA, "role": "synthetic", "scenario": "cart", "frozen_training_commit": self.policy["frozen_git_commit"],
            "window_utc_ms": [QUERY_START, QUERY_START + 100], "coverage_queries": 3, "scorable_queries": 2,
        }
        self.roster = [
            {"key": [1, QUERY_START, 0], "query_ms": QUERY_START, "through_ms": QUERY_START + 1, "targets": [2]},
            {"key": [2, QUERY_START, 0], "query_ms": QUERY_START, "through_ms": QUERY_START + 1, "targets": [3]},
            {"key": [3, QUERY_START, 88], "query_ms": QUERY_START, "through_ms": QUERY_START, "targets": None},
        ]

    def write(self):
        data = "".join(json.dumps(line) + "\n" for line in self.roster).encode()
        (self.path.parent / "roster.jsonl").write_bytes(data)
        self.manifest["roster"] = {"file": "roster.jsonl", "sha256": sha256(data).hexdigest()}
        self.path.write_text(json.dumps(self.manifest), encoding="utf-8")

    def check(self, approval_ref=None):
        self.write()
        return evaluate_roster(self.path, self.policy, approval_ref=approval_ref, load_training=lambda: self.training)

    def test_cart_candidate_keeps_direct_rank_and_baseline_only_fills_empty(self):
        report = self.check()
        new, original = (report["arms"][name] for name in ("candidate", "baseline"))
        self.assertEqual((new["with_ten"], original["with_ten"]), (3, 1))
        self.assertEqual((new["hit_queries"], original["hit_queries"]), (2, 1))
        self.assertEqual(new["slots_by_source"], {"coadd": 2, "popular": 28})
        self.assertEqual(original["slots_by_source"], {"coadd": 2, "popular": 10})
        self.assertEqual(report["paired_first_hit_changes"]["gain"], 1)
        self.assertIsNone(report["adoption_gates_met"])

    def test_purchase_uses_training_purchases_and_keeps_unknown_transactions(self):
        self.manifest["scenario"] = "purchase"
        for transaction, row in enumerate(self.roster, start=17):
            row["key"][1] = transaction
        self.roster[0]["targets"] = [4]
        report = self.check()
        self.assertEqual((report["coverage_queries"], report["scorable_queries"]), (3, 2))
        self.assertEqual(report["arms"]["candidate"]["slots_by_source"]["cobuy"], 2)
        self.assertEqual(report["arms"]["candidate"]["hit_queries"], 2)
        self.assertEqual(report["arms"]["baseline"]["hit_queries"], 1)

    def test_cli_preflights_cart_and_purchase_without_producing_rankings(self):
        for scenario in ("cart", "purchase"):
            with self.subTest(scenario=scenario):
                self.manifest["scenario"] = scenario
                self.write()
                process = subprocess.run(
                    [sys.executable, "-B", "-m", "scripts.score_recommendation_basket_roster",
                     "--check-roster", str(self.path)], capture_output=True, text=True, check=False,
                )
                self.assertEqual(process.returncode, 0, process.stderr)
                result = json.loads(process.stdout)
                self.assertEqual(result["status"], "roster_checked")
                self.assertEqual(result["scenario"], scenario)
                self.assertEqual((result["coverage_queries"], result["scorable_queries"]), (3, 2))
                self.assertEqual((result["coverage_visitors"], result["scorable_visitors"]), (3, 2))
                self.assertEqual(result["unscorable_queries"], 1)
                self.assertNotIn("arms", result)
                self.assertNotIn("training_evidence", result)

    def test_preflight_counts_shared_visitors_once_and_keeps_unscorable_days(self):
        following_day = QUERY_START + DAY_MS
        self.manifest["coverage_queries"] = 4
        self.manifest["window_utc_ms"][1] = following_day + 1
        self.roster[2].update(key=[1, following_day, 88], query_ms=following_day, through_ms=following_day)
        self.roster.append({"key": [3, following_day, 89], "query_ms": following_day,
                            "through_ms": following_day, "targets": None})
        self.write()
        report = check_roster(self.path, self.policy)
        self.assertEqual((report["coverage_visitors"], report["scorable_visitors"]), (3, 2))
        self.assertEqual(report["unscorable_queries"], 2)
        self.assertEqual(report["queries_by_utc_day"], [
            {"utc_day_start_ms": QUERY_START, "coverage_queries": 2, "scorable_queries": 2},
            {"utc_day_start_ms": following_day, "coverage_queries": 2, "scorable_queries": 0},
        ])

    def test_recommendation_handoff_keeps_valid_missing_and_wrong_scenario_results(self):
        self.write()
        plan = self.path.parent / "plan.json"
        entries = {"cart": {"manifest": self.path.name}, "browse": {"manifest": "missing.json"},
                   "purchase": {"manifest": self.path.name}}
        plan.write_text(json.dumps({"rosters": entries}), encoding="utf-8")
        run = subprocess.run([sys.executable, "-B", "-m", "scripts.check_recommendation_handoff", "--plan", str(plan)],
                             capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 1, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["checked_scenarios"], 1)
        self.assertEqual(result["scenarios"]["browse"]["status"], "pending_data")
        self.assertEqual(result["scenarios"]["cart"]["coverage_queries"], 3)
        self.assertEqual(result["scenarios"]["purchase"]["status"], "mismatch")
        self.assertIn("Expected a purchase roster", result["scenarios"]["purchase"]["reason"])

        plan.write_text(json.dumps({"rosters": {"cart": entries["cart"]}}), encoding="utf-8")
        self.assertEqual(check_plan(plan)["status"], "rosters_checked")
        entries["cart"]["manifest_sha256"] = "0" * 64
        plan.write_text(json.dumps({"rosters": {"cart": entries["cart"]}}), encoding="utf-8")
        self.assertIn("SHA-256 differs", check_plan(plan)["scenarios"]["cart"]["reason"])

    def test_combined_training_loads_basket_once_for_both_scenarios(self):
        browse = {"status": "training_checked", "scenario": "browse"}
        with (patch("scripts.check_recommendation_handoff.check_browse_training", return_value=browse) as checked,
              patch("scripts.check_recommendation_handoff.frozen_training", return_value=self.training) as basket):
            report = check_training_artifacts()
        checked.assert_called_once()
        basket.assert_called_once()
        self.assertEqual(report["status"], "training_checks_completed")
        self.assertEqual(report["scenarios_checked"], ["browse", "cart", "purchase"])
        self.assertEqual(report["training_checks"]["basket"], {"status": "training_checked", **self.training.evidence})
        self.assertEqual(report["reserved_test"], "locked")

    def test_combined_training_reports_browse_missing_but_keeps_basket_evidence(self):
        missing = FileNotFoundError(2, "missing", str(self.path.parent / "training-receipt.json"))
        with (patch("scripts.check_recommendation_handoff.check_browse_training", side_effect=missing),
              patch("scripts.check_recommendation_handoff.frozen_training", return_value=self.training)):
            report = check_training_artifacts()
        self.assertEqual(report["status"], "pending_data")
        self.assertEqual(report["scenarios_checked"], ["cart", "purchase"])
        self.assertEqual(report["training_checks"]["browse"], {
            "status": "pending_data", "reason": "Missing file for browse training: training-receipt.json",
        })

    def test_recommendation_training_check_can_start_without_pandas(self):
        script = (
            'import runpy, sys; sys.modules["pandas"] = None; '
            'sys.argv = ["check_recommendation_handoff", "--help"]; '
            'runpy.run_module("scripts.check_recommendation_handoff", run_name="__main__")'
        )
        run = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True, text=True, check=True)
        self.assertIn("--check-training", run.stdout)

    def test_recommendation_batch_scoring_reuses_basket_training_for_verified_rosters(self):
        self.write()
        cart = self.path
        self.path = cart.parent / "purchase" / "manifest.json"
        self.path.parent.mkdir()
        self.manifest["scenario"] = "purchase"
        self.write()
        plan = cart.parent / "plan.json"
        entries = {"cart": {"manifest": cart.name}, "purchase": {"manifest": "purchase/manifest.json"},
                   "browse": {"manifest": "not-delivered.json"}}
        plan.write_text(json.dumps({"rosters": entries}), encoding="utf-8")
        with patch("scripts.check_recommendation_handoff.frozen_training", return_value=self.training) as loader:
            report = check_plan(plan, score=True)
        loader.assert_called_once_with()
        self.assertEqual(report["status"], "pending_data")
        self.assertEqual(report["scored_scenarios"], 2)
        self.assertEqual(report["score_results"].keys(), {"cart", "purchase"})
        summary = plan_summary(report)
        self.assertEqual(summary["status"], "pending_data")
        self.assertEqual(summary["scored_scenarios"], 2)
        text = review_plan(summary)
        self.assertIn("本次結果為待補件", text)
        self.assertIn("| 瀏覽 | — | 待補件 | — | — | — | — | 預檢未通過 | — |", text)
        self.assertIn("| 加購 | 合成 | 已核對 | 3 | 2 | 1 | 2 | 已計分 | 演練不判定 |", text)
        self.assertNotIn("not-delivered", text)
        self.assertEqual(summary["scenarios"]["browse"], {
            "preflight_status": "pending_data", "scoring_status": "not_preflighted",
        })
        for scenario, score in report["score_results"].items():
            entry = summary["scenarios"][scenario]
            self.assertEqual(entry["scoring_status"], "scored")
            self.assertIsNone(entry["adoption_gates_met"])
            self.assertEqual(entry["failed_gates"], [key for key, passed in score["gates"].items() if not passed])
            self.assertEqual(entry["net_hits"], score["arms"]["candidate"]["hit_queries"]
                             - score["arms"]["baseline"]["hit_queries"])
            self.assertEqual(score["manifest_sha256"], report["scenarios"][scenario]["manifest_sha256"])
            self.assertIsNone(score["adoption_gates_met"])
            self.assertEqual(score["reserved_test"], "locked")

    def test_recommendation_batch_scoring_rejects_changes_after_preflight_before_loading_training(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        checker = CHECKERS["cart"]

        def check_then_replace(path, *args, **kwargs):
            verified = checker(path, *args, **kwargs)
            path.write_bytes(path.read_bytes() + b"\n")
            return verified

        with (patch.dict(CHECKERS, cart=check_then_replace),
              patch("scripts.check_recommendation_handoff.frozen_training") as loader):
            report = check_plan(plan, score=True)
        loader.assert_not_called()
        self.assertEqual(report["scenarios"]["cart"]["status"], "roster_checked")
        self.assertEqual(report["status"], "mismatch")
        self.assertIn("SHA-256 differs", report["score_results"]["cart"]["reason"])
        entry = plan_summary(report)["scenarios"]["cart"]
        self.assertEqual(entry["scoring_status"], "mismatch")
        self.assertNotIn("net_hits", entry)

    def test_plan_summary_with_no_scorable_queries_leaves_improvements_and_gates_unknown(self):
        self.roster = self.roster[2:]
        self.manifest.update(coverage_queries=1, scorable_queries=0)
        self.saved_preflight()
        with patch("scripts.check_recommendation_handoff.frozen_training", return_value=self.training):
            report = check_plan(self.path.parent / "plan.json", score=True)
        row = plan_summary(report)["scenarios"]["cart"]
        self.assertEqual(row["scoring_status"], "scored")
        self.assertEqual(row["unscorable_queries"], 1)
        self.assertNotIn("前十名命中變化", review_plan(plan_summary(report)))
        for key in ("net_hits", "failed_gates", "adoption_gates_met"):
            self.assertIsNone(row[key])

    def test_plan_markdown_distinguishes_synthetic_gates_and_non_scorable_inputs(self):
        self.saved_preflight()
        with patch("scripts.check_recommendation_handoff.frozen_training", return_value=self.training):
            report = check_plan(self.path.parent / "plan.json", score=True)
        summary = plan_summary(report)
        text = review_plan(summary)
        self.assertIn("| 加購 | 合成 | 1 | 0 | +1 |", text)
        self.assertIn("演練不判定", text)
        entry = summary["scenarios"]["cart"]
        entry.update(role="retained", adoption_gates_met=False)
        self.assertIn("已計分 | 未通過", review_plan(summary))
        entry.update(adoption_gates_met=True, failed_gates=[])
        self.assertIn("已計分 | 通過", review_plan(summary))
        entry.update(scorable_queries=0, adoption_gates_met=None)
        self.assertIn("無可評分查詢", review_plan(summary))
        self.assertNotIn("前十名命中變化", review_plan(summary))

    def test_plan_markdown_pins_complete_receipt_and_suppresses_private_errors(self):
        self.saved_preflight()
        plan = self.path.parent / "plan.json"
        receipt = self.path.parent / "private-receipt.json"

        def run(*options, code=0):
            args = [sys.executable, "-B", "-X", "utf8", "-m", "scripts.check_recommendation_handoff",
                    "--markdown", *map(str, options)]
            proc = subprocess.run(args, capture_output=True, encoding="utf8")
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertNotIn("private-", proc.stdout)
            self.assertNotIn(str(self.path.parent), proc.stdout)
            return proc.stdout

        saved = run("--plan", plan, "--save-preflight", receipt)
        digest = sha256(receipt.read_bytes()).hexdigest()
        self.assertIn(digest, saved)
        self.assertIn("queries_by_utc_day", json.loads(receipt.read_bytes())["scenarios"]["cart"])
        self.assertIn("未重查", run("--check-preflight", receipt, "--expect-preflight-sha256", digest))
        self.assertIn("核對不符", run("--check-preflight", receipt, "--expect-preflight-sha256", "0" * 64, code=1))
        self.assertIn("未比較筆數", run("--plan", plan, "--compare-preflight", receipt))
        self.assertIn("未保存", run("--plan", plan, "--save-preflight", receipt, code=1))
        self.assertEqual(sha256(receipt.read_bytes()).hexdigest(), digest)
        self.assertIn("待補件", run("--plan", self.path.parent / "private-missing.json", code=2))
        self.assertEqual(run("--plan", plan, "--summary", code=2), "")
        self.assertEqual(run("--check-training", code=2), "")

    def test_plan_summary_keeps_full_receipt_and_does_not_hide_pending_scenarios(self):
        self.saved_preflight()
        plan = self.path.parent / "plan.json"
        receipt = self.path.parent / "preflight.json"
        args = [sys.executable, "-B", "-m", "scripts.check_recommendation_handoff", "--summary"]
        command = [*args, "--plan", str(plan)]
        result = subprocess.run([*command, "--save-preflight", str(receipt)], check=True, capture_output=True)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["report_scope"], "plan_summary")
        self.assertEqual(summary["scenarios"]["cart"]["scoring_status"], "not_requested")
        self.assertNotIn("queries_by_utc_day", summary["scenarios"]["cart"])
        self.assertIn("queries_by_utc_day", json.loads(receipt.read_bytes())["scenarios"]["cart"])
        self.assertEqual(summary["preflight_save"]["sha256"], sha256(receipt.read_bytes()).hexdigest())
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": "pending.json"}}}), encoding="utf-8")
        incomplete = subprocess.run(command, capture_output=True)
        self.assertEqual(incomplete.returncode, 2)
        self.assertEqual(json.loads(incomplete.stdout)["scenarios"]["cart"]["preflight_status"], "pending_data")
        invalid = subprocess.run([*args, "--check-training"], capture_output=True)
        self.assertEqual(invalid.returncode, 2)

    def test_save_preflight_publishes_a_reusable_version_and_keeps_existing_files(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        receipt = self.path.parent / "private" / "preflight.json"
        command = [sys.executable, "-B", "-m", "scripts.check_recommendation_handoff",
                   "--plan", str(plan), "--save-preflight", str(receipt)]
        run = subprocess.run(command, capture_output=True, text=True, check=True)
        report = json.loads(run.stdout)
        raw = receipt.read_bytes()
        self.assertEqual(report.pop("preflight_save"), {
            "status": "saved", "bytes": len(raw), "sha256": sha256(raw).hexdigest(),
        })
        self.assertEqual(json.loads(raw), report)
        self.assertEqual(check_plan(plan, expected_preflight=receipt)["status"], "rosters_checked")
        plan.write_bytes(plan.read_bytes() + b"\n")
        again = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(again.returncode, 1)
        self.assertEqual(json.loads(again.stdout)["preflight_save"]["status"], "failed")
        self.assertEqual(receipt.read_bytes(), raw)
        self.assertEqual(list(receipt.parent.iterdir()), [receipt])

    def test_save_preflight_skips_partial_batches_and_rejects_scoring(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {
            "cart": {"manifest": self.path.name}, "purchase": {"manifest": "missing.json"},
        }}), encoding="utf-8")
        receipt = self.path.parent / "preflight.json"
        command = [sys.executable, "-B", "-m", "scripts.check_recommendation_handoff",
                   "--plan", str(plan), "--save-preflight", str(receipt)]
        run = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        report = json.loads(run.stdout)
        self.assertEqual(report["checked_scenarios"], 1)
        self.assertEqual(report["preflight_save"]["status"], "skipped_unverified")
        self.assertFalse(receipt.exists())
        conflict = subprocess.run([*command, "--score"], capture_output=True, text=True)
        self.assertIn("--save-preflight runs a preflight without scoring", conflict.stderr)
        self.assertFalse(receipt.exists())

    def test_preflight_file_digest_covers_counts_before_comparison_or_scoring(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        receipt = self.path.parent / "preflight.json"
        approved = check_plan(plan)
        receipt.write_bytes(json.dumps(approved).encode())
        expected = sha256(receipt.read_bytes()).hexdigest()
        with patch("scripts.check_recommendation_handoff.frozen_training", return_value=self.training):
            report = check_plan(plan, score=True, expected_preflight=receipt, expected_preflight_sha256=expected)
        self.assertEqual(report["status"], "scores_completed")
        self.assertEqual(report["expected_preflight_sha256"], expected)
        comparison = check_plan(plan, compare_preflight=receipt, expected_preflight_sha256=expected)
        self.assertTrue(comparison["preflight_comparison"]["plan_sha256_matches"])

        approved["scenarios"]["cart"]["coverage_queries"] += 1
        receipt.write_bytes(json.dumps(approved).encode())
        self.assertEqual(check_plan(plan, expected_preflight=receipt)["status"], "rosters_checked")
        with patch("scripts.check_recommendation_handoff.run_entry") as run:
            for opts in (dict(expected_preflight=receipt, score=True), dict(compare_preflight=receipt)):
                with self.assertRaisesRegex(HandoffError, "SHA-256 mismatch in saved recommendation preflight"):
                    check_plan(plan, expected_preflight_sha256=expected, **opts)
            run.assert_not_called()

    def saved_preflight(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        report = check_plan(plan)
        report["scenarios"]["cart"]["source_version"] = "private-source"
        return report

    def test_pinned_preflight_comparison_detects_daily_swaps_with_zero_net_change(self):
        tomorrow = QUERY_START + DAY_MS
        self.manifest["window_utc_ms"][1] = tomorrow + 100
        source = self.saved_preflight()
        path = self.path.parent / "preflight.json"
        plan = self.path.parent / "plan.json"
        path.write_bytes(json.dumps(source).encode())
        digest = sha256(path.read_bytes()).hexdigest()
        self.roster[1].update(key=[2, tomorrow, 0], query_ms=tomorrow, through_ms=tomorrow + 1)
        self.write()
        self.assertNotIn("roster_count_changes", check_plan(plan, compare_preflight=path)["preflight_comparison"])
        result = check_plan(plan, compare_preflight=path, expected_preflight_sha256=digest)
        change = result["preflight_comparison"]["roster_count_changes"]["cart"]
        self.assertEqual(change["status"], "compared")
        self.assertEqual(set(change["net_change"].values()), {0})
        self.assertIn("2 個 UTC 日", review_plan(plan_summary(result)))
        self.assertNotIn("private-source", review_plan(plan_summary(result)))
        self.assertEqual(change["changed_utc_days"], [
            {"utc_day_start_ms": QUERY_START, "coverage_queries": -1, "scorable_queries": -1},
            {"utc_day_start_ms": tomorrow, "coverage_queries": 1, "scorable_queries": 1},
        ])
        self.assertNotIn("private-source", json.dumps(result))
        self.roster.pop()
        self.manifest["coverage_queries"] -= 1
        self.write()
        result = check_plan(plan, compare_preflight=path, expected_preflight_sha256=digest)
        change = result["preflight_comparison"]["roster_count_changes"]["cart"]
        self.assertEqual(change["net_change"], {
            "coverage_queries": -1, "scorable_queries": 0, "unscorable_queries": -1,
            "coverage_visitors": -1, "scorable_visitors": 0,
        })

    def test_pinned_preflight_count_comparison_does_not_mix_scopes_or_pending_data(self):
        source = self.saved_preflight()
        path = self.path.parent / "preflight.json"
        plan = self.path.parent / "plan.json"

        def compare(previous):
            raw = json.dumps(previous).encode()
            path.write_bytes(raw)
            result = check_plan(plan, compare_preflight=path, expected_preflight_sha256=sha256(raw).hexdigest())
            return result["preflight_comparison"]["roster_count_changes"]

        older = deepcopy(source)
        del older["policy_sha256"]
        self.assertEqual(compare(older), {"cart": {"status": "previous_policy_unknown"}})
        older["policy_sha256"] = "0" * 64
        self.assertEqual(compare(older), {"cart": {"status": "policy_changed"}})
        older = deepcopy(source)
        del older["scenarios"]["cart"]["queries_by_utc_day"]
        self.assertEqual(compare(older), {"cart": {"status": "daily_counts_not_recorded"}})
        inconsistent = deepcopy(source)
        inconsistent["scenarios"]["cart"]["coverage_visitors"] = 2
        with self.assertRaisesRegex(HandoffError, "counts differ for the same manifest"):
            compare(inconsistent)
        self.manifest["window_utc_ms"][1] += 10
        self.write()
        self.assertEqual(compare(source), {"cart": {"status": "different_scope", "fields": ["window_utc_ms"]}})
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": "missing.json"}}}), encoding="utf-8")
        self.assertEqual(compare(source), {})

    def test_offline_preflight_checks_only_the_pinned_archive_and_does_not_score(self):
        report = self.saved_preflight()
        with tempfile.TemporaryDirectory() as target:
            receipt = Path(target) / "preflight.json"
            raw = json.dumps(report).encode()
            receipt.write_bytes(raw)
            digest = sha256(raw).hexdigest()
            args = [sys.executable, "-B", "-m", "scripts.check_recommendation_handoff",
                    "--check-preflight", str(receipt)]
            pin = ["--expect-preflight-sha256", digest]
            with patch("scripts.check_recommendation_handoff.FREEZE", Path(target) / "absent.json"):
                result = check_saved_preflight(receipt, expected_sha256=digest)
            cli = subprocess.run([*args, *pin], capture_output=True, check=True, text=True)
            self.assertEqual(json.loads(cli.stdout), result)
            self.assertNotIn("private-source", cli.stdout)
            self.assertEqual(result["status"], "saved_preflight_checked")
            self.assertEqual(result["report_scope"], "receipt_only")
            self.assertEqual(result["scored_scenarios"], 0)
            self.assertFalse(result["rosters_rechecked"])
            self.assertFalse(result["current_policy_checked"])
            cart = result["scenarios"]["cart"]
            self.assertEqual((cart["coverage_queries"], cart["scorable_queries"], cart["days_with_queries"]), (3, 2, 1))
            for options in ([], [*pin, "--score"], [*pin, "--save-preflight", str(receipt)]):
                self.assertEqual(subprocess.run([*args, *options], capture_output=True).returncode, 2)
            self.assertEqual(receipt.read_bytes(), raw)
            receipt.write_bytes(raw + b" ")
            mismatch = subprocess.run([*args, *pin], capture_output=True)
            self.assertEqual(mismatch.returncode, 1)
            self.assertNotIn("scenarios", json.loads(mismatch.stdout))

    def test_offline_preflight_rejects_inconsistent_saved_counts_even_with_matching_digest(self):
        base = self.saved_preflight()
        path = self.path.parent / "preflight.json"

        def inspect(report):
            data = json.dumps(report).encode()
            path.write_bytes(data)
            return check_saved_preflight(path, expected_sha256=sha256(data).hexdigest())

        del base["policy_sha256"]
        self.assertIsNone(inspect(base)["policy_sha256"])
        first = base["scenarios"]["cart"]["queries_by_utc_day"][0]
        for key, value in (
            ("scenario", "purchase"), ("role", "unknown"), ("reserved_test", "open"),
            ("window_utc_ms", [QUERY_START, QUERY_START]), ("coverage_queries", 1),
            ("scorable_visitors", False), ("coverage_visitors", 4), ("unscorable_queries", 0),
            ("queries_by_utc_day", [first, first]), ("queries_by_utc_day", []),
            ("queries_by_utc_day", [{**first, "utc_day_start_ms": QUERY_START - DAY_MS}]),
            ("queries_by_utc_day", [{**first, "scorable_queries": 4}]),
            ("queries_by_utc_day", [{**first, "scorable_queries": 1}]),
        ):
            with self.subTest(key=key, value=value):
                report = deepcopy(base)
                report["scenarios"]["cart"][key] = value
                with self.assertRaises(HandoffError):
                    inspect(report)
        with self.assertRaises(HandoffError):
            inspect({**base, "checked_scenarios": True})

    def test_preflight_digest_cannot_be_ignored_or_used_without_a_receipt(self):
        command = [sys.executable, "-B", "-m", "scripts.check_recommendation_handoff",
                   "--plan", str(self.path), "--expect-preflight-sha256", "1" * 64]
        run = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("requires --expect-preflight or --compare-preflight", run.stderr)
        with self.assertRaisesRegex(HandoffError, "lowercase preflight SHA-256"):
            check_plan(self.path, expected_preflight=self.path, expected_preflight_sha256="")

    def test_recommendation_plan_can_be_scored_against_a_saved_preflight(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        receipt = self.path.parent / "preflight.json"
        approved = check_plan(plan)
        receipt.write_text(json.dumps(approved), encoding="utf-8")
        digest = approved["scenarios"]["cart"]["manifest_sha256"]

        with patch("scripts.check_recommendation_handoff.frozen_training", return_value=self.training):
            report = check_plan(plan, score=True, expected_preflight=receipt)
        self.assertEqual(report["status"], "scores_completed")
        self.assertEqual(report["expected_preflight_policy_sha256"], approved["policy_sha256"])
        self.assertEqual(report["expected_preflight_manifest_sha256"], {"cart": digest})
        self.assertEqual(report["score_results"]["cart"]["manifest_sha256"], digest)

        self.path.write_bytes(self.path.read_bytes() + b"\n")
        with patch("scripts.check_recommendation_handoff.frozen_training") as loader:
            changed = check_plan(plan, score=True, expected_preflight=receipt)
        loader.assert_not_called()
        self.assertEqual(changed["status"], "mismatch")
        self.assertIn("SHA-256 differs", changed["scenarios"]["cart"]["reason"])
        self.assertEqual(changed["scored_scenarios"], 0)

    def test_recommendation_preflight_rejects_a_changed_plan(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        receipt = self.path.parent / "preflight.json"
        receipt.write_text(json.dumps(check_plan(plan)), encoding="utf-8")
        plan.write_bytes(plan.read_bytes() + b"\n")

        run = subprocess.run([sys.executable, "-B", "-m", "scripts.check_recommendation_handoff", "--plan", str(plan),
                              "--expect-preflight", str(receipt), "--score"],
                             capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("Plan SHA-256 differs", json.loads(run.stdout)["reason"])

    def test_recommendation_saved_preflight_pins_policy_content_across_formatting(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        receipt = self.path.parent / "preflight.json"
        approved = check_plan(plan)
        receipt.write_text(json.dumps(approved), encoding="utf-8")
        current = self.path.parent / "policy.json"
        current.write_text(json.dumps(self.policy, sort_keys=True, indent=4), encoding="utf-8", newline="\r\n")

        with patch("scripts.check_recommendation_handoff.FREEZE", current):
            same_policy = check_plan(plan, expected_preflight=receipt)
            self.assertEqual(same_policy["policy_sha256"], approved["policy_sha256"])
            self.policy["adoption"]["minimum_first_rank_hit_rate_delta"] = 0.1
            current.write_text(json.dumps(self.policy), encoding="utf-8")
            with patch("scripts.check_recommendation_handoff.frozen_training") as loader:
                with self.assertRaisesRegex(HandoffError, "policy SHA-256 differs"):
                    check_plan(plan, score=True, expected_preflight=receipt)
            loader.assert_not_called()
            comparison = check_plan(plan, compare_preflight=receipt)["preflight_comparison"]
            self.assertTrue(comparison["plan_sha256_matches"])
            self.assertFalse(comparison["policy_sha256_matches"])
            self.assertEqual(comparison["changed_manifests"], {})

            approved.pop("policy_sha256")
            receipt.write_text(json.dumps(approved), encoding="utf-8")
            with patch("scripts.check_recommendation_handoff.frozen_training", return_value=self.training):
                legacy = check_plan(plan, score=True, expected_preflight=receipt)
            self.assertEqual(legacy["status"], "scores_completed")
            self.assertIsNone(legacy["expected_preflight_policy_sha256"])

    def test_compare_recommendation_preflight_keeps_version_changes_and_missing_scenarios(self):
        self.write()
        cart = self.path
        folder = cart.parent
        self.path = folder / "purchase" / "manifest.json"
        self.path.parent.mkdir()
        self.manifest["scenario"] = "purchase"
        self.write()
        plan = folder / "plan.json"
        original_entries = {"cart": {"manifest": cart.name}, "purchase": {"manifest": "purchase/manifest.json"}}
        plan.write_text(json.dumps({"rosters": original_entries}), encoding="utf-8")
        original = check_plan(plan)
        path = folder / "preflight.json"
        path.write_text(json.dumps(original), encoding="utf-8")

        revised = {"cart": {"manifest": cart.name}, "browse": {"manifest": "not-delivered.json"}}
        plan.write_text(json.dumps({"rosters": revised}), encoding="utf-8")
        cart.write_bytes(cart.read_bytes() + b"\n")
        run = subprocess.run([sys.executable, "-B", "-m", "scripts.check_recommendation_handoff",
                              "--plan", str(plan), "--compare-preflight", str(path)],
                             capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 2, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["scenarios"]["browse"]["status"], "pending_data")
        self.assertEqual(result["preflight_comparison"], {
            "previous_plan_sha256": original["plan_sha256"], "plan_sha256_matches": False,
            "previous_policy_sha256": original["policy_sha256"], "policy_sha256_matches": True,
            "added_scenarios": ["browse"], "removed_scenarios": ["purchase"], "uncompared_scenarios": [],
            "changed_manifests": {"cart": {"previous_sha256": original["scenarios"]["cart"]["manifest_sha256"],
                                           "current_sha256": sha256(cart.read_bytes()).hexdigest()}},
        })
        revised["cart"]["manifest"] = "waiting-for-cart.json"
        plan.write_text(json.dumps({"rosters": revised}), encoding="utf-8")
        compare = check_plan(plan, compare_preflight=path)["preflight_comparison"]
        self.assertEqual(compare["uncompared_scenarios"], ["cart"])
        self.assertEqual(compare["changed_manifests"], {})

    def test_compare_preflight_observes_changed_manifest_before_roster_rows_arrive(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        receipt = self.path.parent / "preflight.json"
        old = check_plan(plan)
        receipt.write_text(json.dumps(old), encoding="utf-8")
        revised = self.path.read_bytes() + b"\n"
        self.path.write_bytes(revised)
        (self.path.parent / "roster.jsonl").unlink()

        report = check_plan(plan, compare_preflight=receipt)
        self.assertEqual(report["scenarios"]["cart"]["status"], "pending_data")
        comparison = report["preflight_comparison"]
        self.assertEqual(comparison["uncompared_scenarios"], ["cart"])
        self.assertEqual(comparison["changed_manifests"], {})
        self.assertEqual(comparison["unverified_manifest_observations"], {
            "cart": {"previous_sha256": old["scenarios"]["cart"]["manifest_sha256"],
                     "observed_sha256": sha256(revised).hexdigest(), "matches": False},
        })

    def test_compare_preflight_reports_null_manifest_path_without_aborting_output(self):
        self.write()
        plan = self.path.parent / "plan.json"
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": self.path.name}}}), encoding="utf-8")
        receipt = self.path.parent / "preflight.json"
        receipt.write_text(json.dumps(check_plan(plan)), encoding="utf-8")
        plan.write_text(json.dumps({"rosters": {"cart": {"manifest": "unreadable\x00manifest.json"}}}),
                        encoding="utf-8")
        run = subprocess.run([sys.executable, "-B", "-m", "scripts.check_recommendation_handoff", "--plan", str(plan),
                              "--compare-preflight", str(receipt)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertFalse(run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["scenarios"]["cart"], {
            "status": "mismatch", "reason": "cart roster.manifest must not contain a NUL character",
        })
        self.assertEqual(result["preflight_comparison"]["uncompared_scenarios"], ["cart"])

    def test_preflight_checks_digest_duplicates_and_frozen_counts_before_training(self):
        self.write()
        roster_path = self.path.parent / "roster.jsonl"
        with patch("scripts.score_recommendation_basket_roster.rebuilt_index.load",
                   side_effect=AssertionError("Preflight loaded training")):
            self.assertEqual(check_roster(self.path, self.policy)["scorable_queries"], 2)
            roster_path.write_bytes(roster_path.read_bytes()[:-1] + b" \n")
            with self.assertRaisesRegex(ValueError, "SHA-256 differs"):
                check_roster(self.path, self.policy)

            self.manifest["scorable_queries"] = 3
            self.write()
            with self.assertRaisesRegex(ValueError, "Roster counts differ"):
                check_roster(self.path, self.policy)

            self.roster[-1] = self.roster[-2]
            self.write()
            with self.assertRaisesRegex(ValueError, "Duplicate query key"):
                check_roster(self.path, self.policy)

    def test_preflight_fingerprint_blocks_a_reexported_cart_or_purchase_manifest(self):
        for scenario in ("cart", "purchase"):
            with self.subTest(scenario=scenario):
                self.roster[0]["targets"] = [2 if scenario == "cart" else 4]
                self.manifest["scenario"] = scenario
                self.write()
                digest = check_roster(self.path, self.policy)["manifest_sha256"]
                report = evaluate_roster(self.path, self.policy, expected_manifest_sha256=digest,
                                         load_training=lambda: self.training)
                self.assertEqual(report["manifest_sha256"], digest)
                self.roster[0]["targets"] = [5]
                self.write()
                with patch("scripts.score_recommendation_basket_roster.rebuilt_index.load") as index_load:
                    with self.assertRaisesRegex(ValueError, "Manifest SHA-256 differs"):
                        evaluate_roster(self.path, self.policy, expected_manifest_sha256=digest)
                    index_load.assert_not_called()

    def test_seed_is_removed_from_popularity_even_when_related_list_is_empty(self):
        record = rank_query(self.training.model, "purchase", {"key": [9, 20, 1]})
        self.assertEqual(record["candidate"], record["baseline"])
        self.assertEqual(record["candidate"], [[item, "popular"] for item in range(2, 12)])

    def test_known_target_outside_catalog_remains_a_miss(self):
        self.roster[1]["targets"] = [777]
        report = self.check()
        self.assertEqual(report["scorable_queries"], 2)
        self.assertEqual(report["arms"]["candidate"]["hit_queries"], 1)

    def test_catalog_disagreement_is_refused(self):
        del self.training.catalogs["cart"][2]
        with self.assertRaisesRegex(ValueError, "ineligible"):
            self.check()

    def test_changing_targets_and_counts_requires_the_matching_frozen_roster(self):
        self.write()
        with (self.path.parent / "roster.jsonl").open("ab") as stream:
            stream.write(json.dumps(self.roster.pop()).encode() + b"\n")
        with self.assertRaisesRegex(ValueError, "Duplicate query key|SHA-256 differs"):
            evaluate_roster(self.path, self.policy, load_training=lambda: self.training)
        with self.assertRaisesRegex(ValueError, "Roster counts differ"):
            self.check()

    def test_scope_checks_precede_loading_training_or_roster(self):
        self.manifest["window_utc_ms"] = [1441065600000, QUERY_START]
        self.path.write_text(json.dumps(self.manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "locked September"):
            evaluate_roster(self.path, self.policy, load_training=lambda: self.fail("Loaded training too early"))

    def test_retained_requires_both_matching_approval_and_item_mapping(self):
        self.manifest.update(role="retained", source_version="example", approval_ref="scope-receipt")
        with self.assertRaisesRegex(ValueError, "recorded approval reference"):
            self.check("wrong-ref")
        with self.assertRaisesRegex(ValueError, "item identity mapping"):
            self.check("scope-receipt")
        self.manifest["item_mapping_ref"] = "reviewed-mapping-ref"
        result = self.check("scope-receipt")
        self.assertEqual(result["role"], "retained")
        self.assertIsInstance(result["adoption_gates_met"], bool)

    def test_browse_and_window_leakage_are_refused(self):
        self.manifest["scenario"] = "browse"
        with self.assertRaisesRegex(ValueError, "cart or purchase"):
            self.check()
        self.manifest["scenario"] = "cart"
        self.roster[0]["through_ms"] = QUERY_START + 100
        with self.assertRaisesRegex(ValueError, "outside its window"):
            self.check()


if __name__ == "__main__":
    unittest.main()
