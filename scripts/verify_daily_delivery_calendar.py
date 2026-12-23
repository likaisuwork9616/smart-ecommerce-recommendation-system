"""Verify that a daily delivery calendar's four reports use the same evidence revisions."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.check_daily_approval_handoff import (
    HandoffError, field, parse_object, publish_receipt, read_bytes, report_cli, roster_timing, timestamp,
)
from scripts.check_daily_frozen_scores import RUNS, score_readiness
from scripts.check_daily_handoff import (
    APPROVAL_MANIFEST, CHECKS, NOTIFICATION_MANIFEST, OUTCOME_MANIFEST, business_date, check_handoff_days,
    calendar_coverage, combined_status, date_ranges, inventory_problems, read_handoff_calendar,
)
from scripts.check_daily_notifications import (
    DELAY_COUNTS, DELIVERY_COUNTS, DISPATCH_COUNTS, HANDOFF_STAGES, OPTIMISTIC_DELAY_COUNTS, WAIT_STAGES,
    before_handoff_capacity_ceiling, before_handoff_gap, check_notification_days, delay_target_on_known,
    dispatch_delay_coverage, monthly_before_handoff, observed_receipt_recall_bounds, possible_before_handoff,
    recall_before_handoff, stage_slot_changes, sum_handoff_stages, sum_readiness, summarize_dispatch_delays,
    summarize_observations,
)
from scripts.daily_carrier_visibility import check_saved_visibility
from scripts.daily_receipt_durations import check_daily_waits, check_period_waits
from scripts.daily_selection_overlap import overlap_report
from scripts.evaluate_daily_handoff_outcomes import (
    OUTCOME_LABELS, READINESS_COUNTS, SELECTION_COUNTS, evaluate_outcome_days, monthly_readiness_summary,
    monthly_selection, readiness_summary, selection_summary as selection_from_counts,
)


EVIDENCE_SCHEMA = "daily_delivery_evidence_v1"
EVIDENCE_MANIFESTS = {APPROVAL_MANIFEST, OUTCOME_MANIFEST, NOTIFICATION_MANIFEST,
                      *(entry[0] for entry in CHECKS.values())}


def selection_conflicts(scores, outcomes, notifications):
    """Cross-check the frozen score, outcome and dispatch calculations for one date."""
    frozen = {(row["version"], row["seed"]): row for row in scores["runs"]}
    observed = {(row["version"], row["seed"]): row for row in outcomes["runs"]}
    key = notifications["run"]["version"], notifications["run"]["seed"]
    if (len(scores["runs"]) != len(RUNS) or len(outcomes["runs"]) != len(RUNS)
            or frozen.keys() != observed.keys() or frozen.keys() != set(RUNS) or key not in observed):
        return ["runs"]
    conflicts = []
    if (any(frozen[k]["model_identity_sha256"] != observed[k]["model_identity_sha256"] for k in frozen)
            or observed[key]["model_identity_sha256"] != notifications["model_identity_sha256"]):
        conflicts.append("model_identity")
    slots = scores["daily_capacity_per_run"]
    if (not slots == outcomes["daily_capacity_per_run"] == notifications["daily_capacity"]
            or any(frozen[k]["research_selections"] != slots or observed[k]["selected_orders"] != slots
                   for k in frozen)):
        conflicts.append("daily_capacity")
    linked = notifications["notification_outcomes"]
    if (linked["outcomes"] != outcomes["outcomes"]
            or any(observed[key][name] != linked["planned"][name] for name in SELECTION_COUNTS)):
        conflicts.append("planned_outcomes")
    stages = linked["handoff_by_stage"]["selected_known_late_orders"]
    expected = {
        "before_handoff": stages["after_ready"],
        "already_handed_off": stages["by_day_end"] + sum(stages[name] for name in WAIT_STAGES),
        "missing_handoff": stages["missing_handoff"],
        "missing_ready_after_freeze": stages["after_freeze_missing_ready"],
    }
    if (scores["score_timing"].get("roster_and_scores_ready_at_utc") != notifications["roster_and_scores_ready_at_utc"]
            or any(observed[key]["selected_late_at_readiness"][name] != value for name, value in expected.items())):
        conflicts.append("selected_late_at_readiness")
    return conflicts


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
    differences = selection_conflicts(handoff["frozen_score_delivery"], outcomes, notifications)
    if differences:
        return {"status": "mismatch", "conflicting_selection_fields": differences}
    return {"status": "revisions_matched"}


def evidence_manifests(inventory):
    days = field(inventory, "days", "inventory", dict)
    if not days:
        raise HandoffError("Delivery evidence must contain at least one business date")
    fingerprints = {}
    for day, row in days.items():
        try:
            business_date(day)
        except argparse.ArgumentTypeError:
            raise HandoffError("Invalid business date in delivery evidence") from None
        manifests = field(row, "manifests", "inventory day", dict)
        if manifests.keys() != EVIDENCE_MANIFESTS:
            raise HandoffError(f"Expected six manifests in the delivery evidence for {day}")
        digests = {name: field(manifest, "manifest_sha256", name, str) for name, manifest in manifests.items()}
        if any(not re.fullmatch(r"[0-9a-f]{64}", digest) for digest in digests.values()):
            raise HandoffError(f"Invalid manifest SHA-256 in the delivery evidence for {day}")
        fingerprints[day] = digests
    return fingerprints


def evidence_fingerprint(manifests_by_day):
    data = {"schema": EVIDENCE_SCHEMA, "manifests_by_day": manifests_by_day}
    payload = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")
    return sha256(payload).hexdigest()


def read_saved_receipt(path, *, expected_receipt_sha256=None):
    raw = read_bytes(path, "saved delivery receipt")
    if expected_receipt_sha256 is not None and sha256(raw).hexdigest() != expected_receipt_sha256:
        raise HandoffError("Saved delivery receipt file differs from the approved receipt SHA-256")
    receipt = parse_object(raw, "saved delivery receipt")
    if receipt.get("status") != "revisions_verified" or receipt.get("evidence_schema") != EVIDENCE_SCHEMA:
        raise HandoffError("Expected a verified delivery receipt with a supported evidence schema")
    digest = field(receipt, "evidence_sha256", "saved delivery receipt", str)
    checks = field(receipt, "checks", "saved delivery receipt", dict)
    manifests = evidence_manifests(field(checks, "inventory", "checks", dict))
    if evidence_fingerprint(manifests) != digest:
        raise HandoffError("Saved delivery receipt SHA-256 does not match its manifest inventory")
    return receipt, manifests


def read_saved_evidence(path, *, expected_receipt_sha256=None):
    receipt, manifests = read_saved_receipt(path, expected_receipt_sha256=expected_receipt_sha256)
    return receipt["evidence_sha256"], manifests


def same_recorded_counts(actual, expected):
    # A JSON boolean must not pass as the integer 0 or 1 in an archived count.
    return json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True, allow_nan=False)


def check_clock_bounds(date, stages, slots, point):
    """Bound the optimistic counts using only recorded clocks, without reconstructing order times."""
    for group, known, optimistic in (
        ("all_known_late_orders", "known_late_before_handoff", "optimistic_daily_slot_ceiling"),
        ("selected_known_late_orders", "selected_before_handoff", "optimistic_selected_before_handoff"),
    ):
        counts = stages[group]
        # A missing handoff always contributes to the optimistic count. Only a
        # missing ready time after roster freeze can add further uncertainty.
        lower = point[known] + counts["missing_handoff"]
        upper = lower + counts["after_freeze_missing_ready"]
        if not min(slots, lower) <= point[optimistic] <= min(slots, upper):
            raise HandoffError(f"Saved delay bounds differ from clock coverage on {date}")


def check_delay_sequence(date, day, points):
    """Waiting longer cannot recover eligibility on a fixed list."""
    outcome = day["notification_outcomes"]
    stages = outcome["handoff_by_stage"]
    selected = stages["selected_known_late_orders"]
    ceilings = {
        "known_late_before_handoff": stages["all_known_late_orders"]["after_ready"],
        "selected_before_handoff": selected["after_ready"],
        "optimistic_daily_slot_ceiling": outcome["before_handoff_capacity_ceiling"][
            "possible_hits_if_unknown_clocks_were_early"
        ],
        "optimistic_selected_before_handoff": possible_before_handoff(selected),
    }
    unselected = ceilings["known_late_before_handoff"] - ceilings["selected_before_handoff"]
    for point in points:
        remaining = point["known_late_before_handoff"] - point["selected_before_handoff"]
        if remaining > unselected:
            raise HandoffError(f"Saved opportunities for unselected orders increased on {date}")
        unselected = remaining
        if "optimistic_daily_slot_ceiling" in point:
            check_clock_bounds(date, stages, day["daily_capacity"], point)
        for key in ceilings.keys() & point.keys():
            if point[key] > ceilings[key] or (point["minutes_after_ready"] == 0 and point[key] != ceilings[key]):
                raise HandoffError(f"Inconsistent saved opportunity counts on {date}")
            ceilings[key] = point[key]


def check_saved_delays(receipt, months):
    """Cross-check the saved wait scenarios. No access to the live order clocks is needed."""
    minutes = receipt.get("delay_minutes", [])
    if (not isinstance(minutes, list) or any(type(m) is not int or m < 0 for m in minutes)
            or minutes != sorted(set(minutes))):
        raise HandoffError("Invalid saved delay minutes")
    groups = defaultdict(list)
    fields = None
    for date, day in receipt["checks"]["notifications"]["days"].items():
        row = day["notification_outcomes"]
        points = row.get("dispatch_delay_scenarios", [])
        if not isinstance(points, list) or len(points) != len(minutes):
            raise HandoffError(f"Saved delay minutes differ on {date}")
        if not minutes:
            continue
        groups[date[:7]].append(row)
        readiness = row["readiness_vs_handoff"]
        if not same_recorded_counts(row["dispatch_delay_coverage"], dispatch_delay_coverage(readiness)):
            raise HandoffError(f"Saved delay coverage differs on {date}")
        selected = readiness["selected_known_late_orders"]["ready_before_handoff"]
        if fields is None:
            fields = {"minutes_after_ready", *DELAY_COUNTS}
            if "optimistic_daily_slot_ceiling" in points[0]:
                fields.update(OPTIMISTIC_DELAY_COUNTS)
        for minute, point in zip(minutes, points, strict=True):
            if (fields != point.keys() or any(type(value) is not int or value < 0 for value in point.values())
                    or point["minutes_after_ready"] != minute
                    or point["daily_slot_ceiling"] != min(day["daily_capacity"], point["known_late_before_handoff"])
                    or point["selected_before_handoff"] > point["daily_slot_ceiling"]
                    or point["selected_before_handoff"] + point["selected_lost_since_ready"] != selected):
                raise HandoffError(f"Inconsistent saved delay scenario on {date}")
            if "optimistic_daily_slot_ceiling" in point and not (
                point["daily_slot_ceiling"] <= point["optimistic_daily_slot_ceiling"] <= day["daily_capacity"]
                and point["selected_before_handoff"] <= point["optimistic_selected_before_handoff"]
                <= point["optimistic_daily_slot_ceiling"]
            ):
                raise HandoffError(f"Inconsistent saved delay bounds on {date}")
        check_delay_sequence(date, day, points)
    for month, row in months.items():
        if row["status"] != "summarized" or not minutes:
            if any(key in row for key in ("dispatch_delay_scenarios", "dispatch_delay_coverage",
                                          "dispatch_delay_target_on_known")):
                raise HandoffError(f"Unexpected saved delay totals for {month}")
            continue
        rows = groups[month]
        expected = summarize_dispatch_delays(rows, sum_readiness(rows))
        if "dispatch_delay_target_on_known" in row:
            expected["dispatch_delay_target_on_known"] = delay_target_on_known(
                expected["dispatch_delay_scenarios"], row["hits_needed_for_30_percent_on_known"],
            )
        for key, value in expected.items():
            if not same_recorded_counts(row.get(key), value):
                raise HandoffError(f"Saved {key} differs from daily counts for {month}")


def check_saved_dispatch(date, day):
    """Cross-check the ready subset against the full selected late population and actual receipts."""
    row = day["notification_outcomes"]
    stages = row["handoff_by_stage"]
    readiness = row["readiness_vs_handoff"]
    ready = day["roster_and_scores_ready_at_utc"] is not None
    for group, size in (("all_known_late_orders", row["outcomes"]["late"]),
                        ("selected_known_late_orders", row["planned"]["true_positives"])):
        counts = stages[group]
        if (counts.keys() != set(HANDOFF_STAGES) or any(type(n) is not int or n < 0 for n in counts.values())
                or sum(counts.values()) != size or counts["after_freeze_missing_ready" if ready else "after_ready"]
                or (not ready and counts["waiting_for_scores"])
                or any(counts[key] > stages["all_known_late_orders"][key] for key in counts)):
            raise HandoffError(f"Invalid saved handoff stages on {date}")
        missing = counts["missing_handoff"]
        expected = {
            "ready_before_handoff": counts["after_ready"],
            "ready_at_or_after_handoff": size - missing - counts["after_ready"] if ready else 0,
            "missing_ready_clock": 0 if ready else size - missing,
            "missing_handoff_clock": missing if ready else 0,
            "missing_both_clocks": 0 if ready else missing,
        }
        if not same_recorded_counts(readiness[group], expected):
            raise HandoffError(f"Saved readiness differs from the handoff stages on {date}")

    losses = stage_slot_changes(stages["all_known_late_orders"], day["daily_capacity"])
    if (stages.keys() != {"all_known_late_orders", "selected_known_late_orders", "daily_slot_ceiling_changes"}
            or not same_recorded_counts(stages["daily_slot_ceiling_changes"], losses)):
        raise HandoffError(f"Saved handoff stage capacity differs on {date}")
    selected = stages["selected_known_late_orders"]
    dispatch = readiness["dispatch_for_selected_ready_before_handoff"]
    delivery = row["selected_late_delivery"]
    if (delivery.keys() != set(DELIVERY_COUNTS) or dispatch.keys() != set(DISPATCH_COUNTS)
            or any(type(n) is not int or not 0 <= n <= delivery[key] for key, n in dispatch.items())
            or sum(dispatch.values()) != selected["after_ready"]
            or delivery["sent_missing_handoff"] + delivery["no_success_missing_handoff"] != selected["missing_handoff"]):
        raise HandoffError(f"Saved dispatch differs from the selected late orders on {date}")
    # Both events require a handoff strictly after the observation window opened.
    early = ("sent_before_handoff", "no_success_observation_ends_before_handoff")
    if (ready and any(dispatch[k] != delivery[k] for k in early)) or (
            not ready and sum(delivery[k] for k in early) > selected["after_freeze_missing_ready"]):
        raise HandoffError(f"Saved dispatch exceeds the observed timing window on {date}")
    ceiling = before_handoff_capacity_ceiling(stages, day["daily_capacity"])
    gap = before_handoff_gap(ceiling, selected["after_ready"], dispatch)
    if (not same_recorded_counts(row["before_handoff_capacity_ceiling"], ceiling)
            or not same_recorded_counts(row["before_handoff_gap"], gap)):
        raise HandoffError(f"Saved capacity or dispatch gap differs on {date}")


def check_saved_rates(date, row):
    """Recompute daily rates even when a monthly rollup uses only the counts."""
    counts = {key: row[key] for key in SELECTION_COUNTS}
    if any(type(n) is not int or n < 0 for n in counts.values()):
        raise HandoffError(f"Invalid saved selection counts on {date}")
    expected = selection_from_counts(counts)
    if not same_recorded_counts({key: row[key] for key in expected}, expected):
        raise HandoffError(f"Saved selection rates differ from daily counts on {date}")


def check_saved_successes(date, day):
    """Reconcile the successful subset with known labels and the recorded handoff buckets."""
    row = day["notification_outcomes"]
    sent, labels = row["successful_receipts"], row["outcomes"]
    check_saved_rates(date, row["planned"])
    check_saved_rates(date, sent)
    delivery = row["selected_late_delivery"]
    late_sent = (delivery["sent_before_handoff"], delivery["sent_at_or_after_handoff"],
                 delivery["sent_missing_handoff"])
    unknown = sent["selected_outcomes_unknown"]
    if (sent["selected_orders"] != day["successful_receipts"]
            or sent["selected_orders"] != sum(late_sent) + sent["false_positives"] + unknown
            or sent["true_positives"] != sum(late_sent)
            or labels["late"] != sent["true_positives"] + sent["false_negatives"]
            or labels["on_time"] != sent["false_positives"] + sent["true_negatives"]
            or labels["unknown"] != unknown + sent["unselected_outcomes_unknown"]
            or any(sent[k] > row["planned"][k] for k in
                   ("true_positives", "false_positives", "selected_outcomes_unknown"))):
        raise HandoffError(f"Saved successful receipts differ from the notified orders on {date}")

    bounds = row["observed_receipt_recall_bounds"]
    early = bounds["unknown_outcomes_sent_before_handoff"]
    missing = bounds["unknown_outcomes_sent_missing_handoff"]
    if type(early) is not int or type(missing) is not int or min(early, missing) < 0 or early + missing > unknown:
        raise HandoffError(f"Saved unknown outcomes exceed successful receipts on {date}")
    expected = observed_receipt_recall_bounds(labels["late"], late_sent[0], late_sent[2],
                                              labels["unknown"], early, missing)
    if not same_recorded_counts(bounds, expected):
        raise HandoffError(f"Saved receipt recall bounds differ on {date}")

    clocks = row["carrier_handoff"]
    if clocks["status"] == "not_declared":
        # Without a handoff source even unselected and unsent late orders lack clocks.
        stages = row["handoff_by_stage"]["all_known_late_orders"]
        if (clocks.keys() != {"status"} or stages["missing_handoff"] != labels["late"]
                or late_sent[0] or late_sent[1] or unknown != missing):
            raise HandoffError(f"Saved successful receipts require undeclared handoff clocks on {date}")
        return
    names = ("before_handoff", "at_or_after_handoff", "handoff_unknown")
    all_sent = tuple(clocks["all_successful_receipts"][k] for k in names)
    observed_late = tuple(clocks["known_late_receipts"][k] for k in names)
    unknown_sent = (early, unknown - early - missing, missing)
    if (clocks["status"] != "handoff_clocks_checked"
            or any(type(n) is not int or n < 0 for n in all_sent + observed_late)
            or sum(all_sent) != sent["selected_orders"] or observed_late != late_sent
            or any(late + other > total for late, other, total in zip(late_sent, unknown_sent, all_sent))):
        raise HandoffError(f"Saved handoff clocks differ from successful receipts on {date}")
    expected_recall = recall_before_handoff(labels["late"], clocks["known_late_receipts"])
    if not same_recorded_counts(clocks["known_late_before_handoff_recall"], expected_recall):
        raise HandoffError(f"Saved recall differs from successful handoff counts on {date}")


def check_saved_window(date, reports):
    """Reconcile the three archived timelines using only recorded instants, without a live calendar."""
    checks = reports["handoff"]["checks"]
    approval = checks["approval_roster"]
    dispatch = reports["notifications"]
    outcomes = reports["outcomes"]
    day = approval["day"]
    if day["date"] != date or day != dispatch["day"] or day != outcomes["day"]:
        raise HandoffError(f"Saved business days differ on {date}")
    start = timestamp(day, "start_utc", date)
    end = timestamp(day, "end_utc", date)
    roster = approval["roster_timing"]
    closed = timestamp(roster, "upstream_closed_at_utc", date)
    queryable = timestamp(roster, "close_queryable_at_utc", date)
    last = timestamp(roster, "last_partition_queryable_at_utc", date)
    frozen = timestamp(roster, "roster_frozen_at_utc", date)
    if (not start < end <= closed <= queryable <= frozen or last > frozen
            or not same_recorded_counts(roster, roster_timing(start, end, closed, queryable, last, frozen))):
        raise HandoffError(f"Saved approval timing differs on {date}")

    timing = checks["frozen_score_delivery"]["score_timing"]
    ready = None
    if timing != {"status": "not_declared"}:
        received = timestamp(timing, "scores_received_at_utc", date)
        available = timestamp(timing, "scores_queryable_at_utc", date)
        ready = max(frozen, available)
        if received > available or not same_recorded_counts(timing, score_readiness(end, frozen, received, available)):
            raise HandoffError(f"Saved score timing differs on {date}")

    observed = timestamp(dispatch, "observed_through_utc", date)
    cutoff = timestamp(outcomes, "evaluation_cutoff_utc", date)
    window = {
        "roster_frozen_to_observation_end_seconds": (observed - frozen).total_seconds(),
        "ready_to_observation_end_seconds": (observed - ready).total_seconds() if ready else None,
    }
    if (not (ready or frozen) <= observed <= cutoff
            or timestamp(dispatch["notification_outcomes"], "evaluation_cutoff_utc", date) != cutoff
            or not same_recorded_counts(dispatch["observation"], window)):
        raise HandoffError(f"Saved notification observation window differs on {date}")
    check_daily_waits(date, dispatch, start, end, frozen, ready, observed)
    if "carrier_visibility" in outcomes:
        check_saved_visibility(date, outcomes["carrier_visibility"], reports, start, frozen, ready, cutoff)


def check_saved_shortfalls(receipt, months):
    """Reconcile recorded target gaps, leaving receipts predating this breakdown untouched."""
    if not any("target_shortfall_breakdown" in month for month in months.values()):
        return {}
    check_saved_notification_totals(receipt)
    checks = receipt["checks"]
    comparable = {}
    for date, day in checks["notifications"]["days"].items():
        if months[date[:7]]["status"] != "summarized":
            continue
        reports = {name: checks[name]["days"][date] for name in ("inventory", "handoff", "outcomes", "notifications")}
        if bind_day_reports(reports)["status"] != "revisions_matched":
            raise HandoffError(f"Saved daily evidence differs on {date}")
        check_saved_window(date, reports)
        outcomes = day["notification_outcomes"]
        delivery = outcomes["selected_late_delivery"]
        if (any(type(count) is not int or count < 0 for count in delivery.values())
                or sum(delivery.values()) != outcomes["planned"]["true_positives"]
                or outcomes["before_handoff_capacity_ceiling"]["daily_slots"] != day["daily_capacity"]):
            raise HandoffError(f"Inconsistent saved delivery counts on {date}")
        check_saved_successes(date, day)
        check_saved_dispatch(date, day)
        comparable[date] = day

    notification_totals = checks["notifications"]["totals"]
    if len(comparable) == len(checks["notifications"]["days"]) and comparable:
        check_period_waits(notification_totals, comparable.values())
        expected_window = summarize_observations(list(comparable.values()))
        if not same_recorded_counts(notification_totals["observation"], expected_window):
            raise HandoffError("Saved observation totals differ from daily evidence")
    totals = notification_totals["notification_outcomes"]
    if totals["status"] == "summarized" and comparable and len(comparable) == len(checks["notifications"]["days"]):
        expected_stages = sum_handoff_stages([day["notification_outcomes"] for day in comparable.values()])
        if not same_recorded_counts(totals["handoff_by_stage"], expected_stages):
            raise HandoffError("Saved handoff stage totals differ from daily evidence")

    # Only re-aggregate months already recorded as comparable. Label-rule identifiers
    # are private and the archive cannot establish comparability for other months.
    for month, expected in monthly_before_handoff(comparable, {}, include_delays=False).items():
        for key, value in expected.items():
            if key not in months[month] or not same_recorded_counts(months[month][key], value):
                raise HandoffError(f"Saved {key} differs from daily evidence for {month}")
    return comparable


def ordered_saved_runs(report):
    runs = {(row["version"], row["seed"]): row for row in report["runs"]}
    if len(report["runs"]) != len(RUNS) or runs.keys() != set(RUNS):
        raise HandoffError("Expected all frozen runs in saved selection evidence")
    return [runs[key] for key in RUNS]


def check_saved_selections(outcomes):
    """Rebuild every comparable selection month, including runs never used for dispatch."""
    grouped = {}
    for date, day in outcomes["days"].items():
        labels = day["outcomes"]
        slots = day["daily_capacity_per_run"]
        n = day["eligible_orders"]
        if (any(type(v) is not int or v < 0 for v in (n, slots, *(labels[key] for key in OUTCOME_LABELS)))
                or n != sum(labels[key] for key in OUTCOME_LABELS) or slots != n // 10):
            raise HandoffError(f"Inconsistent saved selection budget on {date}")
        runs = ordered_saved_runs(day)
        for run in runs:
            check_saved_rates(date, run)
            timing = run["selected_late_at_readiness"]
            clocks = {key: timing[key] for key in READINESS_COUNTS}
            tp, fp = run["true_positives"], run["false_positives"]
            unknown = run["selected_outcomes_unknown"]
            if (any(type(v) is not int or v < 0 for v in clocks.values())
                    or not slots == run["selected_orders"] == tp + fp + unknown
                    or tp + run["false_negatives"] != labels["late"]
                    or fp + run["true_negatives"] != labels["on_time"]
                    or unknown + run["unselected_outcomes_unknown"] != labels["unknown"]
                    or sum(clocks.values()) != tp
                    or not same_recorded_counts(timing, readiness_summary(clocks, labels["late"]))):
                raise HandoffError(f"Inconsistent saved selection counts on {date}")
        grouped.setdefault(date[:7], []).append({**day, "runs": runs})
    for month, reports in grouped.items():
        totals = {k: sum(day["outcomes"][k] for day in reports) for k in OUTCOME_LABELS}
        expected = monthly_selection(month, reports, totals)
        saved = outcomes["totals"]["monthly_recall"][month]
        actual = {**{key: saved[key] for key in expected}, "runs": ordered_saved_runs(saved)}
        if not same_recorded_counts(actual, expected):
            raise HandoffError(f"Saved selection month differs from daily evidence for {month}")


def daily_dispatch_row(day):
    outcomes = day["notification_outcomes"]
    return {
        "daily_slots": day["daily_capacity"], "successful_receipts": day["successful_receipts"],
        "known_late": outcomes["outcomes"]["late"], "selected_known_late": outcomes["planned"]["true_positives"],
        "selected_late_delivery": outcomes["selected_late_delivery"],
    }


def daily_stage_row(day):
    changes = day["notification_outcomes"]["handoff_by_stage"]["daily_slot_ceiling_changes"]
    return {"daily_slots": day["daily_capacity"], **changes}


def daily_visibility(checks):
    return {date: day.get("carrier_visibility") for date, day in checks["outcomes"]["days"].items()}


def check_live_summary(saved, live):
    """Do not label saved figures as rechecked unless they agree with the freshly evaluated evidence."""
    if (live["status"] != "revisions_verified" or live["evidence_sha256"] != saved["evidence_sha256"]
            or live["verified_days"] != saved["verified_days"]):
        raise HandoffError("Live evidence differs from the approved receipt")
    checks = live["checks"]
    if not same_recorded_counts(saved["daily_carrier_visibility"], daily_visibility(checks)):
        raise HandoffError("Live carrier visibility differs from the approved receipt")
    current = delivery_summary(live)
    if saved["selection_summary"]["status"] == "summarized":
        if not same_recorded_counts(saved["selection_summary"], current["selection_summary"]):
            raise HandoffError("Live monthly selections differ from the approved receipt")
    notices = saved["notification_summary"]
    if notices is not None:
        actual = current["notification_summary"]
        if actual is None or notices["months"].keys() != actual["months"].keys():
            raise HandoffError("Live notification months differ from the approved receipt")
        for key, value in notices.items():
            if key != "months" and not same_recorded_counts(value, actual[key]):
                raise HandoffError("Live notification totals differ from the approved receipt")
        # Older receipts may omit newer breakdowns. Only compare the fields they recorded.
        for month, row in notices["months"].items():
            rebuilt = actual["months"][month]
            if not row.keys() <= rebuilt.keys() or not same_recorded_counts(row, {k: rebuilt[k] for k in row}):
                raise HandoffError("Live monthly notifications differ from the approved receipt")
    for month, stages in saved.get("monthly_handoff_stages", {}).items():
        days = [row["notification_outcomes"] for date, row in checks["notifications"]["days"].items()
                if date[:7] == month]
        if not same_recorded_counts(stages, sum_handoff_stages(days)):
            raise HandoffError("Live handoff stages differ from the approved receipt")
    for name, project in (("daily_dispatch", daily_dispatch_row), ("daily_stage_capacity", daily_stage_row)):
        for date, row in saved.get(name, {}).items():
            if not same_recorded_counts(row, project(checks["notifications"]["days"][date])):
                raise HandoffError("Live daily notifications differ from the approved receipt")


def check_receipt(path, receipt_digest, evidence_digest=None, *, summary=False, notification_totals_only=False,
                  include_stages=False, include_stage_days=False, include_dispatch_days=False,
                  include_visibility=False):
    """Verify only the archived bytes and embedded manifest inventory."""
    if (include_stages or include_stage_days or include_dispatch_days or include_visibility) and not summary:
        raise HandoffError("Detailed handoff tables require full receipt verification")
    if summary and notification_totals_only:
        raise HandoffError("Choose either a full receipt summary or only notification totals")
    if receipt_digest is None:
        raise HandoffError("Checking an archived receipt requires its SHA-256")
    receipt, manifests = read_saved_receipt(path, expected_receipt_sha256=receipt_digest)
    digest = receipt["evidence_sha256"]
    if evidence_digest is not None and evidence_digest != digest:
        raise HandoffError("Saved delivery receipt differs from the approved evidence SHA-256")
    result = {
        "status": "saved_receipt_checked", "report_scope": "receipt_only",
        "receipt_sha256": receipt_digest, "evidence_sha256": digest,
        "inventory_days": len(manifests), "inventory_manifests": sum(map(len, manifests.values())),
        "payloads_rechecked": False, "model_applicability": "not_checked", "source_review": "required",
    }
    if summary or notification_totals_only:
        # Project only the pinned receipt. Never read the live calendar or reinterpret its dates.
        try:
            if receipt["verified_days"] != len(manifests) or receipt["revision_binding"].keys() != manifests.keys():
                raise HandoffError("Saved receipt dates do not match the verified inventory")
            for name in ("handoff", "outcomes", "notifications"):
                if receipt["checks"][name]["days"].keys() != manifests.keys():
                    raise HandoffError(f"Saved {name} dates differ from the verified inventory")
            if notification_totals_only:
                counts = check_saved_notification_totals(receipt)
                return {**result, "report_scope": "receipt_notification_totals", "monthly_results_checked": False,
                        "verified_days": len(manifests), "notification_totals": counts}
            brief = delivery_summary(receipt)
            months = brief["notification_summary"]
            if months is not None and months["months"].keys() != {date[:7] for date in manifests}:
                raise HandoffError("Saved notification months differ from the verified inventory")
            comparable = {}
            if months is not None:
                comparable = check_saved_shortfalls(receipt, months["months"])
                check_saved_delays(receipt, months["months"])
                if include_dispatch_days:
                    result["daily_dispatch"] = {date: daily_dispatch_row(day) for date, day in comparable.items()}
                if include_stages or include_stage_days:
                    grouped = defaultdict(list)
                    for date, day in comparable.items():
                        grouped[date[:7]].append(day["notification_outcomes"])
                    result["monthly_handoff_stages"] = {
                        month: sum_handoff_stages(days) for month, days in grouped.items()
                    }
                    if include_stage_days:
                        result["daily_stage_capacity"] = {
                            date: daily_stage_row(day) for date, day in comparable.items()
                        }
            # A day can declare visibility even when its month has no comparable notification summary.
            for date, day in receipt["checks"]["outcomes"]["days"].items():
                if date not in comparable and "carrier_visibility" in day:
                    reports = {name: receipt["checks"][name]["days"][date]
                               for name in ("inventory", "handoff", "outcomes", "notifications")}
                    if bind_day_reports(reports)["status"] != "revisions_matched":
                        raise HandoffError(f"Saved daily evidence differs on {date}")
                    check_saved_window(date, reports)
            if include_visibility:
                result["daily_carrier_visibility"] = daily_visibility(receipt["checks"])
            if brief["selection_summary"]["status"] == "summarized":
                check_saved_selections(receipt["checks"]["outcomes"])
        except HandoffError:
            raise
        except (AttributeError, KeyError, TypeError, ValueError):
            raise HandoffError("Saved receipt lacks a supported delivery summary") from None
        result["report_scope"] = "receipt_summary"
        for key in ("calendar_coverage", "expected_business_dates", "expected_date_range", "verified_days",
                    "delay_minutes", "aggregation_limits", "selection_summary", "notification_summary",
                    "archived_notification_totals"):
            if key in brief:
                result[key] = brief[key]
    return result


def compare_evidence_manifests(previous, current):
    changed = {}
    for day in sorted(previous.keys() & current.keys()):
        files = sorted(name for name, digest in current[day].items() if previous[day][name] != digest)
        if files:
            changed[day] = files
    return {"added_days": sorted(current.keys() - previous.keys()),
            "removed_days": sorted(previous.keys() - current.keys()), "changed_manifests": changed}


def compare_inventory_with_receipt(previous, inventory):
    observed = {
        day: {name: report["manifest_sha256"] for name, report in row.get("manifests", {}).items()
              if "manifest_sha256" in report}
        for day, row in inventory["days"].items()
    }
    uncompared = {day: sorted(previous[day].keys() - observed[day].keys())
                  for day in sorted(previous.keys() & observed.keys())}
    return {**compare_evidence_manifests(previous, observed), "scope": "inventory_only",
            "uncompared_manifests": {day: names for day, names in uncompared.items() if names}}


def compare_business_dates(folders, path):
    """Check an independently supplied schedule, including holidays and make-up days."""
    raw = read_bytes(path, "expected business dates")
    plan = parse_object(raw, "expected business dates")
    values = field(plan, "dates", "expected business dates", list)
    if not values:
        raise HandoffError("Expected at least one scheduled business date")
    expected = set()
    for i, value in enumerate(values, 1):
        if type(value) is not str:
            raise HandoffError(f"Expected a YYYY-MM-DD string at scheduled date {i}")
        try:
            day = business_date(value)
        except argparse.ArgumentTypeError as error:
            raise HandoffError(f"Scheduled date {i}: {error}") from None
        if day in expected:
            raise HandoffError(f"Duplicate scheduled date {value}")
        expected.add(day)
    missing = expected - folders.keys()
    extra = folders.keys() - expected

    def by_month(dates):
        return Counter(day.isoformat()[:7] for day in dates)

    scheduled, absent, outside = map(by_month, (expected, missing, extra))
    months = {
        month: {
            "status": "mismatch" if absent[month] or outside[month] else "matched",
            "expected_days": scheduled[month], "listed_days": scheduled[month] - absent[month],
            "unlisted_days": absent[month], "unexpected_days": outside[month],
        }
        for month in sorted(scheduled.keys() | outside.keys())
    }
    return {
        "status": "mismatch" if missing or extra else "matched", "schedule_sha256": sha256(raw).hexdigest(),
        "months": months,
        "expected_days": len(expected), "listed_days": len(expected) - len(missing),
        "unlisted_days": len(missing), "unlisted_ranges": date_ranges(missing),
        "unexpected_days": len(extra), "unexpected_ranges": date_ranges(extra),
    }


def verify_delivery_calendar(path, *, expected_evidence_sha256=None, previous_receipt=None, verify_payloads=False,
                             expected_range=None, expected_dates=None, expected_receipt_sha256=None, delay_minutes=(),
                             include_overlap=False):
    delay_minutes = tuple(delay_minutes)
    if any(type(minutes) is not int or minutes < 0 for minutes in delay_minutes):
        raise HandoffError("Dispatch delays require nonnegative integer minutes")
    delays = sorted(set(delay_minutes))
    if expected_range is not None and expected_dates is not None:
        raise HandoffError("Use a date range or scheduled business dates, not both")
    previous_manifests = None
    if expected_receipt_sha256 is not None and previous_receipt is None:
        raise HandoffError("A receipt file is required to check its SHA-256")
    if previous_receipt is not None:
        receipt_digest, previous_manifests = read_saved_evidence(
            previous_receipt, expected_receipt_sha256=expected_receipt_sha256,
        )
        if expected_evidence_sha256 is not None and expected_evidence_sha256 != receipt_digest:
            raise HandoffError("Saved delivery receipt differs from the approved evidence SHA-256")
        expected_evidence_sha256 = receipt_digest
    if include_overlap:
        if expected_evidence_sha256 is None:
            raise HandoffError("Selection overlap requires approved evidence")
        verify_payloads = True
    folders, calendar_digest = read_handoff_calendar(path)
    window = calendar_coverage(folders, expected_range=expected_range) if expected_range is not None else None
    schedule = compare_business_dates(folders, expected_dates) if expected_dates is not None else None
    reports = {
        "inventory": check_handoff_days(folders, inventory=True, with_evidence=True, verify_payloads=verify_payloads),
        "handoff": check_handoff_days(folders),
        "outcomes": evaluate_outcome_days(folders, include_overlap=include_overlap),
        "notifications": check_notification_days(folders, delay_minutes=delays),
    }
    binding = {day: bind_day_reports({name: report["days"][day] for name, report in reports.items()})
               for day in reports["inventory"]["days"]}
    status = combined_status(binding, "revisions_verified")
    manifests = evidence_manifests(reports["inventory"]) if status == "revisions_verified" else None
    evidence_digest = evidence_fingerprint(manifests) if manifests is not None else None
    result = {
        "status": status, "calendar_sha256": calendar_digest,
        "calendar_coverage": calendar_coverage(folders),
        "evidence_schema": EVIDENCE_SCHEMA, "evidence_sha256": evidence_digest,
        "verified_days": sum(day["status"] == "revisions_matched" for day in binding.values()),
        "revision_binding": binding, "checks": reports,
        "source_review": "required", "model_applicability": "not_checked",
    }
    if delays:
        result["delay_minutes"] = delays
    if expected_evidence_sha256 is not None:
        result["expected_evidence_sha256"] = expected_evidence_sha256
        if evidence_digest is not None and evidence_digest != expected_evidence_sha256:
            result.update(status="mismatch", reason="Verified evidence SHA-256 differs from the approved evidence")
    if window is not None:
        result["expected_date_range"] = window
        if window["status"] == "mismatch":
            result["status"] = "mismatch"
            result.setdefault("reason", "Listed business dates differ from the required date range")
    if schedule is not None:
        result["expected_business_dates"] = schedule
        if schedule["status"] == "mismatch":
            result["status"] = "mismatch"
            result.setdefault("reason", "Listed business dates differ from the expected business schedule")
    if previous_manifests is not None:
        if expected_receipt_sha256 is not None:
            result["previous_receipt_sha256"] = expected_receipt_sha256
        result["receipt_comparison"] = (
            compare_inventory_with_receipt(previous_manifests, reports["inventory"]) if manifests is None
            else compare_evidence_manifests(previous_manifests, manifests)
        )
    return result


def aggregation_limits(checks):
    """Keep cross-day restrictions visible even when every individual revision matches."""
    limits = {}
    for name in ("handoff", "outcomes", "notifications"):
        report = checks[name]
        if report["totals_status"] != "complete" or report.get("scope_conflicts"):
            limits[name] = {"totals_status": report["totals_status"], **report.get("scope_conflicts", {})}
    changed = checks["handoff"]["model_consistency"].get("changed_runs", [])
    if changed:
        limits["changed_runs"] = [
            {key: row[key] for key in ("version", "seed", "distinct_models")} for row in changed
        ]
    totals = checks["notifications"]["totals"]
    if totals is not None and totals["notification_outcomes"]["status"] != "summarized":
        limits["notification_outcomes"] = totals["notification_outcomes"]["status"]
    return limits


def delivery_problems(report):
    problems = {"mismatch", "pending_data"}
    binding = report["revision_binding"]
    affected = {}
    for day, revision in binding.items():
        if revision["status"] == "revisions_matched":
            continue
        failed = {name: check["days"][day] for name, check in report["checks"].items()
                  if check["days"][day]["status"] in problems}
        if "inventory" in failed:
            failed["inventory"] = inventory_problems(failed["inventory"])
        handoff = failed.get("handoff")
        if handoff is not None and "checks" in handoff:
            failed["handoff"] = {**handoff, "checks": {
                name: item for name, item in handoff["checks"].items() if item["status"] in problems
            }}
        affected[day] = {**revision, **({"check_problems": failed} if failed else {})}
    limits = aggregation_limits(report["checks"])
    return {**{name: value for name, value in report.items() if name != "checks"},
            **({"aggregation_limits": limits} if limits else {}),
            "report_scope": "problems_only", "checked_days": len(binding), "revision_binding": affected}


def selection_summary(outcomes):
    """Never infer missing historical timing evidence from a notification run."""
    if outcomes["totals"] is None:
        return {"status": "aggregation_limited", "months": None}
    months = outcomes["totals"].get("monthly_recall")
    if months is None:
        return {"status": "not_recorded", "months": None}
    dates = Counter(date[:7] for date in outcomes["days"])
    if months.keys() != dates.keys():
        raise HandoffError("Selection months differ from the verified inventory")
    comparable = [run for month in months.values() for run in month["runs"] if run["status"] == "summarized"]
    if comparable and not any("before_handoff_target_on_known" in run for run in comparable):
        return {"status": "not_recorded", "months": None}
    result = {}
    for name, month in months.items():
        runs = month["runs"]
        if month["checked_days"] != dates[name]:
            raise HandoffError("Selection day counts differ from the verified inventory")
        if len(runs) != len(RUNS) or {(run["version"], run["seed"]) for run in runs} != set(RUNS):
            raise HandoffError("Expected all frozen runs in each selection month")
        if any(run["status"] not in ("models_changed", "summarized") for run in runs):
            raise HandoffError("Unsupported monthly selection status")
        result[name] = monthly_readiness_summary(month)
    return {"status": "summarized", "months": result}


def archived_notification_totals(notifications):
    """Validate the recorded period totals against the saved daily counts."""
    fields = ("daily_capacity", "successful_receipts", "selected_without_success_receipt")

    def counts(row):
        values = {key: field(row, key, "saved notification counts", int) for key in fields}
        if (min(values.values()) < 0 or values["daily_capacity"] !=
                values["successful_receipts"] + values["selected_without_success_receipt"]):
            raise HandoffError("Inconsistent saved notification capacity")
        return values

    totals = counts(notifications["totals"])
    observed = Counter()
    for day in notifications["days"].values():
        observed.update(counts(day))
    if dict(observed) != totals:
        raise HandoffError("Saved notification totals differ from the daily counts")
    return totals


def check_saved_notification_totals(receipt):
    """Check period counts and daily budgets independently of monthly report availability."""
    checks = receipt["checks"]
    notifications = checks["notifications"]
    if notifications["totals_status"] != "complete" or notifications["totals"] is None:
        raise HandoffError("Saved notification totals are not comparable across days")
    totals = archived_notification_totals(notifications)
    for date, day in notifications["days"].items():
        outcome = checks["outcomes"]["days"][date]
        eligible = field(day, "eligible_orders", "saved notifications", int)
        if (receipt["revision_binding"][date]["status"] != "revisions_matched"
                or day["status"] != "notification_receipts_checked" or outcome["status"] != "outcomes_evaluated"
                or eligible < 0 or eligible != field(outcome, "eligible_orders", "saved outcomes", int)
                or day["daily_capacity"] != eligible // 10
                or day["daily_capacity"] != field(outcome, "daily_capacity_per_run", "saved outcomes", int)):
            raise HandoffError(f"Saved notification evidence or daily budget differs on {date}")
    return totals


def receipt_shortfall_bounds(month):
    """Bound the 30% gap while keeping the observed set of notifications fixed."""
    known = month["known_late"]
    if not known:
        return {"status": "no_known_late"}
    early = month["receipts_before_handoff"]
    clocks = month["observed_receipt_recall_bounds"]
    confirmed = clocks["unknown_outcomes_sent_before_handoff"]
    possible = confirmed + clocks["unknown_outcomes_sent_missing_handoff"]

    def scenario(extra_late, hits):
        required = (3 * (known + extra_late) + 9) // 10
        return {"additional_late": extra_late, "early_receipts": hits, "required": required,
                "shortfall": max(0, required - hits)}

    # Each additional hit increases the target by at most one. Adding a late
    # order without a hit can only increase the gap or leave it unchanged.
    best = scenario(possible, early + month["receipts_missing_handoff_clock"] + possible)
    worst = scenario(month["unknown_outcomes"] - confirmed, early)
    return {"status": "evaluated", "minimum": best["shortfall"], "maximum": worst["shortfall"],
            "favorable": best, "unfavorable": worst}


def delivery_summary(report):
    """Keep all warnings, but only show operational counts for verified evidence."""
    result = {**delivery_problems(report), "report_scope": "summary", "selection_summary": None,
              "notification_summary": None}
    if report["status"] != "revisions_verified":
        return result
    result["selection_summary"] = selection_summary(report["checks"]["outcomes"])
    notifications = report["checks"]["notifications"]
    totals = notifications["totals"]
    if totals is None:
        return result
    if ("monthly_before_handoff" not in totals and "calendar_coverage" not in report
            and result["selection_summary"]["status"] == "not_recorded"
            and notifications["totals_status"] == "complete"):
        result["archived_notification_totals"] = {"monthly_status": "not_recorded",
                                                  **archived_notification_totals(notifications)}
        return result

    months = {}
    for month, observed in totals["monthly_before_handoff"].items():
        row = months[month] = dict(observed)
        if row["status"] != "summarized":
            continue
        target = row["hits_needed_for_30_percent_on_known"]
        row["selected_shortfall"] = max(0, target - row["selected_known_late"]) if target is not None else None
        row["receipt_shortfall"] = max(0, target - row["receipts_before_handoff"]) if target is not None else None
        if "target_shortfall_breakdown" in observed:
            row["receipt_shortfall_bounds"] = receipt_shortfall_bounds(observed)
        row.update(eligible_order_days=0, daily_slots_total=0, successful_receipts=0)
    for date, day in notifications["days"].items():
        row = months[date[:7]]
        if row["status"] == "summarized":
            row["eligible_order_days"] += day["eligible_orders"]
            row["daily_slots_total"] += day["daily_capacity"]
            row["successful_receipts"] += day["successful_receipts"]
    result["notification_summary"] = {
        "months": months,
        **{name: totals[name] for name in ("unique_notified_orders", "orders_notified_on_multiple_days",
                                          "receipt_ids_reported_on_multiple_days")},
    }
    return result


def save_receipt(path, report):
    """Publish the full verified receipt once, independent of the selected console view."""
    if report["status"] != "revisions_verified":
        return {"status": "skipped_unverified"}
    if "checks" not in report:
        raise HandoffError("A receipt requires the full verification report")
    return publish_receipt(path, report, read_saved_evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--calendar", type=Path)
    source.add_argument("--check-receipt", type=Path, metavar="FILE",
                        help="Verify an archived receipt only, without reading any live handoff files")
    dates = parser.add_mutually_exclusive_group()
    dates.add_argument("--expect-date-range", nargs=2, type=business_date, metavar=("START", "END"),
                       help="Require exactly the inclusive range of consecutive dates (YYYY-MM-DD)")
    dates.add_argument("--expect-business-dates", type=Path, metavar="FILE",
                       help="Require exactly the dates in a separate JSON schedule with a dates array")
    parser.add_argument("--verify-payloads", action="store_true",
                        help="Check the SHA-256 of received files even when upstream evidence is missing")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--problems-only", action="store_true",
                      help="Show dates with incomplete or conflicting revisions and limits on cross-day totals")
    view.add_argument("--summary", action="store_true",
                      help="Show warnings, monthly selection timing and verified notification results")
    view.add_argument("--selection-overlap", action="store_true",
                      help="Recheck payloads and compare the daily lists under their original slot limits")
    view.add_argument("--notification-totals-only", action="store_true",
                      help="With --check-receipt, verify only daily budgets and period notification counts")
    parser.add_argument("--expect-evidence-sha256",
                        help="Require the approved digest for the delivery and any comparison receipt")
    parser.add_argument("--compare-with-receipt", type=Path, help="Compare revisions to a saved verified receipt")
    parser.add_argument("--expect-receipt-sha256", help="Pin the full receipt file, including its summaries")
    parser.add_argument("--save-receipt", type=Path, metavar="FILE",
                        help="Verify payloads and save a complete verified receipt without overwriting an existing file")
    parser.add_argument("--delay-minutes", type=int, nargs="+", metavar="MIN", default=(),
                        help="Simulate dispatch delays by month using the original daily slot limits")
    args = parser.parse_args()
    if any(minutes < 0 for minutes in args.delay_minutes):
        parser.error("--delay-minutes requires nonnegative minutes")
    if args.expect_date_range and args.expect_date_range[0] > args.expect_date_range[1]:
        parser.error("--expect-date-range requires START on or before END")
    digest = args.expect_evidence_sha256
    if digest is not None and not re.fullmatch(r"[0-9a-f]{64}", digest):
        parser.error("--expect-evidence-sha256 requires a lowercase SHA-256 digest")
    receipt_digest = args.expect_receipt_sha256
    if args.selection_overlap:
        if args.calendar is None or args.save_receipt or args.delay_minutes:
            parser.error("--selection-overlap requires --calendar without --save-receipt or --delay-minutes")
        if digest is None and receipt_digest is None:
            parser.error("--selection-overlap requires --expect-evidence-sha256 or a pinned comparison receipt")
    if receipt_digest is not None and not re.fullmatch(r"[0-9a-f]{64}", receipt_digest):
        parser.error("--expect-receipt-sha256 requires a lowercase SHA-256 digest")
    if args.check_receipt is not None:
        if receipt_digest is None:
            parser.error("--check-receipt requires --expect-receipt-sha256")
        if any((args.verify_payloads, args.save_receipt, args.compare_with_receipt,
                args.problems_only, args.expect_date_range, args.expect_business_dates, args.delay_minutes)):
            parser.error("--check-receipt only accepts digests and --summary or --notification-totals-only")
        return report_cli(lambda path: check_receipt(
            path, receipt_digest, digest, summary=args.summary, notification_totals_only=args.notification_totals_only,
        ), args.check_receipt)
    if args.notification_totals_only:
        parser.error("--notification-totals-only requires --check-receipt")
    if receipt_digest is not None and args.compare_with_receipt is None:
        parser.error("--expect-receipt-sha256 requires --compare-with-receipt or --check-receipt")
    save_failed = False

    def check(path):
        nonlocal save_failed
        report = verify_delivery_calendar(path, expected_evidence_sha256=digest,
                                          previous_receipt=args.compare_with_receipt,
                                          expected_receipt_sha256=receipt_digest,
                                          verify_payloads=args.verify_payloads or args.save_receipt is not None,
                                          expected_range=args.expect_date_range,
                                          expected_dates=args.expect_business_dates, delay_minutes=args.delay_minutes,
                                          include_overlap=args.selection_overlap)
        if args.selection_overlap:
            return overlap_report(report)
        if args.save_receipt is not None:
            report["receipt_save"] = save_receipt(args.save_receipt, report)
            save_failed = report["receipt_save"]["status"] == "failed"
        if args.summary:
            return delivery_summary(report)
        return delivery_problems(report) if args.problems_only else report

    return report_cli(check, args.calendar) or int(save_failed)


if __name__ == "__main__":
    raise SystemExit(main())
