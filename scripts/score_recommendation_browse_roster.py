"""Generate frozen K1 and C1-with-recency rankings for an approved independent browse roster."""
from __future__ import annotations

import argparse
from itertools import zip_longest
import json
from pathlib import Path

from api import rebuilt_index
from scripts.rebuild_browse_acceptance_inputs import load, training_evidence
from scripts.score_recommendation_acceptance import (
    FREEZE, ROOT, SCHEMA as PAIRED_SCHEMA, SESSION_GAP_MS, natural, packet_rows, packet_scope, paired_query,
    read_catalog, read_packet_manifest, require, roster_counts, roster_query, score, window_ms,
)
from scripts.verify_rebuilt_browse_august import load_rankers


SCHEMA = "recommendation_default_browse_roster_v1"


def frozen_rankers(catalog_extension, root=ROOT):
    path, receipt = load(root)
    with rebuilt_index.connect_readonly(path) as db:
        training = training_evidence(db)
        require(training == receipt["training"], "Rebuilt K1 identity differs from the data receipt")
        rankers = load_rankers(db, training["fit_id"], root, catalog_extension=catalog_extension)
    return rankers, training


def checked_fit_id(training, policy):
    fit_id = training["fit_id"]
    require(fit_id == policy["scenarios"]["browse"]["training_fingerprint"]["k1_fit_id"], "Frozen K1 fit differs")
    return fit_id


def check_training(policy, *, load_training=frozen_rankers):
    rankers, training = load_training({})
    return {
        "status": "training_checked", "scenario": "browse", "reserved_test": "locked",
        "frozen_training_commit": policy["frozen_git_commit"],
        "training_window_utc_ms": window_ms(policy["frozen_training"]["window_utc_start_inclusive_end_exclusive"]),
        "k1_fit_id": checked_fit_id(training, policy), "c1_fit_id": rankers.cooccurrence.model.fit_id,
        "catalog_items": len(rankers.first_seen), "training": training,
    }


def observed_baskets(row, history, locked):
    require(isinstance(row, dict) and isinstance(history, dict), "Roster and history lengths differ")
    key, history_key = row.get("key"), history.get("key")
    require(isinstance(key, list) and isinstance(history_key, list) and len(key) == 3
            and all(map(natural, key)) and all(map(natural, history_key)) and key == history_key,
            "Browse history and roster keys differ")
    _, session, when = key
    baskets = history.get("baskets")
    require(isinstance(baskets, list) and baskets, "Expected the complete observed session prefix")
    previous = None
    for basket in baskets:
        require(isinstance(basket, list) and len(basket) == 2, "Invalid observed browse basket")
        clock, items = basket
        require(natural(clock) and session <= clock <= when and not locked[0] <= clock < locked[1],
                "Browse history uses a clock outside the observed prefix or inside the locked period")
        require(clock == session if previous is None else 0 < clock - previous <= SESSION_GAP_MS,
                "Browse history has a missing session start, repeated time or session gap")
        require(isinstance(items, list) and items and all(map(natural, items)) and len(items) == len(set(items)),
                "Expected distinct nonnegative item keys in a browse basket")
        previous = clock
    require(previous == when, "Browse history is missing the current query basket")
    return baskets


def history_queries(roster, histories, window, locked):
    for row, history in zip_longest(roster, histories):
        baskets = observed_baskets(row, history, locked)
        yield roster_query(row, "browse", window, locked), baskets


def scoped_context(baskets, first_seen, when):
    context = set()
    recent = None
    for clock, items in baskets:
        require(all(item in first_seen and first_seen[item] <= clock for item in items),
                "Browse history contains an item without a first-view receipt at that time")
        earlier = min((item for item in items if first_seen[item] < when), default=None)
        if earlier is not None:
            recent = earlier
        context.update(items)
    return sorted(context), recent


def ranked_rows(roster, histories, rankers, window, locked):
    for query, baskets in history_queries(roster, histories, window, locked):
        key, when, _ = query
        visitor, session, _ = key
        context, recent = scoped_context(baskets, rankers.first_seen, when)
        candidate, baseline = rankers.rank(visitor, session, when, context, recent)
        ranked = {"key": list(key), "candidate": candidate, "baseline": baseline}
        yield paired_query(query, ranked, rankers.first_seen, "browse")


def read_roster_manifest(manifest_path, policy, approval_ref, expected_manifest_sha256):
    manifest, digest = read_packet_manifest(manifest_path, "browse roster manifest", expected_manifest_sha256)
    require(isinstance(manifest, dict) and manifest.get("schema") == SCHEMA, "Unknown browse roster schema")
    require(manifest.get("scenario") == "browse", "This entry point accepts browse rosters")
    window = packet_scope({**manifest, "schema": PAIRED_SCHEMA}, policy, approval_ref)
    if manifest["role"] == "retained":
        for field in ("item_mapping_ref", "history_export_ref", "first_view_export_ref"):
            value = manifest.get(field)
            require(isinstance(value, str) and value.strip(), f"Retained roster requires its {field}")
    return manifest, window, digest


def read_catalog_extension(manifest_path, descriptor, policy, window_end, locked_end):
    with packet_rows(manifest_path, descriptor) as rows:
        catalog_extension = read_catalog(rows, "browse", policy, window_end)
    require(all(when >= locked_end for when in catalog_extension.values()), "Catalog extension must follow the locked period")
    return catalog_extension


def check_roster(manifest_path, policy, *, approval_ref=None, expected_manifest_sha256=None):
    manifest_path = manifest_path.resolve()
    manifest, window, digest = read_roster_manifest(manifest_path, policy, approval_ref, expected_manifest_sha256)
    locked = window_ms(policy["reserved_test"]["window_utc_start_inclusive_end_exclusive"])
    extension = read_catalog_extension(manifest_path, manifest["catalog_extension"], policy, window[1], locked[1])
    with (packet_rows(manifest_path, manifest["roster"]) as roster,
          packet_rows(manifest_path, manifest["history"]) as histories):
        def checked_queries():
            for query, baskets in history_queries(roster, histories, window, locked):
                for clock, items in baskets:
                    require(all(extension.get(item, clock) <= clock for item in items),
                            "Browse history precedes declared first-view evidence")
                yield query

        counts = roster_counts(checked_queries(), (manifest["coverage_queries"], manifest["scorable_queries"]))
    return {"status": "roster_checked", "schema": SCHEMA, "role": manifest["role"], "scenario": "browse",
            "window_utc_ms": window, "manifest_sha256": digest, "reserved_test": "locked",
            "catalog_extension_items": len(extension), **counts}


def evaluate_roster(manifest_path, policy, *, approval_ref=None, expected_manifest_sha256=None, load_training=frozen_rankers):
    manifest_path = manifest_path.resolve()
    manifest, window, digest = read_roster_manifest(manifest_path, policy, approval_ref, expected_manifest_sha256)
    locked = window_ms(policy["reserved_test"]["window_utc_start_inclusive_end_exclusive"])
    catalog_extension = read_catalog_extension(manifest_path, manifest["catalog_extension"], policy, window[1], locked[1])
    rankers, training = load_training(catalog_extension)
    fit_id = checked_fit_id(training, policy)
    with (packet_rows(manifest_path, manifest["roster"]) as roster,
          packet_rows(manifest_path, manifest["history"]) as histories):
        result = score(ranked_rows(roster, histories, rankers, window, locked), "browse", policy,
                       (manifest["coverage_queries"], manifest["scorable_queries"]))
    return {"schema": SCHEMA, "role": manifest["role"], "scenario": "browse", "window_utc_ms": window,
            "manifest_sha256": digest, "frozen_training_commit": policy["frozen_git_commit"],
            "k1_fit_id": fit_id, "reserved_test": "locked", **result,
            "adoption_gates_met": result["all_gates_pass"] if manifest["role"] == "retained" else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--manifest", type=Path, help="Approved or synthetic roster manifest")
    action.add_argument("--check-roster", type=Path, metavar="MANIFEST", help="Validate the roster before loading training")
    action.add_argument("--check-training", action="store_true", help="Reverify only the frozen browse training")
    parser.add_argument("--approval-ref", help="Recorded scoped approval for the independent roster")
    parser.add_argument("--expect-manifest-sha256", help="Match the manifest fingerprint recorded at roster preflight")
    args = parser.parse_args()
    if args.check_training and args.expect_manifest_sha256 is not None:
        parser.error("--expect-manifest-sha256 requires a roster manifest")
    try:
        policy = json.loads(FREEZE.read_bytes())
        if args.check_training:
            result = check_training(policy)
        elif args.check_roster:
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
