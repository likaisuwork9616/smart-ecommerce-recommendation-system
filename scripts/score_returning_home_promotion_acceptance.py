"""Score tenth-to-first promotion independently for each frozen returning-home ranking."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3

from scripts.evaluate_returning_home_promotion_by_recency import GROUP_ROSTER, score_grouped_ranks
from scripts.evaluate_returning_home_rank10_promotion import ARMS, ORIGINAL, PROMOTED, ROSTER
from scripts.score_recommendation_acceptance import RECIPROCAL_SCALE
from scripts.score_returning_home_acceptance import frozen_inputs, load_returning_packet


POLICY_COMMIT = "d5610523136fcc64f0d9e39874fed4becb171578"
LONG_GAP = "over_30_days"


def scope_metrics(pairs, first_place_hits):
    """Keep exact reciprocal-rank sums, including misses in the visitor denominator."""
    n = sum(pairs.values())
    before_units = after_units = 0
    for (before, after), count in pairs.items():
        if before is not None:
            before_units += count * (RECIPROCAL_SCALE // before)
        if after is not None:
            after_units += count * (RECIPROCAL_SCALE // after)
    denominator = RECIPROCAL_SCALE * n
    return {
        "scored_visitors": n,
        "hits_at_1": first_place_hits,
        "hit_at_1_delta_percentage_points": 100 * first_place_hits["net"] / n if n else None,
        "reciprocal_rank_units": {"before": before_units, "after": after_units, "scale": RECIPROCAL_SCALE},
        "mrr_at_10": {
            "before": before_units / denominator if n else None,
            "after": after_units / denominator if n else None,
            "delta": (after_units - before_units) / denominator if n else None,
        },
    }


def decide_arm(overall, long_gap):
    gates = {}
    # A net hit in ten (or one in twenty-five) and a 9/100 (or 1/25) MRR increase.
    for scope, metrics, hit_factor, mrr_num, mrr_den in (
        ("overall", overall, 10, 9, 100), (LONG_GAP, long_gap, 25, 1, 25),
    ):
        n = metrics["scored_visitors"]
        units = metrics["reciprocal_rank_units"]
        delta = units["after"] - units["before"]
        gates[scope + "_hit_at_1"] = hit_factor * metrics["hits_at_1"]["net"] >= n if n else None
        gates[scope + "_mrr_at_10"] = mrr_den * delta >= mrr_num * RECIPROCAL_SCALE * n if n else None
    if None in gates.values():
        passed, decision = None, "pending"
    else:
        passed = all(gates.values())
        decision = "adopt_promotion" if passed else "keep_original_slot"
    return {"overall": overall, LONG_GAP: long_gap, "gates": gates,
            "all_gates_pass": passed, "decision": decision}


def score_promotion(visitors, popular, model, *, month_start, last_view_for):
    """Apply four gates per arm to the same visitor-level paired ranks as the development replay."""
    result, by_band = score_grouped_ranks(visitors, popular, model, month_start, last_view_for)
    decisions = {}
    for arm in ARMS:
        full_pairs = Counter()
        for band in by_band.values():
            full_pairs.update(band[arm])
        overall = scope_metrics(full_pairs, result["arms"][arm]["hits_at_k"]["1"])
        long_gap = scope_metrics(by_band[LONG_GAP][arm], result["groups"][LONG_GAP]["arms"][arm]["hits_at_1"])
        decisions[arm] = decide_arm(overall, long_gap)
    return {**result, "promotion_acceptance": decisions, "policy_commit": POLICY_COMMIT}


def evaluate_packet(manifest_path, *, approval_ref=None):
    receipt, dated = load_returning_packet(manifest_path, approval_ref)
    popular, model = frozen_inputs()
    prior_views = {row[0]: (row[2], last_view) for row, last_view in dated}
    result = score_promotion((row for row, _ in dated), popular, model,
                             month_start=receipt["window_utc_ms"][0], last_view_for=prior_views.__getitem__)
    return {
        **receipt, "input_schema": receipt["schema"], "schema": "returning_home_promotion_acceptance_v1",
        "policy_commit": POLICY_COMMIT, "promotion_acceptance": result["promotion_acceptance"],
        **{key: result[key] for key in (ROSTER, ORIGINAL, PROMOTED, GROUP_ROSTER)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True, help="Independent returning-visitor roster manifest")
    parser.add_argument("--approval-ref", required=True, help="Recorded approval reference for this roster")
    args = parser.parse_args()
    try:
        report = evaluate_packet(args.manifest, approval_ref=args.approval_ref)
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as error:
        parser.exit(2, f"Scoring refused: {error}\n")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
