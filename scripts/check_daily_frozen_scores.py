"""Verify frozen score coverage and the saved ranks and flags for a reconciled day."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re

from scripts.check_daily_approval_handoff import (
    HandoffError, PendingData, field, file_descriptor, packet_records, read_object,
    reconcile_reference, report_cli, timestamp,
)
from scripts.delay_daily_delivery_acceptance import SEEDS, VERSIONS, VERSION_SOURCE


SCHEMA = "daily_frozen_score_delivery_v1"
FILES = {"approval_manifest": ".json", "frozen_scores": ".jsonl"}
INPUT_MANIFESTS = ("feature_versions", "historical_event_usage")
RUNS = tuple((version, seed) for version in VERSIONS for seed in SEEDS)


def run_key(row, label):
    key = field(row, "version", label, str), field(row, "seed", label, int)
    if key not in RUNS:
        raise HandoffError(f"Unknown version/seed in {label}")
    return key


def model_identity(row, label):
    version = field(row, "model_version", label, str)
    digest = field(row, "model_sha256", label, str)
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise HandoffError(f"Expected lowercase model SHA-256 in {label}")
    return version, digest


def expected_models(rows):
    models = {}
    for row in rows:
        label = "fit receipt"
        key = run_key(row, label)
        candidate = field(row, "candidate", label, str)
        colsample = row.get("colsample_bytree")
        if colsample is None:
            raise PendingData("Missing colsample_bytree in fit receipt")
        if (key in models or type(colsample) not in (int, float)
                or (colsample, candidate) != VERSION_SOURCE[key[0]]):
            raise HandoffError("Duplicate run or different training setting in fit receipt")
        models[key] = model_identity(row, label)
    if models.keys() != set(RUNS):
        raise PendingData("Expect fit receipts for all 20 version/seed combinations")
    return models


@dataclass(frozen=True)
class RecordedScore:
    score: float
    alert: bool
    rank: int | None


def read_scores(records, order_clocks, models, check_saved_ranks):
    scores = {key: {} for key in RUNS}
    for label, row in records:
        key = run_key(row, label)
        model = model_identity(row, label)
        order = field(row, "order_id", label, str)
        when = timestamp(row, "prediction_time", label)
        selected = field(row, "alert", label, bool)
        value = row.get("score")
        if value is None:
            raise PendingData(f"Missing frozen score in {label}")
        if type(value) not in (int, float) or not 0 <= value <= 1:
            raise HandoffError(f"Ranking score must be finite and within [0,1] in {label}")
        rank = field(row, "rank", label, int) if check_saved_ranks else None
        if (model != models[key] or when != order_clocks.get(order) or order in scores[key]
                or (rank is not None and rank < 1)):
            raise HandoffError(f"Model identity, order, exact approval clock, duplicate or rank differs in {label}")
        scores[key][order] = RecordedScore(value, selected, rank)
    return scores


def verify_ranking(scores, order_clocks, *, check_saved_ranks):
    count = len(order_clocks)
    capacity = count // 10
    results = []
    for (version, seed), group in scores.items():
        if group.keys() != order_clocks.keys():
            raise PendingData(f"Missing {count - len(group)} scores in {version}/{seed}")
        ranked = sorted(group.items(), key=lambda row: (-row[1].score, row[0]))
        for index, (_, observed) in enumerate(ranked, start=1):
            if observed.alert != (index <= capacity) or (check_saved_ranks and observed.rank != index):
                raise HandoffError(f"Saved rank or alert differs from the complete day in {version}/{seed}")
        results.append({
            "version": version, "seed": seed, "score_rows": len(group),
            "saved_alert_flags_checked": len(group), "saved_ranks_checked": len(group) if check_saved_ranks else 0,
            "research_selections": capacity,
            "tie_at_budget_boundary": 0 < capacity < count and ranked[capacity - 1][1].score == ranked[capacity][1].score,
        })
    return results


def input_binding(manifest, verified_inputs):
    label = "input_manifest_sha256"
    if label not in manifest:
        return "not_declared"
    declared = field(manifest, label, "manifest", dict)
    if declared.keys() != set(INPUT_MANIFESTS):
        raise HandoffError("Declare SHA-256 for both feature versions and historical event usage")
    for name in INPUT_MANIFESTS:
        digest = field(declared, name, label, str)
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise HandoffError(f"Expected lowercase input SHA-256 for {name}")
    if verified_inputs is None:
        return "declared"
    for name, digest in verified_inputs.items():
        if declared[name] != digest:
            raise HandoffError(f"Score delivery refers to a different {name} manifest")
    return "verified" if declared.keys() == verified_inputs.keys() else "pending_checks"


def check_delivery(manifest_path, *, expected_digest=None, approved_day=None, verified_inputs=None):
    manifest_path = manifest_path.resolve()
    manifest = read_object(manifest_path, "score delivery manifest", expected_digest)
    if field(manifest, "schema", "manifest", str) != SCHEMA:
        raise HandoffError("Unrecognized frozen score delivery schema")
    field(manifest, "score_source_ref", "manifest", str)
    field(manifest, "model_receipts_ref", "manifest", str)
    binding = input_binding(manifest, verified_inputs)
    check_saved_ranks = field(manifest, "check_saved_ranks", "manifest", bool)
    models = expected_models(field(manifest, "runs", "manifest", list))
    files = field(manifest, "files", "manifest", dict)
    descriptors = {
        label: file_descriptor(manifest_path.parent, field(files, label, "files", dict), label, suffix)
        for label, suffix in FILES.items()
    }
    roster_file, roster_digest = descriptors["approval_manifest"]
    approved = reconcile_reference(roster_file, roster_digest, approved_day)
    scores = read_scores(packet_records(*descriptors["frozen_scores"], "frozen_scores"),
                         approved.order_clocks, models, check_saved_ranks)
    runs = verify_ranking(scores, approved.order_clocks, check_saved_ranks=check_saved_ranks)
    count = len(approved.order_clocks)
    return {
        "schema": SCHEMA, "status": "delivery_verified", "approval_roster": approved.summary["status"],
        "eligible_orders": count, "daily_capacity_per_run": count // 10,
        "run_count": len(runs), "score_rows": sum(run["score_rows"] for run in runs),
        "runs": runs, "input_manifest_binding": binding, "source_review": "required",
        "model_applicability": "not_checked",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    return report_cli(check_delivery, args.manifest)


if __name__ == "__main__":
    raise SystemExit(main())
