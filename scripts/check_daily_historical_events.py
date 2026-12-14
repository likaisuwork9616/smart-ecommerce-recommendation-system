"""Check the original clocks of historical event revisions used at order approval."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from scripts.check_daily_approval_handoff import (
    HandoffError, PendingData, conflicting_file_roles, field, file_descriptor, ordered_clock, packet_records, parse_object,
    read_bytes, reconcile_reference, report_cli, timestamp,
)
from scripts.check_daily_feature_versions import end_time, identity_text


SCHEMA = "daily_historical_event_usage_v1"
FILES = {"approval_manifest": ".json", "event_revisions": ".jsonl", "used_events": ".jsonl"}


@dataclass(frozen=True)
class HistoricalRevision:
    version: str
    occurred_at: datetime
    queryable_at: datetime
    available_to: datetime | None
    state: str

    def known_before(self, when):
        return self.queryable_at < when and (self.available_to is None or when <= self.available_to)


def read_revisions(records):
    history = defaultdict(dict)
    for where, row in records:
        event, version, state = (field(row, name, where, str) for name in ("event_id", "revision", "state"))
        occurred = timestamp(row, "occurred_at", where)
        # Keep the source clock distinct from the receiver's persisted and queryable clocks.
        timestamp(row, "source_committed_at", where)
        _, queryable = ordered_clock(row, where, ("received_at", "persisted_at", "queryable_at"))
        until = end_time(row, "available_to", where)
        if state not in {"active", "withdrawn"} or version in history[event]:
            raise HandoffError(f"Unknown state or duplicate historical revision in {where}")
        if until is not None and until <= queryable:
            raise HandoffError(f"Invalid historical revision availability interval in {where}")
        history[event][version] = HistoricalRevision(version, occurred, queryable, until, state)
    return history


def check_usage(records, order_clocks, history):
    orders = set()
    used = set()
    checked = 0
    orders_with_events = 0
    for where, row in records:
        order = field(row, "order_id", where, str)
        when = timestamp(row, "prediction_time", where)
        keys = field(row, "events", where, list)
        if order in orders or order_clocks.get(order) != when:
            raise HandoffError(f"Unknown order, duplicate or different approval clock in {where}")
        orders.add(order)
        orders_with_events += bool(keys)
        used_in_order = set()
        for key in keys:
            if not isinstance(key, list) or len(key) != 2 or not all(map(identity_text, key)):
                raise HandoffError(f"Invalid historical event key in {where}")
            event, revision = key
            if event in used_in_order:
                raise HandoffError(f"A historical event is used more than once in {where}")
            used_in_order.add(event)
            versions = history.get(event)
            if not versions or revision not in versions:
                raise PendingData(f"Missing original historical revision receipt in {where}")
            visible = [version for version in versions.values() if version.known_before(when)]
            if (len(visible) != 1 or visible[0].version != revision or visible[0].state != "active"
                    or visible[0].occurred_at >= when):
                raise HandoffError(f"Expected the unique active revision that occurred and was queryable before approval in {where}")
            checked += 1
            used.add((event, revision))
    if orders != order_clocks.keys():
        raise PendingData("Historical event usage does not cover every reconciled order")
    return checked, len(used), orders_with_events


def check_events(manifest_path, *, expected_digest=None, approved_day=None):
    manifest_path = manifest_path.resolve()
    raw = read_bytes(manifest_path, "event usage manifest", expected_digest)
    manifest = parse_object(raw, "event usage manifest")
    if field(manifest, "schema", "manifest", str) != SCHEMA:
        raise HandoffError("Unrecognized historical event usage schema")
    for name in ("event_source_ref", "original_clock_ref", "revision_semantics_ref", "event_usage_ref"):
        field(manifest, name, "manifest", str)
    files = field(manifest, "files", "manifest", dict)
    descriptors = {
        label: file_descriptor(manifest_path.parent, field(files, label, "files", dict), label, suffix)
        for label, suffix in FILES.items()
    }
    if conflicting_file_roles(manifest_path, {label: path for label, (path, _) in descriptors.items()}):
        raise HandoffError("Each historical evidence role must have a separate file")
    roster_path, roster_digest = descriptors["approval_manifest"]
    approved = reconcile_reference(roster_path, roster_digest, approved_day)
    history = read_revisions(packet_records(*descriptors["event_revisions"], "event_revisions"))
    records = packet_records(*descriptors["used_events"], "used_events")
    checked, distinct, orders_with_events = check_usage(records, approved.order_clocks, history)
    return {
        "schema": SCHEMA, "status": "event_uses_verified", "manifest_sha256": sha256(raw).hexdigest(),
        "approval_roster": approved.summary["status"],
        "eligible_orders": len(approved.order_clocks), "checked_uses": checked, "distinct_revisions_used": distinct,
        "reported_event_usage": {"orders_with_events": orders_with_events,
                                 "orders_without_events": len(approved.order_clocks) - orders_with_events},
        "source_review": "required", "actual_event_capture_rate": None,
        "history_window_completeness": "not_checked", "model_applicability": "not_checked",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    return report_cli(check_events, args.manifest)


if __name__ == "__main__":
    raise SystemExit(main())
