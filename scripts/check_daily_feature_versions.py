"""Verify feature joins and the versions visible at each reconciled approval time."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from scripts.check_daily_approval_handoff import (
    HandoffError, PendingData, conflicting_file_roles, field, file_descriptor, packet_records, parse_object, read_bytes,
    reconcile_reference, report_cli, timestamp,
)


SCHEMA = "daily_feature_versions_v1"
FILES = {"approval_manifest": ".json", "version_history": ".jsonl",
         "required_joins": ".jsonl", "used_versions": ".jsonl"}


@dataclass(frozen=True)
class Dependency:
    entity_type: str
    minimum: int
    maximum: int | str


def dependency_contract(contract):
    if not contract:
        raise PendingData("Missing versioned feature dependencies")
    dependencies = {}
    for name, settings in contract.items():
        where = "versioned dependency"
        if not name.strip() or name != name.strip():
            raise HandoffError("Dependency names must be nonempty without outer whitespace")
        kind = field(settings, "entity_type", where, str)
        minimum = field(settings, "min_entities", where, int)
        maximum = settings.get("max_entities")
        if maximum is None:
            raise PendingData("Missing max_entities in versioned dependency")
        if minimum < 0 or (maximum != "many" and (type(maximum) is not int or maximum < max(1, minimum))):
            raise HandoffError("Invalid cardinality bounds for versioned dependency")
        dependencies[name] = Dependency(kind, minimum, maximum)
    return dependencies


def end_time(row, name, where):
    if row.get(name) == "open":
        return None
    return timestamp(row, name, where)


@dataclass(frozen=True)
class Version:
    identity: tuple[str, str]
    effective_from: datetime
    effective_to: datetime | None
    available_from: datetime
    available_to: datetime | None
    state: str

    def visible_at(self, when):
        # Immediately before t, an update arriving exactly at t is still unknown.
        return (self.available_from < when
                and (self.available_to is None or when <= self.available_to)
                and self.effective_from <= when
                and (self.effective_to is None or when < self.effective_to))


def read_histories(records, entity_types):
    histories = defaultdict(list)
    seen = set()
    for where, row in records:
        kind, entity, record_id, version_id, state = (
            field(row, name, where, str) for name in ("entity_type", "entity_key", "record_id", "version_id", "state")
        )
        effective_from = timestamp(row, "effective_from", where)
        available_from = timestamp(row, "available_from", where)
        effective_to = end_time(row, "effective_to", where)
        available_to = end_time(row, "available_to", where)
        key = kind, entity, record_id, version_id
        if kind not in entity_types or state not in {"active", "withdrawn"} or key in seen:
            raise HandoffError(f"Unknown entity type, state or duplicate version in {where}")
        if ((effective_to is not None and effective_to <= effective_from)
                or (available_to is not None and available_to <= available_from)):
            raise HandoffError(f"Empty or reversed version interval in {where}")
        seen.add(key)
        histories[kind, entity].append(Version((record_id, version_id), effective_from, effective_to,
                                               available_from, available_to, state))
    return histories


def identity_text(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def read_joins(records, order_clocks, dependencies):
    by_order = {}
    for where, row in records:
        order = field(row, "order_id", where, str)
        joins = field(row, "joins", where, dict)
        if order in by_order or order not in order_clocks or joins.keys() != dependencies.keys():
            raise HandoffError(f"Duplicate or unknown order or dependencies differ in {where}")
        by_dependency = {}
        for name, spec in dependencies.items():
            entities = field(joins, name, where, list)
            if (not all(map(identity_text, entities)) or len(set(entities)) != len(entities)
                    or len(entities) < spec.minimum
                    or (spec.maximum != "many" and len(entities) > spec.maximum)):
                raise HandoffError(f"Invalid entity keys or dependency cardinality in {where}")
            by_dependency[name] = set(entities)
        by_order[order] = by_dependency
    if by_order.keys() != order_clocks.keys():
        raise PendingData("Required joins do not cover all reconciled orders")
    return by_order


def check_usage(records, order_clocks, joins, histories, dependencies):
    seen = set()
    checked = 0
    for where, row in records:
        order = field(row, "order_id", where, str)
        used = field(row, "joins", where, dict)
        when = timestamp(row, "prediction_time", where)
        if order in seen or when != order_clocks.get(order) or used.keys() != dependencies.keys():
            raise HandoffError(f"Duplicate order, approval clock or dependencies differ in {where}")
        seen.add(order)
        for name, spec in dependencies.items():
            entities = field(used, name, where, dict)
            if entities.keys() != joins[order][name]:
                raise HandoffError(f"Selected entity keys differ from the required joins in {where}")
            for entity, version_id in entities.items():
                if not isinstance(version_id, list) or len(version_id) != 2 or not all(map(identity_text, version_id)):
                    raise HandoffError(f"Invalid record/version key in {where}")
                history = histories.get((spec.entity_type, entity))
                if not history:
                    raise PendingData(f"Missing version history for a required entity in {where}")
                visible = [version for version in history if version.visible_at(when)]
                if (len(visible) != 1 or visible[0].state != "active"
                        or tuple(version_id) != visible[0].identity):
                    raise HandoffError(f"Expected the unique active version visible at approval in {where}")
                checked += 1
    if seen != order_clocks.keys():
        raise PendingData("Version usage does not cover all reconciled orders")
    return checked


def check_versions(manifest_path, *, expected_digest=None, approved_day=None):
    manifest_path = manifest_path.resolve()
    raw = read_bytes(manifest_path, "feature manifest", expected_digest)
    manifest = parse_object(raw, "feature manifest")
    if field(manifest, "schema", "manifest", str) != SCHEMA:
        raise HandoffError("Unrecognized feature version handoff schema")
    for name in ("feature_dictionary_ref", "interval_semantics_ref", "join_mapping_ref", "feature_usage_ref"):
        field(manifest, name, "manifest", str)
    dependencies = dependency_contract(field(manifest, "dependencies", "manifest", dict))
    files = field(manifest, "files", "manifest", dict)
    descriptors = {
        label: file_descriptor(manifest_path.parent, field(files, label, "files", dict), label, suffix)
        for label, suffix in FILES.items()
    }
    if conflicting_file_roles(manifest_path, {label: path for label, (path, _) in descriptors.items()}):
        raise HandoffError("Each feature evidence role must have a separate file")
    approval_path, approval_digest = descriptors["approval_manifest"]
    approved = reconcile_reference(approval_path, approval_digest, approved_day)
    histories = read_histories(packet_records(*descriptors["version_history"], "version_history"),
                               {spec.entity_type for spec in dependencies.values()})
    joins = read_joins(packet_records(*descriptors["required_joins"], "required_joins"),
                       approved.order_clocks, dependencies)
    checked = check_usage(packet_records(*descriptors["used_versions"], "used_versions"),
                          approved.order_clocks, joins, histories, dependencies)
    orders_with_entities = Counter(name for per_order in joins.values() for name, entities in per_order.items()
                                   if entities)
    return {
        "schema": SCHEMA,
        "status": "versions_verified",
        "manifest_sha256": sha256(raw).hexdigest(),
        "approval_roster": approved.summary["status"],
        "eligible_orders": len(approved.order_clocks),
        "declared_versioned_dependencies": len(dependencies),
        "verified_version_uses": checked,
        "reported_join_coverage": {
            name: {"orders_with_entities": orders_with_entities[name],
                   "orders_without_entities": len(joins) - orders_with_entities[name]}
            for name in dependencies
        },
        "source_review": "required",
        "historical_event_coverage": "not_checked",
        "frozen_score_delivery": "not_checked",
        "model_applicability": "not_checked",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    return report_cli(check_versions, args.manifest)


if __name__ == "__main__":
    raise SystemExit(main())
