"""Check the requested browse, cart, and purchase rosters without producing rankings."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from scripts.check_daily_approval_handoff import HandoffError, PendingData, field, read_bytes, read_object, report_cli
from scripts.check_daily_handoff import combined_status, outcome
from scripts.score_recommendation_acceptance import FREEZE, parse_packet_json
from scripts.score_recommendation_basket_roster import check_roster as check_basket_roster
from scripts.score_recommendation_browse_roster import check_roster as check_browse_roster


CHECKERS = {"browse": check_browse_roster, "cart": check_basket_roster, "purchase": check_basket_roster}


def check_entry(scenario, entry, directory, policy):
    manifest = field(entry, "manifest", f"{scenario} roster", str)
    try:
        result = CHECKERS[scenario](directory / manifest, policy, approval_ref=entry.get("approval_ref"),
                                    expected_manifest_sha256=entry.get("manifest_sha256"))
    except FileNotFoundError as error:
        name = Path(error.filename).name if error.filename is not None else "input"
        raise PendingData(f"Missing file for {scenario} roster: {name}") from None
    except (ValueError, TypeError, KeyError) as error:
        raise HandoffError(str(error)) from None
    except OSError:
        raise HandoffError(f"Cannot read files for {scenario} roster") from None
    if result["scenario"] != scenario:
        raise HandoffError(f"Expected a {scenario} roster, received {result['scenario']}")
    return result


def check_plan(path):
    raw = read_bytes(path, "recommendation roster plan")
    try:
        plan = parse_packet_json(raw, "recommendation roster plan")
    except ValueError as error:
        raise HandoffError(str(error)) from None
    entries = field(plan, "rosters", "plan", dict)
    if not entries or entries.keys() - CHECKERS.keys():
        raise HandoffError("Choose one or more supported roster scenarios: browse, cart, purchase")
    policy = read_object(FREEZE, "frozen recommendation policy")
    results = {scenario: outcome(lambda: check_entry(scenario, entries[scenario], path.parent, policy))
               for scenario in CHECKERS if scenario in entries}
    return {
        "status": combined_status(results, "rosters_checked"),
        "plan_sha256": sha256(raw).hexdigest(), "scenarios": results,
        "checked_scenarios": sum(report["status"] == "roster_checked" for report in results.values()),
        "reserved_test": "locked",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    return report_cli(check_plan, parser.parse_args().plan)


if __name__ == "__main__":
    raise SystemExit(main())
