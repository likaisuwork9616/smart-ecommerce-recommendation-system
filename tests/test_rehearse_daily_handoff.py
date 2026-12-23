from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.rehearse_daily_handoff import rehearse
from scripts.review_daily_receipt import review, save_review
from scripts.check_daily_approval_handoff import HandoffError
from scripts.daily_receipt_durations import check_duration, check_pooled_duration
from scripts.daily_selection_overlap import daily_overlap, monthly_overlap, overlap_report
from scripts.verify_daily_delivery_calendar import (
    bind_day_reports, check_live_summary, check_receipt, check_saved_window, delivery_summary, receipt_shortfall_bounds,
    save_receipt, verify_delivery_calendar,
)


EXAMPLE_DIGEST = "ad406350cfe12a201c732de6ce31ec0cd34b17270c664b62a9d8b99560228776"


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name) / "first"

    def test_pinned_rehearsal_round_trip_across_directories(self):
        first = rehearse(self.folder)
        self.assertNotIn("monthly_rehearsal", first)
        self.assertNotIn("visibility_example", first)
        self.assertNotIn("delay_minutes", first)
        self.assertEqual(first["purpose"], "synthetic_rehearsal")
        self.assertEqual(first["evidence_sha256"], EXAMPLE_DIGEST)
        self.assertEqual(first["notifications_sent"], 0)
        data = Path(first["receipt"]).read_bytes()
        self.assertEqual(first["receipt_save"], {"status": "saved", "bytes": len(data),
                                                 "sha256": sha256(data).hexdigest()})
        self.assertNotEqual(first["receipt_save"]["sha256"], first["evidence_sha256"])
        other = self.folder.with_name("second")
        second = rehearse(other)
        self.assertEqual(second["evidence_sha256"], EXAMPLE_DIGEST)
        self.assertEqual(first["receipt_save"], second["receipt_save"])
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

    def test_extended_dispatch_exercises_six_receipt_cases_and_keeps_first_three_days_unchanged(self):
        initial = rehearse(self.folder, vary_selections=True)
        extended = self.folder.with_name("extended")
        args = [sys.executable, "-B", "-m", "scripts.rehearse_daily_handoff", "--output", str(extended),
                "--vary-dispatch", "--vary-selections", "--delay-minutes", "0", "11", "12", "17"]
        result = json.loads(subprocess.run(args, capture_output=True, check=True).stdout)
        self.assertEqual((result["verified_days"], result["orders"], result["slots_per_run"]), (6, 138, 12))
        self.assertEqual(result["notifications_sent"], 0)
        self.assertNotEqual(initial["evidence_sha256"], result["evidence_sha256"])
        for path in self.folder.glob("2024-*/*"):
            self.assertEqual(path.read_bytes(), (extended / path.relative_to(self.folder)).read_bytes())
        expected = ["sent_before_handoff", "sent_at_or_after_handoff", "no_success_observed_through_handoff",
                    "no_success_observation_ends_before_handoff", "sent_missing_handoff", "no_success_missing_handoff"]
        saved = json.loads(Path(result["receipt"]).read_bytes())
        by_day = saved["checks"]["notifications"]["days"]
        for day, name in zip(sorted(by_day), expected, strict=True):
            counts = by_day[day]["notification_outcomes"]["selected_late_delivery"]
            self.assertEqual(counts, {key: int(key == name) for key in expected})
        verified = check_receipt(Path(result["receipt"]), result["receipt_save"]["sha256"], summary=True)
        months = verified["notification_summary"]["months"]
        self.assertEqual(result["dispatch_example"], {key: row["selected_late_delivery"] for key, row in months.items()})
        bounds = months["2024-03"]["receipt_shortfall_bounds"]
        self.assertEqual((bounds["minimum"], bounds["maximum"]), (4, 6))
        self.assertIn("| 2024-03 | base08（11） | 12 | 4 | 0 | 0 | 1 | 1 | 1 | 1 |",
                      review(verified, show_dispatch=True))

    def test_query_time_rehearsal_keeps_the_same_rankings_and_separates_boundary_clocks(self):
        options = dict(vary_selections=True, vary_stages=True, vary_dispatch=True, delay_minutes=(5, 15))
        original = rehearse(self.folder, **options)
        target = self.folder.with_name("availability")
        result = rehearse(target, vary_visibility=True, **options)
        self.assertNotEqual(original["evidence_sha256"], result["evidence_sha256"])
        for key in ("monthly_rehearsal", "stage_example", "dispatch_example", "slots_per_run"):
            self.assertEqual(result[key], original[key])
        base = json.loads(Path(original["receipt"]).read_bytes())["checks"]["outcomes"]["days"]
        days = json.loads(Path(result["receipt"]).read_bytes())["checks"]["outcomes"]["days"]
        self.assertEqual(len(days), 14)
        for day, row in days.items():
            self.assertEqual(row["runs"], base[day]["runs"])
            self.assertEqual(result["visibility_example"][day], row["carrier_visibility"])
        sample = result["visibility_example"]
        expected = dict(status="checked", handoff_at_or_after=16, visible_before=1,
                        queryable_at_or_after=1, unknown_query_time=1)
        self.assertEqual(sample["2024-03-05"]["at_roster_freeze"], expected)
        self.assertEqual(sample["2024-03-05"]["at_score_readiness"],
                         dict(expected, visible_before=2, queryable_at_or_after=0))
        self.assertEqual(sample["2024-03-06"]["at_score_readiness"], expected)
        self.assertEqual(sample["2024-03-11"]["at_score_readiness"], {"status": "missing_ready_clock"})
        self.assertEqual(sample["2024-03-12"]["without_recorded_handoff"], 4)
        self.assertEqual(result["notifications_sent"], 0)

    def test_visibility_only_cli_leaves_the_default_duration_and_selection_options_off(self):
        output = subprocess.run([sys.executable, "-m", "scripts.rehearse_daily_handoff", "--vary-visibility",
                                 "--output", str(self.folder)], capture_output=True, check=True)
        result = json.loads(output.stdout)
        self.assertEqual((result["verified_days"], result["orders"], result["slots_per_run"]), (3, 69, 6))
        self.assertNotIn("stage_example", result)
        self.assertNotIn("monthly_rehearsal", result)
        self.assertEqual(result["visibility_example"]["2024-02-28"]["missing_query_times"], 4)
        self.assertNotIn("synthetic-query-times", output.stdout.decode())

    def test_stage_example_covers_exact_boundaries_missing_clocks_and_daily_ceiling_losses(self):
        base = rehearse(self.folder)
        self.assertNotIn("stage_example", base)
        dest = self.folder.parent / "stages"
        demo = rehearse(dest, vary_stages=True)
        self.assertEqual((demo["verified_days"], demo["orders"], demo["slots_per_run"]), (11, 229, 22))
        for path in self.folder.glob("2024-*/*"):
            self.assertEqual(path.read_bytes(), (dest / path.relative_to(self.folder)).read_bytes())
        days = json.loads(Path(demo["receipt"]).read_bytes())["checks"]["notifications"]["days"]
        names = ("by_day_end", "waiting_for_close", "waiting_for_approval_evidence", "waiting_for_freeze",
                 "waiting_for_scores", "after_ready", "after_freeze_missing_ready", "missing_handoff")
        for day, stage in zip(sorted(days)[3:], names, strict=True):
            counts = days[day]["notification_outcomes"]["handoff_by_stage"]
            self.assertEqual(counts["selected_known_late_orders"], {name: int(name == stage) for name in names})
            if stage.startswith("waiting_for_"):
                self.assertEqual(counts["all_known_late_orders"][stage], 3)
                self.assertEqual(counts["daily_slot_ceiling_changes"][stage], 1)

    def test_full_stage_example_combines_with_other_options_without_real_notifications(self):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "scripts.rehearse_daily_handoff", "--output", str(self.folder),
             "--vary-stages", "--vary-dispatch", "--vary-selections", "--delay-minutes", "0", "11", "12"],
            check=True, capture_output=True,
        )
        demo = json.loads(result.stdout)
        self.assertEqual((demo["verified_days"], demo["orders"], demo["slots_per_run"]), (14, 298, 28))
        self.assertEqual(demo["notifications_sent"], 0)
        summary = check_receipt(Path(demo["receipt"]), demo["receipt_save"]["sha256"], demo["evidence_sha256"],
                                summary=True, include_stages=True)
        self.assertEqual(demo["stage_example"], summary["monthly_handoff_stages"])
        text = review(summary, show_stages=True, show_dispatch=True, show_selections=True, show_waits=True)
        self.assertIn("| 2024-03 | 全部 | 48 | 3 | 3 | 3 | 3 | 3 | 24 | 4 | 5 |", text)
        self.assertIn("| 2024-03 | 23 | 1 | 1 | 1 | 1 | 17 | 2 |", text)

    def test_rotated_rehearsal_preserves_dispatch_and_respects_each_daily_budget(self):
        original = rehearse(self.folder, delay_minutes=[0, 12])
        varied = self.folder.with_name("varied")
        args = [sys.executable, "-B", "-m", "scripts.rehearse_daily_handoff", "--output", str(varied),
                "--vary-selections", "--delay-minutes", "0", "12"]
        example = json.loads(subprocess.check_output(args))
        self.assertNotIn("selection_example", original)
        self.assertEqual(example["selection_example"], "rotated_non_dispatch_runs")
        self.assertNotEqual(example["evidence_sha256"], EXAMPLE_DIGEST)
        self.assertEqual(example["monthly_rehearsal"], original["monthly_rehearsal"])
        self.assertEqual(example["notifications_sent"], 0)
        for day, slots, distinct in (("2024-02-28", 2, 20), ("2024-02-29", 1, 19), ("2024-03-01", 3, 20)):
            with self.subTest(day=day):
                for filename in ("successful-notifications.jsonl", "outcomes.jsonl", "local-approvals.jsonl"):
                    self.assertEqual((varied / day / filename).read_bytes(), (self.folder / day / filename).read_bytes())
                selected = {}
                for line in (varied / day / "frozen-scores.jsonl").read_bytes().splitlines():
                    row = json.loads(line)
                    if row["alert"]:
                        selected.setdefault((row["version"], row["seed"]), set()).add(row["order_id"])
                self.assertEqual(len(selected), 20)
                self.assertEqual({len(v) for v in selected.values()}, {slots})
                self.assertEqual(len(set(map(frozenset, selected.values()))), distinct)
        report = check_receipt(Path(example["receipt"]), example["receipt_save"]["sha256"], summary=True)
        feb = report["selection_summary"]["months"]["2024-02"]["before_handoff_target_on_known"]
        self.assertEqual({g["before_handoff"]: len(g["runs"]) for g in feb}, {0: 14, 1: 1, 2: 3, 3: 2})
        self.assertIn("base08（73、101）", review(report, show_selections=True))

    def test_overlap_counts_orders_once_and_keeps_unknown_clocks_separate(self):
        selected = {"one": {"a", "b", "d"}, "two": {"a", "c", "e"}, "repeat": {"a", "b", "d"}}
        groups = {"before_handoff": {"b", "c", "x"}, "already_handed_off": {"a"},
                  "missing_handoff": {"d"}, "missing_ready_after_freeze": {"e"}}
        result = daily_overlap(selected, groups, 3)
        self.assertEqual((result["distinct_lists"], result["candidate_orders"], result["orders_on_every_list"]),
                         (2, 5, 1))
        self.assertEqual(result["known_late_by_readiness"]["before_handoff"],
                         {"every_list": 0, "some_lists": 2, "no_list": 1})
        self.assertEqual(result["known_late_by_readiness"]["already_handed_off"]["every_list"], 1)
        self.assertEqual(result["confirmed"], {"best_single_list": 1, "pooled_candidates": 2, "any_eligible": 3})
        self.assertEqual(result["if_missing_clocks_favorable"],
                         {"best_single_list": 2, "pooled_candidates": 3, "any_eligible": 3})
        empty = daily_overlap({"a": set(), "b": set()}, groups, 0)
        self.assertEqual(empty["candidate_orders"], 0)
        self.assertEqual(empty["known_late_by_readiness"]["before_handoff"]["no_list"], 3)
        self.assertEqual(set(empty["if_missing_clocks_favorable"].values()), {0})

    def test_monthly_overlap_never_pools_slots_across_days_or_credits_a_replaced_model(self):
        def day(lists, early, missing):
            return daily_overlap(dict(enumerate(lists)), {
                "before_handoff": early, "missing_handoff": missing, "already_handed_off": set(),
                "missing_ready_after_freeze": set(),
            }, len(lists[0]))

        days = [
            day([{"a", "u"}, {"b", "u"}], {"a", "b", "c", "d"}, set()),
            day([{"u"}, {"e"}], {"f"}, {"e"}),
            day([{"u"}, {"v"}], set(), set()),
        ]
        first = {"status": "summarized", "selected_late_at_readiness": {
            "before_handoff": 1, "missing_handoff": 0, "missing_ready_after_freeze": 0,
        }}
        changed = {"version": "age08", "seed": 11, "status": "models_changed"}
        month = {"checked_days": 3, "calendar_days": 30, "known_late": 6, "unknown_outcomes": 0,
                 "hits_needed_for_30_percent_on_known": 2, "runs": [first, changed]}
        result = monthly_overlap(days, month)
        self.assertEqual(result["models_changed"], ["age08/11"])
        self.assertEqual(result["daily_slots_total"], 4)
        self.assertEqual(result["confirmed"]["opportunities"],
                         {"fixed_run": 1, "daily_best": 1, "pooled_candidates": 2, "any_eligible": 3})
        self.assertEqual(result["confirmed"]["shortfall"]["pooled_candidates"], 0)
        self.assertEqual(result["if_missing_clocks_favorable"]["additional_opportunities"],
                         {"change_list_daily": 1, "combine_lists": 1, "include_never_selected": 0})
        month["runs"] = [changed]
        for scenario in ("confirmed", "if_missing_clocks_favorable"):
            scenario_result = monthly_overlap(days, month)[scenario]
            self.assertIsNone(scenario_result["opportunities"]["fixed_run"])
            self.assertIsNone(scenario_result["shortfall"]["fixed_run"])
            self.assertIsNone(scenario_result["additional_opportunities"]["change_list_daily"])
        empty = monthly_overlap([day([set(), set()], set(), set())],
                                {**month, "known_late": 0, "checked_days": 1, "hits_needed_for_30_percent_on_known": None})
        self.assertEqual(set(empty["confirmed"]["shortfall"].values()), {None})

    def test_monthly_overlap_respects_approval_and_label_scope(self):
        example = rehearse(self.folder)
        report = verify_delivery_calendar(Path(example["calendar"]), expected_evidence_sha256=EXAMPLE_DIGEST,
                                          include_overlap=True)
        feb = overlap_report(report)["months"]["2024-02"]
        self.assertEqual(feb["days_with_identical_lists"], 2)
        self.assertEqual(feb["confirmed"]["shortfall"],
                         {"fixed_run": 1, "daily_best": 1, "pooled_candidates": 1, "any_eligible": 0})
        for status in ("different_label_rules", "different_approval_scopes", "overlapping_business_days"):
            report["checks"]["outcomes"].update(totals_status=status, totals=None)
            result = overlap_report(report)
            self.assertEqual(result["totals_status"], status)
            self.assertIsNone(result["months"])
            self.assertEqual(len(result["days"]), 3)

    def test_overlap_requires_a_live_pinned_calendar_and_suppresses_metrics_after_mismatch(self):
        example = rehearse(self.folder, vary_selections=True)
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar",
                "--calendar", example["calendar"], "--selection-overlap"]
        pin = ["--expect-evidence-sha256", example["evidence_sha256"]]
        base = subprocess.check_output(args + pin)
        self.assertNotIn(b"synthetic-", base)
        result = json.loads(base)
        self.assertTrue(result["hindsight_only"])
        self.assertEqual(result["report_scope"], "selection_overlap")
        self.assertEqual([d["distinct_lists"] for d in result["days"].values()], [20, 19, 20])
        self.assertEqual([d["confirmed"]["pooled_candidates"] for d in result["days"].values()], [2, 1, 3])
        self.assertEqual(result["months"]["2024-02"]["confirmed"]["opportunities"]["fixed_run"], 3)
        self.assertEqual(result["months"]["2024-03"]["days_with_identical_lists"], 0)
        other = subprocess.check_output(args + ["--compare-with-receipt", example["receipt"],
                                                "--expect-receipt-sha256", example["receipt_save"]["sha256"]])
        self.assertEqual(json.loads(other)["days"], result["days"])
        for extra in ([], pin + ["--delay-minutes", "5"], pin + ["--save-receipt", example["receipt"]]):
            rejected = subprocess.run(args + extra, capture_output=True)
            self.assertEqual((rejected.returncode, rejected.stdout), (2, b""))
        for extra in (["--expect-evidence-sha256", "0" * 64], pin + ["--expect-date-range", "2024-02-27", "2024-03-01"]):
            rejected = subprocess.run(args + extra, capture_output=True)
            self.assertEqual(rejected.returncode, 1)
            self.assertNotIn("days", json.loads(rejected.stdout))
        with (self.folder / "2024-02-29" / "frozen-scores.jsonl").open("ab") as payload:
            payload.write(b" ")
        rejected = subprocess.run(args + pin, capture_output=True)
        self.assertEqual(rejected.returncode, 1)
        self.assertNotIn("days", json.loads(rejected.stdout))

    def test_delay_rehearsal_reports_only_checked_monthly_counts_and_strict_handoff_boundary(self):
        command = [sys.executable, "-B", "-m", "scripts.rehearse_daily_handoff", "--output", str(self.folder)]
        run = subprocess.run([*command, "--delay-minutes", "12", "0", "11", "12"],
                             capture_output=True, text=True, check=True)
        example = json.loads(run.stdout)
        self.assertEqual(example["delay_minutes"], [0, 11, 12])
        self.assertEqual(example["evidence_sha256"], EXAMPLE_DIGEST)
        self.assertEqual(example["notifications_sent"], 0)
        saved = check_receipt(Path(example["receipt"]), example["receipt_save"]["sha256"],
                              EXAMPLE_DIGEST, summary=True)
        months = example["monthly_rehearsal"]
        self.assertEqual(set(months), {"2024-02", "2024-03"})
        for month, row in months.items():
            with self.subTest(month=month):
                archived = saved["notification_summary"]["months"][month]
                self.assertEqual(row, {field: archived[field] for field in row})
                retained = 2 if month == "2024-02" else 1
                self.assertEqual([r["selected_before_handoff"] for r in row["dispatch_delay_scenarios"]],
                                 [retained, retained, 0])
                self.assertEqual(row["hits_needed_for_30_percent_on_known"], retained + 1)
                self.assertEqual(sum(row["target_shortfall_breakdown"].values()), 2)
                self.assertEqual(row["dispatch_delay_target_on_known"]["status"], "evaluated")

    def test_invalid_rehearsal_minutes_do_not_create_an_output_directory(self):
        for value in (-1, True, 1.5, "0"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "nonnegative"):
                rehearse(self.folder, delay_minutes=[value])
            self.assertFalse(self.folder.exists())

    def test_rehearsal_rejects_a_receipt_changed_before_readback(self):
        def alter(path, pin, evidence, **options):
            path.write_bytes(path.read_bytes() + b" ")
            return check_receipt(path, pin, evidence, **options)

        with patch("scripts.rehearse_daily_handoff.check_receipt", side_effect=alter):
            with self.assertRaisesRegex(HandoffError, "differs from the approved receipt"):
                rehearse(self.folder)
            with self.assertRaisesRegex(HandoffError, "differs from the approved receipt"):
                rehearse(self.folder.with_name("visibility"), vary_visibility=True)

    def test_daily_binding_checks_the_notified_run_and_all_frozen_models_even_with_matching_hashes(self):
        rehearse(self.folder)
        report = json.loads((self.folder / "receipt.json").read_bytes())
        base = {name: check["days"]["2024-02-29"] for name, check in report["checks"].items()}
        base["outcomes"]["runs"].reverse()
        self.assertEqual(bind_day_reports(base), {"status": "revisions_matched"})
        for field_name, path, value in (
            ("runs", ("outcomes", "runs", 0), base["outcomes"]["runs"][1]),
            ("runs", ("notifications", "run", "seed"), -1),
            ("model_identity", ("notifications", "model_identity_sha256"), "0" * 64),
            ("model_identity", ("outcomes", "runs", 0, "model_identity_sha256"), "0" * 64),
            ("daily_capacity", ("outcomes", "runs", 0, "selected_orders"), 100),
            ("planned_outcomes", ("notifications", "notification_outcomes", "planned", "true_positives"), 99),
            ("selected_late_at_readiness", ("notifications", "roster_and_scores_ready_at_utc"), "different"),
            ("selected_late_at_readiness", ("notifications", "notification_outcomes", "handoff_by_stage",
                                            "selected_known_late_orders", "waiting_for_scores"), 99),
        ):
            with self.subTest(path=path):
                changed = deepcopy(base)
                obj = changed
                for part in path[:-1]:
                    obj = obj[part]
                obj[path[-1]] = value
                self.assertEqual(bind_day_reports(changed), {"status": "mismatch",
                                                             "conflicting_selection_fields": [field_name]})

    def test_selection_conflict_suppresses_digest_summary_and_receipt(self):
        rehearse(self.folder)
        report = json.loads((self.folder / "receipt.json").read_bytes())
        notifications = report["checks"]["notifications"]
        notifications["days"]["2024-02-29"]["daily_capacity"] += 1
        with patch("scripts.verify_daily_delivery_calendar.check_notification_days", return_value=notifications):
            result = verify_delivery_calendar(self.folder / "calendar.json", verify_payloads=True)
        self.assertEqual(result["status"], "mismatch")
        self.assertIsNone(result["evidence_sha256"])
        self.assertEqual(result["verified_days"], 2)
        brief = delivery_summary(result)
        self.assertIsNone(brief["notification_summary"])
        self.assertEqual(brief["revision_binding"]["2024-02-29"]["conflicting_selection_fields"], ["daily_capacity"])
        path = self.folder / "rejected.json"
        self.assertEqual(save_receipt(path, result), {"status": "skipped_unverified"})
        self.assertFalse(path.exists())

    def test_nonconsecutive_schedule_distinguishes_holidays_from_missing_evidence(self):
        rehearse(self.folder)
        calendar = self.folder / "calendar.json"
        dates = self.folder / "expected.json"
        plan = json.loads(calendar.read_bytes())
        plan["days"].pop(1)
        calendar.write_text(json.dumps(plan), encoding="utf-8")
        dates.write_text(json.dumps({"dates": ["2024-03-01", "2024-02-28"]}), encoding="utf-8")
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--calendar", str(calendar),
                "--expect-business-dates", str(dates), "--verify-payloads", "--summary"]
        actual = json.loads(subprocess.run(args, text=True, capture_output=True, check=True).stdout)
        self.assertEqual(actual["status"], "revisions_verified")
        self.assertEqual(actual["expected_business_dates"]["schedule_sha256"], sha256(dates.read_bytes()).hexdigest())
        self.assertEqual(actual["expected_business_dates"]["unlisted_days"], 0)
        for month in ("2024-02", "2024-03"):
            self.assertEqual(actual["expected_business_dates"]["months"][month], {
                "status": "matched", "expected_days": 1, "listed_days": 1, "unlisted_days": 0, "unexpected_days": 0,
            })
        self.assertEqual(actual["calendar_coverage"]["unlisted_days"], 58)
        self.assertEqual(actual["evidence_sha256"], verify_delivery_calendar(calendar)["evidence_sha256"])

        dates.write_text(json.dumps({"dates": ["2024-02-28", "2024-03-02", "2024-03-03"]}), encoding="utf-8")
        run = subprocess.run(args, text=True, capture_output=True)
        self.assertEqual(run.returncode, 1)
        result = json.loads(run.stdout)
        self.assertIsNone(result["notification_summary"])
        self.assertEqual(result["verified_days"], 2)
        self.assertEqual(result["expected_business_dates"]["unlisted_ranges"],
                         [{"start": "2024-03-02", "end": "2024-03-03", "days": 2}])
        self.assertEqual(result["expected_business_dates"]["unexpected_ranges"],
                         [{"start": "2024-03-01", "end": "2024-03-01", "days": 1}])

    def test_rejects_invalid_or_conflicting_business_dates(self):
        rehearse(self.folder)
        calendar = self.folder / "calendar.json"
        dates = self.folder / "expected.json"
        for values in ([], ["2024-02-29"] * 2, [20240229], ["2023-02-29"], ["20240229"], [None]):
            dates.write_text(json.dumps({"dates": values}), encoding="utf-8")
            with self.subTest(values=values), self.assertRaises(HandoffError):
                verify_delivery_calendar(calendar, expected_dates=dates)
        with self.assertRaisesRegex(HandoffError, "date range"):
            verify_delivery_calendar(calendar, expected_dates=dates, expected_range=())

    def test_schedule_keeps_wholly_missing_and_unexpected_months(self):
        rehearse(self.folder)
        path = self.folder / "calendar.json"
        dates = self.folder / "schedule.json"
        dates.write_text(json.dumps({"dates": ["2024-01-31", "2024-02-28", "2024-02-29"]}), encoding="utf-8")
        report = verify_delivery_calendar(path, expected_dates=dates)
        self.assertEqual(report["status"], "mismatch")
        months = report["expected_business_dates"]["months"]
        self.assertEqual(list(months), ["2024-01", "2024-02", "2024-03"])
        self.assertEqual(months["2024-01"], {
            "status": "mismatch", "expected_days": 1, "listed_days": 0, "unlisted_days": 1, "unexpected_days": 0,
        })
        self.assertEqual(months["2024-02"]["status"], "matched")
        self.assertEqual(months["2024-03"], {
            "status": "mismatch", "expected_days": 0, "listed_days": 0, "unlisted_days": 0, "unexpected_days": 1,
        })
        self.assertIsNone(delivery_summary(report)["notification_summary"])

    def test_archived_summary_keeps_the_original_delivery_schedule_or_date_range(self):
        rehearse(self.folder)
        calendar = self.folder / "calendar.json"
        dates = self.folder / "schedule.json"
        days = [entry["date"] for entry in json.loads(calendar.read_bytes())["days"]]
        dates.write_text(json.dumps({"dates": days}), encoding="utf-8")
        for key, options in (
            ("expected_business_dates", {"expected_dates": dates}),
            ("expected_date_range", {"expected_range": (date.fromisoformat(days[0]), date.fromisoformat(days[-1]))}),
        ):
            report = verify_delivery_calendar(calendar, **options)
            path = self.folder / (key + ".json")
            pin = save_receipt(path, report)["sha256"]
            dates.write_text("{}", encoding="utf-8")
            brief = check_receipt(path, pin, summary=True)
            self.assertEqual(brief[key], report[key])
            self.assertFalse(brief["payloads_rechecked"])

    def test_delay_scenarios_are_monthly_and_saved_without_changing_source_fingerprints(self):
        rehearse(self.folder)
        receipt = self.folder / "delay.json"
        command = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar",
                   "--calendar", str(self.folder / "calendar.json"), "--summary", "--save-receipt", str(receipt),
                   "--delay-minutes", "12", "0", "10", "12"]
        result = json.loads(subprocess.run(command, capture_output=True, check=True).stdout)
        self.assertEqual(result["delay_minutes"], [0, 10, 12])
        self.assertEqual(result["evidence_sha256"], EXAMPLE_DIGEST)
        saved = json.loads(receipt.read_bytes())
        self.assertEqual(saved["delay_minutes"], result["delay_minutes"])
        totals = saved["checks"]["notifications"]["totals"]
        archived = check_receipt(receipt, result["receipt_save"]["sha256"], summary=True)
        self.assertEqual(archived["notification_summary"], result["notification_summary"])
        for month, count in (("2024-02", 2), ("2024-03", 1)):
            row = result["notification_summary"]["months"][month]
            points = row["dispatch_delay_scenarios"]
            self.assertEqual(points, totals["monthly_before_handoff"][month]["dispatch_delay_scenarios"])
            self.assertEqual([p["selected_before_handoff"] for p in points], [count, count, 0])
            self.assertEqual([p["selected_lost_since_ready"] for p in points], [0, 0, count])
            self.assertEqual(row["dispatch_delay_coverage"]["selected_known_late_orders"]["comparable_orders"], count)
            self.assertEqual(row["receipts_before_handoff"], 1 if month == "2024-02" else 0)
            self.assertEqual(row["hits_needed_for_30_percent_on_known"], count + 1)
            self.assertEqual(sum(row["target_shortfall_breakdown"].values()), row["receipt_shortfall"])
            target = row["dispatch_delay_target_on_known"]
            self.assertEqual(target["daily_slot_ceiling"]["last_tested_meeting_with_confirmed_clocks"], 12)
            self.assertEqual(target["selected_before_handoff"], {
                "last_tested_meeting_with_confirmed_clocks": None, "first_tested_depending_on_clocks": None,
                "first_tested_below_even_if_favorable": 0,
            })
        self.assertNotIn("delay_minutes", json.loads((self.folder / "receipt.json").read_bytes()))

    def test_delay_scenarios_require_a_calendar_and_nonnegative_minutes(self):
        for invalid in (-1, 1.5, True):
            with self.assertRaisesRegex(HandoffError, "nonnegative integer minutes"):
                verify_delivery_calendar(self.folder / "calendar.json", delay_minutes=[invalid])
        check = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--check-receipt",
                 "missing.json", "--expect-receipt-sha256", EXAMPLE_DIGEST, "--delay-minutes", "0"]
        run = subprocess.run(check, text=True, capture_output=True)
        self.assertIn("--check-receipt only accepts", run.stderr)

    def test_save_receipt_keeps_all_details_and_refuses_overwrite(self):
        rehearse(self.folder)
        calendar = self.folder / "calendar.json"
        receipt = self.folder / "review" / "verified.json"
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--calendar", str(calendar),
                "--expect-evidence-sha256", EXAMPLE_DIGEST, "--save-receipt", str(receipt)]
        run = subprocess.run([*args, "--summary"], text=True, capture_output=True, check=True)
        report = json.loads(run.stdout)
        raw = receipt.read_bytes()
        full = json.loads(raw)
        self.assertNotIn("checks", report)
        self.assertNotIn("receipt_save", full)
        self.assertEqual(report["receipt_save"], {
            "status": "saved", "bytes": len(raw), "sha256": sha256(raw).hexdigest(),
        })
        self.assertEqual(full["checks"]["inventory"]["file_references_verified_sha256"], 54)
        self.assertEqual(verify_delivery_calendar(calendar, previous_receipt=receipt)["status"], "revisions_verified")
        rejected = subprocess.run([*args, "--problems-only"], text=True, capture_output=True)
        self.assertEqual(rejected.returncode, 1)
        result = json.loads(rejected.stdout)
        self.assertEqual(result["status"], "revisions_verified")
        self.assertEqual(result["receipt_save"]["status"], "failed")
        self.assertEqual(receipt.read_bytes(), raw)
        self.assertEqual(list(receipt.parent.iterdir()), [receipt])

    def test_no_file_on_unverified_or_failed_publication(self):
        rehearse(self.folder)
        calendar = self.folder / "calendar.json"
        receipt = self.folder / "review" / "verified.json"
        run = subprocess.run([sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar",
                              "--calendar", str(calendar), "--save-receipt", str(receipt),
                              "--expect-evidence-sha256", "0" * 64, "--problems-only"],
                             text=True, capture_output=True)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(json.loads(run.stdout)["receipt_save"]["status"], "skipped_unverified")
        self.assertFalse(receipt.parent.exists())
        full = verify_delivery_calendar(calendar)
        with self.assertRaises(HandoffError):
            save_receipt(receipt, delivery_summary(full))
        with patch.object(Path, "hardlink_to", side_effect=PermissionError):
            self.assertEqual(save_receipt(receipt, full)["status"], "failed")
        self.assertFalse(list(receipt.parent.iterdir()))

    def test_receipt_file_pin_checks_report_details_even_if_manifest_digests_are_identical(self):
        rehearse(self.folder)
        path = self.folder / "receipt.json"
        calendar = self.folder / "calendar.json"
        digest = sha256(path.read_bytes()).hexdigest()
        linked = verify_delivery_calendar(calendar, previous_receipt=path, expected_receipt_sha256=digest)
        self.assertEqual(linked["previous_receipt_sha256"], digest)
        changed = json.loads(path.read_bytes())
        changed["checks"]["handoff"]["totals"]["eligible_orders"] = 1
        path.write_bytes(json.dumps(changed).encode())
        with self.assertRaisesRegex(HandoffError, "receipt file differs"):
            verify_delivery_calendar(calendar, previous_receipt=path, expected_receipt_sha256=digest)

    def test_offline_receipt_requires_a_file_pin_and_never_claims_to_verify_source_files(self):
        rehearse(self.folder)
        copy = self.folder.parent / "saved.json"
        copy.write_bytes((self.folder / "receipt.json").read_bytes())
        self.folder.rename(self.folder.with_name("offline"))
        command = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--check-receipt", str(copy)]
        pin = ["--expect-receipt-sha256", sha256(copy.read_bytes()).hexdigest()]
        valid = subprocess.run([*command, *pin, "--expect-evidence-sha256", EXAMPLE_DIGEST],
                               text=True, capture_output=True, check=True)
        report = json.loads(valid.stdout)
        self.assertEqual(report["status"], "saved_receipt_checked")
        self.assertFalse(report["payloads_rechecked"])
        self.assertEqual((report["inventory_days"], report["inventory_manifests"]), (3, 18))
        for options, code in (([], 2), ([*pin, "--verify-payloads"], 2), (["--expect-receipt-sha256", "bad"], 2),
                              ([*pin, "--expect-evidence-sha256", "0" * 64], 1)):
            with self.subTest(options=options):
                run = subprocess.run([*command, *options], text=True, capture_output=True)
                self.assertEqual(run.returncode, code)
        copy.write_bytes(copy.read_bytes() + b" ")
        self.assertEqual(subprocess.run([*command, *pin], capture_output=True).returncode, 1)

    def test_archived_summary_uses_only_the_pinned_bytes_including_delay_settings(self):
        rehearse(self.folder)
        calendar = self.folder / "calendar.json"
        report = verify_delivery_calendar(calendar, delay_minutes=(0, 10, 12))
        path = self.folder.parent / "saved.json"
        pin = save_receipt(path, report)["sha256"]
        self.folder.rename(self.folder.with_name("moved"))
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--summary",
                "--check-receipt", str(path), "--expect-receipt-sha256", pin]
        run = subprocess.run(args, capture_output=True, check=True)
        checked = json.loads(run.stdout)
        self.assertEqual(checked["status"], "saved_receipt_checked")
        self.assertEqual(checked["report_scope"], "receipt_summary")
        self.assertEqual(checked["notification_summary"], delivery_summary(report)["notification_summary"])
        self.assertEqual(checked["selection_summary"], delivery_summary(report)["selection_summary"])
        self.assertEqual(checked["selection_summary"]["status"], "summarized")
        self.assertEqual(set(checked["selection_summary"]["months"]), {"2024-02", "2024-03"})
        self.assertEqual(checked["delay_minutes"], [0, 10, 12])
        self.assertFalse(checked["payloads_rechecked"])
        self.assertNotIn("checks", checked)
        self.assertNotIn("revision_binding", checked)
        path.write_bytes(path.read_bytes() + b" ")
        failure = subprocess.run(args, capture_output=True)
        self.assertEqual(failure.returncode, 1)
        self.assertNotIn("notification_summary", json.loads(failure.stdout))

    def test_archived_delay_summary_checks_the_pinned_day_and_month_counts(self):
        rehearse(self.folder)
        source = verify_delivery_calendar(self.folder / "calendar.json", delay_minutes=(0, 10, 12))
        path = self.folder.parent / "delays.json"

        def inspect(report):
            path.write_bytes(json.dumps(report).encode())
            return check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

        for issue in ("minute", "capacity", "selected", "bounds", "month", "coverage", "threshold", "boolean",
                      "increasing"):
            with self.subTest(issue=issue):
                report = deepcopy(source)
                notifications = report["checks"]["notifications"]
                day = notifications["days"]["2024-02-28"]["notification_outcomes"]
                point = day["dispatch_delay_scenarios"][0]
                month = notifications["totals"]["monthly_before_handoff"]["2024-02"]
                if issue == "minute":
                    point["minutes_after_ready"] = 1
                elif issue == "capacity":
                    point["daily_slot_ceiling"] += 1
                elif issue == "selected":
                    point["selected_lost_since_ready"] += 1
                elif issue == "bounds":
                    del point["optimistic_selected_before_handoff"]
                elif issue == "month":
                    month["dispatch_delay_scenarios"][1]["known_late_before_handoff"] += 1
                elif issue == "coverage":
                    day["dispatch_delay_coverage"]["all_known_late_orders"]["orders_missing_clocks"] += 1
                elif issue == "threshold":
                    target = month["dispatch_delay_target_on_known"]["selected_before_handoff"]
                    target["first_tested_below_even_if_favorable"] = 10
                elif issue == "increasing":
                    for node in (day, month):
                        node["dispatch_delay_scenarios"][1]["known_late_before_handoff"] += 1
                else:
                    month["dispatch_delay_scenarios"][0]["minutes_after_ready"] = False
                with self.assertRaises(HandoffError):
                    inspect(report)

        notifications = source["checks"]["notifications"]
        for month in notifications["totals"]["monthly_before_handoff"].values():
            del month["dispatch_delay_target_on_known"]
        rows = [day["notification_outcomes"] for day in notifications["days"].values()]
        for row in [*rows, *notifications["totals"]["monthly_before_handoff"].values()]:
            for point in row["dispatch_delay_scenarios"]:
                del point["optimistic_daily_slot_ceiling"], point["optimistic_selected_before_handoff"]
        older = inspect(source)["notification_summary"]["months"]["2024-02"]
        self.assertNotIn("dispatch_delay_target_on_known", older)
        self.assertNotIn("optimistic_daily_slot_ceiling", older["dispatch_delay_scenarios"][0])

    def test_matching_day_and_month_cannot_invent_clocks_or_new_unselected_opportunities(self):
        example = rehearse(self.folder, delay_minutes=(0, 11, 12, 17))
        path = Path(example["receipt"])
        original = json.loads(path.read_bytes())
        for index, field, error in (
            (2, "optimistic_selected_before_handoff", "clock coverage"),
            (3, "optimistic_daily_slot_ceiling", "clock coverage"),
            (2, "known_late_before_handoff", "unselected orders"),
        ):
            with self.subTest(field=field):
                report = deepcopy(original)
                notifications = report["checks"]["notifications"]
                daily = notifications["days"]["2024-03-01"]["notification_outcomes"]
                month = notifications["totals"]["monthly_before_handoff"]["2024-03"]
                for row in (daily, month):
                    row["dispatch_delay_scenarios"][index][field] += 1
                path.write_bytes(json.dumps(report).encode())
                with self.assertRaisesRegex(HandoffError, error):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_archived_opportunities_cannot_include_unknown_orders_without_receipts(self):
        from scripts.check_daily_notifications import observed_receipt_recall_bounds

        path = Path(rehearse(self.folder)["receipt"])
        original = json.loads(path.read_bytes())
        for issue in ("early", "missing", "daily_bound", "late", "unknown", "clocks", "boolean"):
            with self.subTest(issue=issue):
                report = deepcopy(original)
                notifications = report["checks"]["notifications"]
                daily = notifications["days"]["2024-03-01"]["notification_outcomes"]
                month = notifications["totals"]["monthly_before_handoff"]["2024-03"]
                if issue in ("early", "missing"):
                    for row in (daily, month):
                        row["observed_receipt_recall_bounds"] = observed_receipt_recall_bounds(
                            4, 0, 0, 1, int(issue == "early"), int(issue == "missing"),
                        )
                elif issue == "daily_bound":
                    daily["observed_receipt_recall_bounds"]["maximum"] = 1.0
                elif issue == "late":
                    daily["successful_receipts"]["true_positives"] += 1
                elif issue == "unknown":
                    daily["successful_receipts"]["selected_outcomes_unknown"] += 1
                elif issue == "clocks":
                    daily["carrier_handoff"]["all_successful_receipts"]["before_handoff"] += 1
                else:
                    daily["carrier_handoff"]["known_late_receipts"]["before_handoff"] = False
                path.write_bytes(json.dumps(report).encode())
                with self.assertRaises(HandoffError):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_daily_rates_and_bounds_follow_counts_for_all_runs_and_receipts(self):
        path = Path(rehearse(self.folder)["receipt"])
        original = json.loads(path.read_bytes())
        day = "2024-03-01"
        for source in ("planned", "successful_receipts", "other_run"):
            for metric in ("precision_on_known", "recall_on_known", "outcome_bounds", "boolean_count"):
                with self.subTest(source=source, metric=metric):
                    report = deepcopy(original)
                    checks = report["checks"]
                    row = checks["notifications"]["days"][day]
                    if source == "other_run":
                        checks["notifications"].update(totals_status="different_dispatch_policies", totals=None)
                        runs = checks["outcomes"]["days"][day]["runs"]
                        target = next(run for run in runs if run["seed"] != row["run"]["seed"])
                    else:
                        target = row["notification_outcomes"][source]
                    if metric == "outcome_bounds":
                        target[metric]["recall"]["maximum"] = -1
                    elif metric == "boolean_count":
                        field = next(key for key in ("true_positives", "false_positives", "selected_outcomes_unknown")
                                     if target[key] in (0, 1))
                        target[field] = bool(target[field])
                    else:
                        target[metric] = 0.123456
                    path.write_bytes(json.dumps(report).encode())
                    with self.assertRaises(HandoffError):
                        check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_undeclared_handoffs_cannot_have_known_unsent_clocks_or_recorded_recall(self):
        path = Path(rehearse(self.folder)["receipt"])
        original = json.loads(path.read_bytes())
        for issue in ("undeclared", "known_late", "confirmed", "optimistic"):
            with self.subTest(issue=issue):
                report = deepcopy(original)
                row = report["checks"]["notifications"]["days"]["2024-03-01"]["notification_outcomes"]
                recall = row["carrier_handoff"]["known_late_before_handoff_recall"]
                if issue == "undeclared":
                    self.assertGreater(row["selected_late_delivery"]["no_success_observed_through_handoff"], 0)
                    row["carrier_handoff"] = {"status": "not_declared"}
                elif issue == "known_late":
                    recall["known_late_orders"] += 1
                elif issue == "confirmed":
                    recall["confirmed_recall"] = False
                else:
                    recall["recall_if_unknown_handoffs_were_early"] = 0.123456
                path.write_bytes(json.dumps(report).encode())
                with self.assertRaises(HandoffError):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_saved_dispatch_is_a_subset_of_selected_late_orders_even_without_wait_scenarios(self):
        path = Path(rehearse(self.folder)["receipt"])
        original = json.loads(path.read_bytes())
        for issue in ("phantom", "delivery", "missing", "readiness", "stages", "ceiling", "gap", "boolean"):
            with self.subTest(issue=issue):
                receipt = deepcopy(original)
                day = receipt["checks"]["notifications"]["days"]["2024-03-01"]
                row = day["notification_outcomes"]
                readiness = row["readiness_vs_handoff"]
                dispatch = readiness["dispatch_for_selected_ready_before_handoff"]
                if issue == "phantom":
                    dispatch["sent_before_handoff"] = 1
                    dispatch["no_success_observed_through_handoff"] = 0
                elif issue == "delivery":
                    row["selected_late_delivery"]["unexpected"] = 0
                elif issue == "missing":
                    row["selected_late_delivery"]["no_success_observed_through_handoff"] = 0
                    row["selected_late_delivery"]["no_success_missing_handoff"] = 1
                elif issue == "readiness":
                    readiness["all_known_late_orders"]["ready_before_handoff"] += 1
                elif issue == "stages":
                    row["handoff_by_stage"]["all_known_late_orders"]["after_ready"] -= 1
                elif issue == "ceiling":
                    row["before_handoff_capacity_ceiling"]["possible_hits_with_confirmed_clocks"] = True
                elif issue == "gap":
                    row["before_handoff_gap"]["selected_observed_misses"] = 0
                else:
                    dispatch["no_success_observed_through_handoff"] = True
                path.write_bytes(json.dumps(receipt).encode())
                with self.assertRaises(HandoffError):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_archived_visibility_rejects_bad_counts_clocks_and_impossible_transitions(self):
        path = Path(rehearse(self.folder, vary_visibility=True, vary_stages=True)["receipt"])
        saved = json.loads(path.read_bytes())
        date = "2024-03-02"  # Day-end handoff is not queryable until the freeze.
        day = saved["checks"]["outcomes"]["days"][date]
        original = day["carrier_visibility"]
        for field, value in [
            ("eligible_orders", 21), ("recorded_handoffs", -1), ("missing_query_times", True),
            ("source_review", "done"), ("selection_changed", 0), ("known_query_times", 14),
            ("at_roster_freeze", {"status": "missing_ready_clock"}),
            ("at_score_readiness", {"status": "outside_evaluation_window"}),
            ("at_roster_freeze", dict(original["at_roster_freeze"], visible_before=True)),
            ("at_score_readiness", dict(original["at_score_readiness"], unknown_query_time=2, visible_before=1)),
            ("at_score_readiness", dict(original["at_score_readiness"], visible_before=0, queryable_at_or_after=2)),
            ("at_score_readiness", dict(original["at_score_readiness"], handoff_at_or_after=17, visible_before=1)),
            ("handoff_to_queryable_seconds", dict(minimum=0, median=0, maximum=0)),
            ("handoff_to_queryable_seconds", dict(minimum=0, median=60, maximum=3 * 86400)),
        ]:
            with self.subTest(field=field, value=value):
                day["carrier_visibility"] = dict(original, **{field: value})
                path.write_bytes(json.dumps(saved).encode())
                with self.assertRaises(HandoffError):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)
        day["carrier_visibility"] = original
        missing = saved["checks"]["outcomes"]["days"]["2024-03-08"]["carrier_visibility"]
        missing["at_score_readiness"] = missing["at_roster_freeze"]
        path.write_bytes(json.dumps(saved).encode())
        with self.assertRaises(HandoffError):
            check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_saved_visibility_uses_elapsed_time_between_freeze_and_ready(self):
        path = Path(rehearse(self.folder, vary_visibility=True, vary_stages=True)["receipt"])
        saved = json.loads(path.read_bytes())
        visibility = saved["checks"]["outcomes"]["days"]["2024-03-03"]["carrier_visibility"]
        self.assertEqual(visibility["at_roster_freeze"]["queryable_at_or_after"], 1)
        self.assertEqual(visibility["at_score_readiness"], visibility["at_roster_freeze"])
        # A scan strictly before freeze that is still unavailable at readiness must wait > 180 seconds.
        visibility["handoff_to_queryable_seconds"]["maximum"] = 180
        path.write_bytes(json.dumps(saved).encode())
        with self.assertRaisesRegex(HandoffError, "carrier visibility"):
            check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_saved_observation_uses_the_verified_day_freeze_scores_and_outcome_cutoff(self):
        path = Path(rehearse(self.folder)["receipt"])
        original = json.loads(path.read_bytes())
        date = "2024-02-28"
        for issue in ("date", "day_end", "partition", "evidence", "roster_wait", "freeze", "score_receive",
                      "score_clock", "score_wait", "ready", "before_ready", "after_cutoff", "cutoff",
                      "observation", "ready_wait", "boolean", "totals", "offset"):
            with self.subTest(issue=issue):
                receipt = deepcopy(original)
                checks = receipt["checks"]
                reports = checks["handoff"]["days"][date]["checks"]
                roster = reports["approval_roster"]["roster_timing"]
                scores = reports["frozen_score_delivery"]["score_timing"]
                day = checks["notifications"]["days"][date]
                linked = day["notification_outcomes"]
                if issue == "date":
                    day["day"]["date"] = "2024-02-29"
                elif issue == "day_end":
                    checks["outcomes"]["days"][date]["day"]["end_utc"] = day["day"]["start_utc"]
                elif issue == "partition":
                    roster["last_partition_queryable_at_utc"] = day["observed_through_utc"]
                elif issue == "evidence":
                    roster["approval_evidence_queryable_at_utc"] = roster["upstream_closed_at_utc"]
                elif issue == "roster_wait":
                    roster["approval_evidence_to_roster_freeze_seconds"] -= 1
                elif issue == "freeze":
                    roster["roster_frozen_at_utc"] = day["day"]["end_utc"]
                elif issue == "score_receive":
                    scores["scores_received_at_utc"] = day["observed_through_utc"]
                elif issue == "score_clock":
                    scores["scores_queryable_at_utc"] = roster["roster_frozen_at_utc"]
                elif issue == "score_wait":
                    scores["roster_freeze_to_ready_seconds"] += 1
                elif issue == "ready":
                    day["roster_and_scores_ready_at_utc"] = scores["roster_and_scores_ready_at_utc"] = day["observed_through_utc"]
                elif issue == "before_ready":
                    day["observed_through_utc"] = roster["roster_frozen_at_utc"]
                elif issue == "after_cutoff":
                    day["observed_through_utc"] = "2024-03-03T00:00:00+00:00"
                elif issue == "cutoff":
                    linked["evaluation_cutoff_utc"] = day["observed_through_utc"]
                elif issue == "observation":
                    day["observation"]["roster_frozen_to_observation_end_seconds"] += 1
                elif issue == "ready_wait":
                    day["observation"]["ready_to_observation_end_seconds"] = None
                elif issue == "boolean":
                    day["observation"]["ready_to_observation_end_seconds"] = True
                elif issue == "totals":
                    checks["notifications"]["totals"]["observation"]["days_with_ready_clock"] -= 1
                else:
                    day["observed_through_utc"] = day["observed_through_utc"][:-6] + "-00:00"
                path.write_bytes(json.dumps(receipt).encode())
                with self.assertRaises(HandoffError):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_observation_window_allows_zero_duration_and_missing_score_time_is_not_zero(self):
        path = Path(rehearse(self.folder)["receipt"])
        checks = json.loads(path.read_bytes())["checks"]
        date = "2024-03-01"
        reports = {name: checks[name]["days"][date] for name in ("handoff", "notifications", "outcomes")}
        handoff = reports["handoff"]["checks"]
        frozen = handoff["approval_roster"]["roster_timing"]["roster_frozen_at_utc"]
        dispatch = reports["notifications"]
        ready = dispatch["roster_and_scores_ready_at_utc"]
        observation = dispatch["observation"]
        for has_clock in (True, False):
            with self.subTest(has_clock=has_clock):
                if not has_clock:
                    handoff["frozen_score_delivery"]["score_timing"] = {"status": "not_declared"}
                    dispatch["roster_and_scores_ready_at_utc"] = None
                    dispatch["ready_to_sent_seconds"] = None
                start = ready if has_clock else frozen
                dispatch["observed_through_utc"] = start
                reports["outcomes"]["evaluation_cutoff_utc"] = start
                dispatch["notification_outcomes"]["evaluation_cutoff_utc"] = start
                observation["roster_frozen_to_observation_end_seconds"] = 180.0 if has_clock else 0.0
                observation["ready_to_observation_end_seconds"] = 0.0 if has_clock else None
                check_saved_window(date, reports)
                observation["ready_to_observation_end_seconds"] = None if has_clock else 0.0
                with self.assertRaises(HandoffError):
                    check_saved_window(date, reports)

    def test_saved_dispatch_waits_must_fit_the_observation_and_period(self):
        path = Path(rehearse(self.folder)["receipt"])
        original = json.loads(path.read_bytes())
        for issue in ("negative", "overrun", "approval", "different", "median", "empty", "boolean",
                      "days", "count", "range", "pooled_median"):
            with self.subTest(issue=issue):
                receipt = deepcopy(original)
                notifications = receipt["checks"]["notifications"]
                daily = notifications["days"]["2024-02-28"]
                totals = notifications["totals"]
                waits = daily["ready_to_sent_seconds"]
                if issue == "negative":
                    waits.update(dict.fromkeys(waits, -1.0))
                elif issue == "overrun":
                    waits.update(dict.fromkeys(waits, daily["observation"]["ready_to_observation_end_seconds"] + 1))
                elif issue == "approval":
                    daily["approval_to_sent_seconds"].update(dict.fromkeys(waits, 0.0))
                elif issue == "different":
                    daily["approval_to_sent_seconds"].update(dict.fromkeys(waits, 800.0))
                elif issue == "median":
                    waits["median"] -= 0.1
                elif issue == "empty":
                    notifications["days"]["2024-03-01"]["ready_to_sent_seconds"] = waits
                elif issue == "boolean":
                    waits.update(dict.fromkeys(waits, False))
                elif issue == "days":
                    totals["ready_to_sent_days"] -= 1
                elif issue == "count":
                    totals["ready_to_sent_receipts"] += 1
                elif issue == "range":
                    totals["approval_to_sent_seconds"]["maximum"] += 1
                else:
                    totals["ready_to_sent_seconds"]["median"] += 1
                path.write_bytes(json.dumps(receipt).encode())
                with self.assertRaises(HandoffError):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_pooled_wait_median_is_not_the_median_of_daily_medians(self):
        first = dict(minimum=1, median=6, maximum=10)
        second = dict(minimum=2, median=3, maximum=4)
        period = dict(minimum=1, median=4, maximum=10)
        check_duration("test", first, 3, 1, 10)
        check_duration("test", second, 2, 1, 10)
        with self.assertRaises(HandoffError):
            check_duration("test", first, 2, 1, 10)
        check_pooled_duration("test", period, [(3, first), (2, second)])
        with self.assertRaises(HandoffError):
            check_pooled_duration("test", {**period, "median": 4.5}, [(3, first), (2, second)])
        # With four observations the two central values cannot be recovered from their mean.
        check_pooled_duration("test", {**period, "median": 3.5}, [(4, first), (2, second)])
        with self.assertRaises(HandoffError):
            check_pooled_duration("test", {**period, "maximum": 9}, [(4, first), (2, second)])

    def test_saved_stage_losses_are_recomputed_per_day_and_checked_before_aggregation(self):
        path = Path(rehearse(self.folder)["receipt"])
        source = json.loads(path.read_bytes())
        date = "2024-02-29"
        original = source["checks"]["notifications"]["days"][date]["notification_outcomes"]
        fields = original["handoff_by_stage"]["daily_slot_ceiling_changes"]
        self.assertEqual(fields["at_ready"], 1)
        for change in (*fields, "shift", "boolean", "extra", "total"):
            with self.subTest(change=change):
                notifications = deepcopy(source["checks"]["notifications"])
                stages = notifications["days"][date]["notification_outcomes"]["handoff_by_stage"]
                slots = stages["daily_slot_ceiling_changes"]
                if change == "shift":
                    slots["at_ready"] -= 1
                    slots["waiting_for_freeze"] += 1
                elif change == "boolean":
                    slots["at_ready"] = True
                elif change == "extra":
                    stages["extra"] = {}
                elif change == "total":
                    total = notifications["totals"]["notification_outcomes"]["handoff_by_stage"]
                    total["selected_known_late_orders"]["after_ready"] += 1
                else:
                    slots[change] += 1
                modified = {**source, "checks": {**source["checks"], "notifications": notifications}}
                path.write_bytes(json.dumps(modified).encode())
                with self.assertRaisesRegex(HandoffError, "Saved handoff stage"):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

    def test_saved_shortfalls_reconcile_against_the_daily_reports_without_inventing_old_counts(self):
        rehearse(self.folder)
        path = self.folder / "receipt.json"
        source = json.loads(path.read_bytes())

        def inspect(report):
            path.write_bytes(json.dumps(report).encode())
            return check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

        for issue in ("shortfall", "lost_month", "selection", "delivery", "slots", "threshold", "date"):
            with self.subTest(issue=issue):
                report = deepcopy(source)
                notifications = report["checks"]["notifications"]
                month = notifications["totals"]["monthly_before_handoff"]["2024-02"]
                day = notifications["days"]["2024-02-28"]
                if issue == "shortfall":
                    # Keep the total gap unchanged while moving a loss into another stage.
                    month["target_shortfall_breakdown"]["selection"] -= 1
                    month["target_shortfall_breakdown"]["daily_slots"] += 1
                elif issue == "lost_month":
                    del month["target_shortfall_breakdown"]
                elif issue == "selection":
                    day["notification_outcomes"]["planned"]["true_positives"] += 1
                elif issue == "delivery":
                    day["notification_outcomes"]["selected_late_delivery"]["sent_before_handoff"] += 1
                elif issue == "slots":
                    day["notification_outcomes"]["before_handoff_capacity_ceiling"]["daily_slots"] += 1
                elif issue == "threshold":
                    month["hits_needed_for_30_percent_on_known"] += 1
                else:
                    month["checked_days"] += 1
                with self.assertRaises(HandoffError):
                    inspect(report)
        for month in source["checks"]["notifications"]["totals"]["monthly_before_handoff"].values():
            del month["target_shortfall_breakdown"]
        for month in inspect(source)["notification_summary"]["months"].values():
            self.assertNotIn("target_shortfall_breakdown", month)

    def test_archived_summary_distinguishes_older_receipts_from_incomplete_new_months(self):
        rehearse(self.folder)
        path = self.folder / "receipt.json"
        source = json.loads(path.read_bytes())

        def inspect(report):
            path.write_bytes(json.dumps(report).encode())
            return check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

        older = deepcopy(source)
        for month in older["checks"]["outcomes"]["totals"]["monthly_recall"].values():
            for run in month["runs"]:
                del run["selected_late_at_readiness"], run["before_handoff_target_on_known"]
        brief = inspect(older)
        self.assertEqual(brief["selection_summary"], {"status": "not_recorded", "months": None})
        self.assertEqual(brief["notification_summary"], delivery_summary(source)["notification_summary"])
        limited = deepcopy(source)
        limited["checks"]["outcomes"].update(totals_status="different_label_rules", totals=None)
        self.assertEqual(inspect(limited)["selection_summary"], {"status": "aggregation_limited", "months": None})
        for issue, error in (("month", "months differ"), ("day", "day counts differ"),
                             ("run", "all frozen runs"), ("timing", "lacks a supported delivery summary")):
            with self.subTest(issue=issue):
                report = deepcopy(source)
                months = report["checks"]["outcomes"]["totals"]["monthly_recall"]
                if issue == "month":
                    del months["2024-03"]
                elif issue == "day":
                    months["2024-03"]["checked_days"] += 1
                elif issue == "run":
                    months["2024-03"]["runs"].pop()
                else:
                    del months["2024-03"]["runs"][0]["selected_late_at_readiness"]
                with self.assertRaisesRegex(HandoffError, error):
                    inspect(report)

    def test_archived_selection_checks_non_dispatched_runs_by_key_even_without_notification_totals(self):
        rehearse(self.folder)
        path = self.folder / "receipt.json"
        source = json.loads(path.read_bytes())
        source["checks"]["notifications"].update(totals_status="different_dispatch_policies", totals=None)

        def inspect(report):
            path.write_bytes(json.dumps(report).encode())
            return check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

        outcomes = source["checks"]["outcomes"]
        date = next(iter(outcomes["days"]))
        baseline = inspect(source)
        outcomes["days"][date]["runs"].reverse()
        self.assertEqual(inspect(source)["selection_summary"], baseline["selection_summary"])
        for issue in ("capacity", "late", "needed", "clock", "gap", "model", "daily", "boolean", "duplicate"):
            with self.subTest(issue=issue):
                report = deepcopy(source)
                evidence = report["checks"]["outcomes"]
                month = evidence["totals"]["monthly_recall"][date[:7]]
                run = month["runs"][-1]
                daily = evidence["days"][date]["runs"][0]
                if issue == "capacity":
                    month["daily_slot_ceiling_on_known"] += 1
                elif issue == "late":
                    month["known_late"] += 1
                elif issue == "needed":
                    month["hits_needed_for_30_percent_on_known"] = 999
                elif issue == "clock":
                    run["selected_late_at_readiness"]["before_handoff"] += 1
                elif issue == "gap":
                    run["before_handoff_target_on_known"]["minimum_shortfall"] = 999
                elif issue == "model":
                    run.update(status="models_changed", distinct_models=2)
                elif issue == "daily":
                    daily["false_positives"] += 1
                elif issue == "boolean":
                    daily["selected_late_at_readiness"]["missing_handoff"] = False
                else:
                    evidence["days"][date]["runs"][1] = daily
                with self.assertRaisesRegex(HandoffError, "selection"):
                    inspect(report)

    def test_older_receipt_can_show_only_recorded_totals_when_daily_notification_counts_match(self):
        rehearse(self.folder)
        path = self.folder / "receipt.json"
        report = json.loads(path.read_bytes())
        notifications = report["checks"]["notifications"]
        totals = notifications["totals"]
        del totals["monthly_before_handoff"]

        def inspect():
            path.write_bytes(json.dumps(report).encode())
            return check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

        with self.assertRaisesRegex(HandoffError, "lacks a supported delivery summary"):
            inspect()
        del report["calendar_coverage"]
        del report["checks"]["outcomes"]["totals"]["monthly_recall"]
        brief = inspect()
        self.assertIsNone(brief["notification_summary"])
        self.assertEqual(brief["selection_summary"]["status"], "not_recorded")
        self.assertEqual(brief["archived_notification_totals"], {
            "monthly_status": "not_recorded", "daily_capacity": 6, "successful_receipts": 2,
            "selected_without_success_receipt": 4,
        })
        self.assertFalse(brief["payloads_rechecked"])
        totals["successful_receipts"] += 1
        totals["selected_without_success_receipt"] -= 1
        with self.assertRaisesRegex(HandoffError, "differ from the daily counts"):
            inspect()
        notifications["days"]["2024-02-28"]["daily_capacity"] = -1
        with self.assertRaisesRegex(HandoffError, "Inconsistent saved notification capacity"):
            inspect()
        del notifications["days"]["2024-02-28"]
        with self.assertRaisesRegex(HandoffError, "dates differ"):
            inspect()

    def test_receipt_totals_view_is_explicit_and_does_not_bypass_monthly_checks(self):
        rehearse(self.folder)
        path = self.folder / "receipt.json"
        report = json.loads(path.read_bytes())
        del report["checks"]["notifications"]["totals"]["monthly_before_handoff"]
        path.write_bytes(json.dumps(report).encode())
        pin = sha256(path.read_bytes()).hexdigest()
        with self.assertRaises(HandoffError):
            check_receipt(path, pin, summary=True)
        command = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar",
                   "--notification-totals-only"]
        args = [*command, "--check-receipt", str(path), "--expect-receipt-sha256", pin]
        brief = json.loads(subprocess.run(args, capture_output=True, check=True).stdout)
        self.assertEqual(brief["report_scope"], "receipt_notification_totals")
        self.assertFalse(brief["monthly_results_checked"])
        self.assertFalse(brief["payloads_rechecked"])
        self.assertNotIn("notification_summary", brief)
        self.assertEqual(brief["notification_totals"], {
            "daily_capacity": 6, "successful_receipts": 2, "selected_without_success_receipt": 4,
        })
        for invalid in ([*args, "--summary"], [*command, "--calendar", str(self.folder / "calendar.json")],
                        [*command, "--check-receipt", str(path)]):
            self.assertEqual(subprocess.run(invalid, capture_output=True).returncode, 2)
        path.write_bytes(path.read_bytes() + b" ")
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)

    def test_receipt_totals_require_comparable_days_and_a_matching_ten_percent_budget(self):
        rehearse(self.folder)
        path = self.folder / "receipt.json"
        original = json.loads(path.read_bytes())
        for issue in ("totals", "scope", "revision", "eligible", "budget", "missing"):
            with self.subTest(issue=issue):
                report = deepcopy(original)
                notifications = report["checks"]["notifications"]
                date = "2024-02-28"
                day = notifications["days"][date]
                if issue == "totals":
                    notifications["totals"]["successful_receipts"] += 1
                elif issue == "scope":
                    notifications["totals_status"] = "different_dispatch_policies"
                elif issue == "revision":
                    report["revision_binding"][date]["status"] = "mismatch"
                elif issue == "eligible":
                    day["eligible_orders"] += 1
                elif issue == "budget":
                    for row in (day, notifications["totals"]):
                        row["daily_capacity"] += 1
                        row["selected_without_success_receipt"] += 1
                else:
                    del notifications["days"][date]
                path.write_bytes(json.dumps(report).encode())
                with self.assertRaises(HandoffError):
                    check_receipt(path, sha256(path.read_bytes()).hexdigest(), notification_totals_only=True)

    def test_archived_summary_does_not_fill_missing_rows_or_hide_scope_conflicts(self):
        rehearse(self.folder)
        path = self.folder / "receipt.json"
        report = json.loads(path.read_bytes())
        notifications = report["checks"]["notifications"]
        notifications.update(totals_status="different_dispatch_policies", totals=None)

        def inspect():
            path.write_bytes(json.dumps(report).encode())
            return check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)

        brief = inspect()
        self.assertIsNone(brief["notification_summary"])
        self.assertEqual(brief["selection_summary"]["status"], "summarized")
        self.assertEqual(brief["aggregation_limits"]["notifications"]["totals_status"], "different_dispatch_policies")
        notifications["days"].popitem()
        with self.assertRaisesRegex(HandoffError, "dates differ"):
            inspect()
        del notifications["days"]
        with self.assertRaisesRegex(HandoffError, "lacks a supported delivery summary"):
            inspect()
        self.assertEqual(check_receipt(path, sha256(path.read_bytes()).hexdigest())["report_scope"], "receipt_only")

    def test_chinese_review_reads_only_the_pinned_receipt_and_never_prints_partial_results(self):
        example = rehearse(self.folder)
        path = self.folder.parent / "standalone.json"
        path.write_bytes(Path(example["receipt"]).read_bytes())
        args = [sys.executable, "-B", "-X", "utf8", "-m", "scripts.review_daily_receipt",
                "--check-receipt", str(path), "--expect-receipt-sha256", example["receipt_save"]["sha256"],
                "--expect-evidence-sha256", EXAMPLE_DIGEST]
        run = subprocess.run(args, capture_output=True, check=True, encoding="utf-8")
        self.assertIn("| 2024-02 | 2/29 | 3 | 8 | 2 | 2 | 1 | 3 | 2 | 2 |", run.stdout)
        self.assertIn("未入選 1 張、已確認錯過 1 張", run.stdout)
        for private in ("synthetic-", str(path.parent), EXAMPLE_DIGEST):
            self.assertNotIn(private, run.stdout)
        path.write_bytes(path.read_bytes() + b" ")
        failed = subprocess.run(args, capture_output=True)
        self.assertEqual((failed.returncode, failed.stdout), (1, b""))

    def test_chinese_review_export_stages_utf8_and_refuses_replacement_or_invalid_input(self):
        example = rehearse(self.folder, vary_selections=True, delay_minutes=[0, 12])
        output = self.folder / "review" / "monthly.md"
        args = [sys.executable, "-B", "-X", "utf8", "-m", "scripts.review_daily_receipt",
                "--check-receipt", example["receipt"], "--show-waits", "--show-selections",
                "--compare-lists", example["calendar"], "--expect-receipt-sha256"]
        export = ["--save-review", str(output)]
        rejected = subprocess.run([*args, "0" * 64, *export], capture_output=True)
        self.assertEqual((rejected.returncode, rejected.stdout), (1, b""))
        self.assertFalse(output.parent.exists())
        args.append(example["receipt_save"]["sha256"])
        expected = subprocess.check_output(args, encoding="utf-8").encode("utf-8")
        saved = json.loads(subprocess.check_output(args + export))
        self.assertEqual(output.read_bytes(), expected)
        self.assertNotIn(b"\r", expected)
        self.assertEqual(saved, {"status": "saved", "bytes": len(expected), "sha256": sha256(expected).hexdigest()})
        output.write_bytes(b"earlier review")
        rejected = subprocess.run(args + export, capture_output=True)
        self.assertEqual((rejected.returncode, rejected.stdout), (1, b""))
        self.assertEqual(output.read_bytes(), b"earlier review")
        with patch.object(Path, "hardlink_to", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                save_review(output.with_name("blocked.md"), "未完成")
        with patch.object(Path, "read_bytes", return_value=b"changed"):
            with self.assertRaises(HandoffError):
                save_review(output.with_name("changed.md"), "未完成")
        self.assertEqual(list(output.parent.iterdir()), [output])

    def test_saved_review_matches_both_regeneration_and_the_optional_markdown_pin(self):
        example = rehearse(self.folder, delay_minutes=[0, 12])
        output = self.folder / "month.md"
        args = [sys.executable, "-B", "-X", "utf8", "-m", "scripts.review_daily_receipt",
                "--check-receipt", example["receipt"], "--expect-receipt-sha256", example["receipt_save"]["sha256"]]
        saved = json.loads(subprocess.check_output(args + ["--show-waits", "--save-review", str(output)]))
        check = ["--check-review", str(output)]
        pin = ["--expect-review-sha256", saved["sha256"]]
        command = [*args, "--show-waits", *check]
        result = json.loads(subprocess.check_output(command + pin))
        self.assertEqual(result, {**saved, "status": "review_verified", "file_pin_checked": True,
                                  "payloads_rechecked": False})
        self.assertFalse(json.loads(subprocess.check_output(command))["file_pin_checked"])
        for bad, code in ((args + check + pin, 1), (command + [pin[0], "0" * 64], 1),
                          (args + pin, 2), (command + ["--save-review", str(output)], 2)):
            rejected = subprocess.run(bad, capture_output=True)
            self.assertEqual((rejected.returncode, rejected.stdout), (code, b""))
        data = output.read_bytes()
        for bad in (data[:-1], data + b" ", data.replace(b"\n", b"\r\n")):
            output.write_bytes(bad)
            result = subprocess.run(command + pin, capture_output=True)
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertEqual(output.read_bytes(), bad)

    def test_live_chinese_comparison_requires_the_same_evidence_and_prints_no_partial_review(self):
        example = rehearse(self.folder, delay_minutes=[0, 12])
        varied = rehearse(self.folder.with_name("varied"), vary_selections=True)
        args = [sys.executable, "-B", "-X", "utf8", "-m", "scripts.review_daily_receipt",
                "--check-receipt", example["receipt"], "--expect-receipt-sha256", example["receipt_save"]["sha256"],
                "--show-waits", "--show-selections", "--compare-lists"]
        text = subprocess.check_output([*args, example["calendar"]], encoding="utf-8")
        self.assertIn("| 2024-02 | 時間已確認 | 3 | 2 | 2 | 2 | 3 | 全部合格單 |", text)
        self.assertIn("已重查原始交接檔案", text)
        self.assertIn("等待分鐘", text)
        self.assertIn("版本（種子）", text)
        self.assertNotIn("synthetic-", text)
        self.assertNotIn("未重查原始資料", text)
        wrong = subprocess.run([*args, varied["calendar"]], capture_output=True)
        self.assertEqual((wrong.returncode, wrong.stdout), (1, b""))
        with (self.folder / "2024-02-28" / "outcomes.jsonl").open("ab") as source:
            source.write(b" ")
        changed = subprocess.run([*args, example["calendar"]], capture_output=True)
        self.assertEqual((changed.returncode, changed.stdout), (1, b""))
        offline = subprocess.check_output(args[:-1], encoding="utf-8")
        self.assertIn("未重查原始資料", offline)
        self.assertNotIn("換名單能多涵蓋", offline)

    def test_live_comparison_catches_balanced_visibility_edits_even_with_a_recomputed_file_pin(self):
        demo = rehearse(self.folder, vary_visibility=True, delay_minutes=(0, 8))
        receipt = Path(demo["receipt"])
        saved = json.loads(receipt.read_bytes())
        day = saved["checks"]["outcomes"]["days"]["2024-02-28"]["carrier_visibility"]
        day["known_query_times"] -= 1
        day["missing_query_times"] += 1
        receipt.write_bytes(json.dumps(saved).encode())
        output = self.folder / "untrusted.md"
        args = [sys.executable, "-B", "-m", "scripts.review_daily_receipt", "--check-receipt", str(receipt),
                "--expect-receipt-sha256", sha256(receipt.read_bytes()).hexdigest(),
                "--expect-evidence-sha256", demo["evidence_sha256"]]
        offline = subprocess.run([*args, "--show-visibility"], capture_output=True, check=True)
        self.assertIn(b"| 20 | 1 | 19 | 14 | 5 |", offline.stdout)
        for options in ([], ["--show-visibility", "--show-waits"]):
            run = subprocess.run([*args, *options, "--compare-lists", demo["calendar"], "--save-review", str(output)],
                                 capture_output=True)
            self.assertEqual((run.returncode, run.stdout, output.exists()), (1, b"", False))

    def test_live_comparison_recomputes_waits_stages_selections_and_daily_receipts(self):
        demo = rehearse(self.folder, vary_visibility=True, vary_dispatch=True, vary_stages=True, delay_minutes=(0, 8))
        checked = check_receipt(Path(demo["receipt"]), demo["receipt_save"]["sha256"], summary=True,
                                include_visibility=True, include_stage_days=True, include_dispatch_days=True)
        live = verify_delivery_calendar(Path(demo["calendar"]), expected_evidence_sha256=demo["evidence_sha256"],
                                        include_overlap=True, delay_minutes=checked["delay_minutes"])
        check_live_summary(checked, live)
        for edit in ("known", "visibility", "totals", "wait", "selection", "stages", "capacity", "dispatch"):
            with self.subTest(edit=edit):
                copy = deepcopy(checked)
                if edit == "known":
                    copy["notification_summary"]["months"]["2024-03"]["known_late"] += 1
                elif edit == "visibility":
                    copy["daily_carrier_visibility"]["2024-03-05"] = None
                elif edit == "totals":
                    copy["notification_summary"]["unique_notified_orders"] += 1
                elif edit == "wait":
                    copy["notification_summary"]["months"]["2024-03"]["dispatch_delay_scenarios"] = []
                elif edit == "selection":
                    copy["selection_summary"]["months"].pop("2024-03")
                elif edit == "stages":
                    copy["monthly_handoff_stages"]["2024-03"]["daily_slot_ceiling_changes"]["at_ready"] += 1
                elif edit == "capacity":
                    copy["daily_stage_capacity"]["2024-03-05"]["daily_slots"] += 1
                else:
                    copy["daily_dispatch"]["2024-03-05"]["successful_receipts"] = False
                with self.assertRaises(HandoffError):
                    check_live_summary(copy, live)

    def test_live_comparison_marks_unavailable_months_and_no_fixed_run(self):
        example = rehearse(self.folder)
        verified = check_receipt(Path(example["receipt"]), example["receipt_save"]["sha256"], summary=True)
        overlap = overlap_report(verify_delivery_calendar(Path(example["calendar"]),
                                                         expected_evidence_sha256=EXAMPLE_DIGEST, include_overlap=True))
        feb = overlap["months"]["2024-02"]
        for scenario in ("confirmed", "if_missing_clocks_favorable"):
            feb[scenario]["opportunities"]["fixed_run"] = None
        overlap["months"]["2024-03"]["known_late"] = 0
        content = review(verified, overlap=overlap)
        self.assertIn("| 2024-02 | 缺時間均有利 | 3 | — | 2 | 2 | 3 | 全部合格單 |", content)
        self.assertIn("2024-03 沒有已知晚到單", content)
        overlap["months"] = None
        self.assertIn("請用 --selection-overlap 查每日結果", review(verified, overlap=overlap))
        overlap["evidence_sha256"] = "0" * 64
        with self.assertRaises(HandoffError):
            review(verified, overlap=overlap)

    def test_selection_review_can_combine_frozen_runs_with_waits_without_counting_as_receipts(self):
        example = rehearse(self.folder, delay_minutes=[0, 12])
        path = Path(example["receipt"])
        digest = example["receipt_save"]["sha256"]
        verified = check_receipt(path, digest, summary=True)
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "scripts.review_daily_receipt",
             "--check-receipt", str(path), "--expect-receipt-sha256", digest, "--show-selections", "--show-waits"],
            capture_output=True, encoding="utf-8", check=True,
        ).stdout
        self.assertTrue(result.startswith(review(verified)))
        self.assertNotIn("版本（種子）", review(verified))
        self.assertIn("| 全部 20 組 | 2 | 0 | 0 | 0 | 1 |", result)
        self.assertIn("| 2024-02 | 12 | 3／3 | 0／0 | 2 |", result)
        self.assertNotIn(digest, result)
        self.assertNotIn("synthetic-", result)

    def test_selection_review_distinguishes_unknown_clocks_changed_models_and_missing_evidence(self):
        example = rehearse(self.folder)
        verified = check_receipt(Path(example["receipt"]), example["receipt_save"]["sha256"], summary=True)
        verified["notification_summary"] = None
        selection = verified["selection_summary"]
        row = selection["months"]["2024-02"]
        group = row["before_handoff_target_on_known"][0]
        row["models_changed"].append(group["runs"].pop(0))
        group.update(missing_handoff=1, missing_ready_after_freeze=1, minimum_shortfall=0)
        selection["months"]["2024-03"]["known_late"] = 0
        result = review(verified, show_selections=True)
        self.assertIn("base08（11）月內換版", result)
        self.assertIn("| 其餘 19 組 | 2 至 4 | 0 | 1 | 1 | 0 至 1 |", result)
        self.assertIn("沒有已知晚到單", result)
        group["runs"][0] = "invalid|text"
        with self.assertRaises(HandoffError):
            review(verified, show_selections=True)
        for status, message in (("not_recorded", "未記錄各組名單"), ("aggregation_limited", "名單範圍無法合併")):
            verified["selection_summary"] = {"status": status, "months": None}
            self.assertIn(message, review(verified, show_selections=True))

    def test_wait_table_shows_only_pinned_minutes_and_keeps_success_counts_separate(self):
        example = rehearse(self.folder, delay_minutes=[17, 12, 11, 0, 11])
        path = Path(example["receipt"])
        data = path.read_bytes()
        verified = check_receipt(path, example["receipt_save"]["sha256"], summary=True)
        basic = review(verified)
        self.assertNotIn("等待分鐘", basic)
        command = [sys.executable, "-B", "-X", "utf8", "-m", "scripts.review_daily_receipt",
                   "--check-receipt", str(path), "--expect-receipt-sha256", example["receipt_save"]["sha256"],
                   "--show-waits"]
        text = subprocess.run(command, check=True, capture_output=True, encoding="utf-8").stdout
        self.assertTrue(text.startswith(basic + "\n"))
        self.assertIn("| 2024-02 | 名額上限 | 12 | — | 17 |", text)
        self.assertIn("| 2024-03 | 原名單 | — | — | 0 |", text)
        self.assertEqual(text.count("| 2024-02 | 11 | 3／3 | 2／2 | 0 |"), 1)
        self.assertIn("| 2024-02 | 12 | 3／3 | 0／0 | 2 |", text)
        self.assertIn("| 2024-03 | 17 | 0／0 | 0／0 | 1 |", text)
        self.assertNotIn("| 2024-03 | 13 |", text)
        self.assertEqual(data, path.read_bytes())
        rejected = subprocess.run([*command, "--delay-minutes", "13"], capture_output=True)
        self.assertEqual((rejected.returncode, rejected.stdout), (2, b""))

    def test_review_does_not_interpolate_thresholds_or_claim_a_target_for_missing_months(self):
        example = rehearse(self.folder, delay_minutes=[0, 11, 17])
        verified = check_receipt(Path(example["receipt"]), example["receipt_save"]["sha256"], summary=True)
        months = verified["notification_summary"]["months"]
        del months["2024-02"]["dispatch_delay_target_on_known"]
        text = review(verified, show_waits=True)
        self.assertNotIn("| 2024-02 | 名額上限 |", text)
        self.assertIn("| 2024-03 | 名額上限 | 11 | — | 17 |", text)
        self.assertIn("| 2024-02 | 11 | 3／3 | 2／2 | 0 |", text)
        months["2024-03"]["dispatch_delay_target_on_known"] = {"status": "no_known_late"}
        self.assertNotIn("首次取決於缺件", review(verified, show_waits=True))

    def test_stage_review_requires_checked_daily_counts_and_preserves_the_default_summary(self):
        example = rehearse(self.folder, vary_dispatch=True, vary_selections=True)
        path = Path(example["receipt"])
        pin = example["receipt_save"]["sha256"]
        plain = check_receipt(path, pin, summary=True)
        self.assertNotIn("monthly_handoff_stages", plain)
        with self.assertRaisesRegex(HandoffError, "full receipt"):
            check_receipt(path, pin, include_stages=True)
        with self.assertRaisesRegex(HandoffError, "Missing verified"):
            review(plain, show_stages=True)
        verified = check_receipt(path, pin, summary=True, include_stages=True)
        self.assertEqual(review(verified), review(plain))
        body = review(verified, show_stages=True, show_dispatch=True)
        self.assertIn("| 2024-02 | 未入選 | 6 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 |", body)
        self.assertIn("| 2024-03 | 入選 | 4 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 2 |", body)
        self.assertIn("| 2024-02 | 3 | 0 | 0 | 0 | 0 | 3 | 0 |", body)
        self.assertNotIn("synthetic-", body)
        counts = verified["monthly_handoff_stages"]["2024-02"]
        for group, field in (("all_known_late_orders", "missing_handoff"),
                             ("selected_known_late_orders", "after_ready"),
                             ("daily_slot_ceiling_changes", "at_ready")):
            counts[group][field] += 1
            with self.assertRaises(HandoffError):
                review(verified, show_stages=True)
            counts[group][field] -= 1
        months = verified["notification_summary"]["months"]
        months["2024-02"]["status"] = "models_changed"
        del months["2024-03"]["target_shortfall_breakdown"]
        self.assertIn("沒有可核對的逐月交運階段", review(verified, show_stages=True))

    def test_daily_stage_report_identifies_each_wait_and_excludes_unavailable_months(self):
        example = rehearse(self.folder, vary_selections=True, vary_dispatch=True, vary_stages=True)
        args = (Path(example["receipt"]), example["receipt_save"]["sha256"])
        monthly = check_receipt(*args, summary=True, include_stages=True)
        self.assertNotIn("daily_stage_capacity", monthly)
        with self.assertRaisesRegex(HandoffError, "full receipt"):
            check_receipt(*args, include_stage_days=True)
        with self.assertRaisesRegex(HandoffError, "Missing verified daily"):
            review(monthly, show_stage_days=True)
        verified = check_receipt(*args, summary=True, include_stage_days=True)
        self.assertEqual(review(monthly, show_stages=True), review(verified, show_stages=True))
        text = review(verified, show_stage_days=True)
        self.assertEqual(text, review(verified, show_stages=True, show_stage_days=True))
        for i in range(4):
            losses = " | ".join(str(int(j == i)) for j in range(4))
            self.assertIn(f"| 2024-03-0{6+i} | 2 | 2 | {losses} | 1 | 0 |", text)
        self.assertIn("| 2024-03-11 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 2 |", text)
        self.assertIn("| 2024-02-29 | 1 | 1 | 0 | 0 | 0 | 0 | 1 | 0 |", text)
        self.assertNotIn("synthetic-", text)
        verified["notification_summary"]["months"]["2024-03"]["status"] = "models_changed"
        self.assertNotIn("2024-03-11", review(verified, show_stage_days=True))

    def test_daily_stage_report_rejects_partial_inconsistent_and_misdated_rows(self):
        example = rehearse(self.folder)
        verified = check_receipt(Path(example["receipt"]), example["receipt_save"]["sha256"],
                                 summary=True, include_stage_days=True)
        for change in ({"daily_slots": 3}, {"at_ready": 1}, {"at_ready": True},
                       {"at_ready": 1, "waiting_for_scores": 1}, {"at_ready": 1, "missing_ready_clock": 1}):
            data = deepcopy(verified)
            data["daily_stage_capacity"]["2024-02-28"].update(change)
            with self.subTest(change=change), self.assertRaises(HandoffError):
                review(data, show_stage_days=True)
        rows = verified["daily_stage_capacity"]
        row = rows.pop("2024-02-28")
        with self.assertRaisesRegex(HandoffError, "Missing verified daily"):
            review(verified, show_stage_days=True)
        rows["2024-02-30"] = row
        with self.assertRaisesRegex(HandoffError, "Invalid stage date"):
            review(verified, show_stage_days=True)

    def test_stage_review_round_trips_only_with_the_same_options(self):
        demo = rehearse(self.folder)
        receipt = Path(demo["receipt"])
        original = receipt.read_bytes()
        cmd = [sys.executable, "-B", "-m", "scripts.review_daily_receipt", "--check-receipt", str(receipt),
               "--expect-receipt-sha256", demo["receipt_save"]["sha256"]]
        report = self.folder / "stages.md"
        saved = subprocess.run([*cmd, "--show-stages", "--save-review", str(report)], capture_output=True, check=True)
        self.assertIn("等關帳減少", report.read_text(encoding="utf8"))
        verify = [*cmd, "--check-review", str(report), "--expect-review-sha256", json.loads(saved.stdout)["sha256"]]
        subprocess.run([*verify, "--show-stages"], capture_output=True, check=True)
        self.assertEqual(subprocess.run([*verify, "--show-stage-days"], capture_output=True).returncode, 1)
        extra = self.folder / "stage-days.md"
        subprocess.run([*cmd, "--show-stage-days", "--save-review", str(extra)], capture_output=True, check=True)
        self.assertIn("| 2024-02-29 |", extra.read_text(encoding="utf8"))
        subprocess.run([*cmd, "--show-stage-days", "--check-review", str(extra)], capture_output=True, check=True)
        self.assertEqual(subprocess.run(verify, capture_output=True).returncode, 1)
        self.assertEqual(receipt.read_bytes(), original)

    def test_dispatch_days_reconcile_six_buckets_and_suppress_incomparable_dates(self):
        demo = rehearse(self.folder, vary_dispatch=True, vary_selections=True)
        args = Path(demo["receipt"]), demo["receipt_save"]["sha256"]
        with self.assertRaises(HandoffError):
            check_receipt(*args, include_dispatch_days=True)
        plain = check_receipt(*args, summary=True)
        self.assertNotIn("daily_dispatch", plain)
        with self.assertRaises(HandoffError):
            review(plain, show_dispatch_days=True)
        verified = check_receipt(*args, summary=True, include_dispatch_days=True, include_stage_days=True)
        self.assertEqual(review(verified, show_dispatch=True), review(plain, show_dispatch=True))
        text = review(verified, show_dispatch_days=True)
        self.assertEqual(text, review(verified, show_dispatch=True, show_dispatch_days=True))
        self.assertIn("| 2024-02 | base08（11） | 6 | 2 | 1 | 1 | 0 | 0 | 0 | 0 |", text)
        self.assertNotIn("synthetic-", text)
        for day, n, success, bucket in (("02-28", 2, 1, 0), ("02-29", 1, 1, 1),
                                        ("03-01", 3, 0, 3), ("03-02", 2, 0, 4),
                                        ("03-03", 1, 1, 2), ("03-04", 3, 0, 5)):
            values = " | ".join(str(int(i == bucket)) for i in range(6))
            self.assertIn(f"| 2024-{day} | {n} | {success} | 3 | 1 | {values} |", text)
        both = review(verified, show_stage_days=True, show_dispatch_days=True)
        self.assertEqual(both.count("| 2024-02-28 |"), 2)
        month = verified["notification_summary"]["months"]["2024-03"]
        month["checked_days"] += 1
        verified["daily_dispatch"]["2024-03-05"] = {
            "daily_slots": 0, "successful_receipts": 0, "known_late": 0, "selected_known_late": 0,
            "selected_late_delivery": dict.fromkeys(month["selected_late_delivery"], 0),
        }
        self.assertIn("| 2024-03-05 | " + "0 | " * 9 + "0 |", review(verified, show_dispatch_days=True))
        months = verified["notification_summary"]["months"]
        months["2024-03"]["status"] = "models_changed"
        self.assertNotIn("2024-03-01", review(verified, show_dispatch_days=True))
        del months["2024-02"]["target_shortfall_breakdown"]
        self.assertIn("沒有可核對的逐日通知明細", review(verified, show_dispatch_days=True))

    def test_dispatch_days_reject_missing_misdated_and_impossible_counts(self):
        demo = rehearse(self.folder)
        verified = check_receipt(Path(demo["receipt"]), demo["receipt_save"]["sha256"],
                                 summary=True, include_dispatch_days=True)
        for issue in ("date", "missing", "slots", "successful", "total", "boolean", "shift", "negative"):
            with self.subTest(issue=issue):
                copy = deepcopy(verified)
                days = copy["daily_dispatch"]
                item = days["2024-02-28"]
                if issue == "date":
                    days["2024-02-30"] = days.pop("2024-02-28")
                elif issue == "missing":
                    del days["2024-02-29"]
                elif issue == "slots":
                    item["daily_slots"] = 0
                elif issue == "successful":
                    item["successful_receipts"] = 0
                elif issue == "total":
                    item["known_late"] += 1
                elif issue == "boolean":
                    item["selected_known_late"] = True
                elif issue == "shift":
                    item["selected_late_delivery"].update(sent_before_handoff=0, sent_at_or_after_handoff=1)
                else:
                    item["selected_late_delivery"]["sent_missing_handoff"] = -1
                with self.assertRaises(HandoffError):
                    review(copy, show_dispatch_days=True)

    def test_visibility_review_separates_unknown_ready_times_and_absent_evidence(self):
        demo = rehearse(self.folder, vary_visibility=True, vary_dispatch=True, vary_stages=True)
        path, pin = Path(demo["receipt"]), demo["receipt_save"]["sha256"]
        with self.assertRaises(HandoffError):
            check_receipt(path, pin, include_visibility=True)
        default = check_receipt(path, pin, summary=True)
        self.assertNotIn("daily_carrier_visibility", default)
        verified = check_receipt(path, pin, summary=True, include_visibility=True)
        self.assertEqual(review(verified), review(default))
        self.assertEqual(verified["daily_carrier_visibility"], demo["visibility_example"])
        text = review(verified, show_visibility=True)
        self.assertIn("| 2024-03 | 12 | 12 | 11 |", text)
        self.assertIn("| 2024-03-05 | 已核對 | 20 | 1 | 19 | 15 | 4 |", text)
        self.assertIn("| 2024-03-05 | 名單凍結 | 16 | 1 | 1 | 1 |", text)
        self.assertIn("| 2024-03-05 | 分數就緒 | 16 | 2 | 0 | 1 |", text)
        self.assertIn("| 2024-03-11 | 就緒時間未明 | — | — | — | — |", text)
        self.assertNotIn("synthetic-", text)
        verified["notification_summary"] = None
        verified["daily_carrier_visibility"]["2024-03-04"] = None
        partial = review(verified, show_visibility=True)
        self.assertIn("| 2024-03 | 12 | 11 | 10 |", partial)
        self.assertIn("| 2024-03-04 | 未附來源 | — | — | — | — | — |", partial)
        self.assertNotIn("| 2024-03-04 | 名單凍結", partial)

    def test_visibility_review_rejects_incomplete_or_untrusted_dates_and_counts(self):
        demo = rehearse(self.folder, vary_visibility=True)
        verified = check_receipt(Path(demo["receipt"]), demo["receipt_save"]["sha256"],
                                 summary=True, include_visibility=True)
        for issue in ("date", "coverage", "counts", "checkpoint", "corrupt", "status"):
            with self.subTest(issue=issue):
                report = deepcopy(verified)
                daily = report["daily_carrier_visibility"]
                key = "2024-02-29"
                if issue == "date":
                    daily["2024-02-30"] = daily.pop(key)
                elif issue == "coverage":
                    del daily[key]
                elif issue == "counts":
                    daily[key]["eligible_orders"] += 1
                elif issue == "checkpoint":
                    daily[key]["at_roster_freeze"]["visible_before"] += 1
                elif issue == "corrupt":
                    daily[key]["at_score_readiness"]["visible_before"] = False
                else:
                    daily[key]["at_roster_freeze"] = {"status": "private-message"}
                with self.assertRaises(HandoffError):
                    review(report, show_visibility=True)

    def test_visibility_cli_verifies_the_chosen_options_and_preserves_old_receipts(self):
        demo = rehearse(self.folder)
        saved = self.folder / "carrier-review.md"
        args = [sys.executable, "-B", "-m", "scripts.review_daily_receipt", "--check-receipt", demo["receipt"],
                "--expect-receipt-sha256", demo["receipt_save"]["sha256"]]
        result = subprocess.run([*args, "--show-visibility", "--save-review", str(saved)],
                                capture_output=True, check=True)
        digest = json.loads(result.stdout)["sha256"]
        self.assertIn("這份收據沒有交運首次可查證據", saved.read_text(encoding="utf-8"))
        verify = [*args, "--check-review", str(saved), "--expect-review-sha256", digest]
        subprocess.run([*verify, "--show-visibility"], capture_output=True, check=True)
        self.assertEqual(subprocess.run(verify, capture_output=True).returncode, 1)

    def test_daily_dispatch_cli_rechecks_the_same_report_options(self):
        example = rehearse(self.folder)
        output = self.folder / "dispatch-days.md"
        args = [sys.executable, "-B", "-m", "scripts.review_daily_receipt", "--check-receipt", example["receipt"],
                "--expect-receipt-sha256", example["receipt_save"]["sha256"]]
        saved = subprocess.run([*args, "--show-dispatch-days", "--save-review", str(output)],
                               capture_output=True, check=True)
        digest = json.loads(saved.stdout)["sha256"]
        self.assertEqual(digest, sha256(output.read_bytes()).hexdigest())
        self.assertIn("每個業務日有哪些通知結果", output.read_text(encoding="utf-8"))
        verify = [*args, "--check-review", str(output), "--expect-review-sha256", digest]
        subprocess.run([*verify, "--show-dispatch-days"], capture_output=True, check=True)
        self.assertEqual(subprocess.run([*verify, "--show-dispatch"], capture_output=True).returncode, 1)

    def test_dispatch_table_reconciles_known_late_receipts_and_respects_unavailable_months(self):
        example = rehearse(self.folder, delay_minutes=[0, 10], vary_selections=True)
        verified = check_receipt(Path(example["receipt"]), example["receipt_save"]["sha256"], summary=True)
        self.assertNotIn("至交運未見成功", review(verified))
        text = review(verified, show_dispatch=True, show_waits=True, show_selections=True)
        self.assertIn("| 2024-02 | base08（11） | 6 | 2 | 1 | 1 | 0 | 0 | 0 | 0 |", text)
        self.assertIn("| 2024-03 | base08（11） | 3 | 1 | 0 | 0 | 0 | 1 | 0 | 0 |", text)
        self.assertNotIn("synthetic-", text)
        months = verified["notification_summary"]["months"]
        march = months["2024-03"]
        march["selected_late_delivery"]["no_success_missing_handoff"] += 1
        with self.assertRaisesRegex(HandoffError, "monthly dispatch"):
            review(verified, show_dispatch=True)
        march["status"] = "models_changed"
        months["2024-02"].pop("target_shortfall_breakdown")
        self.assertIn("沒有可核對的逐月通知明細", review(verified, show_dispatch=True))
        verified["notification_summary"] = None
        self.assertNotIn("至交運未見成功", review(verified, show_dispatch=True))

    def test_dispatch_table_separates_observation_ending_before_or_exactly_at_handoff(self):
        demo = rehearse(self.folder)
        manifest = self.folder / "2024-03-01" / "notification-manifest.json"
        data = json.loads(manifest.read_bytes())
        for at, expected in (("00:24:59", "0 | 1 | 0"), ("00:25:00", "1 | 0 | 0")):
            data["observed_through"] = f"2024-03-02T{at}+08:00"
            manifest.write_bytes(json.dumps(data).encode())
            report = verify_delivery_calendar(Path(demo["calendar"]), verify_payloads=True)
            path = self.folder / f"window-{at.replace(':', '')}.json"
            path.write_bytes(json.dumps(report).encode())
            verified = check_receipt(path, sha256(path.read_bytes()).hexdigest(), summary=True)
            text = review(verified, show_dispatch=True)
            self.assertIn(f"| 2024-03 | base08（11） | 3 | 1 | 0 | 0 | 0 | {expected} |", text)

    def test_review_without_recorded_waits_does_not_create_opportunities(self):
        example = rehearse(self.folder)
        verified = check_receipt(Path(example["receipt"]), example["receipt_save"]["sha256"], summary=True)
        text = review(verified, show_waits=True)
        self.assertIn("沒有可列出的逐月等待試算", text)
        self.assertNotIn("| 等待分鐘 |", text)

    def test_chinese_review_preserves_unavailable_months_without_printing_untrusted_labels(self):
        base = dict(verified_days=3, inventory_manifests=18, status="saved_receipt_checked",
                    report_scope="receipt_summary", aggregation_limits={"changed_runs": ["private"]})
        missing = review(dict(base, notification_summary=None, archived_notification_totals={}))
        self.assertIn("未記錄通知月報", missing)
        self.assertNotIn("已知缺口", missing)
        report = dict(base, notification_summary={"months": {
            "2024-02": {"status": "models_changed"}, "2024-03": {"status": "private"},
            "2024-04": {"status": "summarized"},
        }})
        text = review(report)
        self.assertIn("跨日合併受限", text)
        self.assertIn("部分日期使用不同模型", text)
        self.assertIn("月內模型換版", text)
        self.assertIn("缺少完整的缺口", text)
        self.assertNotIn("private", text)
        report["notification_summary"]["months"]["invalid|label"] = {"status": "summarized"}
        with self.assertRaises(HandoffError):
            review(report)

    def test_target_gap_bounds_account_for_both_new_hits_and_the_larger_denominator(self):
        row = {
            "known_late": 10, "unknown_outcomes": 12, "receipts_before_handoff": 1,
            "receipts_missing_handoff_clock": 1,
            "observed_receipt_recall_bounds": {
                "unknown_outcomes_sent_before_handoff": 1, "unknown_outcomes_sent_missing_handoff": 1,
            },
        }
        self.assertEqual(receipt_shortfall_bounds(row), {
            "status": "evaluated", "minimum": 0, "maximum": 6,
            "favorable": {"additional_late": 2, "early_receipts": 4, "required": 4, "shortfall": 0},
            "unfavorable": {"additional_late": 11, "early_receipts": 1, "required": 7, "shortfall": 6},
        })
        self.assertEqual(receipt_shortfall_bounds({"known_late": 0}), {"status": "no_known_late"})

    def test_compact_months_use_daily_caps_and_only_pre_handoff_receipts(self):
        rehearse(self.folder)
        args = [sys.executable, "-B", "-m", "scripts.verify_daily_delivery_calendar", "--summary",
                "--calendar", str(self.folder / "calendar.json"), "--expect-evidence-sha256", EXAMPLE_DIGEST,
                "--compare-with-receipt", str(self.folder / "receipt.json")]
        run = subprocess.run(args, text=True, capture_output=True, check=True)
        report = json.loads(run.stdout)
        self.assertEqual(report["report_scope"], "summary")
        self.assertNotIn("checks", report)
        self.assertEqual(report["evidence_sha256"], EXAMPLE_DIGEST)
        stats = report["notification_summary"]
        self.assertEqual(stats["unique_notified_orders"], 2)
        feb, march = stats["months"].values()
        self.assertEqual((feb["eligible_order_days"], feb["daily_slots_total"]), (39, 3))
        self.assertEqual((feb["successful_receipts"], feb["receipts_before_handoff"]), (2, 1))
        self.assertEqual((feb["selected_shortfall"], feb["receipt_shortfall"]), (1, 2))
        self.assertEqual(feb["receipt_shortfall_bounds"]["minimum"], 2)
        self.assertEqual(feb["receipt_shortfall_bounds"]["maximum"], 2)
        self.assertEqual(feb["receipt_shortfall_bounds"]["unfavorable"]["additional_late"], 2)
        bounds = feb["observed_receipt_recall_bounds"]
        self.assertEqual((bounds["minimum"], bounds["maximum"]), (1 / 10, 1 / 8))
        self.assertEqual(bounds["target_30_percent"], "below_even_best_case")
        self.assertEqual(feb["unselected_known_late"], 6)
        self.assertEqual(feb["selected_late_delivery"]["sent_before_handoff"], 1)
        self.assertEqual(feb["selected_late_delivery"]["sent_at_or_after_handoff"], 1)
        self.assertEqual(march["selected_late_delivery"]["no_success_observed_through_handoff"], 1)
        for month in (feb, march):
            self.assertEqual(sum(month["selected_late_delivery"].values()), month["selected_known_late"])
        self.assertEqual((march["selected_shortfall"], march["receipt_shortfall"]), (1, 2))
        self.assertEqual(march["successful_receipts"], 0)
        bad = subprocess.run([*args, "--expect-date-range", "2024-02-29", "2024-03-01"],
                             text=True, capture_output=True)
        self.assertEqual(bad.returncode, 1)
        self.assertIsNone(json.loads(bad.stdout)["notification_summary"])
        self.assertIsNone(json.loads(bad.stdout)["selection_summary"])
        self.assertEqual(json.loads(bad.stdout)["expected_date_range"]["unexpected_days"], 1)

    def test_compact_summary_retains_scope_restrictions_and_unavailable_targets(self):
        rehearse(self.folder)
        report = json.loads((self.folder / "receipt.json").read_bytes())
        notifications = report["checks"]["notifications"]
        months = notifications["totals"]["monthly_before_handoff"]
        months["2024-02"] = {"status": "models_changed", "checked_days": 2}
        months["2024-03"]["hits_needed_for_30_percent_on_known"] = None
        brief = delivery_summary(report)["notification_summary"]["months"]
        self.assertEqual(brief["2024-02"], months["2024-02"])
        self.assertIsNone(brief["2024-03"]["receipt_shortfall"])
        self.assertNotIn("receipt_shortfall", months["2024-03"])
        notifications.update(totals=None, totals_status="different_dispatch_policies")
        refused = delivery_summary(report)
        self.assertIsNone(refused["notification_summary"])
        self.assertEqual(refused["aggregation_limits"]["notifications"]["totals_status"], "different_dispatch_policies")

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
            brief = delivery_summary(report)
            self.assertIsNone(brief["notification_summary"])
            self.assertEqual(list(brief["revision_binding"]), ["2024-02-29"])
            if status == "pending_data":
                rows.write_bytes(b"{}\n")


if __name__ == "__main__":
    unittest.main()
