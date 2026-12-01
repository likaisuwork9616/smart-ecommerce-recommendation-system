"""Describe next-year activity by the three previously frozen UCI Online Retail II T1 scores."""
import argparse
from bisect import bisect_left
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
from zipfile import ZipFile

from scripts.uci_rfm_temporal import AXES, STATES, ratio


ROOT = Path(__file__).resolve().parents[1]
RELEASE = "reports/stage6/uci_rfm_v1_research_release.json"
ORIGINAL = "data/raw/online_retail_ii/online_retail_II.xlsx"
TEMPORAL = "reports/stage6/uci_rfm_temporal_v1.json"
SCORES = "shop-mysql-runtime/uci_rfm_temporal_v1/main/T1/scores.csv"
CUSTOMERS = "shop-mysql-runtime/uci_rfm_dataset_v1/main/T2/customers.csv"
CUTS = "shop-mysql-runtime/uci_rfm_temporal_v1/cutpoints.json"
OUTPUT = ROOT / "reports/stage6/uci_rfm_next_year_activity_20261201.json"
ACTIVE = "active_complete"
ZERO = "inactive_complete"


def frozen_bytes(root, name, descriptor, archive):
    path = root / name
    if path.is_file():
        data = path.read_bytes()
    else:
        with ZipFile(root / archive) as file:
            data = file.read(name)
    if len(data) != descriptor["bytes"] or sha256(data).hexdigest() != descriptor["sha256"]:
        raise ValueError(f"Source differs from the frozen release: {name}")
    return data


def indexed(rows, period):
    result = {}
    for row in rows:
        key, state = row["customer_key"], row["state"]
        if (not key or key in result or row["arm"] != "main" or row["T_id"] != period or state not in STATES
                or row["rfm_usable"] != ("true" if state == ACTIVE else "false")):
            raise ValueError(f"Invalid or repeated customer, state or score eligibility in {period}/main")
        result[key] = row
    return result


def counts_and_rates(states):
    n = states.total()
    active, zero = states[ACTIVE], states[ZERO]
    partial = states["active_with_quarantine"]
    isolated = partial + states["inactive_with_quarantine"]
    if active + zero + isolated != n:
        raise ValueError("T1 complete purchases cannot become a customer with no eligible history")
    return {
        "customers": n, "complete_active": active, "clean_zero_activity": zero, "quality_quarantine": isolated,
        "complete_active_rate": ratio(active, n), "clean_zero_activity_rate": ratio(zero, n),
        "quality_quarantine_rate": ratio(isolated, n),
        "quality_quarantine_with_partial_activity": partial,
        "quality_quarantine_without_observed_eligible_activity": states["inactive_with_quarantine"],
        "complete_or_clean_zero_customers": active + zero,
        "complete_active_rate_among_complete_or_clean_zero": ratio(active, active + zero),
    }


def score_cohort(first, second, cuts):
    t1, t2 = indexed(first, "T1"), indexed(second, "T2")
    if not t1.keys() <= t2.keys():
        raise ValueError("A T1 customer is absent from the T2 roster")
    by_axis = {axis: {level: Counter() for level in range(1, 6)} for axis in AXES}
    transitions = Counter()
    joined = sha256()
    for key, row in sorted(t1.items()):
        if row["state"] != ACTIVE:
            continue
        state = t2[key]["state"]
        transitions[state] += 1
        scores = []
        for axis, field in AXES.items():
            level = int(row[axis + "_score"])
            numeric_bin = bisect_left(cuts[axis]["cutpoints"], int(row[field]))
            if level != (5 - numeric_bin if axis == "R" else numeric_bin + 1) or level not in by_axis[axis]:
                raise ValueError("Published T1 score does not match its fixed cutpoints")
            by_axis[axis][level][state] += 1
            scores.append(level)
        joined.update((json.dumps([key, *scores, state], separators=(",", ":")) + "\n").encode("ascii"))
    return {
        "t1_main_roster_customers": len(t1), "t2_main_roster_customers": len(t2),
        "t1_complete_active_by_t2_outcome": counts_and_rates(transitions),
        "joined_customer_t1_scores_and_t2_state_sha256": joined.hexdigest(),
        "axes": {
            axis: {"raw_unit": cuts[axis]["unit"], "fixed_raw_cutpoints": cuts[axis]["cutpoints"],
                   "score_order": "less recent to more recent" if axis == "R" else "lower to higher",
                   "levels": [{"score": level, **counts_and_rates(counter)} for level, counter in groups.items()]}
            for axis, groups in by_axis.items()
        },
    }, transitions


def study(root=ROOT):
    release = json.loads((root / RELEASE).read_bytes())
    sources = {item["path"]: item for item in release["sources"]}
    needed = (ORIGINAL, SCORES, CUSTOMERS, CUTS, TEMPORAL)

    def read(name):
        return frozen_bytes(root, name, sources[name], release["archive"]["path"])

    read(ORIGINAL)  # Check only the source bytes; all grouping uses the frozen score/roster tables.
    cuts = json.loads(read(CUTS))["cutpoints"]
    if cuts["reference"] != "main/T1" or cuts["status"] != "fitted_once" or any(
            axis["levels"] != 5 or len(axis["cutpoints"]) != 4 for axis in cuts["axes"].values()):
        raise ValueError("Expected five frozen T1/main levels for every axis")
    prior = json.loads(read(TEMPORAL))["results"]
    first, second = (csv.DictReader(io.StringIO(read(name).decode("utf-8-sig"))) for name in (SCORES, CUSTOMERS))
    cohort, transitions = score_cohort(first, second, cuts["axes"])
    cells = prior["temporal"]["main"]["state_transition_on_U1"]["cells"]
    expected = Counter({cell["to"]: cell["n"] for cell in cells if cell["from"] == ACTIVE})
    totals = cohort["t1_complete_active_by_t2_outcome"]
    if (transitions != expected or (totals["customers"], totals["complete_active"], totals["clean_zero_activity"],
            totals["quality_quarantine"]) != (4232, 2663, 1546, 23)):
        raise ValueError("First-year active cohort differs from the published state transition")
    for axis, data in cohort["axes"].items():
        actual = {str(row["score"]): row["customers"] for row in data["levels"]}
        if actual != prior["snapshots"]["main/T1"]["support"]["axes"][axis]["counts"]:
            raise ValueError("A frozen T1 score-bin denominator changed")
    return {
        "role": "Retrospective description of second-year observed activity among identified T1/main complete-active customers",
        "dataset": "UCI Online Retail II", "source_doi": "https://doi.org/10.24432/C5CG6D",
        "release": RELEASE, "verified_sources": [
            {key: sources[name][key] for key in ("path", "bytes", "sha256")} for name in needed
        ],
        "windows_start_inclusive_end_exclusive": {"T1": ["2009-12-01", "2010-12-01"], "T2": ["2010-12-01", "2011-12-01"]},
        **cohort,
        "denominators": "Each axis separately partitions the same T1 active cohort. All three outcome rates use every "
                        "customer in the score bin. The separate conditional rate excludes both quarantine states. "
                        "Equal cutoff values stay in the lower raw-value bin; R scores reverse raw-value order.",
        "interpretation": "Clean zero means there was no qualifying purchase in the T2 observation window. The "
                          "quarantine category retains partial activity, even with known qualifying invoices. This "
                          "paired historical description does not identify permanent churn or a marketing effect.",
        "new_cutpoint_fits": 0, "new_models_fitted": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = study()
    if args.check:
        if json.loads(OUTPUT.read_bytes()) != result:
            raise SystemExit("UCI next-year activity differs from the published aggregate")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print("F1 to F5, next-year complete active / T1 cohort:",
          [(row["complete_active"], row["customers"]) for row in result["axes"]["F"]["levels"]])


if __name__ == "__main__":
    main()
