"""Verify frozen recommendation training, or preflight and score approved rosters."""
from __future__ import annotations

import argparse
from functools import cache, partial
from hashlib import sha256
import json
from pathlib import Path
import re
from sqlite3 import DatabaseError

from scripts.check_daily_approval_handoff import (
    HandoffError, PendingData, combined_status, field, outcome, publish_receipt, read_bytes, read_object, report_cli,
)
from scripts.score_recommendation_acceptance import DAY_MS, FREEZE, ROOT, natural, parse_packet_json
from scripts.recommendation_handoff_review import review_plan
from scripts.score_recommendation_basket_roster import (
    SCHEMA as BASKET_SCHEMA,
    check_roster as check_basket_roster, checked_training as checked_basket_training,
    evaluate_roster as evaluate_basket_roster, frozen_training,
)
from scripts.score_recommendation_browse_roster import (
    SCHEMA as BROWSE_SCHEMA,
    check_roster as check_browse_roster, check_training as check_browse_training,
    evaluate_roster as evaluate_browse_roster, frozen_rankers,
)


CHECKERS = {"browse": check_browse_roster, "cart": check_basket_roster, "purchase": check_basket_roster}
ROSTER_COUNTS = ("coverage_queries", "scorable_queries", "unscorable_queries", "coverage_visitors", "scorable_visitors")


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


def read_preflight_receipt(path, expected_sha256=None):
    receipt = read_object(path, "saved recommendation preflight", expected_sha256)
    return preflight_fingerprints(receipt)


def preflight_fingerprints(receipt):
    if receipt.get("status") != "rosters_checked":
        raise HandoffError("Expected a saved preflight with all planned rosters checked")
    plan_digest = receipt.get("plan_sha256")
    if not isinstance(plan_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", plan_digest):
        raise HandoffError("Invalid plan SHA-256 in saved preflight")
    policy_digest = None
    if "policy_sha256" in receipt:
        policy_digest = field(receipt, "policy_sha256", "saved preflight", str)
        if not re.fullmatch(r"[0-9a-f]{64}", policy_digest):
            raise HandoffError("Invalid policy SHA-256 in saved preflight")
    scenarios = field(receipt, "scenarios", "saved preflight", dict)
    if not scenarios or scenarios.keys() - CHECKERS.keys():
        raise HandoffError("Invalid scenarios in saved preflight")
    digests = {}
    for scenario, report in scenarios.items():
        label = f"saved {scenario} preflight"
        digest = field(report, "manifest_sha256", label, str)
        if report.get("status") != "roster_checked" or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise HandoffError(f"Invalid roster status or SHA-256 in {label}")
        digests[scenario] = digest
    return plan_digest, policy_digest, digests


def archived_roster_counts(scenario, report):
    """Validate only recorded aggregates, without loading the roster or current policy."""
    schema = BROWSE_SCHEMA if scenario == "browse" else BASKET_SCHEMA
    if (report.get("scenario") != scenario or report.get("schema") != schema
            or report.get("role") not in ("retained", "synthetic") or report.get("reserved_test") != "locked"):
        raise HandoffError(f"Invalid scenario metadata in saved {scenario} preflight")
    window = report.get("window_utc_ms")
    if not (isinstance(window, list) and len(window) == 2 and all(map(natural, window)) and window[0] < window[1]):
        raise HandoffError(f"Invalid time window in saved {scenario} preflight")
    counts = {key: report.get(key) for key in ROSTER_COUNTS}
    total, scored = counts["coverage_queries"], counts["scorable_queries"]
    excluded = counts["unscorable_queries"]
    visitors, eligible = counts["coverage_visitors"], counts["scorable_visitors"]
    if (not all(map(natural, counts.values())) or scored + excluded != total
            or not eligible <= visitors <= total or eligible > scored or visitors - eligible > excluded
            or bool(total) != bool(visitors) or bool(scored) != bool(eligible)):
        raise HandoffError(f"Inconsistent query or visitor counts in saved {scenario} preflight")
    days = report.get("queries_by_utc_day")
    if not isinstance(days, list):
        raise HandoffError(f"Missing daily counts in saved {scenario} preflight")
    last = -1
    covered = scorable = 0
    for row in days:
        day = field(row, "utc_day_start_ms", scenario, int)
        n = field(row, "coverage_queries", scenario, int)
        k = field(row, "scorable_queries", scenario, int)
        if (day <= last or day % DAY_MS or day >= window[1] or day + DAY_MS <= window[0]
                or n <= 0 or not 0 <= k <= n):
            raise HandoffError(f"Invalid UTC day or counts in saved {scenario} preflight")
        last = day
        covered += n
        scorable += k
    if (covered, scorable) != (total, scored):
        raise HandoffError(f"Daily counts differ from totals in saved {scenario} preflight")
    return {"role": report["role"], "window_utc_ms": window, "days_with_queries": len(days), **counts}


def check_saved_preflight(path, *, expected_sha256):
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise HandoffError("Checking a saved preflight requires its lowercase SHA-256")
    receipt = read_object(path, "saved recommendation preflight", expected_sha256)
    try:
        plan, policy, digests = preflight_fingerprints(receipt)
        checked = field(receipt, "checked_scenarios", "saved preflight", int)
        if checked != len(digests) or receipt.get("reserved_test") != "locked":
            raise HandoffError("Inconsistent scenario count or test status in saved preflight")
        scenarios = {name: archived_roster_counts(name, receipt["scenarios"][name]) for name in digests}
    except PendingData as exc:
        raise HandoffError("Incomplete saved preflight") from exc
    return {
        "status": "saved_preflight_checked", "report_scope": "receipt_only", "receipt_sha256": expected_sha256,
        "plan_sha256": plan, "policy_sha256": policy, "manifest_sha256": digests,
        "checked_scenarios": checked, "scenarios": scenarios, "scored_scenarios": 0,
        "rosters_rechecked": False, "current_policy_checked": False, "reserved_test": "locked",
    }


def roster_manifest_path(directory, entry, scenario):
    label = f"{scenario} roster"
    manifest = field(entry, "manifest", label, str)
    if "\x00" in manifest:
        raise HandoffError(f"{label}.manifest must not contain a NUL character")
    return directory / manifest


def compare_roster_counts(name, previous, current, *, policy_matches):
    """Report changes in aggregate counts, never infer which people or queries changed."""
    if policy_matches is None:
        return {"status": "previous_policy_unknown"}
    if not policy_matches:
        return {"status": "policy_changed"}
    if "queries_by_utc_day" not in previous:
        return {"status": "daily_counts_not_recorded"}
    archived_roster_counts(name, previous)
    changed = [key for key in ("role", "window_utc_ms") if previous[key] != current[key]]
    if changed:
        return {"status": "different_scope", "fields": changed}
    old = {row["utc_day_start_ms"]: row for row in previous["queries_by_utc_day"]}
    new = {row["utc_day_start_ms"]: row for row in current["queries_by_utc_day"]}
    differences = []
    for day in sorted(old.keys() | new.keys()):
        delta = {key: new.get(day, {}).get(key, 0) - old.get(day, {}).get(key, 0)
                 for key in ("coverage_queries", "scorable_queries")}
        if any(delta.values()):
            differences.append({"utc_day_start_ms": day, **delta})
    totals = {key: current[key] - previous[key] for key in ROSTER_COUNTS}
    if previous["manifest_sha256"] == current["manifest_sha256"] and (any(totals.values()) or differences):
        raise HandoffError(f"Saved {name} counts differ for the same manifest")
    return {"status": "compared", "net_change": totals, "changed_utc_days": differences}


def compare_preflight_versions(plan_digest, policy_digest, results, previous, *, entries, directory, pinned=None):
    previous_plan, previous_policy, previous_digests = previous
    common = sorted(results.keys() & previous_digests.keys())
    observed = {name: results[name]["manifest_sha256"] for name in common if results[name]["status"] == "roster_checked"}
    uncompared = [name for name in common if name not in observed]
    observations = {}
    for name in uncompared:
        try:
            manifest = roster_manifest_path(directory, entries[name], name)
            digest = sha256(read_bytes(manifest, f"{name} roster manifest")).hexdigest()
        except HandoffError:
            continue
        earlier = previous_digests[name]
        observations[name] = {"previous_sha256": earlier, "observed_sha256": digest, "matches": digest == earlier}
    policy_matches = previous_policy == policy_digest if previous_policy is not None else None
    comparison = {
        "previous_plan_sha256": previous_plan, "plan_sha256_matches": previous_plan == plan_digest,
        "previous_policy_sha256": previous_policy,
        "policy_sha256_matches": policy_matches,
        "added_scenarios": sorted(results.keys() - previous_digests.keys()),
        "removed_scenarios": sorted(previous_digests.keys() - results.keys()),
        "changed_manifests": {name: {"previous_sha256": previous_digests[name], "current_sha256": digest}
                              for name, digest in observed.items() if previous_digests[name] != digest},
        "uncompared_scenarios": uncompared,
        **({"unverified_manifest_observations": observations} if observations else {}),
    }
    if pinned is not None:
        comparison["roster_count_changes"] = {
            name: compare_roster_counts(name, pinned["scenarios"][name], results[name], policy_matches=policy_matches)
            for name in observed
        }
    return comparison


def run_entry(scenario, entry, directory, policy, action, *, checked_digest=None):
    manifest = roster_manifest_path(directory, entry, scenario)
    declared_digest = entry.get("manifest_sha256")
    if checked_digest is not None and declared_digest is not None:
        if not isinstance(declared_digest, str) or declared_digest.lower() != checked_digest:
            raise HandoffError("Plan manifest SHA-256 differs from the checked fingerprint")
    digest = checked_digest if checked_digest is not None else declared_digest
    result = run_checked(f"{scenario} roster", lambda: action(
        manifest, policy, approval_ref=entry.get("approval_ref"), expected_manifest_sha256=digest,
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


def check_plan(path, *, score=False, expected_preflight=None, compare_preflight=None, expected_preflight_sha256=None):
    if expected_preflight_sha256 is not None:
        if expected_preflight is None and compare_preflight is None:
            raise HandoffError("A preflight SHA-256 requires a saved preflight")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_preflight_sha256):
            raise HandoffError("Expected a lowercase preflight SHA-256 digest")
    raw = read_bytes(path, "recommendation roster plan")
    try:
        plan = parse_packet_json(raw, "recommendation roster plan")
    except ValueError as error:
        raise HandoffError(str(error)) from None
    entries = field(plan, "rosters", "plan", dict)
    if not entries or entries.keys() - CHECKERS.keys():
        raise HandoffError("Choose one or more supported roster scenarios: browse, cart, purchase")
    plan_digest = sha256(raw).hexdigest()
    approved_policy = None
    approved_digests = {}
    if expected_preflight is not None:
        previous_plan, approved_policy, approved_digests = read_preflight_receipt(
            expected_preflight, expected_preflight_sha256,
        )
        if plan_digest != previous_plan:
            raise HandoffError("Plan SHA-256 differs from the saved preflight")
        if entries.keys() != approved_digests.keys():
            raise HandoffError("Saved preflight scenarios differ from the plan")
    previous = None
    pinned = None
    if compare_preflight is not None:
        saved = read_object(compare_preflight, "saved recommendation preflight", expected_preflight_sha256)
        previous = preflight_fingerprints(saved)
        if expected_preflight_sha256 is not None:
            pinned = saved
    policy = read_object(FREEZE, "frozen recommendation policy")
    try:
        policy_payload = json.dumps(policy, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    except ValueError:
        raise HandoffError("Invalid numeric value in frozen recommendation policy") from None
    policy_digest = sha256(policy_payload).hexdigest()
    if approved_policy is not None and approved_policy != policy_digest:
        raise HandoffError("Frozen recommendation policy SHA-256 differs from the saved preflight")
    results = {
        scenario: outcome(lambda: run_entry(scenario, entries[scenario], path.parent, policy, CHECKERS[scenario],
                                            checked_digest=approved_digests.get(scenario)))
        for scenario in CHECKERS if scenario in entries
    }
    report = {
        "status": combined_status(results, "rosters_checked"),
        "plan_sha256": plan_digest, "policy_sha256": policy_digest, "scenarios": results,
        "checked_scenarios": sum(report["status"] == "roster_checked" for report in results.values()),
        "reserved_test": "locked",
    }
    if expected_preflight_sha256 is not None:
        report["expected_preflight_sha256"] = expected_preflight_sha256
    if approved_digests:
        report["expected_preflight_policy_sha256"] = approved_policy
        report["expected_preflight_manifest_sha256"] = approved_digests
    if previous is not None:
        report["preflight_comparison"] = compare_preflight_versions(
            plan_digest, policy_digest, results, previous, entries=entries, directory=path.parent, pinned=pinned,
        )
    if score:
        scored = score_preflighted_rosters(entries, results, path.parent, policy)
        report.update(status=combined_status({**results, **scored}, "scores_completed"), score_results=scored,
                      scored_scenarios=sum(result["status"] == "scored" for result in scored.values()))
    return report


def plan_summary(report):
    """Separate receipt, scoring and adoption status for each requested scenario."""
    scoring = "score_results" in report
    scenarios = {}
    for name, roster in report["scenarios"].items():
        entry = scenarios[name] = {"preflight_status": roster["status"]}
        if roster["status"] != "roster_checked":
            entry.update(scoring_status="not_preflighted" if scoring else "not_requested")
            continue
        entry.update(archived_roster_counts(name, roster))
        entry["manifest_sha256"] = roster["manifest_sha256"]
        if not scoring:
            entry["scoring_status"] = "not_requested"
            continue
        result = report["score_results"][name]
        entry["scoring_status"] = result["status"]
        if result["status"] != "scored":
            continue
        if not roster["scorable_queries"]:
            entry.update(gained_hits=None, lost_hits=None, net_hits=None, failed_gates=None, adoption_gates_met=None)
            continue
        gates = result["gates"]
        changes = result["paired_first_hit_changes"]
        entry.update(
            gained_hits=changes["gain"], lost_hits=changes["loss"],
            net_hits=changes["gain"] - changes["loss"],
            failed_gates=[key for key, passed in gates.items() if not passed] if gates is not None else None,
            adoption_gates_met=result["adoption_gates_met"],
        )
    meta = {key: report[key] for key in (
        "status", "plan_sha256", "policy_sha256", "checked_scenarios", "reserved_test",
        "expected_preflight_sha256", "preflight_comparison", "preflight_save", "reason",
    ) if key in report}
    return {**meta, "report_scope": "plan_summary", "scored_scenarios": report.get("scored_scenarios", 0),
            "scenarios": scenarios}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--plan", type=Path)
    source.add_argument("--check-preflight", type=Path, metavar="FILE",
                        help="Check an archived preflight and its counts without the live plan or rosters")
    source.add_argument("--check-training", action="store_true", help="Check frozen browse, cart and purchase training")
    parser.add_argument("--score", action="store_true", help="Score the rosters that pass preflight")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--summary", action="store_true",
                        help="With --plan, show scenario status, query counts and any scoring gaps")
    view.add_argument("--markdown", action="store_true",
                      help="Print a Traditional Chinese overview for a plan or saved preflight")
    receipt = parser.add_mutually_exclusive_group()
    receipt.add_argument("--save-preflight", type=Path, metavar="FILE",
                         help="Save a successful preflight to a new JSON file without scoring")
    receipt.add_argument("--expect-preflight", type=Path,
                         help="Require the plan, roster and recorded policy fingerprints from a saved preflight")
    receipt.add_argument("--compare-preflight", type=Path, help="Report roster revisions relative to a saved preflight")
    parser.add_argument("--expect-preflight-sha256", help="Pin all saved preflight bytes for checking or scoring")
    args = parser.parse_args()
    render = review_plan if args.markdown else None
    if args.markdown and args.check_training:
        parser.error("--markdown requires --plan or --check-preflight")
    if args.summary and args.plan is None:
        parser.error("--summary requires --plan")
    if args.check_preflight is not None:
        if args.score or args.save_preflight or args.expect_preflight or args.compare_preflight:
            parser.error("--check-preflight only accepts --expect-preflight-sha256")
        if args.expect_preflight_sha256 is None:
            parser.error("--check-preflight requires --expect-preflight-sha256")
        return report_cli(partial(check_saved_preflight, expected_sha256=args.expect_preflight_sha256),
                          args.check_preflight, render=render)
    if args.expect_preflight_sha256 is not None and not (args.expect_preflight or args.compare_preflight):
        parser.error("--expect-preflight-sha256 requires --expect-preflight or --compare-preflight")
    if args.check_training:
        if args.score or args.expect_preflight or args.compare_preflight or args.save_preflight:
            parser.error("Scoring and saved preflight options require --plan")
        return report_cli(check_training_artifacts, ROOT)
    if args.score and args.compare_preflight is not None:
        parser.error("--compare-preflight runs a preflight without scoring")
    if args.score and args.save_preflight is not None:
        parser.error("--save-preflight runs a preflight without scoring")

    def check(path):
        report = check_plan(path, score=args.score, expected_preflight=args.expect_preflight,
                            compare_preflight=args.compare_preflight, expected_preflight_sha256=args.expect_preflight_sha256)
        if args.save_preflight is not None:
            if report["status"] != "rosters_checked":
                report["preflight_save"] = {"status": "skipped_unverified"}
            else:
                saved = publish_receipt(args.save_preflight, report, read_preflight_receipt)
                report["preflight_save"] = saved
                if saved["status"] == "failed":
                    report.update(status="mismatch", reason=saved["reason"])
        return plan_summary(report) if args.summary or args.markdown else report

    return report_cli(check, args.plan, render=render)


if __name__ == "__main__":
    raise SystemExit(main())
