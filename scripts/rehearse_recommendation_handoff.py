"""Create fictional browse, cart and purchase rosters and pin a local preflight without training."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_daily_approval_handoff import HandoffError, publish_receipt, read_object
from scripts.check_recommendation_handoff import check_plan, read_preflight_receipt
from scripts.score_recommendation_acceptance import FREEZE
from scripts.score_recommendation_basket_roster import SCHEMA as BASKET_SCHEMA
from scripts.score_recommendation_browse_roster import SCHEMA as BROWSE_SCHEMA

# Fictional events after the locked month, independent of any downloaded data.
START = 1443657600000  # 2015-10-01 00:00 UTC
SEED_ITEM = 99000001
NEXT_ITEM = 99000002


def write_packet_file(path, rows):
    records = rows if path.suffix == ".jsonl" else [rows]
    data = "".join(json.dumps(row, sort_keys=True, allow_nan=False) + "\n" for row in records).encode("utf-8")
    with path.open("xb") as stream:
        stream.write(data)
    return {"file": path.name, "sha256": sha256(data).hexdigest()}


def build_roster(folder, scenario, training_commit):
    folder.mkdir()
    roster, history = [], []
    for visitor in (1, 2, 3):
        when = START + 1000 * visitor
        targets = [NEXT_ITEM] if visitor != 3 else None
        if scenario == "browse":
            if targets is None:
                continue  # A browse example must observe a subsequent basket.
            key = [visitor, when - 1, when]
            history.append({"key": key, "baskets": [[when - 1, [SEED_ITEM]], [when, [NEXT_ITEM]]]})
            targets = [SEED_ITEM]
        else:
            key = [visitor, when if scenario == "cart" else 8000 + visitor, SEED_ITEM]
        roster.append({"key": key, "query_ms": when, "through_ms": when + int(targets is not None), "targets": targets})
    packet = {
        "schema": BROWSE_SCHEMA if scenario == "browse" else BASKET_SCHEMA,
        "role": "synthetic", "scenario": scenario, "window_utc_ms": [START, START + 3600000],
        "frozen_training_commit": training_commit, "coverage_queries": len(roster),
        "scorable_queries": sum(row["targets"] is not None for row in roster),
        "roster": write_packet_file(folder / "roster.jsonl", roster),
    }
    if history:
        packet["history"] = write_packet_file(folder / "history.jsonl", history)
        packet["catalog_extension"] = write_packet_file(
            folder / "catalog_extension.jsonl", [[SEED_ITEM, START + 999], [NEXT_ITEM, START + 1000]],
        )
    write_packet_file(folder / "manifest.json", packet)
    return {"manifest": f"{scenario}/manifest.json"}


def rehearse(output):
    policy = read_object(FREEZE, "frozen recommendation policy")
    output.mkdir(parents=True, exist_ok=False)
    entries = {name: build_roster(output / name, name, policy["frozen_git_commit"])
               for name in ("browse", "cart", "purchase")}
    plan = output / "plan.json"
    write_packet_file(plan, {"rosters": entries})
    report = check_plan(plan)
    if report["status"] != "rosters_checked":
        raise HandoffError("Synthetic rosters did not pass preflight")
    receipt = output / "preflight.json"
    saved = publish_receipt(receipt, report, read_preflight_receipt)
    if saved["status"] != "saved":
        raise HandoffError(saved["reason"])
    checked = check_plan(plan, expected_preflight=receipt, expected_preflight_sha256=saved["sha256"])
    if checked["status"] != "rosters_checked":
        raise HandoffError("Synthetic rosters changed after preflight")
    rows = checked["scenarios"].values()
    return {
        "purpose": "synthetic_rehearsal", "status": checked["status"], "checked_scenarios": checked["checked_scenarios"],
        "plan": str(plan), "receipt": str(receipt), "preflight_save": saved,
        "coverage_queries": sum(row["coverage_queries"] for row in rows),
        "scorable_queries": sum(row["scorable_queries"] for row in rows),
        "scored_scenarios": 0, "reserved_test": "locked",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".runtime/examples/recommendation-handoff-v1"),
                        help="New directory for synthetic rosters. Existing directories are never overwritten.")
    args = parser.parse_args()
    try:
        result = rehearse(args.output)
    except FileExistsError:
        parser.error("Choose a new output directory for the synthetic handoff")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
