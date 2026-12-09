"""Verify that a daily delivery calendar's four reports use the same evidence revisions."""
from __future__ import annotations

import argparse
from pathlib import Path

from scripts.check_daily_approval_handoff import report_cli
from scripts.check_daily_handoff import (
    APPROVAL_MANIFEST, CHECKS, NOTIFICATION_MANIFEST, OUTCOME_MANIFEST, calendar_folders, check_handoff_days,
    combined_status,
)
from scripts.check_daily_notifications import check_notification_days
from scripts.evaluate_daily_handoff_outcomes import evaluate_outcome_days


def bind_day_reports(reports):
    status = combined_status(reports, "checks_completed")
    if status != "checks_completed":
        return {"status": status, "reason": "Resolve incomplete daily checks before binding revisions"}

    inventory = reports["inventory"]["manifests"]
    handoff = reports["handoff"]["checks"]
    outcomes, notifications = reports["outcomes"], reports["notifications"]
    linked_outcomes = notifications["notification_outcomes"]
    verified = {
        APPROVAL_MANIFEST: (
            handoff["approval_roster"]["approval_manifest_sha256"],
            outcomes["approval_manifest_sha256"], notifications["approval_manifest_sha256"],
        ),
        CHECKS["feature_versions"][0]: (handoff["feature_versions"]["manifest_sha256"],),
        CHECKS["historical_event_usage"][0]: (handoff["historical_event_usage"]["manifest_sha256"],),
        CHECKS["frozen_score_delivery"][0]: (
            handoff["frozen_score_delivery"]["score_manifest_sha256"],
            outcomes["score_manifest_sha256"], notifications["score_manifest_sha256"],
        ),
        OUTCOME_MANIFEST: (outcomes["outcome_manifest_sha256"],),
        NOTIFICATION_MANIFEST: (notifications["notification_manifest_sha256"],),
    }
    if linked_outcomes["status"] == "outcomes_matched":
        verified[OUTCOME_MANIFEST] += (linked_outcomes["outcome_manifest_sha256"],)
    conflicts = [name for name, digests in verified.items()
                 if any(digest != inventory[name]["manifest_sha256"] for digest in digests)]
    if conflicts:
        return {"status": "mismatch", "conflicting_manifests": conflicts}
    if linked_outcomes["status"] != "outcomes_matched":
        return {"status": "pending_data", "reason": "Link the mature outcome manifest from the notification receipt"}
    return {"status": "revisions_matched"}


def verify_delivery_calendar(path):
    folders = calendar_folders(path)
    reports = {
        "inventory": check_handoff_days(folders, inventory=True, with_evidence=True),
        "handoff": check_handoff_days(folders),
        "outcomes": evaluate_outcome_days(folders),
        "notifications": check_notification_days(folders),
    }
    binding = {day: bind_day_reports({name: report["days"][day] for name, report in reports.items()})
               for day in reports["inventory"]["days"]}
    return {
        "status": combined_status(binding, "revisions_verified"),
        "verified_days": sum(day["status"] == "revisions_matched" for day in binding.values()),
        "revision_binding": binding, "checks": reports,
        "source_review": "required", "model_applicability": "not_checked",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calendar", type=Path, required=True)
    args = parser.parse_args()
    return report_cli(verify_delivery_calendar, args.calendar)


if __name__ == "__main__":
    raise SystemExit(main())
