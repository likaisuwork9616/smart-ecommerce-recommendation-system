"""Generate both frozen basket rankings and score an approved independent roster."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from itertools import tee
import json
from pathlib import Path

from api import rebuilt_index
from api.serving_cache import MANIFEST as SERVING_MANIFEST, verify_rankings
from scripts.basket_demo_model import BasketDemoModel, CART_REPORT, PURCHASE_REPORT
from scripts.evaluate_cart_recommendations import ROOT, WINDOWS, activity_rows, build_model
from scripts.evaluate_purchase_baskets import build_baskets, build_lists
from scripts.score_recommendation_acceptance import (
    FREEZE, SCHEMA as PAIRED_SCHEMA, natural, packet_rows, packet_scope, paired_rows, read_packet_manifest, require,
    roster_counts, roster_query, score, window_ms,
)


SCHEMA = "recommendation_default_basket_roster_v1"
EVENTS = {"cart": "addtocart", "purchase": "transaction"}


@dataclass(frozen=True)
class BasketTraining:
    model: BasketDemoModel
    catalogs: dict[str, dict[int, int]]
    evidence: dict


def catalog(db, event, start, end):
    rows = db.execute("""SELECT i, MIN(t) FROM qualified WHERE role='train' AND e=? AND t>=? AND t<?
                         GROUP BY i""", (event, start, end))
    return {int(item): when for item, when in rows}


def frozen_training(root=ROOT):
    start, end = WINDOWS["train"]
    # The serving loader verifies its private index files and the published archive receipt.
    stored = rebuilt_index.load(root)
    with rebuilt_index.connect_readonly(stored.database) as db:
        carts = build_model(activity_rows(db, "train", start, end))
        transaction_events = db.execute("""SELECT v,x,i,t FROM qualified WHERE role='train' AND e='transaction'
                                           AND t>=? AND t<? ORDER BY v,x,i,t""", (start, end)).fetchall()
        transactions, counts = build_baskets(transaction_events)
        neighbors, popularity, support = build_lists(transactions)
        catalogs = {scenario: catalog(db, event, start, end) for scenario, event in EVENTS.items()}
    require(carts.training == rebuilt_index.read_json(root / CART_REPORT)["training"], "Cart training receipt differs")
    require({**counts, **support} == rebuilt_index.read_json(root / PURCHASE_REPORT)["training"],
            "Purchase training receipt differs")
    require(set(catalogs["cart"]) == set(map(int, carts.cart_items))
            and set(catalogs["purchase"]) == set(map(int, popularity)), "Frozen catalog coverage differs")
    model = BasketDemoModel(carts, neighbors, popularity)
    compared = verify_rankings(model, stored.baskets)
    frozen = rebuilt_index.read_json(root / SERVING_MANIFEST)["equivalence"]
    require(all(frozen.get(name) == value for name, value in compared.items()), "Published basket signature differs")
    return BasketTraining(model, catalogs, {
        **compared, "training_window_ms": [start, end],
        "cart_eligible_items": len(catalogs["cart"]), "purchase_eligible_items": len(catalogs["purchase"]),
    })


def rank_query(model, scenario, row):
    key = row.get("key") if isinstance(row, dict) else None
    require(isinstance(key, list) and len(key) == 3 and all(map(natural, key)), "Invalid query key")
    recommendations = model.recommend(scenario, str(key[2]))["recommendations"]
    candidate = [[int(slot["item_id"]), slot["source"]] for slot in recommendations]
    baseline = [slot for slot in candidate if slot[1] != "popular"] or candidate
    return {"key": key, "candidate": candidate, "baseline": baseline}


def checked_training(policy, *, load_training=frozen_training):
    training = load_training()
    require(tuple(training.evidence["training_window_ms"]) == window_ms(
        policy["frozen_training"]["window_utc_start_inclusive_end_exclusive"]), "Basket training window differs")
    return training


def score_roster_rows(records, training, scenario, policy, window, expected_counts):
    locked = window_ms(policy["reserved_test"]["window_utc_start_inclusive_end_exclusive"])
    roster, to_rank = tee(records)
    rankings = (rank_query(training.model, scenario, row) for row in to_rank)
    rows = paired_rows(roster, rankings, training.catalogs[scenario], scenario, window, locked)
    return score(rows, scenario, policy, expected_counts)


def read_roster_manifest(manifest_path, policy, approval_ref, expected_manifest_sha256):
    manifest, digest = read_packet_manifest(manifest_path, "basket roster manifest", expected_manifest_sha256)
    require(isinstance(manifest, dict) and manifest.get("schema") == SCHEMA, "Unknown basket roster schema")
    scenario = manifest.get("scenario")
    require(scenario in EVENTS, "This entry point accepts cart or purchase rosters")
    window = packet_scope({**manifest, "schema": PAIRED_SCHEMA}, policy, approval_ref)
    if manifest["role"] == "retained":
        mapping = manifest.get("item_mapping_ref")
        require(isinstance(mapping, str) and mapping.strip(), "Retained roster requires its item identity mapping reference")
    return manifest, window, digest


def check_roster(manifest_path, policy, *, approval_ref=None, expected_manifest_sha256=None):
    manifest_path = manifest_path.resolve()
    manifest, window, digest = read_roster_manifest(manifest_path, policy, approval_ref, expected_manifest_sha256)
    scenario = manifest["scenario"]
    locked = window_ms(policy["reserved_test"]["window_utc_start_inclusive_end_exclusive"])
    with packet_rows(manifest_path, manifest["roster"]) as records:
        queries = (roster_query(row, scenario, window, locked) for row in records)
        counts = roster_counts(queries, (manifest["coverage_queries"], manifest["scorable_queries"]))
    return {"status": "roster_checked", "schema": SCHEMA, "role": manifest["role"], "scenario": scenario,
            "window_utc_ms": window, "manifest_sha256": digest, "reserved_test": "locked", **counts}


def evaluate_roster(manifest_path, policy, *, approval_ref=None, expected_manifest_sha256=None, load_training=frozen_training):
    manifest_path = manifest_path.resolve()
    manifest, window, digest = read_roster_manifest(manifest_path, policy, approval_ref, expected_manifest_sha256)
    scenario = manifest["scenario"]
    training = checked_training(policy, load_training=load_training)
    with packet_rows(manifest_path, manifest["roster"]) as records:
        result = score_roster_rows(records, training, scenario, policy, window,
                                  (manifest["coverage_queries"], manifest["scorable_queries"]))
    return {
        "schema": SCHEMA, "role": manifest["role"], "scenario": scenario, "window_utc_ms": window,
        "manifest_sha256": digest, "frozen_training_commit": policy["frozen_git_commit"],
        "reserved_test": "locked", "training_evidence": training.evidence, **result,
        "adoption_gates_met": result["all_gates_pass"] if manifest["role"] == "retained" else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--manifest", type=Path, help="Approved or synthetic roster manifest")
    action.add_argument("--check-roster", type=Path, metavar="MANIFEST", help="Validate the roster before loading training")
    action.add_argument("--check-training", action="store_true", help="Reverify only the frozen basket training")
    parser.add_argument("--approval-ref", help="Recorded scoped approval for the independent roster")
    parser.add_argument("--expect-manifest-sha256", help="Match the manifest fingerprint recorded at roster preflight")
    args = parser.parse_args()
    if args.check_training and args.expect_manifest_sha256 is not None:
        parser.error("--expect-manifest-sha256 requires a roster manifest")
    try:
        if args.check_training:
            result = frozen_training().evidence
        else:
            policy = json.loads(FREEZE.read_bytes())
            if args.check_roster:
                result = check_roster(args.check_roster, policy, approval_ref=args.approval_ref,
                                      expected_manifest_sha256=args.expect_manifest_sha256)
            else:
                result = evaluate_roster(args.manifest, policy, approval_ref=args.approval_ref,
                                         expected_manifest_sha256=args.expect_manifest_sha256)
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(2, f"Scoring refused: {error}\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
