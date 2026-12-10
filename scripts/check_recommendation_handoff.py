"""Verify frozen recommendation training, or preflight and score approved rosters."""
from __future__ import annotations

import argparse
from functools import cache, partial
from hashlib import sha256
from pathlib import Path
import re
from sqlite3 import DatabaseError

from scripts.check_daily_approval_handoff import HandoffError, PendingData, field, read_bytes, read_object, report_cli
from scripts.check_daily_handoff import combined_status, outcome
from scripts.score_recommendation_acceptance import FREEZE, ROOT, parse_packet_json
from scripts.score_recommendation_basket_roster import (
    check_roster as check_basket_roster, checked_training as checked_basket_training,
    evaluate_roster as evaluate_basket_roster, frozen_training,
)
from scripts.score_recommendation_browse_roster import (
    check_roster as check_browse_roster, check_training as check_browse_training,
    evaluate_roster as evaluate_browse_roster, frozen_rankers,
)


CHECKERS = {"browse": check_browse_roster, "cart": check_basket_roster, "purchase": check_basket_roster}


def run_checked(label, action):
    try:
        return action()
    except HandoffError:
        raise
    except FileNotFoundError as error:
        name = Path(error.filename).name if error.filename is not None else "input"
        raise PendingData(f"Missing file for {label}: {name}") from None
    except (ValueError, TypeError, KeyError, DatabaseError) as error:
        raise HandoffError(str(error)) from None
    except (OSError, RuntimeError):
        raise HandoffError(f"Cannot read files for {label}") from None


def check_training_artifacts(root=ROOT):
    policy = read_object(root / FREEZE.relative_to(ROOT), "frozen recommendation policy")
    browse_evidence = partial(check_browse_training, policy, load_training=partial(frozen_rankers, root=root))

    def basket_evidence():
        training = checked_basket_training(policy, load_training=partial(frozen_training, root=root))
        return {"status": "training_checked", **training.evidence}

    checks = {
        "browse": outcome(lambda: run_checked("browse training", browse_evidence)),
        "basket": outcome(lambda: run_checked("cart and purchase training", basket_evidence)),
    }
    scenarios = {"browse": ("browse",), "basket": ("cart", "purchase")}
    return {
        "status": combined_status(checks, "training_checks_completed"), "training_checks": checks,
        "scenarios_checked": [scenario for key, report in checks.items() if report["status"] == "training_checked"
                              for scenario in scenarios[key]],
        "reserved_test": "locked",
    }


def read_preflight_digests(path, plan_digest, entries):
    receipt = read_object(path, "saved recommendation preflight")
    if receipt.get("status") != "rosters_checked":
        raise HandoffError("Expected a saved preflight with all planned rosters checked")
    if receipt.get("plan_sha256") != plan_digest:
        raise HandoffError("Plan SHA-256 differs from the saved preflight")
    scenarios = field(receipt, "scenarios", "saved preflight", dict)
    if scenarios.keys() != entries.keys():
        raise HandoffError("Saved preflight scenarios differ from the plan")
    digests = {}
    for scenario, report in scenarios.items():
        label = f"saved {scenario} preflight"
        digest = field(report, "manifest_sha256", label, str)
        if report.get("status") != "roster_checked" or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise HandoffError(f"Invalid roster status or SHA-256 in {label}")
        digests[scenario] = digest
    return digests


def run_entry(scenario, entry, directory, policy, action, *, checked_digest=None):
    manifest = field(entry, "manifest", f"{scenario} roster", str)
    declared_digest = entry.get("manifest_sha256")
    if checked_digest is not None and declared_digest is not None:
        if not isinstance(declared_digest, str) or declared_digest.lower() != checked_digest:
            raise HandoffError("Plan manifest SHA-256 differs from the checked fingerprint")
    digest = checked_digest if checked_digest is not None else declared_digest
    result = run_checked(f"{scenario} roster", lambda: action(
        directory / manifest, policy, approval_ref=entry.get("approval_ref"), expected_manifest_sha256=digest,
    ))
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


def check_plan(path, *, score=False, expected_preflight=None):
    raw = read_bytes(path, "recommendation roster plan")
    try:
        plan = parse_packet_json(raw, "recommendation roster plan")
    except ValueError as error:
        raise HandoffError(str(error)) from None
    entries = field(plan, "rosters", "plan", dict)
    if not entries or entries.keys() - CHECKERS.keys():
        raise HandoffError("Choose one or more supported roster scenarios: browse, cart, purchase")
    plan_digest = sha256(raw).hexdigest()
    approved_digests = read_preflight_digests(expected_preflight, plan_digest, entries) if expected_preflight else {}
    policy = read_object(FREEZE, "frozen recommendation policy")
    results = {
        scenario: outcome(lambda: run_entry(scenario, entries[scenario], path.parent, policy, CHECKERS[scenario],
                                            checked_digest=approved_digests.get(scenario)))
        for scenario in CHECKERS if scenario in entries
    }
    report = {
        "status": combined_status(results, "rosters_checked"),
        "plan_sha256": plan_digest, "scenarios": results,
        "checked_scenarios": sum(report["status"] == "roster_checked" for report in results.values()),
        "reserved_test": "locked",
    }
    if approved_digests:
        report["expected_preflight_manifest_sha256"] = approved_digests
    if score:
        scored = score_preflighted_rosters(entries, results, path.parent, policy)
        report.update(status=combined_status({**results, **scored}, "scores_completed"), score_results=scored,
                      scored_scenarios=sum(result["status"] == "scored" for result in scored.values()))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--plan", type=Path)
    source.add_argument("--check-training", action="store_true", help="Check frozen browse, cart and purchase training")
    parser.add_argument("--score", action="store_true", help="Score the rosters that pass preflight")
    parser.add_argument("--expect-preflight", type=Path, help="Require the plan and roster fingerprints from a saved preflight")
    args = parser.parse_args()
    if args.check_training:
        if args.score or args.expect_preflight is not None:
            parser.error("--score and --expect-preflight require --plan")
        return report_cli(check_training_artifacts, ROOT)
    return report_cli(lambda path: check_plan(path, score=args.score, expected_preflight=args.expect_preflight), args.plan)


if __name__ == "__main__":
    raise SystemExit(main())
