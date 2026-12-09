"""Evaluate frozen daily selections against an independently supplied outcome ledger."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from scripts.check_daily_approval_handoff import (
    HandoffError, PendingData, field, file_descriptor, packet_records, parse_object, read_bytes, report_cli, timestamp,
)
from scripts.check_daily_frozen_scores import verify_delivery
from scripts.delay_daily_delivery_acceptance import SEEDS


SCHEMA = "daily_handoff_outcomes_v1"
FILES = {"score_delivery": ".json", "outcomes": ".jsonl"}
VERSION_PAIRS = (("base08", "age08"), ("base10", "age10"))


def read_outcomes(records, order_clocks, cutoff, *, check_handoffs):
    labels = {}
    handoffs = {} if check_handoffs else None
    for where, row in records:
        order = field(row, "order_id", where, str)
        if order not in order_clocks or order in labels:
            raise HandoffError(f"Unexpected or duplicate order in {where}")
        if timestamp(row, "prediction_time", where) != order_clocks[order]:
            raise HandoffError(f"Prediction time differs from the approval roster in {where}")
        if "delayed" not in row:
            raise PendingData(f"Missing {where}.delayed; use null for an explicitly unknown outcome")
        label = row["delayed"]
        if label is not None:
            if type(label) is not int or label not in (0, 1):
                raise HandoffError(f"Expected 0, 1 or null for {where}.delayed")
            if not order_clocks[order] <= timestamp(row, "known_at", where) < cutoff:
                raise HandoffError(f"Outcome availability falls outside approval and evaluation cutoff in {where}")
        elif row.get("known_at") is not None:
            raise HandoffError(f"Unknown outcome has a known_at timestamp in {where}")
        labels[order] = label
        if row.get("carrier_handoff_at") is not None:
            if handoffs is None:
                raise PendingData("Provide carrier_handoff_source_ref for carrier handoff evidence")
            handoff_at = timestamp(row, "carrier_handoff_at", where)
            if not order_clocks[order] <= handoff_at < cutoff:
                raise HandoffError(f"Carrier handoff falls outside approval and evaluation cutoff in {where}")
            handoffs[order] = handoff_at
    if len(labels) != len(order_clocks):
        raise PendingData(f"Missing outcome rows for {len(order_clocks) - len(labels)} eligible orders")
    return labels, handoffs


def outcome_counts(orders, late, on_time):
    late_count = len(orders & late)
    on_time_count = len(orders & on_time)
    return {"late": late_count, "on_time": on_time_count, "unknown": len(orders) - late_count - on_time_count}


def selection_metrics(selected, late, on_time):
    counts = outcome_counts(selected, late, on_time)
    true_positive = counts["late"]
    false_positive = counts["on_time"]
    known_selected = true_positive + false_positive
    return {
        "selected_orders": len(selected), "selected_outcomes_unknown": counts["unknown"],
        "true_positives": true_positive, "false_positives": false_positive,
        "true_negatives": len(on_time) - false_positive, "false_negatives": len(late) - true_positive,
        "precision_on_known": true_positive / known_selected if known_selected else None,
        "recall_on_known": true_positive / len(late) if late else None,
    }


def compare_selections(selections, late, on_time):
    pairs = []
    for baseline, candidate in VERSION_PAIRS:
        for seed in SEEDS:
            before, after = selections[baseline, seed], selections[candidate, seed]
            added = outcome_counts(after - before, late, on_time)
            removed = outcome_counts(before - after, late, on_time)
            pairs.append({"baseline": baseline, "candidate": candidate, "seed": seed, "kept": len(before & after),
                          "added": added, "removed": removed,
                          "net_change": {label: added[label] - removed[label] for label in added}})
    return pairs


@dataclass(frozen=True)
class VerifiedOutcomes:
    summary: dict
    cutoff: datetime
    late: set[str]
    on_time: set[str]
    carrier_handoffs: dict[str, datetime] | None


def verify_outcomes(manifest_path, *, expected_digest=None, verified_scores=None):
    manifest_path = manifest_path.resolve()
    raw = read_bytes(manifest_path, "outcome manifest", expected_digest)
    manifest = parse_object(raw, "outcome manifest")
    if field(manifest, "schema", "manifest", str) != SCHEMA:
        raise HandoffError("Unrecognized daily outcome schema")
    field(manifest, "outcome_source_ref", "manifest", str)
    field(manifest, "label_rule_ref", "manifest", str)
    check_handoffs = "carrier_handoff_source_ref" in manifest
    if check_handoffs:
        field(manifest, "carrier_handoff_source_ref", "manifest", str)
    cutoff = timestamp(manifest, "evaluation_cutoff", "manifest")
    files = field(manifest, "files", "manifest", dict)
    descriptors = {label: file_descriptor(manifest_path.parent, field(files, label, "files", dict), label, suffix)
                   for label, suffix in FILES.items()}
    score_path, score_digest = descriptors["score_delivery"]
    if verified_scores is None:
        verified = verify_delivery(score_path, expected_digest=score_digest, include_selections=True)
    else:
        if score_digest != verified_scores.manifest_sha256:
            raise HandoffError("Outcome manifest refers to a different score revision")
        read_bytes(score_path, "score delivery manifest", score_digest)
        verified = verified_scores
    approval = verified.approval
    if cutoff < approval.day.end:
        raise HandoffError("Evaluation cutoff precedes the end of the business day")
    labels, handoffs = read_outcomes(packet_records(*descriptors["outcomes"], "outcomes"), approval.order_clocks, cutoff,
                                     check_handoffs=check_handoffs)
    late = {order for order, label in labels.items() if label == 1}
    on_time = {order for order, label in labels.items() if label == 0}
    runs = [{"version": version, "seed": seed, **selection_metrics(selected, late, on_time)}
            for (version, seed), selected in verified.selections.items()]
    summary = {
        "schema": SCHEMA, "status": "outcomes_evaluated", "day": approval.summary["day"],
        "evaluation_cutoff_utc": cutoff.isoformat(), "approval_manifest_sha256": approval.manifest_sha256,
        "score_manifest_sha256": verified.manifest_sha256, "outcome_manifest_sha256": sha256(raw).hexdigest(),
        "eligible_orders": len(labels), "daily_capacity_per_run": verified.summary["daily_capacity_per_run"],
        "outcomes": outcome_counts(labels.keys(), late, on_time), "runs": runs,
        "paired_comparisons": compare_selections(verified.selections, late, on_time),
        "source_review": "required", "model_applicability": "not_checked",
        "notification_delivery": "not_checked",
    }
    return VerifiedOutcomes(summary, cutoff, late, on_time, handoffs)


def evaluate_outcomes(manifest_path):
    return verify_outcomes(manifest_path).summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    return report_cli(evaluate_outcomes, parser.parse_args().manifest)


if __name__ == "__main__":
    raise SystemExit(main())
