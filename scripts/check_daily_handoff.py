"""Run all daily handoff checks for a single approval revision."""
from __future__ import annotations

import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from stat import S_ISREG

from scripts import check_daily_feature_versions, check_daily_frozen_scores, check_daily_historical_events
from scripts.check_daily_approval_handoff import (
    FILES as APPROVAL_FILES, SCHEMA as APPROVAL_SCHEMA, HandoffError, PendingData, field, file_descriptor,
    parse_object, read_bytes, reconcile,
)


APPROVAL_MANIFEST = "manifest.json"
CHECKS = {
    "feature_versions": ("feature-versions.json", check_daily_feature_versions,
                         check_daily_feature_versions.check_versions),
    "historical_event_usage": ("event-usage.json", check_daily_historical_events,
                               check_daily_historical_events.check_events),
    "frozen_score_delivery": ("score-delivery.json", check_daily_frozen_scores,
                              check_daily_frozen_scores.check_delivery),
}
EXIT = {"inventory_complete": 0, "checks_completed": 0, "mismatch": 1, "pending_data": 2}


def resolve_manifest(folder, name):
    try:
        path = (folder / name).resolve()
    except (OSError, RuntimeError):
        raise HandoffError(f"Cannot resolve {name}") from None
    if path.parent != folder:
        raise HandoffError(f"{name} must stay in the handoff directory")
    return path


def child_check(folder, name, check, approval_digest):
    path = resolve_manifest(folder, name)
    raw = read_bytes(path, name)
    manifest = parse_object(raw, name)
    files = field(manifest, "files", name, dict)
    descriptor = field(files, "approval_manifest", name, dict)
    _, digest = file_descriptor(folder, descriptor, "approval_manifest", ".json")
    if digest != approval_digest:
        raise HandoffError(f"{name} refers to a different approval revision")
    return check(path, expected_digest=sha256(raw).hexdigest())


def outcome(check):
    try:
        return check()
    except PendingData as error:
        return {"status": "pending_data", "reason": str(error)}
    except HandoffError as error:
        return {"status": "mismatch", "reason": str(error)}


def combined_status(results, success):
    statuses = {value["status"] for value in results.values()}
    if "mismatch" in statuses:
        return "mismatch"
    if "pending_data" in statuses:
        return "pending_data"
    return success


def require_regular_file(path, label):
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        raise PendingData(f"Missing file for {label}") from None
    except OSError:
        raise HandoffError(f"Cannot inspect file for {label}") from None
    if not S_ISREG(mode):
        raise HandoffError(f"Expected a regular file for {label}")


def inventory_file(folder, files, label, suffix):
    path, _ = file_descriptor(folder, field(files, label, "files", dict), label, suffix)
    require_regular_file(path, label)
    return {"status": "present"}


def inventory_manifest(folder, name, schema, file_types):
    path = resolve_manifest(folder, name)
    require_regular_file(path, name)
    manifest = parse_object(read_bytes(path, name), name)
    if field(manifest, "schema", name, str) != schema:
        raise HandoffError(f"Unrecognized schema in {name}")
    files = field(manifest, "files", name, dict)
    results = {
        label: outcome(lambda: inventory_file(folder, files, label, suffix))
        for label, suffix in file_types.items()
    }
    return {"status": combined_status(results, "present"), "files": results}


def inventory_handoff(folder):
    folder = folder.resolve()
    manifests = {
        APPROVAL_MANIFEST: outcome(lambda: inventory_manifest(folder, APPROVAL_MANIFEST,
                                                               APPROVAL_SCHEMA, APPROVAL_FILES)),
    }
    for name, module, _ in CHECKS.values():
        manifests[name] = outcome(lambda: inventory_manifest(folder, name, module.SCHEMA, module.FILES))
    return {"status": combined_status(manifests, "inventory_complete"), "manifests": manifests}


def check_handoff(folder, *, expected_date=None):
    folder = folder.resolve()
    approval = outcome(lambda: reconcile(resolve_manifest(folder, APPROVAL_MANIFEST),
                                         expected_date=expected_date).summary)
    result = {"approval_roster": approval}
    for label, (name, _, check) in CHECKS.items():
        if approval["status"] == "reconciled":
            result[label] = outcome(lambda: child_check(folder, name, check, approval["approval_manifest_sha256"]))
        else:
            result[label] = {"status": "not_run", "reason": "Wait for approval roster reconciliation"}
    return {"status": combined_status(result, "checks_completed"), "checks": result, "source_review": "required",
            "model_applicability": "not_checked", "notification_delivery": "not_checked"}


def business_date(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        parsed = None
    if parsed is None or value != parsed.isoformat():
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD for the expected business date")
    return parsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--date", type=business_date, help="Require the declared business date (YYYY-MM-DD)")
    mode.add_argument("--inventory", action="store_true", help="List every missing manifest and referenced file")
    args = parser.parse_args()
    try:
        if args.inventory:
            report = inventory_handoff(args.directory)
        else:
            report = check_handoff(args.directory, expected_date=args.date)
    except (OSError, RuntimeError):
        report = {"status": "mismatch", "reason": "Cannot resolve handoff directory"}
    print(json.dumps(report, indent=2))
    return EXIT[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
