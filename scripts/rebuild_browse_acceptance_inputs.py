"""Rebuild the frozen K1 training sessions and the August browse validation roster."""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from contextlib import closing
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from api import rebuilt_index, rebuilt_visitors
from scripts.evaluate_cart_recommendations import ROOT, WINDOWS, digest_row
from scripts.retailrocket_builder import HORIZON
from scripts.retailrocket_session_knn import encoded
from scripts.score_recommendation_acceptance import FREEZE, require, window_ms


DIRECTORY = Path(".runtime/browse-acceptance-v1")
DATABASE = "browse-inputs.sqlite"
RECEIPT = "manifest.json"
K1_REPORT = "reports/stage12/k1_august_readback_20261119.json"
TRAIN = WINDOWS["train"]
AUGUST = WINDOWS["validation"]
SCHEMA_SQL = """
    PRAGMA journal_mode=OFF;
    CREATE TABLE catalog(item INTEGER PRIMARY KEY, first_view_ms INTEGER NOT NULL);
    CREATE TABLE train_sessions(
        visitor INTEGER, session_ms INTEGER, items TEXT NOT NULL,
        basket_count INTEGER NOT NULL, basket_memberships INTEGER NOT NULL,
        PRIMARY KEY(visitor, session_ms)) WITHOUT ROWID;
    CREATE TABLE august_queries(
        ordinal INTEGER PRIMARY KEY, visitor INTEGER NOT NULL, session_ms INTEGER NOT NULL,
        query_ms INTEGER NOT NULL, through_ms INTEGER NOT NULL, history TEXT NOT NULL,
        targets TEXT NOT NULL, recent_item INTEGER);
"""


def history_sessions(rows):
    """Keep the original text visitor order and allow sessions to cross role boundaries."""
    for visitor, history in groupby(rows, key=lambda row: row[0]):
        previous = None
        baskets = []
        for _, when, items, role in history:
            if previous is not None and when - previous > HORIZON:
                yield visitor, baskets
                baskets = []
            if previous is not None and when <= previous:
                raise ValueError("History times must increase within a visitor")
            baskets.append((when, tuple(sorted(map(int, json.loads(items)))), role))
            previous = when
        yield visitor, baskets


def august_queries(visitor, baskets, first):
    session = baskets[0][0]
    prefix = set()
    for offset, (when, items, role) in enumerate(baskets[:-1]):
        prefix.update(items)
        target_time, targets, target_role = baskets[offset + 1]
        if role != "validation" or target_role != "validation" or when + HORIZON > AUGUST[1]:
            continue
        recent = None
        for position in range(offset, -1, -1):
            eligible = (item for item in baskets[position][1] if first[item] < when)
            recent = next(eligible, None)
            if recent is not None:
                break
        yield (visitor, session, when, target_time, sorted(prefix), targets, recent, len(items))


def millis_items(db):
    return dict(db.execute("""SELECT CAST(item.value AS INTEGER), MIN(h.t)
                              FROM history AS h, json_each(h.items) AS item
                              WHERE h.t < ? GROUP BY CAST(item.value AS INTEGER)""", (AUGUST[1],)))


def write_inputs(source, db, first):
    db.executescript(SCHEMA_SQL)
    db.executemany("INSERT INTO catalog VALUES (?,?)", first.items())
    first_times = sorted(first.values())
    history = source.execute("SELECT v,t,items,role FROM history WHERE t < ? ORDER BY v,t", (AUGUST[1],))
    counts = Counter()
    visitors = set()
    keys = sha256()
    min_candidates = len(first)
    for visitor, baskets in history_sessions(history):
        members = [items for _, items, role in baskets if role == "train"]
        if members:
            union = sorted({item for items in members for item in items})
            db.execute("INSERT INTO train_sessions VALUES (?,?,?,?,?)",
                       (int(visitor), baskets[0][0], encoded(union), len(members), sum(map(len, members))))
        for v, session, when, through, context, targets, recent, current_size in august_queries(visitor, baskets, first):
            counts["queries"] += 1
            visitors.add(v)
            digest_row(keys, [v, session, when])
            reachable = sum(first[item] < when for item in targets)
            counts["labelled_targets"] += len(targets)
            counts["reachable_targets"] += reachable
            counts["all_targets_reachable_queries"] += reachable == len(targets)
            counts["multi_item_context_queries"] += current_size > 1
            counts["multi_item_target_queries"] += len(targets) > 1
            min_candidates = min(min_candidates, bisect_left(first_times, when))
            db.execute("INSERT INTO august_queries VALUES (?,?,?,?,?,?,?,?)",
                       (counts["queries"], int(v), session, when, through, encoded(context), encoded(targets), recent))
    db.commit()
    return {**counts, "labelled_visitors": len(visitors), "min_candidate_count": min_candidates,
            "ordered_query_keys_sha256": keys.hexdigest()}


def training_evidence(db):
    start, end = TRAIN
    fit = sha256(f"K1_Jaccard_exact_session_k500_v1\n{start},{end}\n".encode())
    support = Counter()
    counts = Counter()
    maximum = 0
    for visitor, session, raw, baskets, occurrences in db.execute("SELECT * FROM train_sessions ORDER BY visitor,session_ms"):
        members = json.loads(raw)
        support.update(members)
        counts["train_sessions"] += 1
        counts["singleton_sessions"] += len(members) == 1
        counts["train_baskets"] += baskets
        counts["basket_item_memberships"] += occurrences
        counts["distinct_session_item_memberships"] += len(members)
        maximum = max(maximum, len(members))
        fit.update((encoded([[str(visitor), session], list(map(str, members))]) + "\n").encode())
    return {**counts, "positive_support_items": len(support), "maximum_session_items": maximum,
            "maximum_posting_size": max(support.values(), default=0), "fit_id": fit.hexdigest()}


def expected_input_checks(root, training, validation):
    policy = rebuilt_index.read_json(root / FREEZE.relative_to(ROOT))
    require(window_ms(policy["frozen_training"]["window_utc_start_inclusive_end_exclusive"]) == TRAIN
            and window_ms(policy["development_window_utc_start_inclusive_end_exclusive"]) == AUGUST,
            "Frozen training or development window differs")
    frozen_train = rebuilt_index.read_json(root / K1_REPORT)["training"]
    browse = policy["scenarios"]["browse"]
    require(training == frozen_train and training["fit_id"] == browse["training_fingerprint"]["k1_fit_id"],
            "Rebuilt K1 training identity or counts differ")
    cohort = browse["development_roster"]
    require(validation["queries"] == cohort["coverage_queries"] == cohort["scorable_queries"]
            and validation["ordered_query_keys_sha256"] == cohort["ordered_query_keys_sha256"],
            "Rebuilt August browse roster keys differ")
    expected = rebuilt_index.read_json(root / rebuilt_visitors.REPORT)["summary"]["roles"]["validation"]
    require(all(validation[name] == expected[name] for name in (
        "labelled_targets", "reachable_targets", "all_targets_reachable_queries", "labelled_visitors",
        "multi_item_context_queries", "multi_item_target_queries", "min_candidate_count",
    )), "Rebuilt August browse cohort counts differ")


def load(root=ROOT):
    folder = root / DIRECTORY
    manifest = rebuilt_index.read_json(folder / RECEIPT)
    require(manifest["version"] == 1 and manifest["database"] == rebuilt_index.descriptor(folder / DATABASE)
            and manifest["source"] == rebuilt_index.training_source(root), "Browse input manifest differs")
    expected_input_checks(root, manifest["training"], manifest["august_validation"])
    return folder / DATABASE, manifest


def build(root=ROOT):
    destination = root / DIRECTORY
    if destination.exists():
        return load(root)[1]
    source_path = rebuilt_visitors.load(root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".browse-inputs-", dir=destination.parent) as temporary:
        staged = Path(temporary) / destination.name
        staged.mkdir()
        database = staged / DATABASE
        with rebuilt_index.connect_readonly(source_path) as source, closing(sqlite3.connect(database)) as db:
            first = millis_items(source)
            validation = write_inputs(source, db, first)
            training = training_evidence(db)
        expected_input_checks(root, training, validation)
        rebuilt_visitors.manifest(root, source_path.parent)
        manifest = {"version": 1, "source": rebuilt_index.training_source(root), "database": rebuilt_index.descriptor(database),
                    "training": training, "august_validation": validation, "catalog_items": len(first),
                    "reserved_test": "locked", "formal_scored_queries": 0}
        (staged / RECEIPT).write_bytes(rebuilt_index.canonical(manifest))
        staged.rename(destination)
    return manifest


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, allow_nan=False))
