"""Check the promotion policy on complete synthetic rankings and a synthetic input packet."""
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import score_returning_home_promotion_acceptance as scorer
from scripts.returning_home_promotion_acceptance_boundary_cases import (
    DAY_MS, POPULAR, START, SyntheticNeighbors, synthetic_cases,
)


GATES = ("overall_hit_at_1", "overall_mrr_at_10", "over_30_days_hit_at_1", "over_30_days_mrr_at_10")


class PromotionAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = synthetic_cases()

    def test_equalities_and_isolated_failures_from_actual_ranks(self):
        # Each scope's expected observations are (all people, net first hits,
        # exact change in reciprocal-rank units using 2520 per rank-one hit).
        all_exact, far_exact = (2000, 200, 453600), (1000, 40, 100800)
        examples = [
            ("all_four_exact", all_exact, far_exact, None),
            ("overall_hit_just_below", (2001, 200, 453852), far_exact, "overall_hit_at_1"),
            ("overall_mrr_one_unit_below", (2000, 200, 453599), far_exact, "overall_mrr_at_10"),
            ("over_30_hit_just_below", (2001, 201, 455994), (1001, 40, 100926), "over_30_days_hit_at_1"),
            ("over_30_mrr_one_unit_below", (2000, 200, 453725), (1000, 40, 100799), "over_30_days_mrr_at_10"),
        ]
        for name, overall, old, failed in examples:
            for arm in ("baseline", "candidate"):
                with self.subTest(case=name, arm=arm):
                    result = self.cases[name][arm]
                    for scope, expected in (("overall", overall), ("over_30_days", old)):
                        row = result[scope]
                        self.assertEqual((row["visitors"], row["net_first_hits"], row["mrr_delta_units"]), expected)
                        self.assertEqual(row["mrr_delta"], float(Fraction(expected[2], 2520 * expected[0])))
                    self.assertEqual(result["gates"], {gate: gate != failed for gate in GATES})
                    self.assertEqual(result["decision"], "keep_original_slot" if failed else "adopt_promotion")

    def test_missing_group_prevents_adoption_even_when_overall_passes(self):
        for arm in ("baseline", "candidate"):
            without_far = self.cases["empty_over_30_days"][arm]
            self.assertEqual(without_far["gates"], dict(zip(GATES, (True, True, None, None), strict=True)))
            self.assertIsNone(without_far["over_30_days"]["mrr_delta"])
            self.assertEqual(without_far["decision"], "pending")
            empty = self.cases["empty_roster"][arm]
            self.assertEqual(empty["gates"], dict.fromkeys(GATES))
            self.assertIsNone(empty["overall"]["mrr_delta"])
            self.assertEqual(empty["decision"], "pending")

    def test_one_arm_can_adopt_when_the_other_keeps_its_slot(self):
        results = self.cases["independent_arm_decisions"]
        for arm, net, units, decision in [("baseline", 10, 22680, "adopt_promotion"),
                                          ("candidate", 9, 21420, "keep_original_slot")]:
            with self.subTest(arm=arm):
                self.assertEqual(results[arm]["overall"]["net_first_hits"], net)
                self.assertEqual(results[arm]["overall"]["mrr_delta_units"], units)
                self.assertEqual(results[arm]["decision"], decision)
                self.assertIs(results[arm]["gates"]["over_30_days_hit_at_1"], True)
                self.assertIs(results[arm]["gates"]["over_30_days_mrr_at_10"], True)

    def test_cli_uses_the_last_view_time_and_authenticates_the_packet(self):
        def row(visitor, prior_time, viewed, targets):
            return {
                "visitor": visitor, "prior_event": {"type": "transaction", "time_ms": prior_time, "item": "5"},
                "last_view": viewed, "first_view_ms": START + DAY_MS, "targets": targets,
            }

        cutoff = START - 30 * DAY_MS
        rows = [
            row("a", START - 1, {"time_ms": cutoff - 1, "items": ["90", "80"]}, ["500", "80"]),
            row("b", cutoff - 1, {"time_ms": cutoff, "items": ["80"]}, ["1"]),
            row("c", cutoff - 1, None, ["1"]),
            row("d", START - 1, {"time_ms": START - 2, "items": ["81"]}, ["11", "81"]),
        ]
        with TemporaryDirectory() as directory, patch.object(scorer, "frozen_inputs", return_value=(POPULAR, SyntheticNeighbors())):
            path = Path(directory) / "manifest.json"
            roster = path.with_name("roster.jsonl")
            roster.write_bytes("".join(json.dumps(r) + "\n" for r in reversed(rows)).encode())
            packet = {"schema": "returning_home_acceptance_v1", "role": "independent", "source_version": "synthetic",
                      "approval_ref": "test-only", "history_evidence": "synthetic", "item_key_version": "retailrocket_original_itemid_v1",
                      "window_utc_ms": [START, START + 2 * DAY_MS], "active_returning": 4, "returning_without_view": 0,
                      "scored_visitors": 4, "roster": {"file": roster.name, "sha256": sha256(roster.read_bytes()).hexdigest()}}
            path.write_bytes(json.dumps(packet).encode())

            def run_cli(ref="test-only"):
                args = ["scorer", "--manifest", str(path), "--approval-ref", ref]
                stdout = StringIO()
                with patch.object(sys, "argv", args), redirect_stdout(stdout), redirect_stderr(StringIO()):
                    scorer.main()
                return json.loads(stdout.getvalue())

            result = run_cli()
            self.assertEqual(result["manifest_sha256"], sha256(path.read_bytes()).hexdigest())
            self.assertEqual(result["roster_file_sha256"], packet["roster"]["sha256"])
            self.assertEqual(result["reserved_test_ranked_queries"], 0)
            for arm, gains in (("baseline", 2), ("candidate", 1)):
                with self.subTest(arm=arm):
                    scoped = result["promotion_acceptance"][arm]
                    self.assertEqual(scoped["overall"]["scored_visitors"], 4)
                    self.assertEqual(scoped["overall"]["hits_at_1"]["gained"], gains)
                    self.assertEqual(scoped["overall"]["hits_at_1"]["lost"], 1)
                    self.assertEqual(scoped["over_30_days"]["scored_visitors"], 1)
                    self.assertEqual(scoped["over_30_days"]["hits_at_1"]["net"], 1)
            with self.assertRaises(SystemExit) as wrong_ref:
                run_cli("unrelated")
            self.assertEqual(wrong_ref.exception.code, 2)
            roster.write_bytes(roster.read_bytes().replace(b'"d"', b'"e"', 1))
            with self.assertRaises(SystemExit) as changed_file:
                run_cli()
            self.assertEqual(changed_file.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
