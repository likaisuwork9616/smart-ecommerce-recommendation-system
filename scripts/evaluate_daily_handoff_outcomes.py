"""Evaluate frozen daily selections against an independently supplied outcome ledger."""
from __future__ import annotations

import argparse
from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from itertools import product
from pathlib import Path

from scripts.check_daily_approval_handoff import (
    HandoffError, PendingData, field, file_descriptor, packet_records, parse_object, read_bytes, report_cli, timestamp,
)
from scripts.check_daily_frozen_scores import verify_delivery
from scripts.check_daily_handoff import (
    OUTCOME_MANIFEST, calendar_coverage, calendar_folders, calendar_manifest, calendar_reference_groups, calendar_scope_status,
    combined_status, outcome,
)
from scripts.daily_carrier_visibility import read_query_time, visibility_changes, visibility_summary
from scripts.daily_selection_overlap import daily_overlap
from scripts.delay_daily_delivery_acceptance import SEEDS


SCHEMA = "daily_handoff_outcomes_v1"
FILES = {"score_delivery": ".json", "outcomes": ".jsonl"}
VERSION_PAIRS = (("base08", "age08"), ("base10", "age10"))
OUTCOME_LABELS = ("late", "on_time", "unknown")
SELECTION_COUNTS = ("selected_orders", "selected_outcomes_unknown", "unselected_outcomes_unknown",
                    "true_positives", "false_positives", "true_negatives", "false_negatives")
READINESS_COUNTS = ("before_handoff", "already_handed_off", "missing_handoff", "missing_ready_after_freeze")


def read_outcomes(records, order_clocks, cutoff, *, check_handoffs, queryable=None):
    labels = {}
    known_times = {}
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
            known_at = timestamp(row, "known_at", where)
            if not order_clocks[order] <= known_at < cutoff:
                raise HandoffError(f"Outcome availability falls outside approval and evaluation cutoff in {where}")
            known_times[order] = known_at
        elif row.get("known_at") is not None:
            raise HandoffError(f"Unknown outcome has a known_at timestamp in {where}")
        labels[order] = label
        handoff_at = None
        if row.get("carrier_handoff_at") is not None:
            if handoffs is None:
                raise PendingData("Provide carrier_handoff_source_ref for carrier handoff evidence")
            handoff_at = timestamp(row, "carrier_handoff_at", where)
            if not order_clocks[order] <= handoff_at < cutoff:
                raise HandoffError(f"Carrier handoff falls outside approval and evaluation cutoff in {where}")
            handoffs[order] = handoff_at
        clock = read_query_time(row, where, handoff_at, cutoff, declared=queryable is not None)
        if clock is not None:
            queryable[order] = clock
    if len(labels) != len(order_clocks):
        raise PendingData(f"Missing outcome rows for {len(order_clocks) - len(labels)} eligible orders")
    return labels, known_times, handoffs


def outcome_counts(orders, late, on_time):
    late_count = len(orders & late)
    on_time_count = len(orders & on_time)
    return {"late": late_count, "on_time": on_time_count, "unknown": len(orders) - late_count - on_time_count}


def known_rates(counts):
    known_selected = counts["true_positives"] + counts["false_positives"]
    known_late = counts["true_positives"] + counts["false_negatives"]
    return {"precision_on_known": counts["true_positives"] / known_selected if known_selected else None,
            "recall_on_known": counts["true_positives"] / known_late if known_late else None}


def outcome_bounds(counts):
    selected = counts["selected_orders"]
    hits = counts["true_positives"]
    false_positives = counts["false_positives"]
    unknown_inside = counts["selected_outcomes_unknown"]
    unknown_outside = counts["unselected_outcomes_unknown"]
    known_late = hits + counts["false_negatives"]
    lower_denominator = known_late + unknown_outside
    upper_denominator = known_late + unknown_inside
    recall = None
    if known_late + unknown_inside + unknown_outside:
        # A zero endpoint denominator means all possible late orders fall on the other side.
        recall = {"minimum": hits / lower_denominator if lower_denominator else 1.0,
                  "maximum": (hits + unknown_inside) / upper_denominator if upper_denominator else 0.0}
    return {
        "precision": {"minimum": hits / selected, "maximum": (hits + unknown_inside) / selected} if selected else None,
        "recall": recall,
        "false_positives": {"minimum": false_positives, "maximum": false_positives + unknown_inside},
    }


def selection_summary(counts):
    return {**counts, **known_rates(counts), "outcome_bounds": outcome_bounds(counts)}


def selection_metrics(selected, late, on_time, *, unknown_outcomes):
    counts = outcome_counts(selected, late, on_time)
    true_positive = counts["late"]
    false_positive = counts["on_time"]
    metrics = {
        "selected_orders": len(selected), "selected_outcomes_unknown": counts["unknown"],
        "unselected_outcomes_unknown": unknown_outcomes - counts["unknown"],
        "true_positives": true_positive, "false_positives": false_positive,
        "true_negatives": len(on_time) - false_positive, "false_negatives": len(late) - true_positive,
    }
    return selection_summary(metrics)


def readiness_groups(delivery, late, handoffs):
    """Partition known late orders once for all frozen runs. Equality is already too late."""
    frozen = datetime.fromisoformat(delivery.approval.summary["roster_timing"]["roster_frozen_at_utc"])
    clock = delivery.summary["score_timing"].get("roster_and_scores_ready_at_utc")
    ready = datetime.fromisoformat(clock) if clock else None
    groups = {key: set() for key in READINESS_COUNTS}
    for order in late:
        handoff = handoffs.get(order)
        if handoff is None:
            key = "missing_handoff"
        elif handoff <= (ready or frozen):
            key = "already_handed_off"
        elif ready is None:
            key = "missing_ready_after_freeze"
        else:
            key = "before_handoff"
        groups[key].add(order)
    return groups


def readiness_summary(counts, late_count):
    confirmed = counts["before_handoff"]
    possible = confirmed + counts["missing_handoff"] + counts["missing_ready_after_freeze"]
    return {
        **counts,
        "minimum_recall_on_known": confirmed / late_count if late_count else None,
        "maximum_recall_on_known": possible / late_count if late_count else None,
    }


def known_late_hits_by_tie_break(selected, tied, late):
    """Vary only the order of the boundary tie, keeping the day's capacity fixed."""
    fixed_hits = len((selected - tied) & late)
    slots = len(selected & tied)
    late_in_tie = len(tied & late)
    return {"minimum": fixed_hits + max(0, slots - (len(tied) - late_in_tie)),
            "maximum": fixed_hits + min(slots, late_in_tie)}


def joint_recall_bounds(hits, late, unknown, inside_min, inside_max):
    """The endpoint counts are additive across days, unlike the recall ratios."""
    low_total = late + unknown - inside_min
    high_total = late + inside_max
    return {
        "selected_unknown_for_minimum": inside_min,
        "selected_unknown_for_maximum": inside_max,
        "minimum": hits["minimum"] / low_total if low_total else (1.0 if unknown else None),
        "maximum": (hits["maximum"] + inside_max) / high_total if high_total else (0.0 if unknown else None),
    }


def tie_sensitivity(selected, tied, late, on_time, unknown):
    hits = known_late_hits_by_tie_break(selected, tied, late)
    fixed = selected - tied
    fixed_unknown = len(fixed) - len(fixed & late) - len(fixed & on_time)
    slots = len(selected & tied)
    tied_late = len(tied & late)
    tied_on_time = len(tied & on_time)
    tied_unknown = len(tied) - tied_late - tied_on_time
    # For the lower bound fill tied slots on-time first, then unknown, then late.
    # Reversing this order maximizes recall without awarding more than one hit per slot.
    inside_min = fixed_unknown + min(tied_unknown, max(0, slots - tied_on_time))
    inside_max = fixed_unknown + min(tied_unknown, max(0, slots - tied_late))
    return {
        "known_late_hits_by_tie_break": hits,
        "recall_bounds_with_ties_and_unknowns": joint_recall_bounds(hits, len(late), unknown, inside_min, inside_max),
    }


def selection_change_metrics(added, removed, outcomes):
    net = {label: added[label] - removed[label] for label in added}
    added_unknown, removed_unknown = added["unknown"], removed["unknown"]
    other_unknown = outcomes["unknown"] - added_unknown - removed_unknown
    recall_differences = []
    # The joint recall difference is a ratio of linear counts. Its extrema are at the defined corners.
    for added_late, removed_late, other_late in product((0, added_unknown), (0, removed_unknown), (0, other_unknown)):
        late_total = outcomes["late"] + added_late + removed_late + other_late
        if late_total:
            recall_differences.append((net["late"] + added_late - removed_late) / late_total)
    recall_bounds = (
        {"minimum": min(recall_differences), "maximum": max(recall_differences)} if recall_differences else None
    )
    return {
        "net_change": net,
        "outcome_difference_bounds": {
            "late_hits": {"minimum": net["late"] - removed_unknown, "maximum": net["late"] + added_unknown},
            "recall_difference": recall_bounds,
        },
    }


def readiness_change(added, removed, late_count):
    """Only swapped orders can change hits. Shared unknown clocks cancel exactly."""
    net = added["confirmed"] - removed["confirmed"]
    low = net - removed["timing_unknown"]
    high = net + added["timing_unknown"]
    return {
        "added": added, "removed": removed,
        "late_hits": {"minimum": low, "maximum": high},
        "recall_difference_on_known": (
            {"minimum": low / late_count, "maximum": high / late_count} if late_count else None
        ),
    }


def compare_selections(selections, late, on_time, outcomes, groups):
    def available(orders):
        return {
            "confirmed": len(orders & groups["before_handoff"]),
            "timing_unknown": len(orders & groups["missing_handoff"]) + len(orders & groups["missing_ready_after_freeze"]),
        }

    pairs = []
    for baseline, candidate in VERSION_PAIRS:
        for seed in SEEDS:
            before, after = selections[baseline, seed], selections[candidate, seed]
            gains, losses = after - before, before - after
            added = outcome_counts(gains, late, on_time)
            removed = outcome_counts(losses, late, on_time)
            pairs.append({"baseline": baseline, "candidate": candidate, "seed": seed, "kept": len(before & after),
                          "before_handoff_change": readiness_change(available(gains), available(losses), len(late)),
                          "added": added, "removed": removed, **selection_change_metrics(added, removed, outcomes)})
    return pairs


@dataclass(frozen=True)
class VerifiedOutcomes:
    summary: dict
    cutoff: datetime
    outcome_source_ref: str
    label_rule_ref: str
    late: set[str]
    on_time: set[str]
    known_times: dict[str, datetime]
    carrier_source_ref: str | None
    carrier_handoffs: dict[str, datetime] | None
    selections: dict[tuple[str, int], set[str]]
    visibility_source_ref: str | None = None
    carrier_query_times: dict[str, datetime] | None = None


def verify_outcomes(manifest_path, *, expected_digest=None, verified_scores=None, expected_date=None,
                    include_overlap=False):
    manifest_path = manifest_path.resolve()
    raw = read_bytes(manifest_path, "outcome manifest", expected_digest)
    manifest = parse_object(raw, "outcome manifest")
    if field(manifest, "schema", "manifest", str) != SCHEMA:
        raise HandoffError("Unrecognized daily outcome schema")
    outcome_source = field(manifest, "outcome_source_ref", "manifest", str)
    label_rule_ref = field(manifest, "label_rule_ref", "manifest", str)
    carrier_source = (field(manifest, "carrier_handoff_source_ref", "manifest", str)
                      if "carrier_handoff_source_ref" in manifest else None)
    visibility_source = (field(manifest, "carrier_visibility_source_ref", "manifest", str)
                         if "carrier_visibility_source_ref" in manifest else None)
    if visibility_source is not None and carrier_source is None:
        raise PendingData("Carrier visibility evidence requires carrier_handoff_source_ref")
    queryable = {} if visibility_source is not None else None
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
    if expected_date is not None and approval.day.date != expected_date:
        raise HandoffError(f"Expected business date {expected_date.isoformat()}, received {approval.day.date.isoformat()}")
    if cutoff < approval.day.end:
        raise HandoffError("Evaluation cutoff precedes the end of the business day")
    records = packet_records(*descriptors["outcomes"], "outcomes")
    labels, known_times, handoffs = read_outcomes(records, approval.order_clocks, cutoff,
                                                  check_handoffs=carrier_source is not None, queryable=queryable)
    late = {order for order, label in labels.items() if label == 1}
    on_time = {order for order, label in labels.items() if label == 0}
    outcomes = outcome_counts(labels.keys(), late, on_time)
    groups = readiness_groups(verified, late, handoffs or {})
    runs = []
    for row in verified.summary["runs"]:
        key = row["version"], row["seed"]
        selected = verified.selections[key]
        tied = verified.boundary_orders.get(key, set())
        runs.append({
            "version": row["version"], "seed": row["seed"], "model_identity_sha256": row["model_identity_sha256"],
            **selection_metrics(selected, late, on_time, unknown_outcomes=outcomes["unknown"]),
            "selected_late_at_readiness": readiness_summary(
                {name: len(selected & orders) for name, orders in groups.items()}, len(late),
            ),
            **tie_sensitivity(selected, tied, late, on_time, outcomes["unknown"]),
        })
    summary = {
        "schema": SCHEMA, "status": "outcomes_evaluated", "day": approval.summary["day"],
        "approval_scope_sha256": approval.summary["approval_scope_sha256"],
        "evaluation_cutoff_utc": cutoff.isoformat(), "approval_manifest_sha256": approval.manifest_sha256,
        "score_manifest_sha256": verified.manifest_sha256, "outcome_manifest_sha256": sha256(raw).hexdigest(),
        "eligible_orders": len(labels), "daily_capacity_per_run": verified.summary["daily_capacity_per_run"],
        "outcomes": outcomes, "runs": runs,
        "paired_comparisons": compare_selections(verified.selections, late, on_time, outcomes, groups),
        "source_review": "required", "model_applicability": "not_checked",
        "notification_delivery": "not_checked",
    }
    if queryable is not None:
        summary["carrier_visibility"] = visibility_summary(verified, handoffs, queryable, cutoff)
    if include_overlap:
        summary["selection_overlap"] = daily_overlap(verified.selections, groups, summary["daily_capacity_per_run"])
    return VerifiedOutcomes(summary, cutoff, outcome_source, label_rule_ref, late, on_time, known_times,
                            carrier_source, handoffs, verified.selections, visibility_source, queryable)


def evaluate_outcomes(manifest_path):
    return verify_outcomes(manifest_path).summary


def outcome_label_transitions(previous, updated, *, selected=None):
    prior = {"late": previous.late, "on_time": previous.on_time}
    current = {"late": updated.late, "on_time": updated.on_time}
    total = previous.summary["eligible_orders"]
    if selected is not None:
        total = len(selected)
        prior = {label: orders & selected for label, orders in prior.items()}
        current = {label: orders & selected for label, orders in current.items()}
    transitions = {}
    for label, orders in prior.items():
        row = {new_label: len(orders & new_orders) for new_label, new_orders in current.items()}
        transitions[label] = {**row, "unknown": len(orders) - sum(row.values())}
    previously_known = prior["late"] | prior["on_time"]
    now_known = current["late"] | current["on_time"]
    transitions["unknown"] = {
        "late": len(current["late"] - previously_known),
        "on_time": len(current["on_time"] - previously_known),
        "unknown": total - len(previously_known | now_known),
    }
    return transitions


def outcome_clock_changes(previous, updated):
    prior, current = previous.known_times, updated.known_times
    common_orders = prior.keys() & current.keys()
    moved_earlier = sum(current[order] < prior[order] for order in common_orders)
    moved_later = sum(current[order] > prior[order] for order in common_orders)
    return {
        "previous_clock_count": len(prior), "updated_clock_count": len(current),
        "source_ref_matches": previous.outcome_source_ref == updated.outcome_source_ref,
        "added": len(current) - len(common_orders), "removed": len(prior) - len(common_orders),
        "moved_earlier": moved_earlier, "moved_later": moved_later,
        "unchanged": len(common_orders) - moved_earlier - moved_later,
    }


def carrier_clock_changes(previous, updated):
    earlier, later = previous.carrier_handoffs, updated.carrier_handoffs
    coverage = {"previous_clock_count": len(earlier) if earlier is not None else None,
                "updated_clock_count": len(later) if later is not None else None}
    if earlier is None or later is None:
        return {"status": "missing_carrier_source", **coverage}
    shared = earlier.keys() & later.keys()
    changed = sum(earlier[order] != later[order] for order in shared)
    return {
        "status": "compared", **coverage,
        "source_ref_matches": previous.carrier_source_ref == updated.carrier_source_ref,
        "added": len(later.keys() - earlier.keys()), "removed": len(earlier.keys() - later.keys()),
        "changed": changed, "unchanged": len(shared) - changed,
    }


def compare_outcome_revisions(paths):
    previous_path, updated_path = paths
    previous, updated = verify_outcomes(previous_path), verify_outcomes(updated_path)
    shared_fields = ("approval_manifest_sha256", "score_manifest_sha256")
    if any(previous.summary[key] != updated.summary[key] for key in shared_fields):
        raise HandoffError("Outcome revisions must use the same frozen scores and approval roster")
    if previous.label_rule_ref != updated.label_rule_ref:
        raise HandoffError("Outcome revisions must use the same label rule")
    if updated.cutoff < previous.cutoff:
        raise HandoffError("Updated outcome evaluation cutoff precedes the previous cutoff")
    receipt_fields = ("evaluation_cutoff_utc", "outcome_manifest_sha256", "outcomes")
    result = {
        "status": "outcome_revisions_compared", "day": updated.summary["day"],
        **{key: updated.summary[key] for key in shared_fields},
        "previous": {key: previous.summary[key] for key in receipt_fields},
        "updated": {key: updated.summary[key] for key in receipt_fields},
        "outcome_transitions": outcome_label_transitions(previous, updated),
        "outcome_clock_changes": outcome_clock_changes(previous, updated),
        "carrier_clock_changes": carrier_clock_changes(previous, updated),
        "selected_order_transitions": [
            {"version": version, "seed": seed, "selected_orders": len(selected),
             "outcome_transitions": outcome_label_transitions(previous, updated, selected=selected)}
            for (version, seed), selected in sorted(previous.selections.items())
        ],
        "source_review": "required", "model_applicability": "not_checked",
    }
    if previous.carrier_query_times is not None or updated.carrier_query_times is not None:
        result["carrier_visibility_changes"] = visibility_changes(previous, updated)
    return result


def summarize_selection_days(rows):
    totals = {name: sum(row[name] for row in rows) for name in SELECTION_COUNTS}
    return selection_summary(totals)


def summarize_run_days(rows):
    first = rows[0]
    key = {"version": first["version"], "seed": first["seed"]}
    identities = {row["model_identity_sha256"] for row in rows}
    if len(identities) > 1:
        return {**key, "status": "models_changed", "distinct_models": len(identities)}
    metrics = summarize_selection_days(rows)
    readiness = {name: sum(row["selected_late_at_readiness"][name] for row in rows) for name in READINESS_COUNTS}
    hits = {bound: sum(row["known_late_hits_by_tie_break"][bound] for row in rows)
            for bound in ("minimum", "maximum")}
    bounds = [row["recall_bounds_with_ties_and_unknowns"] for row in rows]
    joint = joint_recall_bounds(
        hits, metrics["true_positives"] + metrics["false_negatives"],
        metrics["selected_outcomes_unknown"] + metrics["unselected_outcomes_unknown"],
        sum(row["selected_unknown_for_minimum"] for row in bounds),
        sum(row["selected_unknown_for_maximum"] for row in bounds),
    )
    return {**key, "status": "summarized", "model_identity_sha256": first["model_identity_sha256"],
            "selected_late_at_readiness": readiness_summary(readiness, metrics["true_positives"] + metrics["false_negatives"]),
            "known_late_hits_by_tie_break": hits, "recall_bounds_with_ties_and_unknowns": joint, **metrics}


def summarize_pair_days(rows, runs, outcomes):
    first = rows[0]
    baseline, candidate, seed = first["baseline"], first["candidate"], first["seed"]
    key = {"baseline": baseline, "candidate": candidate, "seed": seed}
    changed = [version for version in (baseline, candidate) if runs[version, seed]["status"] == "models_changed"]
    if changed:
        return {**key, "status": "models_changed", "changed_versions": changed}
    swaps = {
        side: {label: sum(row[side][label] for row in rows) for label in first[side]}
        for side in ("added", "removed")
    }
    added, removed = swaps["added"], swaps["removed"]
    timing = {
        side: {name: sum(row["before_handoff_change"][side][name] for row in rows)
               for name in ("confirmed", "timing_unknown")}
        for side in ("added", "removed")
    }
    return {**key, "status": "summarized", "kept": sum(row["kept"] for row in rows), **swaps,
            "before_handoff_change": readiness_change(timing["added"], timing["removed"], outcomes["late"]),
            **selection_change_metrics(added, removed, outcomes)}


def paired_summary(reports, runs, outcomes):
    runs_by_key = {(row["version"], row["seed"]): row for row in runs}
    pair_days = zip(*(row["paired_comparisons"] for row in reports), strict=True)
    return [summarize_pair_days(rows, runs_by_key, outcomes) for rows in pair_days]


def recall_target_sensitivity(run):
    """Keep the selection fixed and vary only outcomes that have not matured."""
    hits = run["true_positives"]
    late = hits + run["false_negatives"]
    inside = run["selected_outcomes_unknown"]
    outside = run["unselected_outcomes_unknown"]
    counts = {"selected_unknown": inside, "unselected_unknown": outside}
    if not late:
        return {**counts, "status": "no_known_late"}

    def needed(extra_misses):
        # Each newly confirmed hit also increases the recall denominator.
        # 10 * (hits + x) >= 3 * (late + extra_misses + x).
        deficit = 3 * (late + extra_misses) - 10 * hits
        return max(0, (deficit + 6) // 7)

    best = needed(0)
    worst = needed(outside)
    if best > inside:
        status = "below_even_best_case"
    elif worst == 0:
        status = "meets_even_worst_case"
    else:
        status = "depends_on_unknowns"
    return {
        **counts, "status": status,
        "new_hits_needed_if_unselected_unknowns_on_time": best,
        "new_hits_needed_if_unselected_unknowns_late": worst,
    }


def before_handoff_target(timing, required):
    """Compare a fixed selection with the target, varying only unavailable clocks."""
    if required is None:
        return {"status": "no_known_late", "minimum_shortfall": None, "maximum_shortfall": None}
    confirmed = timing["before_handoff"]
    possible = confirmed + timing["missing_handoff"] + timing["missing_ready_after_freeze"]
    if confirmed >= required:
        status = "meets_on_known"
    elif possible >= required:
        status = "depends_on_timing"
    else:
        status = "below_even_if_timing_favorable"
    return {"status": status, "minimum_shortfall": max(0, required - possible),
            "maximum_shortfall": max(0, required - confirmed)}


def monthly_selection(month, reports, outcomes, *, include_pairs=False):
    """Summarize the same ordered frozen runs across the supplied dates."""
    late = outcomes["late"]
    required = (3 * late + 9) // 10 if late else None
    runs = []
    for rows in zip(*(row["runs"] for row in reports), strict=True):
        run = summarize_run_days(rows)
        if run["status"] == "models_changed":
            runs.append(run)
            continue
        hits = run["true_positives"]
        runs.append({
            "version": run["version"], "seed": run["seed"], "status": run["status"],
            "model_identity_sha256": run["model_identity_sha256"],
            "known_late_hits": hits, "recall_on_known": run["recall_on_known"],
            "selected_late_at_readiness": run["selected_late_at_readiness"],
            "before_handoff_target_on_known": before_handoff_target(run["selected_late_at_readiness"], required),
            "recall_bounds": run["outcome_bounds"]["recall"],
            "recall_bounds_with_ties_and_unknowns": run["recall_bounds_with_ties_and_unknowns"],
            "shortfall_for_30_percent_on_known": max(0, required - hits) if late else None,
            "target_30_percent_sensitivity": recall_target_sensitivity(run),
        })
    return {
        "checked_days": len(reports), "calendar_days": monthrange(*map(int, month.split("-")))[1],
        "known_late": late, "unknown_outcomes": outcomes["unknown"],
        **({"paired_comparisons": paired_summary(reports, runs, outcomes)} if include_pairs else {}),
        "hits_needed_for_30_percent_on_known": required,
        "daily_slot_ceiling_on_known": sum(min(row["daily_capacity_per_run"], row["outcomes"]["late"])
                                           for row in reports),
        "runs": runs,
    }


def monthly_recall(days):
    """Compare each run with the research target on the supplied business dates only."""
    months = {}
    for date, report in days.items():
        months.setdefault(date[:7], []).append(report)
    summaries = {}
    for month, reports in months.items():
        outcomes = {label: sum(row["outcomes"][label] for row in reports) for label in OUTCOME_LABELS}
        summaries[month] = monthly_selection(month, reports, outcomes, include_pairs=True)
    return summaries


def monthly_readiness_summary(month):
    """Group matching counts, keeping all run names visible even after a model change."""
    summary = {key: month[key] for key in ("checked_days", "calendar_days", "known_late", "unknown_outcomes",
                                          "hits_needed_for_30_percent_on_known", "daily_slot_ceiling_on_known")}
    groups = {}
    changed = []
    for run in month["runs"]:
        name = f'{run["version"]}/{run["seed"]}'
        if run["status"] == "models_changed":
            changed.append(name)
            continue
        timing = run["selected_late_at_readiness"]
        counts = tuple(timing[key] for key in READINESS_COUNTS)
        target = run["before_handoff_target_on_known"]
        group = groups.setdefault(counts, {
            "runs": [],
            **{key: timing[key] for key in (*READINESS_COUNTS, "minimum_recall_on_known", "maximum_recall_on_known")},
            **{key: target[key] for key in ("status", "minimum_shortfall", "maximum_shortfall")},
        })
        group["runs"].append(name)
    return {**summary, "models_changed": changed, "before_handoff_target_on_known": list(groups.values())}


def calendar_summary(report):
    result = {key: value for key, value in report.items() if key not in ("days", "totals")}
    result["unchecked_days"] = {date: row["status"] for date, row in report["days"].items()
                                if row["status"] != "outcomes_evaluated"}
    totals = report["totals"]
    result["monthly_recall"] = None if totals is None else {
        month: monthly_readiness_summary(data) for month, data in totals["monthly_recall"].items()
    }
    return result


def evaluate_calendar(path):
    folders = calendar_folders(path)
    return {**evaluate_outcome_days(folders), "calendar_coverage": calendar_coverage(folders)}


def evaluate_outcome_days(folders, *, include_overlap=False):
    label_rules = {}

    def evaluate_day(folder, day):
        verified = verify_outcomes(calendar_manifest(folder, OUTCOME_MANIFEST), expected_date=day,
                                   include_overlap=include_overlap)
        label_rules[day.isoformat()] = verified.label_rule_ref
        return verified.summary

    days = {day.isoformat(): outcome(lambda: evaluate_day(folder, day))
            for day, folder in sorted(folders.items())}
    label_groups = calendar_reference_groups(label_rules)
    status = combined_status(days, "outcomes_evaluated")
    totals, totals_status = None, "incomplete_day_checks"
    if status == "outcomes_evaluated":
        reports = list(days.values())
        totals_status = calendar_scope_status(reports)
        if totals_status == "complete" and len(label_groups) > 1:
            totals_status = "different_label_rules"
        if totals_status == "complete":
            run_days = zip(*(row["runs"] for row in reports), strict=True)
            runs = [summarize_run_days(rows) for rows in run_days]
            outcomes = {label: sum(row["outcomes"][label] for row in reports) for label in OUTCOME_LABELS}
            totals = {
                "eligible_order_days": sum(row["eligible_orders"] for row in reports),
                "capacity_per_run": sum(row["daily_capacity_per_run"] for row in reports),
                "outcome_order_days": outcomes,
                "monthly_recall": monthly_recall(days),
                "runs": runs,
                "paired_comparisons": paired_summary(reports, runs, outcomes),
            }
    report = {"status": status, "days": days, "totals_status": totals_status, "totals": totals,
              "source_review": "required", "model_applicability": "not_checked", "notification_delivery": "not_checked"}
    if len(label_groups) > 1:
        report["scope_conflicts"] = {"label_rule_date_groups": label_groups}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path)
    source.add_argument("--calendar", type=Path)
    parser.add_argument("--summary", action="store_true",
                        help="Show monthly pre-handoff gaps to 30%% of known late orders with --calendar")
    source.add_argument("--compare-revisions", type=Path, nargs=2, metavar=("PREVIOUS_OUTCOMES", "UPDATED_OUTCOMES"),
                        help="Compare two verified outcome exports for the same frozen selection")
    args = parser.parse_args()
    if args.summary and args.calendar is None:
        parser.error("--summary requires --calendar")
    if args.calendar is not None:
        if args.summary:
            return report_cli(lambda path: calendar_summary(evaluate_calendar(path)), args.calendar)
        return report_cli(evaluate_calendar, args.calendar)
    if args.compare_revisions is not None:
        return report_cli(compare_outcome_revisions, args.compare_revisions)
    return report_cli(evaluate_outcomes, args.manifest)


if __name__ == "__main__":
    raise SystemExit(main())
