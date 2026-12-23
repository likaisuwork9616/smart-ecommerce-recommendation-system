"""Reconcile the upstream close and local approval ledger for one frozen day."""
from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory
from types import MappingProxyType
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


SCHEMA = "daily_approval_handoff_v1"
RECEIPTS = ("upstream_close", "local_ingestion")
FILES = {"upstream_close": ".json", "local_ingestion": ".json",
         "upstream_approvals": ".jsonl", "local_approvals": ".jsonl"}
SOURCE_FIELDS = ("system", "scope", "schema_version", "snapshot", "eligibility_rule", "identity_mapping")
DISPOSITIONS = ("eligible", "ineligible", "superseded", "quarantined")
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:[0-5]\d)", re.ASCII)


class HandoffError(ValueError):
    pass


class PendingData(HandoffError):
    pass


def field(record, name, where, expected):
    label = f"{where}.{name}"
    if not isinstance(record, dict):
        raise HandoffError(f"{where} must be an object")
    value = record.get(name)
    if value is None:
        raise PendingData(f"Missing {label}")
    if type(value) is not expected:
        raise HandoffError(f"Invalid type for {label}")
    if expected is str and (not value or value != value.strip()):
        raise HandoffError(f"Expected nonempty text without outer whitespace for {label}")
    return value


def timestamp(record, name, where):
    value = field(record, name, where, str)
    if not STAMP.fullmatch(value) or value.endswith("-00:00"):
        raise HandoffError(f"{where}.{name} requires RFC 3339 with a known UTC offset and at most six fractional digits")
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise HandoffError(f"Invalid timestamp for {where}.{name}") from None


def duration_summary(seconds):
    return {"minimum": min(seconds, default=None), "median": median(seconds) if seconds else None,
            "maximum": max(seconds, default=None)}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def reject_json_constant(_):
    raise ValueError("Nonfinite JSON number")


def finite_float(token):
    number = float(token)
    if not isfinite(number):
        reject_json_constant(token)
    return number


def load_handoff_json(raw):
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_json_constant,
                      parse_float=finite_float)


def parse_object(raw, label):
    try:
        parsed = load_handoff_json(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise HandoffError(f"Malformed JSON in {label}") from None
    if not isinstance(parsed, dict):
        raise HandoffError(f"{label} must be a JSON object")
    return parsed


def read_bytes(path, label, digest=None):
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise PendingData(f"Missing file for {label}") from None
    except OSError:
        raise HandoffError(f"Cannot read file for {label}") from None
    if digest is not None and sha256(raw).hexdigest() != digest:
        raise HandoffError(f"SHA-256 mismatch in {label}")
    return raw


def read_object(path, label, digest=None):
    return parse_object(read_bytes(path, label, digest), label)


def publish_checked_bytes(path, data, validate, *, staged_name):
    """Expose a single validated file, never replacing a destination created by another writer."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent, prefix=".receipt-") as folder:
        staged = Path(folder) / staged_name
        staged.write_bytes(data)
        validate(staged)
        path.hardlink_to(staged)


def publish_receipt(path, report, validate):
    """Read back a staged JSON receipt before exposing it without replacing any existing file."""
    data = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8")
    try:
        publish_checked_bytes(path, data, validate, staged_name="receipt.json")
    except FileExistsError:
        return {"status": "failed", "reason": "Receipt already exists. Choose a new path"}
    except OSError:
        return {"status": "failed", "reason": "Cannot publish receipt. Check directory access and hard-link support"}
    return {"status": "saved", "bytes": len(data), "sha256": sha256(data).hexdigest()}


def file_descriptor(root, descriptor, label, suffix):
    name = field(descriptor, "file", label, str)
    digest = field(descriptor, "sha256", label, str)
    if re.search(r'[/\\:\x00-\x1f<>"|?*]', name) or Path(name).suffix != suffix:
        raise HandoffError(f"Use a {suffix} basename for {label}")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise HandoffError(f"Expected lowercase SHA-256 for {label}")
    try:
        path = (root / name).resolve()
    except (OSError, RuntimeError):
        raise HandoffError(f"Cannot resolve file for {label}") from None
    if path.parent != root:
        raise HandoffError(f"File for {label} must stay in the handoff directory")
    return path, digest


def conflicting_file_roles(manifest, paths):
    identities = {}
    groups = {}
    for role, path in (("manifest", manifest), *paths.items()):
        if path not in identities:
            identity = path
            try:
                stat = path.stat()
                if stat.st_ino:
                    identity = (stat.st_dev, stat.st_ino)
            except OSError:
                pass  # Let the role-specific check report missing or unreadable files.
            identities[path] = identity
        groups.setdefault(identities[path], []).append(role)
    return [roles for roles in groups.values() if len(roles) > 1]


def packet_records(path, expected_digest, label):
    digest = sha256()
    try:
        with path.open("rb") as stream:
            for line_number, raw in enumerate(stream, 1):
                digest.update(raw)
                where = f"{label} row {line_number}"
                yield where, parse_object(raw, where)
    except FileNotFoundError:
        raise PendingData(f"Missing file for {label}") from None
    except OSError:
        raise HandoffError(f"Cannot read file for {label}") from None
    if digest.hexdigest() != expected_digest:
        raise HandoffError(f"SHA-256 mismatch in {label}")


@dataclass(frozen=True)
class ApprovalDay:
    date: date
    start: datetime
    end: datetime
    batch: str
    revision: str

    @classmethod
    def from_record(cls, record):
        value = field(record, "date", "day", str)
        zone_name = field(record, "timezone", "day", str)
        batch = field(record, "batch", "day", str)
        revision = field(record, "revision", "day", str)
        start, end = (timestamp(record, name, "day") for name in ("start", "end"))
        try:
            day = date.fromisoformat(value)
            zone = ZoneInfo(zone_name)
            local_days = start.astimezone(zone).date(), end.astimezone(zone).date()
            expected_days = day, day + timedelta(days=1)
        except ZoneInfoNotFoundError:
            raise PendingData("The business timezone is unavailable in the IANA timezone database") from None
        except (ValueError, OverflowError):
            raise HandoffError("Invalid business date or timezone") from None
        if value != day.isoformat() or local_days != expected_days or start >= end:
            raise HandoffError("Day boundaries must span the declared local dates in a half-open interval")
        return cls(day, start, end, batch, revision)


def ordered_clock(record, label, names):
    clocks = tuple(timestamp(record, name, label) for name in names)
    if list(clocks) != sorted(clocks):
        raise HandoffError(f"Received, persisted and queryable clocks are out of order for {label}")
    return clocks[0], clocks[-1]


def partitions(record, label, freeze_time=None):
    result = {}
    queryable_clocks = {}
    rows = field(record, "partitions", label, list)
    if not rows:
        raise PendingData(f"No declared partitions for {label}")
    for row in rows:
        name = field(row, "partition", label, str)
        checkpoint = field(row, "checkpoint", label, str)
        events = field(row, "event_revisions", label, int)
        orders = field(row, "eligible_orders", label, int)
        if name in result or not 0 <= orders <= events:
            raise HandoffError(f"Duplicate partition or inconsistent counts in {label}")
        if freeze_time is not None:
            _, queryable = ordered_clock(row, label, ("received_at", "persisted_at", "queryable_at"))
            if queryable > freeze_time:
                raise HandoffError("Partition was first queryable after the local roster was frozen")
            queryable_clocks[name] = queryable
        result[name] = (checkpoint, events, orders)
    return result, queryable_clocks


@dataclass(frozen=True)
class Approval:
    partition: str
    order_id: str
    occurred_at: datetime
    disposition: str


def read_approvals(path, expected_digest, label, expected_partitions, day, *, partition_queryable=None):
    ledger = {}
    order_clocks = {}
    events = Counter()
    eligible = Counter()
    for where, row in packet_records(path, expected_digest, label):
        partition, order, event, revision, disposition = (
            field(row, name, where, str) for name in
            ("partition", "order_id", "approval_event_id", "approval_revision", "disposition")
        )
        when = timestamp(row, "occurred_at", where)
        key = event, revision
        if key in ledger:
            raise HandoffError(f"Duplicate event revision in {where}")
        if partition not in expected_partitions or not day.start <= when < day.end:
            raise HandoffError(f"Undeclared partition or approval outside the day in {where}")
        if partition_queryable is not None and when > partition_queryable[partition]:
            raise HandoffError(f"Partition was first queryable before the approval occurred in {where}")
        if disposition not in DISPOSITIONS:
            raise HandoffError(f"Unrecognized approval disposition in {where}")
        if disposition == "eligible":
            if order in order_clocks:
                raise HandoffError(f"Multiple eligible approvals for the same order in {where}")
            order_clocks[order] = when
            eligible[partition] += 1
        events[partition] += 1
        ledger[key] = Approval(partition, order, when, disposition)
    if any(counts[1:] != (events[name], eligible[name]) for name, counts in expected_partitions.items()):
        raise HandoffError(f"Partition counts differ from the ledger in {label}")
    return ledger, order_clocks


@dataclass(frozen=True)
class ReconciledDay:
    day: ApprovalDay
    directory: Path
    manifest_sha256: str
    order_clocks: Mapping[str, datetime]
    summary: dict


def roster_timing(start, end, closed_at, queryable_at, last_partition_at, frozen_at):
    """Derive the recorded timeline from UTC instants without assuming 24-hour business days."""
    approval_evidence_at = max(queryable_at, last_partition_at)
    return {
        "business_day_seconds": (end - start).total_seconds(),
        "upstream_closed_at_utc": closed_at.isoformat(),
        "close_queryable_at_utc": queryable_at.isoformat(),
        "last_partition_queryable_at_utc": last_partition_at.isoformat(),
        "approval_evidence_queryable_at_utc": approval_evidence_at.isoformat(),
        "roster_frozen_at_utc": frozen_at.isoformat(),
        "day_end_to_upstream_close_seconds": (closed_at - end).total_seconds(),
        "close_to_approval_evidence_seconds": (approval_evidence_at - closed_at).total_seconds(),
        "approval_evidence_to_roster_freeze_seconds": (frozen_at - approval_evidence_at).total_seconds(),
        "day_end_to_roster_freeze_seconds": (frozen_at - end).total_seconds(),
    }


def reconcile(manifest_path, *, expected_digest=None, expected_date=None):
    manifest_path = manifest_path.resolve()
    raw_manifest = read_bytes(manifest_path, "manifest", expected_digest)
    manifest = parse_object(raw_manifest, "manifest")
    if field(manifest, "schema", "manifest", str) != SCHEMA:
        raise HandoffError("Unrecognized approval handoff schema")
    source = field(manifest, "source", "manifest", dict)
    for name in SOURCE_FIELDS:
        field(source, name, "source", str)
    day_record = field(manifest, "day", "manifest", dict)
    day = ApprovalDay.from_record(day_record)
    if expected_date is not None and day.date != expected_date:
        raise HandoffError(f"Expected business date {expected_date.isoformat()}, received {day.date.isoformat()}")
    files = field(manifest, "files", "manifest", dict)
    descriptors = {
        label: file_descriptor(manifest_path.parent, field(files, label, "files", dict), label, suffix)
        for label, suffix in FILES.items()
    }
    if conflicting_file_roles(manifest_path, {label: path for label, (path, _) in descriptors.items()}):
        raise HandoffError("Each handoff role must have a separate file")
    upstream, local = (
        read_object(descriptors[label][0], label, descriptors[label][1]) for label in RECEIPTS
    )
    for label, record in zip(RECEIPTS, (upstream, local), strict=True):
        if (field(record, "day", label, dict) != day_record
                or field(record, "source", label, dict) != source):
            raise HandoffError(f"Source, day, batch or revision metadata differs in {label}")
    status = field(upstream, "status", "upstream_close", str)
    if status in {"open", "reopened"}:
        raise PendingData("The upstream batch revision is still open")
    if status != "closed":
        raise HandoffError("Unrecognized upstream close status")
    closed_at = timestamp(upstream, "closed_at", "upstream_close")
    frozen_at = timestamp(local, "frozen_at", "local_ingestion")
    received_at, queryable_at = ordered_clock(
        local, "local_ingestion", ("close_received_at", "close_persisted_at", "close_queryable_at")
    )
    if not day.end <= closed_at <= received_at or queryable_at > frozen_at:
        raise HandoffError("Recorded close, local availability and roster freeze are out of order")
    declared, _ = partitions(upstream, "upstream_close")
    ingested, partition_queryable = partitions(local, "local_ingestion", frozen_at)
    if declared != ingested:
        raise HandoffError("Upstream and local partition sets, checkpoints or counts differ")
    last_partition_at = max(partition_queryable.values())

    expected, _ = read_approvals(*descriptors["upstream_approvals"], "upstream_approvals", declared, day)
    actual, order_clocks = read_approvals(*descriptors["local_approvals"], "local_approvals", declared, day,
                                          partition_queryable=partition_queryable)
    if expected != actual:
        missing = len(expected.keys() - actual.keys())
        added = len(actual.keys() - expected.keys())
        changed = sum(expected[key] != actual[key] for key in expected.keys() & actual.keys())
        raise HandoffError(f"Ledger mismatch: {missing} missing, {added} extra and {changed} changed event revisions")
    dispositions = Counter(row.disposition for row in actual.values())
    if dispositions["quarantined"]:
        raise HandoffError(f"Resolve {dispositions['quarantined']} quarantined approval rows before reconciliation")
    manifest_digest = sha256(raw_manifest).hexdigest()
    scope = {name: source[name] for name in SOURCE_FIELDS if name != "snapshot"}
    scope["timezone"] = day_record["timezone"]
    scope_digest = sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return ReconciledDay(day, manifest_path.parent, manifest_digest, MappingProxyType(order_clocks), {
        "schema": SCHEMA,
        "status": "reconciled",
        "day": {"date": day.date.isoformat(), "timezone": day_record["timezone"],
                "start_utc": day.start.isoformat(), "end_utc": day.end.isoformat()},
        "approval_manifest_sha256": manifest_digest,
        "approval_scope_sha256": scope_digest,
        "roster_timing": roster_timing(day.start, day.end, closed_at, queryable_at, last_partition_at, frozen_at),
        "partitions": len(declared),
        "explicit_empty_partitions": sum(counts[1] == 0 for counts in declared.values()),
        "event_revisions": len(actual),
        "approval_dispositions": {name: dispositions[name] for name in DISPOSITIONS},
        "eligible_orders": len(order_clocks),
        "daily_capacity_if_accepted": len(order_clocks) // 10,
        "source_review": "required",
        "point_in_time_features": "not_checked",
        "frozen_score_delivery": "not_checked",
        "model_applicability": "not_checked",
    })


def reconcile_reference(path, digest, approved_day):
    if approved_day is None:
        return reconcile(path, expected_digest=digest)
    if digest != approved_day.manifest_sha256 or path.parent != approved_day.directory:
        raise HandoffError("Evidence refers to a different approval revision")
    read_bytes(path, "approval_manifest", digest)
    return approved_day


def compare_revisions(manifests):
    checked = []
    for role, manifest in zip(("Previous", "Updated"), manifests, strict=True):
        try:
            checked.append(reconcile(manifest))
        except HandoffError as error:
            raise type(error)(f"{role} revision: {error}") from None
    return compare_reconciled_revisions(*checked)


def compare_reconciled_revisions(previous, updated):
    if previous.summary["day"] != updated.summary["day"]:
        raise HandoffError("Revisions must describe the same business day and time boundaries")
    if previous.summary["approval_scope_sha256"] != updated.summary["approval_scope_sha256"]:
        raise HandoffError("Revisions must use the same approval scope and identity mapping")

    identical = previous.manifest_sha256 == updated.manifest_sha256
    if not identical and (previous.day.batch, previous.day.revision) == (updated.day.batch, updated.day.revision):
        raise HandoffError("Different receipts claim the same batch revision")

    before, after = previous.order_clocks, updated.order_clocks
    shared = before.keys() & after.keys()
    changed_clocks = sum(before[order] != after[order] for order in shared)
    before_capacity = previous.summary["daily_capacity_if_accepted"]
    after_capacity = updated.summary["daily_capacity_if_accepted"]
    return {
        "status": "revisions_compared", "day": updated.summary["day"], "identical_receipts": identical,
        "previous_manifest_sha256": previous.manifest_sha256, "updated_manifest_sha256": updated.manifest_sha256,
        "eligible_orders": {"previous": len(before), "updated": len(after), "added": len(after) - len(shared),
                            "removed": len(before) - len(shared), "approval_time_changed": changed_clocks,
                            "unchanged": len(shared) - changed_clocks},
        "daily_capacity_if_accepted": {"previous": before_capacity, "updated": after_capacity,
                                       "change": after_capacity - before_capacity},
        "source_review": "required", "notification_delivery": "not_checked",
    }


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


def report_cli(check, manifest, *, render=None):
    try:
        report = check(manifest)
    except PendingData as error:
        report = {"status": "pending_data", "reason": str(error)}
    except HandoffError as error:
        report = {"status": "mismatch", "reason": str(error)}
    except (OSError, RuntimeError):
        report = {"status": "mismatch", "reason": "Cannot resolve the handoff manifest"}
    print(render(report) if render is not None else json.dumps(report, indent=2))
    return {"pending_data": 2, "mismatch": 1}.get(report["status"], 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path)
    source.add_argument("--compare-revisions", type=Path, nargs=2, metavar=("PREVIOUS_MANIFEST", "UPDATED_MANIFEST"),
                        help="Compare two reconciled approval rosters for the same business day")
    args = parser.parse_args()
    if args.compare_revisions:
        return report_cli(compare_revisions, args.compare_revisions)
    return report_cli(lambda path: reconcile(path).summary, args.manifest)


if __name__ == "__main__":
    raise SystemExit(main())
