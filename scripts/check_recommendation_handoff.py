"""Preflight recommendation rosters and optionally score the verified manifests."""
from __future__ import annotations

import argparse
from functools import cache, partial
from hashlib import sha256
from pathlib import Path

from scripts.check_daily_approval_handoff import HandoffError, PendingData, field, read_bytes, read_object, report_cli
from scripts.check_daily_handoff import combined_status, outcome
from scripts.score_recommendation_acceptance import FREEZE, parse_packet_json
from scripts.score_recommendation_basket_roster import (
    check_roster as check_basket_roster, evaluate_roster as evaluate_basket_roster, frozen_training,
)
from scripts.score_recommendation_browse_roster import (
    check_roster as check_browse_roster, evaluate_roster as evaluate_browse_roster,
)


CHECKERS = {"browse": check_browse_roster, "cart": check_basket_roster, "purchase": check_basket_roster}


def run_entry(scenario, entry, directory, policy, action, *, checked_digest=None):
    manifest = field(entry, "manifest", f"{scenario} roster", str)
    digest = checked_digest if checked_digest is not None else entry.get("manifest_sha256")
    try:
        result = action(directory / manifest, policy, approval_ref=entry.get("approval_ref"),
                        expected_manifest_sha256=digest)
    except FileNotFoundError as error:
        name = Path(error.filename).name if error.filename is not None else "input"
        raise PendingData(f"Missing file for {scenario} roster: {name}") from None
    except (ValueError, TypeError, KeyError) as error:
        raise HandoffError(str(error)) from None
    except OSError:
        raise HandoffError(f"Cannot read files for {scenario} roster") from None
    if result["scenario"] != scenario:
        raise HandoffError(f"Expected a {scenario} roster, received {result['scenario']}")
    return result


def score_preflighted_rosters(entries, preflight, directory, policy):
    score_basket = partial(evaluate_basket_roster, load_training=cache(frozen_training))
    scorers = {"browse": evaluate_browse_roster, "cart": score_basket, "purchase": score_basket}

    def score_entry(scenario, checked):
        result = run_entry(scenario, entries[scenario], directory, policy, scorers[scenario],
                           checked_digest=checked["manifest_sha256"])
        return {**result, "status": "scored"}

    return {scenario: outcome(lambda: score_entry(scenario, checked))
            for scenario, checked in preflight.items() if checked["status"] == "roster_checked"}


def check_plan(path, *, score=False):
    raw = read_bytes(path, "recommendation roster plan")
    try:
        plan = parse_packet_json(raw, "recommendation roster plan")
    except ValueError as error:
        raise HandoffError(str(error)) from None
    entries = field(plan, "rosters", "plan", dict)
    if not entries or entries.keys() - CHECKERS.keys():
        raise HandoffError("Choose one or more supported roster scenarios: browse, cart, purchase")
    policy = read_object(FREEZE, "frozen recommendation policy")
    results = {scenario: outcome(lambda: run_entry(scenario, entries[scenario], path.parent, policy, CHECKERS[scenario]))
               for scenario in CHECKERS if scenario in entries}
    report = {
        "status": combined_status(results, "rosters_checked"),
        "plan_sha256": sha256(raw).hexdigest(), "scenarios": results,
        "checked_scenarios": sum(report["status"] == "roster_checked" for report in results.values()),
        "reserved_test": "locked",
    }
    if score:
        scored = score_preflighted_rosters(entries, results, path.parent, policy)
        report.update(status=combined_status({**results, **scored}, "scores_completed"), score_results=scored,
                      scored_scenarios=sum(result["status"] == "scored" for result in scored.values()))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--score", action="store_true", help="Score the rosters that pass preflight")
    args = parser.parse_args()
    return report_cli(lambda path: check_plan(path, score=args.score), args.plan)


if __name__ == "__main__":
    raise SystemExit(main())
