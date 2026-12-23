"""Reconcile successful daily notifications and compare reopened selections."""
from __future__ import annotations

import argparse
from calendar import monthrange
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from hashlib import sha256
from pathlib import Path

from scripts.check_daily_approval_handoff import (
    HandoffError, compare_reconciled_revisions, duration_summary, field, file_descriptor, packet_records, parse_object,
    read_bytes, report_cli, timestamp,
)
from scripts.check_daily_frozen_scores import VerifiedDelivery, run_key, verify_delivery
from scripts.check_daily_handoff import (
    NOTIFICATION_MANIFEST, calendar_coverage, calendar_folders, calendar_manifest, calendar_reference_groups,
    calendar_scope_status,
    combined_status, outcome,
)
from scripts.evaluate_daily_handoff_outcomes import (
    OUTCOME_LABELS, selection_metrics, summarize_selection_days, verify_outcomes,
)


SCHEMA = "daily_notification_evidence_v1"
FILES = {"score_delivery": ".json", "successful_notifications": ".jsonl"}
CAPACITY_CEILING_COUNTS = ("daily_slots", "known_late_orders", "possible_hits_with_confirmed_clocks",
                           "possible_hits_if_unknown_clocks_were_early")
READINESS_GROUPS = ("all_known_late_orders", "selected_known_late_orders")
DELAY_COUNTS = ("known_late_before_handoff", "daily_slot_ceiling", "selected_before_handoff",
                "selected_lost_since_ready")
OPTIMISTIC_DELAY_COUNTS = ("optimistic_daily_slot_ceiling", "optimistic_selected_before_handoff")
WAIT_STAGES = ("waiting_for_close", "waiting_for_approval_evidence", "waiting_for_freeze", "waiting_for_scores")
HANDOFF_STAGES = ("by_day_end", *WAIT_STAGES, "after_ready", "after_freeze_missing_ready", "missing_handoff")
DISPATCH_COUNTS = ("sent_before_handoff", "sent_at_or_after_handoff",
                   "no_success_observed_through_handoff", "no_success_observation_ends_before_handoff")
DELIVERY_COUNTS = (*DISPATCH_COUNTS[:2], "sent_missing_handoff", *DISPATCH_COUNTS[2:], "no_success_missing_handoff")


@dataclass(frozen=True)
class SuccessfulNotification:
    receipt_id: str
    sent_at: datetime


def read_notifications(records, selected, order_clocks, earliest, observed_through):
    sent = {}
    receipt_ids = set()
    for where, row in records:
        order = field(row, "order_id", where, str)
        receipt = field(row, "notification_id", where, str)
        if order not in selected:
            raise HandoffError(f"Notification is outside the declared run's selection in {where}")
        if order in sent or receipt in receipt_ids:
            raise HandoffError(f"Duplicate order or notification receipt in {where}")
        if timestamp(row, "prediction_time", where) != order_clocks[order]:
            raise HandoffError(f"Notification approval time differs from the roster in {where}")
        sent_at = timestamp(row, "sent_at", where)
        if not earliest <= sent_at <= observed_through:
            raise HandoffError(f"Notification timestamp is outside the checked delivery window in {where}")
        receipt_ids.add(receipt)
        sent[order] = SuccessfulNotification(receipt, sent_at)
    return sent


def handoff_metrics(lead_times, receipt_count):
    positive_lead = [seconds for seconds in lead_times if seconds > 0]
    return {"before_handoff": len(positive_lead), "at_or_after_handoff": len(lead_times) - len(positive_lead),
            "handoff_unknown": receipt_count - len(lead_times), "lead_time_seconds": duration_summary(positive_lead)}


def recall_before_handoff(known_late_orders, successful_late_receipts):
    early = successful_late_receipts["before_handoff"]
    unresolved = successful_late_receipts["handoff_unknown"]
    return {
        "known_late_orders": known_late_orders,
        "confirmed_recall": early / known_late_orders if known_late_orders else None,
        "recall_if_unknown_handoffs_were_early": (early + unresolved) / known_late_orders if known_late_orders else None,
    }


def readiness_before_handoff(orders, ready, handoffs):
    observed = [handoffs[order] for order in orders if order in handoffs]
    missing_handoff = len(orders) - len(observed)
    if ready is None:
        return {"ready_before_handoff": 0, "ready_at_or_after_handoff": 0,
                "missing_ready_clock": len(observed), "missing_handoff_clock": 0,
                "missing_both_clocks": missing_handoff}, []
    lead_times = [(handoff - ready).total_seconds() for handoff in observed if ready < handoff]
    return {"ready_before_handoff": len(lead_times), "ready_at_or_after_handoff": len(observed) - len(lead_times),
            "missing_ready_clock": 0, "missing_handoff_clock": missing_handoff, "missing_both_clocks": 0}, lead_times


def summarize_readiness_leads(leads):
    return {group: {"measured_orders": len(seconds), "lead_time_seconds": duration_summary(seconds)}
            for group, seconds in leads.items()}


def capacity_ceiling_rates(counts):
    late = counts["known_late_orders"]
    confirmed = counts["possible_hits_with_confirmed_clocks"]
    possible = counts["possible_hits_if_unknown_clocks_were_early"]
    return {
        **counts,
        "recall_ceiling_with_confirmed_clocks": confirmed / late if late else None,
        "recall_ceiling_if_unknown_clocks_were_early": possible / late if late else None,
    }


def possible_before_handoff(counts):
    # With no score clock, roster freeze is still a hard lower bound on readiness.
    return counts["after_ready"] + counts["after_freeze_missing_ready"] + counts["missing_handoff"]


def before_handoff_capacity_ceiling(stages, slots):
    counts = stages["all_known_late_orders"]
    return capacity_ceiling_rates({
        "daily_slots": slots, "known_late_orders": sum(counts.values()),
        "possible_hits_with_confirmed_clocks": min(slots, counts["after_ready"]),
        "possible_hits_if_unknown_clocks_were_early": min(slots, possible_before_handoff(counts)),
    })


def dispatch_after_early_readiness(orders, ready, handoffs, sent, observed_through):
    ready_orders = {order for order in orders if order in handoffs and ready < handoffs[order]} if ready else set()
    successful = ready_orders & sent.keys()
    before_handoff = sum(sent[order].sent_at < handoffs[order] for order in successful)
    without_success = ready_orders - successful
    observed_handoff = sum(handoffs[order] <= observed_through for order in without_success)
    return {
        "sent_before_handoff": before_handoff,
        "sent_at_or_after_handoff": len(successful) - before_handoff,
        "no_success_observed_through_handoff": observed_handoff,
        "no_success_observation_ends_before_handoff": len(without_success) - observed_handoff,
    }


def before_handoff_gap(capacity, selected_before_handoff, dispatch):
    return {
        "selection_shortfall": capacity["possible_hits_with_confirmed_clocks"] - selected_before_handoff,
        "selected_observed_misses": dispatch["sent_at_or_after_handoff"] + dispatch["no_success_observed_through_handoff"],
        "selected_observation_incomplete": dispatch["no_success_observation_ends_before_handoff"],
    }


def selected_late_delivery(orders, handoffs, sent, observed_through):
    """Place every selected known late order in one bucket, even without score clocks."""
    counts = dict.fromkeys(DELIVERY_COUNTS, 0)
    for order in orders:
        handoff = handoffs.get(order)
        if handoff is None:
            key = "sent_missing_handoff" if order in sent else "no_success_missing_handoff"
        elif order in sent:
            key = "sent_before_handoff" if sent[order].sent_at < handoff else "sent_at_or_after_handoff"
        elif handoff <= observed_through:
            key = "no_success_observed_through_handoff"
        else:
            key = "no_success_observation_ends_before_handoff"
        counts[key] += 1
    return counts


def sum_selected_late_delivery(rows):
    return {key: sum(row["selected_late_delivery"][key] for row in rows) for key in rows[0]["selected_late_delivery"]}


def observed_receipt_recall_bounds(late, early, missing, unknown, unknown_early, unknown_missing):
    """Keep the observed receipts fixed, varying outcome labels and missing handoff clocks together."""
    # In the lower case, unknown outcomes with confirmed early receipts cannot add misses.
    low_total = late + unknown - unknown_early
    # In the upper case, a new hit must also enter the denominator.
    high_total = late + unknown_early + unknown_missing
    high_hits = early + missing + unknown_early + unknown_missing
    if not late:
        status = "no_known_late"
    elif high_hits * 10 < 3 * high_total:
        status = "below_even_best_case"
    elif early * 10 >= 3 * low_total:
        status = "meets_even_worst_case"
    else:
        status = "depends_on_unknowns"
    return {
        "unknown_outcomes_sent_before_handoff": unknown_early,
        "unknown_outcomes_sent_missing_handoff": unknown_missing,
        "unknown_outcomes_without_possible_early_receipt": unknown - unknown_early - unknown_missing,
        "minimum": early / low_total if low_total else (1.0 if unknown else None),
        "maximum": high_hits / high_total if high_total else (0.0 if unknown else None),
        "target_30_percent": status,
    }


def combined_receipt_bounds(rows, delivery):
    parts = [row["observed_receipt_recall_bounds"] for row in rows]
    return observed_receipt_recall_bounds(
        sum(row["outcomes"]["late"] for row in rows),
        delivery["sent_before_handoff"], delivery["sent_missing_handoff"],
        sum(row["outcomes"]["unknown"] for row in rows),
        sum(part["unknown_outcomes_sent_before_handoff"] for part in parts),
        sum(part["unknown_outcomes_sent_missing_handoff"] for part in parts),
    )


def handoff_by_stage(approval, ready, handoffs, late, selected):
    """Assign each known late order to one interval, preserving the day's slot limit."""
    timing = approval.summary["roster_timing"]
    limits = (approval.day.end, datetime.fromisoformat(timing["upstream_closed_at_utc"]),
              datetime.fromisoformat(timing["approval_evidence_queryable_at_utc"]),
              datetime.fromisoformat(timing["roster_frozen_at_utc"]), ready)
    stages = HANDOFF_STAGES
    groups = {key: dict.fromkeys(stages, 0) for key in READINESS_GROUPS}
    for order in late:
        clock = handoffs.get(order)
        if clock is None:
            stage = "missing_handoff"
        else:
            stage = "after_ready" if ready is not None else "after_freeze_missing_ready"
            for name, end in zip(stages, limits):
                if end is not None and clock <= end:
                    stage = name
                    break
        groups["all_known_late_orders"][stage] += 1
        if order in selected:
            groups["selected_known_late_orders"][stage] += 1

    ceiling = stage_slot_changes(groups["all_known_late_orders"], len(selected))
    return {**groups, "daily_slot_ceiling_changes": ceiling}


def stage_slot_changes(counts, slots):
    """Count a lost opportunity only when the day's capacity can no longer be filled."""
    remaining = sum(counts.values()) - counts["missing_handoff"] - counts["by_day_end"]
    ceiling = {"at_day_end": min(slots, remaining)}
    for name in WAIT_STAGES:
        # A handoff reduces the ceiling only if no other eligible late order can fill its slot.
        ceiling[name] = min(slots, remaining) - min(slots, remaining - counts[name])
        remaining -= counts[name]
    ceiling["at_ready"] = min(slots, counts["after_ready"])
    ceiling["missing_ready_clock"] = min(slots, counts["after_freeze_missing_ready"])
    return ceiling


def match_outcomes(folder, descriptor, delivery, selected, sent, observed_through, *, ready, delay_minutes):
    path, digest = file_descriptor(folder, descriptor, "outcome_manifest", ".json")
    outcomes = verify_outcomes(path, expected_digest=digest, verified_scores=delivery)
    if outcomes.cutoff < observed_through:
        raise HandoffError("Outcome evaluation cutoff precedes the notification observation end")
    handoffs, handoff_leads = {"status": "not_declared"}, None
    carrier_times = outcomes.carrier_handoffs or {}
    if outcomes.carrier_handoffs is not None:
        leads = {order: (carrier_times[order] - receipt.sent_at).total_seconds()
                 for order, receipt in sent.items() if order in carrier_times}
        handoff_leads = {"all_successful_receipts": list(leads.values()),
                         "known_late_receipts": [seconds for order, seconds in leads.items() if order in outcomes.late]}
        handoffs = {"status": "handoff_clocks_checked",
                    "all_successful_receipts": handoff_metrics(handoff_leads["all_successful_receipts"], len(sent)),
                    "known_late_receipts": handoff_metrics(handoff_leads["known_late_receipts"],
                                                           len(sent.keys() & outcomes.late))}
        handoffs["known_late_before_handoff_recall"] = recall_before_handoff(len(outcomes.late),
                                                                            handoffs["known_late_receipts"])
    selected_late = selected & outcomes.late
    unknown_outcomes = outcomes.summary["outcomes"]["unknown"]
    readiness, leads = readiness_before_handoff(outcomes.late, ready, carrier_times)
    selected_readiness, selected_leads = readiness_before_handoff(selected_late, ready, carrier_times)
    readiness_leads = dict(zip(READINESS_GROUPS, (leads, selected_leads), strict=True))
    stages = handoff_by_stage(delivery.approval, ready, carrier_times, outcomes.late, selected)
    capacity = before_handoff_capacity_ceiling(stages, len(selected))
    dispatch = dispatch_after_early_readiness(selected_late, ready, carrier_times, sent, observed_through)
    delivered = selected_late_delivery(selected_late, carrier_times, sent, observed_through)
    sent_unknown = sent.keys() - outcomes.late - outcomes.on_time
    early_unknown = sum(sent[order].sent_at < carrier_times[order] for order in sent_unknown & carrier_times.keys())
    summary = {
        "status": "outcomes_matched", "outcome_manifest_sha256": outcomes.summary["outcome_manifest_sha256"],
        "evaluation_cutoff_utc": outcomes.cutoff.isoformat(), "outcomes": outcomes.summary["outcomes"],
        "planned": selection_metrics(selected, outcomes.late, outcomes.on_time, unknown_outcomes=unknown_outcomes),
        "successful_receipts": selection_metrics(sent.keys(), outcomes.late, outcomes.on_time,
                                                unknown_outcomes=unknown_outcomes),
        "carrier_handoff": handoffs,
        "selected_late_delivery": delivered,
        "observed_receipt_recall_bounds": observed_receipt_recall_bounds(
            len(outcomes.late), delivered["sent_before_handoff"], delivered["sent_missing_handoff"],
            unknown_outcomes, early_unknown, len(sent_unknown - carrier_times.keys()),
        ),
        "handoff_by_stage": stages,
        "before_handoff_capacity_ceiling": capacity,
        "before_handoff_gap": before_handoff_gap(capacity, selected_readiness["ready_before_handoff"], dispatch),
        "readiness_lead_time": summarize_readiness_leads(readiness_leads),
        "readiness_vs_handoff": {
            "all_known_late_orders": readiness,
            "selected_known_late_orders": selected_readiness,
            "dispatch_for_selected_ready_before_handoff": dispatch,
        },
    }
    if delay_minutes:
        possible_leads = readiness_leads
        if ready is None:
            # A missing score timestamp never makes the roster available before its freeze.
            freeze = datetime.fromisoformat(delivery.approval.summary["roster_timing"]["roster_frozen_at_utc"])
            possible_leads = {
                name: readiness_before_handoff(orders, freeze, carrier_times)[1]
                for name, orders in zip(READINESS_GROUPS, (outcomes.late, selected_late), strict=True)
            }
        summary.update(dispatch_delays(delay_minutes, len(selected), summary, readiness_leads, possible_leads))
    return summary, outcomes.label_rule_ref, handoff_leads, readiness_leads


@dataclass(frozen=True)
class VerifiedNotifications:
    summary: dict
    dispatch_policy_ref: str
    label_rule_ref: str | None
    receipts: dict[str, SuccessfulNotification]
    approval_waits: list[float]
    ready_waits: list[float] | None
    handoff_leads: dict[str, list[float]] | None
    readiness_leads: dict[str, list[float]] | None
    delivery: VerifiedDelivery
    window_start: datetime
    window_end: datetime


def verify_notifications(manifest_path, *, expected_date=None, delay_minutes=()):
    manifest_path = manifest_path.resolve()
    raw = read_bytes(manifest_path, "notification manifest")
    manifest = parse_object(raw, "notification manifest")
    if field(manifest, "schema", "manifest", str) != SCHEMA:
        raise HandoffError("Unrecognized daily notification schema")
    field(manifest, "notification_source_ref", "manifest", str)
    dispatch_policy_ref = field(manifest, "dispatch_policy_ref", "manifest", str)
    run = run_key(field(manifest, "run", "manifest", dict), "manifest.run")
    observed_through = timestamp(manifest, "observed_through", "manifest")
    files = field(manifest, "files", "manifest", dict)
    descriptors = {label: file_descriptor(manifest_path.parent, field(files, label, "files", dict), label, suffix)
                   for label, suffix in FILES.items()}
    score_path, score_digest = descriptors["score_delivery"]
    verified = verify_delivery(score_path, expected_digest=score_digest, include_selections=True)
    approval = verified.approval
    if expected_date is not None and approval.day.date != expected_date:
        raise HandoffError(f"Expected business date {expected_date.isoformat()}, received {approval.day.date.isoformat()}")
    ready_clock = verified.summary["score_timing"].get("roster_and_scores_ready_at_utc")
    freeze = datetime.fromisoformat(approval.summary["roster_timing"]["roster_frozen_at_utc"])
    ready = datetime.fromisoformat(ready_clock) if ready_clock is not None else None
    earliest = ready or freeze
    if observed_through < earliest:
        raise HandoffError("Notification observation ends before the roster and available score evidence")
    selected = verified.selections[run]
    sent = read_notifications(packet_records(*descriptors["successful_notifications"], "successful_notifications"),
                              selected, approval.order_clocks, earliest, observed_through)
    waits = [(receipt.sent_at - approval.order_clocks[order]).total_seconds() for order, receipt in sent.items()]
    after_ready = [(receipt.sent_at - ready).total_seconds() for receipt in sent.values()] if ready is not None else None
    outcomes, label_rule_ref, handoff_leads, readiness_leads = {"status": "not_declared"}, None, None, None
    if "outcome_manifest" in files:
        descriptor = field(files, "outcome_manifest", "files", dict)
        outcomes, label_rule_ref, handoff_leads, readiness_leads = match_outcomes(
            manifest_path.parent, descriptor, verified, selected, sent, observed_through,
            ready=ready, delay_minutes=delay_minutes,
        )
    model = next(row for row in verified.summary["runs"] if (row["version"], row["seed"]) == run)
    summary = {
        "schema": SCHEMA, "status": "notification_receipts_checked", "day": approval.summary["day"],
        "approval_scope_sha256": approval.summary["approval_scope_sha256"],
        "observed_through_utc": observed_through.isoformat(), "roster_and_scores_ready_at_utc": ready_clock,
        "observation": {
            "roster_frozen_to_observation_end_seconds": (observed_through - freeze).total_seconds(),
            "ready_to_observation_end_seconds": (observed_through - ready).total_seconds() if ready is not None else None,
        },
        "approval_manifest_sha256": approval.manifest_sha256, "score_manifest_sha256": verified.manifest_sha256,
        "notification_manifest_sha256": sha256(raw).hexdigest(), "run": {"version": run[0], "seed": run[1]},
        "model_identity_sha256": model["model_identity_sha256"],
        "eligible_orders": len(approval.order_clocks), "daily_capacity": len(selected),
        "successful_receipts": len(sent), "selected_without_success_receipt": len(selected) - len(sent),
        "approval_to_sent_seconds": duration_summary(waits),
        "ready_to_sent_seconds": duration_summary(after_ready) if after_ready is not None else None,
        "notification_outcomes": outcomes, "source_review": "required", "model_applicability": "not_checked",
    }
    return VerifiedNotifications(summary, dispatch_policy_ref, label_rule_ref, sent, waits, after_ready,
                                 handoff_leads, readiness_leads, verified, earliest, observed_through)


def dispatch_delay_coverage(readiness):
    coverage = {}
    for group in READINESS_GROUPS:
        counts = readiness[group]
        measured = counts["ready_before_handoff"] + counts["ready_at_or_after_handoff"]
        missing = counts["missing_ready_clock"] + counts["missing_handoff_clock"] + counts["missing_both_clocks"]
        if not measured:
            status = "no_comparable_clocks" if missing else "no_known_late_orders"
        else:
            status = "partial" if missing else "complete"
        coverage[group] = {"status": status, "comparable_orders": measured, "orders_missing_clocks": missing}
    return coverage


def dispatch_delays(delay_minutes, slots, matched, leads, possible_leads):
    """Keep observed opportunities separate from the best case with incomplete clocks."""
    selected = leads["selected_known_late_orders"]
    stages = matched["handoff_by_stage"]
    scenarios = []
    for minutes in sorted(set(delay_minutes)):
        seconds = minutes * 60
        reachable = sum(lead > seconds for lead in leads["all_known_late_orders"])
        retained = sum(lead > seconds for lead in selected)
        possible = {
            name: stages[name]["missing_handoff"] + sum(lead > seconds for lead in times)
            for name, times in possible_leads.items()
        }
        scenarios.append({
            "minutes_after_ready": minutes,
            "known_late_before_handoff": reachable,
            "daily_slot_ceiling": min(reachable, slots),
            "optimistic_daily_slot_ceiling": min(possible["all_known_late_orders"], slots),
            "selected_before_handoff": retained,
            "optimistic_selected_before_handoff": possible["selected_known_late_orders"],
            "selected_lost_since_ready": len(selected) - retained,
        })
    return {"dispatch_delay_scenarios": scenarios,
            "dispatch_delay_coverage": dispatch_delay_coverage(matched["readiness_vs_handoff"])}


def check_notifications(manifest_path, *, delay_minutes=()):
    return verify_notifications(manifest_path, delay_minutes=delay_minutes).summary


def same_day_budget(previous_orders, updated_orders, capacity):
    """Count one slot per distinct order across both revisions, using the revised cap."""
    remaining = max(0, capacity - len(previous_orders))
    additional = len(updated_orders - previous_orders)
    return {
        "updated_capacity": capacity,
        "remaining_after_previous_successes": remaining,
        "previous_successes_above_capacity": max(0, len(previous_orders) - capacity),
        "additional_orders": additional,
        "additional_orders_above_remaining": max(0, additional - remaining),
    }


def compare_notified_to_updated_scores(paths):
    previous_path, updated_path = paths
    previous = verify_notifications(previous_path)
    updated = verify_delivery(updated_path, include_selections=True)
    approvals = compare_reconciled_revisions(previous.delivery.approval, updated.approval)

    run = previous.summary["run"]
    key = run["version"], run["seed"]
    previous_selection = previous.delivery.selections[key]
    selected = updated.selections[key]
    eligible = updated.approval.order_clocks.keys()
    sent = previous.receipts.keys()
    selected_without_previous_success = selected - sent
    return {
        "status": "notified_orders_compared", "approval_changes": approvals, "run": run,
        "model_identity_matches": previous.delivery.models[key] == updated.models[key],
        "previous_notification_manifest_sha256": previous.summary["notification_manifest_sha256"],
        "previous_score_manifest_sha256": previous.delivery.manifest_sha256,
        "updated_score_manifest_sha256": updated.manifest_sha256,
        "previous_observed_through_utc": previous.summary["observed_through_utc"],
        "previous_successful_receipts": len(sent),
        "previous_success_still_selected": len(sent & selected),
        "previous_success_eligible_not_selected": len((sent & eligible) - selected),
        "previous_success_no_longer_eligible": len(sent - eligible),
        "same_day_budget_if_prior_successes_count": same_day_budget(sent, selected, len(selected)),
        "updated_selected_without_previous_success": len(selected_without_previous_success),
        "updated_selected_without_previous_success_breakdown": {
            "retained_from_previous_selection": len(selected_without_previous_success & previous_selection),
            "newly_selected": len(selected_without_previous_success - previous_selection),
        },
        "source_review": "required", "dispatch_policy_review": "required",
    }


def receipt_details_by_id(verified):
    clocks = verified.delivery.approval.order_clocks
    return {receipt.receipt_id: (order, clocks[order], receipt.sent_at)
            for order, receipt in verified.receipts.items()}


def compare_receipt_window(details, other_details, other_revision):
    sent_times = [details[key][2] for key in details.keys() - other_details.keys()]
    before = sum(sent < other_revision.window_start for sent in sent_times)
    after = sum(sent > other_revision.window_end for sent in sent_times)
    return {
        "before_other_window": before,
        "within_both_windows": len(sent_times) - before - after,
        "after_other_window": after,
    }


def compare_notification_revisions(paths):
    previous_path, updated_path = paths
    previous, updated = verify_notifications(previous_path), verify_notifications(updated_path)
    approvals = compare_reconciled_revisions(previous.delivery.approval, updated.delivery.approval)

    earlier, later = previous.receipts, updated.receipts
    prior_details, later_details = receipt_details_by_id(previous), receipt_details_by_id(updated)
    shared_orders = earlier.keys() & later.keys()
    shared_ids = prior_details.keys() & later_details.keys()
    identical = sum(prior_details[key] == later_details[key] for key in shared_ids)
    previous_only = compare_receipt_window(prior_details, later_details, updated)
    updated_only = compare_receipt_window(later_details, prior_details, previous)
    summary_fields = ("notification_manifest_sha256", "score_manifest_sha256", "run",
                      "model_identity_sha256", "observed_through_utc", "successful_receipts")
    return {
        "status": "notification_revisions_compared", "approval_changes": approvals,
        "previous": {key: previous.summary[key] for key in summary_fields},
        "updated": {key: updated.summary[key] for key in summary_fields},
        "dispatch_policy_ref_matches": previous.dispatch_policy_ref == updated.dispatch_policy_ref,
        "unique_notified_orders": len(earlier) + len(later) - len(shared_orders),
        "same_day_budget_if_prior_successes_count": same_day_budget(
            earlier.keys(), later.keys(), updated.delivery.summary["daily_capacity_per_run"]),
        "orders_reported_in_both_revisions": len(shared_orders),
        "orders_with_distinct_receipt_ids": sum(earlier[order].receipt_id != later[order].receipt_id
                                                for order in shared_orders),
        "identical_receipt_records": identical,
        "shared_receipt_ids_with_conflicting_details": len(shared_ids) - identical,
        "receipt_ids_by_revision": {
            "previous_only": sum(previous_only.values()),
            "updated_only": sum(updated_only.values()),
            "updated_only_sent_by_previous_cutoff": updated_only["before_other_window"] + updated_only["within_both_windows"],
        },
        "receipt_window_comparison": {
            "previous_start_utc": previous.window_start.isoformat(),
            "updated_start_utc": updated.window_start.isoformat(),
            "previous_only": previous_only,
            "updated_only": updated_only,
        },
        "source_review": "required", "dispatch_policy_review": "required",
    }


def summarize_handoff_days(lead_days, receipt_metrics, checked_days):
    summary = {"status": "handoff_clocks_checked" if lead_days else "not_declared",
               "days_with_carrier_source": len(lead_days), "checked_days": checked_days}
    if not lead_days:
        return summary
    counts = {"all_successful_receipts": receipt_metrics["selected_orders"],
              "known_late_receipts": receipt_metrics["true_positives"]}
    for group, count in counts.items():
        lead_times = [seconds for day in lead_days for seconds in day[group]]
        summary[group] = handoff_metrics(lead_times, count)
    late_orders = receipt_metrics["true_positives"] + receipt_metrics["false_negatives"]
    summary["known_late_before_handoff_recall"] = recall_before_handoff(late_orders, summary["known_late_receipts"])
    return summary


def notification_scope(days, label_groups):
    matched = sum(day["notification_outcomes"]["status"] == "outcomes_matched" for day in days)
    coverage = {"matched_days": matched, "checked_days": len(days)}
    if matched != len(days):
        return {"status": "missing_outcome_evidence", **coverage}
    if len(label_groups) > 1:
        return {"status": "different_label_rules", **coverage}
    if len({(day["run"]["version"], day["run"]["seed"]) for day in days}) > 1:
        return {"status": "different_runs", **coverage}
    if len({day["model_identity_sha256"] for day in days}) > 1:
        return {"status": "models_changed", **coverage}
    return {"status": "summarized", **coverage}


def sum_readiness(rows):
    readiness = [row["readiness_vs_handoff"] for row in rows]
    return {
        group: {name: sum(day[group][name] for day in readiness) for name in counts}
        for group, counts in readiness[0].items()
    }


def summarize_dispatch_delays(rows, readiness):
    # Each day has already applied its own capacity. Unused slots cannot cross dates.
    scenarios = []
    for group in zip(*(row["dispatch_delay_scenarios"] for row in rows), strict=True):
        point = {"minutes_after_ready": group[0]["minutes_after_ready"]}
        counts = DELAY_COUNTS
        if "optimistic_daily_slot_ceiling" in group[0]:
            counts += OPTIMISTIC_DELAY_COUNTS
        for key in counts:
            point[key] = sum(row[key] for row in group)
        scenarios.append(point)
    return {"dispatch_delay_coverage": dispatch_delay_coverage(readiness),
            "dispatch_delay_scenarios": scenarios}


def delay_target_on_known(scenarios, required):
    """Only describe the tested minutes. An untested interval may contain the transition."""
    if required is None:
        return {"status": "no_known_late"}

    def thresholds(confirmed, optimistic):
        sufficient = [point["minutes_after_ready"] for point in scenarios if point[confirmed] >= required]
        uncertain = [point["minutes_after_ready"] for point in scenarios
                     if point[confirmed] < required <= point[optimistic]]
        below = [point["minutes_after_ready"] for point in scenarios if point[optimistic] < required]
        return {
            "last_tested_meeting_with_confirmed_clocks": max(sufficient, default=None),
            "first_tested_depending_on_clocks": min(uncertain, default=None),
            "first_tested_below_even_if_favorable": min(below, default=None),
        }

    return {
        "status": "evaluated",
        "daily_slot_ceiling": thresholds("daily_slot_ceiling", "optimistic_daily_slot_ceiling"),
        "selected_before_handoff": thresholds("selected_before_handoff", "optimistic_selected_before_handoff"),
    }


def target_shortfall_breakdown(required, *, slots, capacity, selected, possible, delivery):
    """Apply each limit once, in order, to the monthly target for known late orders."""
    if required is None:
        return None
    early = delivery["sent_before_handoff"]
    sent = early + delivery["sent_missing_handoff"]
    pending = delivery["no_success_observation_ends_before_handoff"] + delivery["no_success_missing_handoff"]
    limits = (
        ("daily_slots", slots),
        ("readiness", capacity),
        ("selection", selected),
        ("selected_timing", possible),
        ("observed_dispatch_misses", sent + pending),
        ("incomplete_observation", sent),
        ("sent_missing_handoff", early),
    )
    remaining = required
    losses = {}
    for name, limit in limits:
        losses[name] = max(0, remaining - limit)
        remaining -= losses[name]
    return losses


def monthly_before_handoff(days, label_rules, *, include_delays=True):
    """Keep the 30% diagnostic local to each month, even when model versions change between months."""
    months = defaultdict(dict)
    for date, day in days.items():
        months[date[:7]][date] = day
    results = {}
    for month, group in months.items():
        rules = {label_rules[date] for date in group if date in label_rules}
        scope = notification_scope(group.values(), rules)
        scope["calendar_days"] = monthrange(*map(int, month.split("-")))[1]
        results[month] = scope
        if scope["status"] != "summarized":
            continue
        first = next(iter(group.values()))
        rows = [day["notification_outcomes"] for day in group.values()]
        late = sum(row["outcomes"]["late"] for row in rows)
        required = (3 * late + 9) // 10 if late else None
        if include_delays and "dispatch_delay_scenarios" in rows[0]:
            scope.update(summarize_dispatch_delays(rows, sum_readiness(rows)))
            scope["dispatch_delay_target_on_known"] = delay_target_on_known(scope["dispatch_delay_scenarios"], required)
        slots = sum(min(row["before_handoff_capacity_ceiling"]["daily_slots"], row["outcomes"]["late"])
                    for row in rows)
        capacity = sum(row["before_handoff_capacity_ceiling"]["possible_hits_if_unknown_clocks_were_early"]
                       for row in rows)
        selected = sum(row["planned"]["true_positives"] for row in rows)
        possible = sum(possible_before_handoff(row["handoff_by_stage"]["selected_known_late_orders"]) for row in rows)
        delivery = sum_selected_late_delivery(rows)
        early = delivery["sent_before_handoff"]
        unknown = delivery["sent_missing_handoff"]
        if not late:
            outcome = "no_known_late"
        elif capacity < required:
            outcome = "insufficient_daily_capacity_before_handoff"
        elif selected < required:
            outcome = "insufficient_selected_late_orders"
        elif possible < required:
            outcome = "insufficient_selected_before_handoff"
        elif early >= required:
            outcome = "met_on_observed_receipts"
        elif early + unknown >= required:
            outcome = "depends_on_missing_handoff_clocks"
        else:
            outcome = "insufficient_observed_receipts"
        scope.update(
            run=first["run"], model_identity_sha256=first["model_identity_sha256"],
            known_late=late, unknown_outcomes=sum(row["outcomes"]["unknown"] for row in rows),
            hits_needed_for_30_percent_on_known=required, optimistic_daily_slot_ceiling=capacity,
            selected_known_late=selected, optimistic_selected_before_handoff=possible,
            unselected_known_late=late - selected, selected_late_delivery=delivery,
            observed_receipt_recall_bounds=combined_receipt_bounds(rows, delivery),
            receipts_before_handoff=early, receipts_missing_handoff_clock=unknown,
            target_30_percent_on_known=outcome,
            target_shortfall_breakdown=target_shortfall_breakdown(
                required, slots=slots, capacity=capacity, selected=selected, possible=possible, delivery=delivery,
            ),
        )
    return results


def sum_handoff_stages(matched):
    """Sum per-day counts, keeping each day's slot ceiling separate."""
    return {
        group: {key: sum(day["handoff_by_stage"][group][key] for day in matched) for key in counts}
        for group, counts in matched[0]["handoff_by_stage"].items()
    }


def summarize_notification_outcomes(days, label_groups, lead_days, ready_lead_days):
    coverage = notification_scope(days, label_groups)
    if coverage["status"] != "summarized":
        return coverage
    matched = [day["notification_outcomes"] for day in days]
    delivery = sum_selected_late_delivery(matched)
    receipt_metrics = summarize_selection_days([row["successful_receipts"] for row in matched])
    readiness_counts = sum_readiness(matched)
    if "dispatch_delay_scenarios" in matched[0]:
        coverage.update(summarize_dispatch_delays(matched, readiness_counts))
    return {
        **coverage,
        "outcome_order_days": {name: sum(row["outcomes"][name] for row in matched) for name in OUTCOME_LABELS},
        "planned": summarize_selection_days([row["planned"] for row in matched]),
        "successful_receipts": receipt_metrics,
        "carrier_handoff": summarize_handoff_days(lead_days, receipt_metrics, len(matched)),
        "selected_late_delivery": delivery,
        "observed_receipt_recall_bounds": combined_receipt_bounds(matched, delivery),
        "handoff_by_stage": sum_handoff_stages(matched),
        "before_handoff_capacity_ceiling": capacity_ceiling_rates({
            key: sum(day["before_handoff_capacity_ceiling"][key] for day in matched) for key in CAPACITY_CEILING_COUNTS
        }),
        "before_handoff_gap": {key: sum(day["before_handoff_gap"][key] for day in matched)
                               for key in matched[0]["before_handoff_gap"]},
        "readiness_lead_time": summarize_readiness_leads({
            group: [seconds for day in ready_lead_days for seconds in day[group]] for group in READINESS_GROUPS
        }),
        "readiness_vs_handoff": readiness_counts,
    }


def check_notification_calendar(path, *, delay_minutes=()):
    folders = calendar_folders(path)
    report = check_notification_days(folders, delay_minutes=delay_minutes)
    return {**report, "calendar_coverage": calendar_coverage(folders)}


def summarize_observations(days):
    observations = [day["observation"] for day in days]
    after_freeze = [row["roster_frozen_to_observation_end_seconds"] for row in observations]
    after_ready = [row["ready_to_observation_end_seconds"] for row in observations
                   if row["ready_to_observation_end_seconds"] is not None]
    return {
        "checked_days": len(observations), "days_with_ready_clock": len(after_ready),
        "roster_frozen_to_observation_end_seconds": duration_summary(after_freeze),
        "ready_to_observation_end_seconds": duration_summary(after_ready) if after_ready else None,
    }


def count_repeated_dates(dates_by_id):
    repeated = [dates for dates in dates_by_id.values() if len(dates) > 1]
    return len(repeated), Counter(day for dates in repeated for day in dates)


def check_notification_days(folders, *, delay_minutes=()):
    policies, label_rules = {}, {}
    order_days, receipt_days = defaultdict(list), defaultdict(list)
    approval_waits, ready_waits = [], []
    lead_days, ready_lead_days = [], []
    ready_days = 0

    def check_day(folder, day):
        nonlocal ready_days
        verified = verify_notifications(calendar_manifest(folder, NOTIFICATION_MANIFEST), expected_date=day,
                                        delay_minutes=delay_minutes)
        date = day.isoformat()
        policies[date] = verified.dispatch_policy_ref
        if verified.label_rule_ref is not None:
            label_rules[date] = verified.label_rule_ref
        if verified.handoff_leads is not None:
            lead_days.append(verified.handoff_leads)
        if verified.readiness_leads is not None:
            ready_lead_days.append(verified.readiness_leads)
        for order, receipt in verified.receipts.items():
            order_days[order].append(date)
            receipt_days[receipt.receipt_id].append(date)
        approval_waits.extend(verified.approval_waits)
        if verified.ready_waits is not None:
            ready_days += 1
            ready_waits.extend(verified.ready_waits)
        return verified.summary

    days = {day.isoformat(): outcome(lambda: check_day(folder, day))
            for day, folder in sorted(folders.items())}
    policy_groups = calendar_reference_groups(policies)
    label_groups = calendar_reference_groups(label_rules)
    status = combined_status(days, "notification_receipts_checked")
    totals, totals_status = None, "incomplete_day_checks"
    if status == "notification_receipts_checked":
        totals_status = calendar_scope_status(days.values())
        if totals_status == "complete" and len(policy_groups) > 1:
            totals_status = "different_dispatch_policies"
        if totals_status == "complete":
            counts = ("daily_capacity", "successful_receipts", "selected_without_success_receipt")
            repeated_orders, orders_by_date = count_repeated_dates(order_days)
            repeated_receipts, receipts_by_date = count_repeated_dates(receipt_days)
            totals = {
                **{name: sum(day[name] for day in days.values()) for name in counts},
                "unique_notified_orders": len(order_days),
                "orders_notified_on_multiple_days": repeated_orders,
                "receipt_ids_reported_on_multiple_days": repeated_receipts,
                "repeated_notifications_by_day": {
                    day: {"repeated_orders": orders_by_date[day], "repeated_receipt_ids": receipts_by_date[day]}
                    for day in sorted(orders_by_date.keys() | receipts_by_date.keys())
                },
                "approval_to_sent_seconds": duration_summary(approval_waits),
                "ready_to_sent_seconds": duration_summary(ready_waits) if ready_days else None,
                "ready_to_sent_days": ready_days, "ready_to_sent_receipts": len(ready_waits),
                "observation": summarize_observations(days.values()),
                "monthly_before_handoff": monthly_before_handoff(days, label_rules),
                "notification_outcomes": summarize_notification_outcomes(days.values(), label_groups, lead_days,
                                                                         ready_lead_days),
            }
    report = {"status": status, "days": days, "totals_status": totals_status, "totals": totals,
              "source_review": "required", "model_applicability": "not_checked"}
    reference_groups = {"dispatch_policy_date_groups": policy_groups, "label_rule_date_groups": label_groups}
    conflicts = {name: groups for name, groups in reference_groups.items() if len(groups) > 1}
    if conflicts:
        report["scope_conflicts"] = conflicts
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path)
    source.add_argument("--calendar", type=Path)
    source.add_argument("--compare-updated-scores", type=Path, nargs=2,
                        metavar=("PREVIOUS_NOTIFICATIONS", "UPDATED_SCORES"),
                        help="Compare verified previous notifications to a newer frozen selection")
    source.add_argument("--compare-revisions", type=Path, nargs=2,
                        metavar=("PREVIOUS_NOTIFICATIONS", "UPDATED_NOTIFICATIONS"),
                        help="Compare verified notification receipts from two revisions of the same business day")
    parser.add_argument("--delay-minutes", type=int, nargs="+", metavar="MIN",
                        help="Simulate sending after readiness, using confirmed clocks and the original daily slots")
    args = parser.parse_args()
    delays = args.delay_minutes or []
    if delays and (args.compare_updated_scores or args.compare_revisions):
        parser.error("--delay-minutes requires --manifest or --calendar")
    if any(value < 0 for value in delays):
        parser.error("--delay-minutes requires nonnegative minutes")
    if args.calendar is not None:
        return report_cli(partial(check_notification_calendar, delay_minutes=delays), args.calendar)
    if args.compare_updated_scores is not None:
        return report_cli(compare_notified_to_updated_scores, args.compare_updated_scores)
    if args.compare_revisions is not None:
        return report_cli(compare_notification_revisions, args.compare_revisions)
    return report_cli(partial(check_notifications, delay_minutes=delays), args.manifest)


if __name__ == "__main__":
    raise SystemExit(main())
