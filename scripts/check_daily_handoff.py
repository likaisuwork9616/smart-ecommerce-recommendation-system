"""Run all daily handoff checks for a single approval revision."""
from __future__ import annotations

import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_daily_approval_handoff import (
    HandoffError, PendingData, field, file_descriptor, parse_object, read_bytes, reconcile,
)
from scripts.check_daily_feature_versions import check_versions
from scripts.check_daily_frozen_scores import check_delivery
from scripts.check_daily_historical_events import check_events


CHECKS = {
    "feature_versions": ("feature-versions.json", check_versions),
    "historical_event_usage": ("event-usage.json", check_events),
    "frozen_score_delivery": ("score-delivery.json", check_delivery),
}
EXIT = {"checks_completed": 0, "mismatch": 1, "pending_data": 2}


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


def check_handoff(folder, *, expected_date=None):
    folder = folder.resolve()
    approval = outcome(lambda: reconcile(resolve_manifest(folder, "manifest.json"),
                                          expected_date=expected_date).summary)
    result = {"approval_roster": approval}
    for label, (name, check) in CHECKS.items():
        if approval["status"] == "reconciled":
            result[label] = outcome(lambda: child_check(folder, name, check, approval["approval_manifest_sha256"]))
        else:
            result[label] = {"status": "not_run", "reason": "Wait for approval roster reconciliation"}
    statuses = {value["status"] for value in result.values()}
    if "mismatch" in statuses:
        status = "mismatch"
    elif "pending_data" in statuses:
        status = "pending_data"
    else:
        status = "checks_completed"
    return {"status": status, "checks": result, "source_review": "required",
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
    parser.add_argument("--date", type=business_date, help="Require the declared business date (YYYY-MM-DD)")
    args = parser.parse_args()
    try:
        report = check_handoff(args.directory, expected_date=args.date)
    except (OSError, RuntimeError):
        report = {"status": "mismatch", "reason": "Cannot resolve handoff directory"}
    print(json.dumps(report, indent=2))
    return EXIT[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
