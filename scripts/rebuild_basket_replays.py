"""Restore the published cart and purchase replay cases from the Retailrocket events."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import sys

from api.rebuilt_index import read_json
from scripts import cart_popular_fill_replay, cart_replay_examples, purchase_popular_fill_replay
from scripts.cart_replay_examples import encode, load_verified_examples, restore_verified_examples
from scripts.evaluate_cart_recommendations import ROOT
from scripts.score_recommendation_acceptance import FREEZE, require
from scripts.score_recommendation_basket_roster import frozen_training
from scripts.verify_rebuilt_basket_august import august_rosters, original_lists, validated_august, verify_fingerprints


GROUPS = {"cart": cart_replay_examples, "cart_fill": cart_popular_fill_replay, "purchase_fill": purchase_popular_fill_replay}


def load_available(root, *, strict=False):
    payloads = {}
    for name, archive in GROUPS.items():
        if (root / archive.EXAMPLES).exists():
            try:
                payloads[name] = load_verified_examples(root, archive.REPORT, archive.RECEIPT, archive.EXAMPLES)
            except (OSError, ValueError, KeyError) as error:
                if strict:
                    raise
                print(f"無法載入 {name} 回放。{error}", file=sys.stderr)
    return payloads


def rebuild_payloads(root):
    policy = read_json(root / FREEZE.relative_to(ROOT))
    training = frozen_training(root)
    state = training.model.serving_state()
    covered = cart_replay_examples.FirstCoveredExamples()
    cart_fill = cart_popular_fill_replay.FirstFillGains()
    purchase_fill = purchase_popular_fill_replay.PurchaseFillExamples()
    with validated_august(root) as (db, _):
        for scenario, rows in august_rosters(db).items():
            expected = policy["scenarios"][scenario]["development_roster"]
            for row in verify_fingerprints(rows, scenario, training, expected):
                if row["targets"] is None:
                    continue
                seed = str(row["key"][2])
                targets = list(map(str, row["targets"]))
                related, popular = original_lists(state, scenario, seed)
                if scenario == "cart":
                    covered.observe(row["query_ms"], seed, targets, related, popular)
                    cart_fill.observe(row["query_ms"], seed, targets, related, popular)
                else:
                    purchase_fill.observe(seed, set(targets), related, popular)
    reports = {name: read_json(root / archive.REPORT)["scorable"] for name, archive in GROUPS.items()}
    return {"cart": covered.payload(reports["cart"]), "cart_fill": cart_fill.payload(reports["cart_fill"]),
            "purchase_fill": purchase_fill.payload(reports["purchase_fill"])}


def restore(root=ROOT, *, reuse_verified=False):
    if reuse_verified:
        verified = load_available(root, strict=True)
        if verified.keys() == GROUPS.keys():
            return {name: len(payload["cases"]) for name, payload in verified.items()}
    payloads = rebuild_payloads(root)
    pending = []
    for name, archive in GROUPS.items():
        receipt = read_json(root / archive.RECEIPT)
        raw = encode(payloads[name])
        require(sha256(raw).hexdigest() == receipt["local_examples_sha256"], f"Rebuilt {name} replay bytes differ")
        require(sha256((root / archive.REPORT).read_bytes()).hexdigest() == receipt["validation_report_sha256"],
                f"Published {name} report SHA-256 differs")
        if (root / archive.EXAMPLES).exists():
            load_verified_examples(root, archive.REPORT, archive.RECEIPT, archive.EXAMPLES)
        else:
            pending.append((archive, raw, receipt))
    for archive, raw, receipt in pending:
        restore_verified_examples(root, archive.RECEIPT, archive.EXAMPLES, raw, receipt)
    return {name: len(payload["cases"]) for name, payload in payloads.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse-verified", action="store_true",
                        help="Skip reading original events when all three replay files match the published receipts.")
    args = parser.parse_args()
    print(json.dumps(restore(reuse_verified=args.reuse_verified), indent=2))


if __name__ == "__main__":
    main()
