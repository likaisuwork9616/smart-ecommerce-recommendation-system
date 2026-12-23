"""Build a deterministic offline handoff example from the six public templates and verify it."""

import argparse
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_daily_frozen_scores import RUNS
from scripts.check_daily_handoff import APPROVAL_MANIFEST, CHECKS, NOTIFICATION_MANIFEST, OUTCOME_MANIFEST
from scripts.daily_carrier_visibility import QUERYABLE
from scripts.delay_daily_delivery_acceptance import VERSION_SOURCE
from scripts.verify_daily_delivery_calendar import check_receipt, verify_delivery_calendar


TEMPLATES = Path(__file__).resolve().parents[1] / "docs/templates/daily_data_handoff"
FIRST = date(2024, 2, 28)
SIZES = (20, 19, 30)
# Extra days for the first selected late order. Durations are minutes after local day end.
# (carrier handoff, successful receipt, end of observation)
EXTRA_DISPATCH = ((25, None, 24), (None, 15, 60), (None, None, 60))
# (handoff minutes after local day end, score readiness recorded).
# Include each closed interval's right boundary, a later handoff and both missing clocks.
EXTRA_STAGES = ((0, True), (2, True), (5, True), (10, True), (13, True), (25, True),
                (25, False), (None, True))
SOURCE = {name: f"synthetic-{name}" for name in (
    "system", "scope", "schema_version", "snapshot", "eligibility_rule", "identity_mapping",
)}


def write_json(path, value):
    def line(obj):
        return json.dumps(obj, sort_keys=True, allow_nan=False) + "\n"

    with path.open("xb") as stream:
        text = "".join(map(line, value)) if path.suffix == ".jsonl" else line(value)
        data = text.encode("utf-8")
        stream.write(data)
    return data


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def manifest(folder, template, filename, payloads, **fields):
    data = json.loads((TEMPLATES / f"{template}_manifest.template.json").read_bytes())
    for name in data:
        if name.endswith("_ref"):
            data[name] = f"synthetic-{name}"
    data.update(fields)
    if template == "notification":
        data["files"]["outcome_manifest"] = {"file": OUTCOME_MANIFEST}
    for name, descriptor in data["files"].items():
        path = folder / descriptor["file"]
        if path.parent != folder:
            raise ValueError("Expected a local template file name")
        if name in payloads:
            write_json(path, payloads[name])
        descriptor["sha256"] = digest(path)
    write_json(folder / filename, data)
    return digest(folder / filename)


def example_scores(orders, *, vary_selections=False):
    # Fictional model identities and a tie spanning the last slot. No model is loaded.
    slots = len(orders) // 10
    runs, scores = [], []
    for index, (version, seed) in enumerate(RUNS):
        colsample, candidate = VERSION_SOURCE[version]
        model = f"synthetic-{version}-{seed}"
        # Preserve the dispatch run and its boundary tie. Rotate the other lists
        # using only roster positions, before any outcome labels are created.
        rotated = vary_selections and (version, seed) != ("base08", 11)
        ranked = orders
        if rotated:
            offset = index % len(orders) if orders else 0
            ranked = orders[offset:] + orders[:offset]
            model += "-rotated"
        identity = dict(version=version, seed=seed, model_version=model,
                        model_sha256=sha256(model.encode()).hexdigest())
        runs.append(dict(identity, candidate=candidate, colsample_bytree=colsample))
        for rank, order in enumerate(ranked, 1):
            score = (100 - (slots if not rotated and rank == slots + 1 else rank)) / 100
            scores.append(dict(identity, **order, rank=rank, score=score, alert=rank <= slots))
    return runs, scores


def add_query_times(outcomes, end):
    """Include both exact cutoffs, immediate visibility and explicitly unknown arrival times."""
    for i, row in enumerate(outcomes):
        if row["carrier_handoff_at"] is None:
            continue
        handoff = datetime.fromisoformat(row["carrier_handoff_at"])
        if i == 3:
            # Use the freeze for the day-end handoff and readiness for later stage examples.
            boundary = end + timedelta(minutes=10 if handoff == end else 13)
            seen = max(handoff, boundary)
        elif i % 5 == 4:
            seen = None
        else:
            seen = handoff + timedelta(seconds=(0, 1, 60, 300)[i % 5])
        row[QUERYABLE] = seen.isoformat() if seen else None


def build_day(folder, day, count, index, *, vary_selections=False, dispatch=None, stage=None,
              vary_visibility=False):
    folder.mkdir()
    start = datetime.combine(day, time(), timezone(timedelta(hours=8)))
    end = start + timedelta(days=1)

    def after(minutes):
        return (end + timedelta(minutes=minutes)).isoformat()

    window = dict(date=str(day), timezone="Asia/Taipei", start=start.isoformat(), end=end.isoformat(),
                  batch=f"synthetic-{day}", revision="1")
    orders = [dict(order_id=f"synthetic-{day}-{i:02}",
                   prediction_time=(start + timedelta(hours=9, minutes=i)).isoformat()) for i in range(count)]
    approvals = [dict(partition="demo", order_id=row["order_id"], approval_event_id="event-" + row["order_id"],
                      approval_revision="1", occurred_at=row["prediction_time"], disposition="eligible")
                 for row in orders]
    part = dict(partition="demo", checkpoint=f"synthetic-{day}", event_revisions=count, eligible_orders=count)
    manifest(folder, "approval", APPROVAL_MANIFEST, {
        "upstream_approvals": approvals,
        "local_approvals": approvals[::-1],
        "upstream_close": dict(day=window, source=SOURCE, closed_at=after(2), status="closed", partitions=[part]),
        "local_ingestion": dict(day=window, source=SOURCE, frozen_at=after(10), close_received_at=after(3),
                                close_persisted_at=after(4), close_queryable_at=after(5),
                                partitions=[dict(part, received_at=after(-3), persisted_at=after(-2),
                                                 queryable_at=after(-1))]),
    }, source=SOURCE, day=window)
    features = manifest(folder, "feature_versions", CHECKS["feature_versions"][0], {
        "version_history": [dict(entity_type="seller", entity_key="demo", record_id="seller-demo", version_id="v1",
                                 effective_from="2024-02-01T00:00:00Z", available_from="2024-02-01T00:01:00Z",
                                 effective_to="open", available_to="open", state="active")],
        "required_joins": [dict(order_id=row["order_id"], joins={"seller": ["demo"]}) for row in orders],
        "used_versions": [dict(row, joins={"seller": {"demo": ["seller-demo", "v1"]}}) for row in orders],
    }, dependencies={"seller": dict(entity_type="seller", min_entities=1, max_entities=1)})
    events = manifest(folder, "historical_event", CHECKS["historical_event_usage"][0], {
        "event_revisions": [dict(event_id="synthetic-event", revision="r1", state="active",
                                 occurred_at="2024-02-02T03:00:00Z", source_committed_at="2024-02-02T03:01:00Z",
                                 received_at="2024-02-02T03:02:00Z", persisted_at="2024-02-02T03:03:00Z",
                                 queryable_at="2024-02-02T03:04:00Z", available_to="open")],
        "used_events": [dict(row, events=[["synthetic-event", "r1"]]) for row in orders],
    })
    runs, scores = example_scores(orders, vary_selections=vary_selections)
    timing = {}
    if stage is None or stage[1]:
        timing["score_ingestion"] = dict(receipt_ref="synthetic-score", received_at=after(11),
                                         persisted_at=after(12), queryable_at=after(13))
    manifest(folder, "score_delivery", CHECKS["frozen_score_delivery"][0], {"frozen_scores": scores},
             runs=runs, check_saved_ranks=True,
             input_manifest_sha256=dict(feature_versions=features, historical_event_usage=events), **timing)
    outcomes = [dict(row, delayed=None if i == 1 else int(i in (0, 3, 4, 5)),
                     known_at=None if i == 1 else after(1440),
                     carrier_handoff_at=None if i == 1 else after(25 if i == 0 else 30))
                for i, row in enumerate(orders)]
    # One early receipt, one exactly at handoff and a third day with no receipt.
    sent_at, through = (15 + 10 * index if index < 2 else None), 60
    if dispatch is not None:
        handoff, sent_at, through = dispatch
        outcomes[0]["carrier_handoff_at"] = after(handoff) if handoff is not None else None
    if stage is not None:
        # Three of four late orders share a clock. The fourth still fills one of two daily slots.
        handoff, _ = stage
        for i in (0, 3, 4):
            outcomes[i]["carrier_handoff_at"] = after(handoff) if handoff is not None else None
    visibility = {}
    if vary_visibility:
        add_query_times(outcomes, end)
        visibility["carrier_visibility_source_ref"] = "synthetic-query-times"
    manifest(folder, "outcome", OUTCOME_MANIFEST, {"outcomes": outcomes},
             carrier_handoff_source_ref="synthetic-handoff", evaluation_cutoff=after(2880), **visibility)
    sent = [] if sent_at is None else [
        dict(orders[0], notification_id=f"synthetic-notice-{day}", sent_at=after(sent_at))
    ]
    manifest(folder, "notification", NOTIFICATION_MANIFEST, {"successful_notifications": sent},
             run=dict(version="base08", seed=11), observed_through=after(through))


def rehearse(output, *, delay_minutes=(), vary_selections=False, vary_dispatch=False, vary_stages=False,
             vary_visibility=False):
    delay_minutes = tuple(delay_minutes)
    if any(type(minutes) is not int or minutes < 0 for minutes in delay_minutes):
        raise ValueError("--delay-minutes requires nonnegative integers")
    output.mkdir(parents=True, exist_ok=False)
    sizes = SIZES * 2 if vary_dispatch else SIZES
    first_stage = len(sizes)
    if vary_stages:
        sizes += (20,) * len(EXTRA_STAGES)
    dates = [FIRST + timedelta(days=i) for i in range(len(sizes))]
    for index, (day, count) in enumerate(zip(dates, sizes, strict=True)):
        extra = EXTRA_DISPATCH[index - len(SIZES)] if len(SIZES) <= index < first_stage else None
        stage = EXTRA_STAGES[index - first_stage] if index >= first_stage else None
        build_day(output / str(day), day, count, index, vary_selections=vary_selections, dispatch=extra, stage=stage,
                  vary_visibility=vary_visibility)
    path = output / "calendar.json"
    write_json(path, {"days": [{"date": str(day), "directory": str(day)} for day in dates]})
    receipt = verify_delivery_calendar(path, verify_payloads=True, expected_range=(dates[0], dates[-1]),
                                       delay_minutes=delay_minutes)
    if receipt["status"] != "revisions_verified":
        raise ValueError(f"Example did not verify. Inspect the calendar at {path}")
    saved = output / "receipt.json"
    data = write_json(saved, receipt)
    # Pin what was issued, then independently reopen the file to verify the archived view.
    pin = sha256(data).hexdigest()
    verified = check_receipt(saved, pin, receipt["evidence_sha256"], summary=True, include_stages=vary_stages)
    result = {
        "purpose": "synthetic_rehearsal", "calendar": str(path), "receipt": str(saved),
        "receipt_save": {"status": "saved", "bytes": len(data), "sha256": pin},
        "verified_days": receipt["verified_days"], "evidence_sha256": receipt["evidence_sha256"],
        "orders": sum(sizes), "slots_per_run": sum(n // 10 for n in sizes),
        "model_applicability": "not_checked", "notifications_sent": 0,
    }
    if vary_selections:
        result["selection_example"] = "rotated_non_dispatch_runs"
    if vary_stages:
        result["stage_example"] = verified["monthly_handoff_stages"]
    if vary_visibility:
        result["visibility_example"] = {
            day: row["carrier_visibility"] for day, row in receipt["checks"]["outcomes"]["days"].items()
        }
    if vary_dispatch:
        result["dispatch_example"] = {
            month: row["selected_late_delivery"] for month, row in verified["notification_summary"]["months"].items()
        }
    if delay_minutes:
        # Show only the values independently checked in the saved receipt.
        result["delay_minutes"] = verified["delay_minutes"]
        fields = ("known_late", "hits_needed_for_30_percent_on_known", "receipts_before_handoff",
                  "target_shortfall_breakdown", "dispatch_delay_scenarios", "dispatch_delay_target_on_known")
        result["monthly_rehearsal"] = {
            month: {field: row[field] for field in fields}
            for month, row in verified["notification_summary"]["months"].items()
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".runtime/examples/daily-handoff-v1"),
                        help="New directory for synthetic data. Existing directories are never overwritten.")
    parser.add_argument("--delay-minutes", type=int, nargs="+", default=(), metavar="MIN",
                        help="Include monthly opportunities after each wait in the saved receipt and output")
    parser.add_argument("--vary-selections", action="store_true",
                        help="Rotate synthetic rankings while preserving the original notification run")
    parser.add_argument("--vary-dispatch", action="store_true",
                        help="Extend the rehearsal to six days covering every selected late receipt category")
    parser.add_argument("--vary-stages", action="store_true",
                        help="Append eight days covering handoff boundaries and missing clocks")
    parser.add_argument("--vary-visibility", action="store_true",
                        help="Record immediate, delayed and unknown availability of synthetic carrier events")
    args = parser.parse_args()
    try:
        result = rehearse(args.output, delay_minutes=args.delay_minutes, vary_selections=args.vary_selections,
                          vary_dispatch=args.vary_dispatch, vary_stages=args.vary_stages,
                          vary_visibility=args.vary_visibility)
        print(json.dumps(result, indent=2))
    except FileExistsError:
        parser.error("Output already exists. Choose a new folder with --output")
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
