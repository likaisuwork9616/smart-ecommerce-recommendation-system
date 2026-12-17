"""Check one daily approval revision or a calendar of daily handoffs."""
from __future__ import annotations

import argparse
from calendar import monthrange
from collections import Counter
from datetime import date, datetime
from hashlib import file_digest, sha256
from itertools import groupby, pairwise
import json
from pathlib import Path
from stat import S_ISREG

from scripts import check_daily_feature_versions, check_daily_frozen_scores, check_daily_historical_events
from scripts.check_daily_approval_handoff import (
    FILES as APPROVAL_FILES, SCHEMA as APPROVAL_SCHEMA, HandoffError, PendingData, combined_status,
    conflicting_file_roles, duration_summary, field, file_descriptor, outcome, parse_object, read_bytes, reconcile,
)


def check_frozen_scores(path, *, approved_day, verified_inputs):
    checked = check_daily_frozen_scores.verify_delivery(path, approved_day=approved_day, verified_inputs=verified_inputs)
    return {**checked.summary, "score_manifest_sha256": checked.manifest_sha256}


APPROVAL_MANIFEST = "manifest.json"
OUTCOME_MANIFEST = "outcome-manifest.json"
NOTIFICATION_MANIFEST = "notification-manifest.json"
REFERENCED_REVISIONS = {"approval_manifest": "approval", "score_delivery": "score", "outcome_manifest": "outcome"}
CHECKS = {
    "feature_versions": ("feature-versions.json", check_daily_feature_versions,
                         check_daily_feature_versions.check_versions),
    "historical_event_usage": ("event-usage.json", check_daily_historical_events,
                               check_daily_historical_events.check_events),
    "frozen_score_delivery": ("score-delivery.json", check_daily_frozen_scores, check_frozen_scores),
}
EXIT = {"inventory_complete": 0, "checks_completed": 0, "mismatch": 1, "pending_data": 2}
INVENTORY_PROBLEMS = {"mismatch", "pending_data"}


def resolve_manifest(folder, name):
    try:
        path = (folder / name).resolve()
    except (OSError, RuntimeError):
        raise HandoffError(f"Cannot resolve {name}") from None
    if path.parent != folder:
        raise HandoffError(f"{name} must stay in the handoff directory")
    return path


def require_regular_file(path, label):
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        raise PendingData(f"Missing file for {label}") from None
    except OSError:
        raise HandoffError(f"Cannot inspect file for {label}") from None
    if not S_ISREG(mode):
        raise HandoffError(f"Expected a regular file for {label}")


def verify_payload_digest(path, label, expected):
    try:
        with path.open("rb") as stream:
            observed = file_digest(stream, "sha256").hexdigest()
    except FileNotFoundError:
        raise PendingData(f"Missing file for {label}") from None
    except OSError:
        raise HandoffError(f"Cannot read file for {label}") from None
    if observed != expected:
        raise HandoffError(f"SHA-256 mismatch in {label}")


def inventory_file(folder, files, label, suffix, revision_digests, *, verify_payloads):
    path, digest = file_descriptor(folder, field(files, label, "files", dict), label, suffix)

    def check():
        require_regular_file(path, label)
        if label in REFERENCED_REVISIONS:
            expected = revision_digests.get(label)
            if expected is not None and digest != expected:
                raise HandoffError(f"Evidence refers to a different {REFERENCED_REVISIONS[label]} revision")
        if verify_payloads or label in REFERENCED_REVISIONS:
            verify_payload_digest(path, label, digest)
        return {"status": "present", **({"sha256_verified": True} if verify_payloads else {})}

    return {"path": path, **outcome(check)}


def inventory_business_date(manifest, expected_date):
    value = field(field(manifest, "day", "manifest", dict), "date", "day", str)
    try:
        declared_date = business_date(value)
    except argparse.ArgumentTypeError as error:
        raise HandoffError(f"Approval manifest: {error}") from None
    if declared_date != expected_date:
        raise HandoffError(f"Expected business date {expected_date.isoformat()}, received {declared_date.isoformat()}")
    return {"status": "matched", "date": declared_date.isoformat()}


def inventory_score_binding(manifest, observed_inputs):
    binding = check_daily_frozen_scores.input_binding(manifest, observed_inputs)
    if binding == "pending_checks":
        missing = [name for name in check_daily_frozen_scores.INPUT_MANIFESTS if name not in observed_inputs]
        return {"status": "pending_data", "missing_manifests": missing}
    return {"status": "matched" if binding == "verified" else binding}


def inventory_manifest(folder, name, schema, file_types, *, expected_date=None, revision_digests=None,
                       score_inputs=None, optional_files=None, verify_payloads=False):
    path = resolve_manifest(folder, name)
    require_regular_file(path, name)
    raw = read_bytes(path, name)
    manifest = parse_object(raw, name)
    if field(manifest, "schema", name, str) != schema:
        raise HandoffError(f"Unrecognized schema in {name}")
    files = field(manifest, "files", name, dict)
    declared_types = {**file_types, **{label: suffix for label, suffix in (optional_files or {}).items()
                                     if label in files}}
    results = {
        label: outcome(lambda: inventory_file(folder, files, label, suffix, revision_digests or {},
                                              verify_payloads=verify_payloads))
        for label, suffix in declared_types.items()
    }
    checks = {}
    paths = {}
    for label, result in results.items():
        resolved_path = result.pop("path", None)
        if resolved_path is not None:
            paths[label] = resolved_path
    conflicts = conflicting_file_roles(path, paths)
    if conflicts:
        checks["file_roles"] = {"status": "mismatch", "conflicting_roles": conflicts,
                                "reason": "Each evidence role must have a separate file"}
    if expected_date is not None:
        checks["business_date"] = outcome(lambda: inventory_business_date(manifest, expected_date))
    if score_inputs is not None:
        checks["input_manifest_binding"] = outcome(lambda: inventory_score_binding(manifest, score_inputs))
    return {"status": combined_status({**results, **checks}, "present"), "files": results,
            "manifest_sha256": sha256(raw).hexdigest(), **checks}


def inventory_handoff(folder, *, expected_date=None, with_evidence=False, verify_payloads=False):
    try:
        folder = folder.resolve()
    except (OSError, RuntimeError):
        return {"status": "mismatch", "reason": "Cannot resolve handoff directory"}
    manifests = {
        APPROVAL_MANIFEST: outcome(lambda: inventory_manifest(folder, APPROVAL_MANIFEST,
                                                               APPROVAL_SCHEMA, APPROVAL_FILES,
                                                               expected_date=expected_date,
                                                               verify_payloads=verify_payloads)),
    }
    revisions = {"approval_manifest": manifests[APPROVAL_MANIFEST].get("manifest_sha256")}
    for label, (name, module, _) in CHECKS.items():
        score_inputs = None
        if label == "frozen_score_delivery":
            inputs = {key: manifests[CHECKS[key][0]] for key in check_daily_frozen_scores.INPUT_MANIFESTS}
            score_inputs = {key: report["manifest_sha256"] for key, report in inputs.items()
                            if "manifest_sha256" in report}
        manifests[name] = outcome(lambda: inventory_manifest(folder, name, module.SCHEMA, module.FILES,
                                                             revision_digests=revisions, score_inputs=score_inputs,
                                                             verify_payloads=verify_payloads))
    if with_evidence:
        # The receipt validators also use the calendar helpers in this module.
        from scripts import check_daily_notifications, evaluate_daily_handoff_outcomes

        score = manifests[CHECKS["frozen_score_delivery"][0]]
        revisions["score_delivery"] = score.get("manifest_sha256")
        manifests[OUTCOME_MANIFEST] = outcome(lambda: inventory_manifest(
            folder, OUTCOME_MANIFEST, evaluate_daily_handoff_outcomes.SCHEMA, evaluate_daily_handoff_outcomes.FILES,
            revision_digests=revisions, verify_payloads=verify_payloads,
        ))
        revisions["outcome_manifest"] = manifests[OUTCOME_MANIFEST].get("manifest_sha256")
        manifests[NOTIFICATION_MANIFEST] = outcome(lambda: inventory_manifest(
            folder, NOTIFICATION_MANIFEST, check_daily_notifications.SCHEMA, check_daily_notifications.FILES,
            revision_digests=revisions, optional_files={"outcome_manifest": ".json"}, verify_payloads=verify_payloads,
        ))
    report = {"status": combined_status(manifests, "inventory_complete"), "manifests": manifests}
    if verify_payloads:
        report["file_references_verified_sha256"] = sum(
            file.get("sha256_verified", False)
            for manifest in manifests.values() for file in manifest.get("files", {}).values()
        )
    return report


def inspect_handoff(folder, expected_date):
    try:
        folder = folder.resolve()
    except (OSError, RuntimeError):
        return {"status": "mismatch", "reason": "Cannot resolve handoff directory"}, None
    approved_day = None

    def check_approval():
        nonlocal approved_day
        approved_day = reconcile(resolve_manifest(folder, APPROVAL_MANIFEST), expected_date=expected_date)
        return approved_day.summary

    result = {"approval_roster": outcome(check_approval)}
    for label, (name, _, check) in CHECKS.items():
        if approved_day is not None:
            kwargs = {"approved_day": approved_day}
            if label == "frozen_score_delivery":
                kwargs["verified_inputs"] = {key: result[key]["manifest_sha256"]
                                             for key in check_daily_frozen_scores.INPUT_MANIFESTS
                                             if "manifest_sha256" in result[key]}
            result[label] = outcome(lambda: check(resolve_manifest(folder, name), **kwargs))
        else:
            result[label] = {"status": "not_run", "reason": "Wait for approval roster reconciliation"}
    report = {"status": combined_status(result, "checks_completed"), "checks": result, "source_review": "required",
              "model_applicability": "not_checked", "notification_delivery": "not_checked"}
    return report, approved_day


def check_handoff(folder, *, expected_date=None):
    return inspect_handoff(folder, expected_date)[0]


def business_date(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        parsed = None
    if parsed is None or value != parsed.isoformat():
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD for the expected business date")
    return parsed


def summarize_approval_timing(days):
    approvals = {date: day.get("checks", {}).get("approval_roster", {}) for date, day in days.items()}
    checked = {date: approval for date, approval in approvals.items() if approval.get("status") == "reconciled"}
    if not checked:
        return {"status": "no_reconciled_rosters", "checked_days": 0}
    scope_dates = calendar_reference_groups({date: approval["approval_scope_sha256"]
                                              for date, approval in checked.items()})
    if len(scope_dates) > 1:
        return {"status": "different_approval_scopes", "checked_days": len(checked),
                "approval_scope_date_groups": scope_dates}

    timings = [approval["roster_timing"] for approval in checked.values()]
    freeze_seconds = [timing["day_end_to_roster_freeze_seconds"] for timing in timings]
    limits = {"close_signal": 0, "last_partition": 0, "simultaneous": 0}
    for timing in timings:
        close = datetime.fromisoformat(timing["close_queryable_at_utc"])
        partition = datetime.fromisoformat(timing["last_partition_queryable_at_utc"])
        if close == partition:
            limits["simultaneous"] += 1
        else:
            limits["close_signal" if close > partition else "last_partition"] += 1
    return {"status": "summarized", "checked_days": len(checked), "last_approval_evidence": limits,
            "day_end_to_roster_freeze_seconds": duration_summary(freeze_seconds)}


def summarize_score_timing(days):
    timings = []
    scopes = set()
    missing_clock_dates = []
    prerequisite_dates = {name: [] for name in ("roster_freeze", "scores_queryable", "simultaneous")}
    for day, report in days.items():
        checks = report.get("checks", {})
        delivery = checks.get("frozen_score_delivery", {})
        if delivery.get("status") != "delivery_verified":
            continue
        timing = delivery["score_timing"]
        if timing["status"] != "receipt_clocks_checked":
            missing_clock_dates.append(day)
            continue
        timings.append(timing)
        scopes.add(checks["approval_roster"]["approval_scope_sha256"])
        prerequisite_dates[timing["last_prerequisite"]].append(day)

    coverage = {"checked_days": len(timings), "verified_score_days": len(timings) + len(missing_clock_dates),
                "missing_score_clock_dates": missing_clock_dates, "last_prerequisite_dates": prerequisite_dates}
    if not timings:
        return {"status": "no_score_timings", **coverage}
    if len(scopes) != 1:
        return {"status": "different_approval_scopes", **coverage}
    fields = ("day_end_to_roster_and_scores_ready_seconds", "roster_freeze_to_ready_seconds")
    return {"status": "summarized", **coverage,
            "last_prerequisite": {name: len(dates) for name, dates in prerequisite_dates.items()},
            **{name: duration_summary([row[name] for row in timings]) for name in fields}}


def summarize_model_consistency(complete):
    checked_days = len(complete)
    if checked_days < 2:
        return {"status": "insufficient_days", "checked_days": checked_days}
    scopes = {checks["approval_roster"]["approval_scope_sha256"] for checks in complete.values()}
    if len(scopes) != 1:
        return {"status": "different_approval_scopes", "checked_days": checked_days}

    by_run = {key: {} for key in check_daily_frozen_scores.RUNS}
    for day, checks in complete.items():
        for run in checks["frozen_score_delivery"]["runs"]:
            by_run[run["version"], run["seed"]][day] = run["model_identity_sha256"]
    changes = []
    for (version, seed), models in by_run.items():
        date_groups = calendar_reference_groups(models)
        if len(date_groups) > 1:
            changes.append({"version": version, "seed": seed, "distinct_models": len(date_groups),
                            "model_date_groups": date_groups})
    return {"status": "models_changed" if changes else "same_models", "checked_days": checked_days,
            "changed_runs": changes}


def calendar_folders(path):
    return read_handoff_calendar(path)[0]


def read_handoff_calendar(path):
    raw = read_bytes(path, "calendar")
    plan = parse_object(raw, "calendar")
    entries = field(plan, "days", "calendar", list)
    if not entries:
        raise HandoffError("The calendar must include at least one business date")
    folders = {}
    for index, entry in enumerate(entries, start=1):
        label = f"calendar entry {index}"
        value = field(entry, "date", label, str)
        try:
            day = business_date(value)
        except argparse.ArgumentTypeError as error:
            raise HandoffError(f"{label}: {error}") from None
        if day in folders:
            raise HandoffError(f"Duplicate business date {value} in the calendar")
        directory = field(entry, "directory", label, str)
        if "\x00" in directory:
            raise HandoffError(f"{label}.directory must not contain a NUL character")
        folders[day] = path.parent / directory
    return folders, sha256(raw).hexdigest()


def calendar_manifest(folder, name):
    try:
        folder = folder.resolve()
    except (OSError, RuntimeError):
        raise HandoffError("Cannot resolve the handoff directory") from None
    return resolve_manifest(folder, name)


def calendar_scope_status(approvals):
    if len({row["approval_scope_sha256"] for row in approvals}) != 1:
        return "different_approval_scopes"
    windows = [(datetime.fromisoformat(row["day"]["start_utc"]), datetime.fromisoformat(row["day"]["end_utc"]))
               for row in approvals]
    if any(previous[1] > current[0] for previous, current in pairwise(windows)):
        return "overlapping_business_days"
    return "complete"


def calendar_reference_groups(references):
    by_reference = {}
    for day, reference in sorted(references.items()):
        by_reference.setdefault(reference, []).append(day)
    return list(by_reference.values())


def date_ranges(dates):
    """Group consecutive business dates, without expanding gaps between them."""
    ranges = []
    for _, group in groupby(enumerate(sorted(dates)), key=lambda item: item[1].toordinal() - item[0]):
        days = [day for _, day in group]
        ranges.append({"start": days[0].isoformat(), "end": days[-1].isoformat(), "days": len(days)})
    return ranges


def calendar_coverage(folders, *, expected_range=None):
    """Compare listed dates with their calendar months or an explicit inclusive window."""
    dates = sorted(folders)
    if expected_range is None:
        start = dates[0].replace(day=1)
        end = dates[-1].replace(day=monthrange(dates[-1].year, dates[-1].month)[1])
    else:
        start, end = expected_range
        if start > end:
            raise HandoffError("The expected date range must start on or before its end")
        outside = [day for day in dates if not start <= day <= end]
        dates = [day for day in dates if start <= day <= end]
    # Ordinal sentinels keep this bounded even for sparse calendars and date.min/date.max.
    points = [start.toordinal() - 1, *(day.toordinal() for day in dates), end.toordinal() + 1]
    gaps = [{"start": date.fromordinal(a + 1).isoformat(), "end": date.fromordinal(b - 1).isoformat(),
             "days": b - a - 1} for a, b in pairwise(points) if b > a + 1]
    result = {"start": start.isoformat(), "end": end.isoformat(), "listed_days": len(dates),
              "unlisted_days": sum(row["days"] for row in gaps), "unlisted_ranges": gaps}
    if expected_range is not None:
        result.update(unexpected_days=len(outside), unexpected_ranges=date_ranges(outside),
                      status="mismatch" if gaps or outside else "matched")
    return result


def check_calendar(path, *, inventory=False, with_evidence=False, verify_payloads=False):
    folders = calendar_folders(path)
    report = check_handoff_days(folders, inventory=inventory, with_evidence=with_evidence,
                                verify_payloads=verify_payloads)
    return {**report, "calendar_coverage": calendar_coverage(folders)}


def check_handoff_days(folders, *, inventory=False, with_evidence=False, verify_payloads=False):
    if inventory:
        days = {day.isoformat(): inventory_handoff(folder, expected_date=day, with_evidence=with_evidence,
                                                 verify_payloads=verify_payloads)
                for day, folder in sorted(folders.items())}
        report = {"status": combined_status(days, "inventory_complete"), "days": days,
                  "days_with_all_files": sum(day["status"] == "inventory_complete" for day in days.values())}
        if verify_payloads:
            report["file_references_verified_sha256"] = sum(
                day.get("file_references_verified_sha256", 0) for day in days.values()
            )
        return report

    days = {}
    order_days = Counter()
    for day, folder in sorted(folders.items()):
        report, approval = inspect_handoff(folder, day)
        days[day.isoformat()] = report
        if report["status"] == "checks_completed":
            order_days.update(approval.order_clocks.keys())
    status = combined_status(days, "checks_completed")
    complete = {day: report["checks"] for day, report in days.items() if report["status"] == "checks_completed"}
    totals = None
    order_overlap = None
    totals_status = "incomplete_day_checks"
    if status == "checks_completed":
        approvals = [checks["approval_roster"] for checks in complete.values()]
        totals_status = calendar_scope_status(approvals)
        if totals_status == "complete":
            totals = {"eligible_orders": sum(row["eligible_orders"] for row in approvals),
                      "capacity_per_run": sum(checks["frozen_score_delivery"]["daily_capacity_per_run"]
                                              for checks in complete.values())}
            order_overlap = {"unique_eligible_orders": len(order_days),
                             "orders_eligible_on_multiple_days": sum(count > 1 for count in order_days.values())}
    return {"status": status, "days": days, "completed_days": len(complete), "totals_status": totals_status,
            "totals": totals, "order_overlap": order_overlap, "approval_timing": summarize_approval_timing(days),
            "score_timing": summarize_score_timing(days), "model_consistency": summarize_model_consistency(complete),
            "source_review": "required",
            "model_applicability": "not_checked", "notification_delivery": "not_checked"}


def inventory_problems(report):
    if "days" in report:
        days = report["days"]
        return {**report, "checked_days": len(days),
                "days": {date: inventory_problems(day) for date, day in days.items()
                         if day["status"] in INVENTORY_PROBLEMS}}
    if "manifests" not in report:
        return report
    manifests = {}
    for name, manifest in report["manifests"].items():
        if manifest["status"] not in INVENTORY_PROBLEMS:
            continue
        entry = {key: value for key, value in manifest.items() if key != "files"
                 and (not isinstance(value, dict) or value.get("status") in INVENTORY_PROBLEMS)}
        files = {label: row for label, row in manifest.get("files", {}).items() if row["status"] in INVENTORY_PROBLEMS}
        if files:
            entry["files"] = files
        manifests[name] = entry
    return {**report, "manifests": manifests}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--directory", type=Path, help="Folder for one daily handoff")
    source.add_argument("--calendar", type=Path, help="JSON list of expected days and their handoff folders")
    parser.add_argument("--date", type=business_date, help="Require the declared business date (YYYY-MM-DD)")
    parser.add_argument("--inventory", action="store_true", help="List every missing manifest and referenced file")
    parser.add_argument("--with-evidence", action="store_true",
                        help="Include mature outcomes and notification receipts in the inventory")
    parser.add_argument("--verify-payloads", action="store_true",
                        help="Check the SHA-256 of referenced files during inventory")
    parser.add_argument("--problems-only", action="store_true",
                        help="List only inventory dates, manifests and fields that need attention")
    args = parser.parse_args()
    if args.calendar and args.date is not None:
        parser.error('--calendar supplies its own dates')
    if args.with_evidence and not args.inventory:
        parser.error("--with-evidence requires --inventory")
    if args.verify_payloads and not args.inventory:
        parser.error("--verify-payloads requires --inventory")
    if args.problems_only and not args.inventory:
        parser.error("--problems-only requires --inventory")
    try:
        if args.calendar:
            report = outcome(lambda: check_calendar(args.calendar, inventory=args.inventory,
                                                     with_evidence=args.with_evidence,
                                                     verify_payloads=args.verify_payloads))
        elif args.inventory:
            report = inventory_handoff(args.directory, expected_date=args.date, with_evidence=args.with_evidence,
                                       verify_payloads=args.verify_payloads)
        else:
            report = check_handoff(args.directory, expected_date=args.date)
    except (OSError, RuntimeError):
        report = {"status": "mismatch", "reason": "Cannot resolve handoff directory"}
    if args.problems_only:
        report = inventory_problems(report)
    print(json.dumps(report, indent=2))
    return EXIT[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
