"""Recompute the complete August K1 versus C1-with-recency development comparison."""
from __future__ import annotations

from dataclasses import dataclass
import json
import sys

from api import rebuilt_index
from scripts.evaluate_recency_slot import reserve_slot
from scripts.rebuild_browse_acceptance_inputs import AUGUST, HORIZON, ROOT, TRAIN, load, training_evidence
from scripts.retailrocket_cooccurrence import Model as Cooccurrence, Ranker, identity
from scripts.retailrocket_popularity import Catalog
from scripts.score_recommendation_acceptance import FREEZE, require, score
from scripts.verify_k1_predictions_v1 import Model as Neighbors
from scripts.verify_rebuilt_basket_august import PUBLISHED, verification_cli
from scripts.verify_recommendation_acceptance_august import browse_slots


@dataclass(frozen=True)
class BrowseRankers:
    neighbors: Neighbors
    cooccurrence: Ranker
    first_seen: dict[int, int]

    def predict(self, visitor, session, when, context):
        history = list(map(str, context))
        k1 = self.neighbors.predict(when, history, (str(visitor), session))
        c1 = self.cooccurrence.rank(when, history)
        return k1, c1

    def rank(self, visitor, session, when, context, recent):
        k1, c1 = self.predict(visitor, session, when, context)
        candidate = browse_slots(k1, "knn")
        baseline = browse_slots(c1, "cooccurrence")
        original = c1["ids"]
        eligible_recent = str(recent) if recent is not None else None
        revised = reserve_slot(original, eligible_recent)
        if revised != original:
            baseline[-1] = (revised[-1], "recency")
        return ([[int(item), origin] for item, origin in candidate],
                [[int(item), origin] for item, origin in baseline])


def load_rankers(db, k1_fit_id, root=ROOT, *, catalog_extension=None):
    local = root / rebuilt_index.DIRECTORY
    receipt = rebuilt_index.manifest(root, local)
    with rebuilt_index.connect_readonly(local / "index.sqlite") as index:
        counts = index.execute("SELECT item,sessions,views FROM browsing").fetchall()
        pairs = {(a, b): count for a, b, count in index.execute("SELECT a,b,n FROM edges")}
    support = {item: sessions for item, sessions, _ in counts}
    popularity = {item: views for item, _, views in counts}
    published = rebuilt_index.read_json(root / rebuilt_index.BROWSE_REPORT)["fit_audit"]
    c1_fit_id = identity(support, pairs, *TRAIN)
    require(c1_fit_id == receipt["verification"]["browse_fit_id"] == published["fit_id"], "Rebuilt C1 identity differs")
    first = dict(db.execute("SELECT item,first_view_ms FROM catalog"))
    require(first and max(first.values()) < AUGUST[1], "Browse catalog crosses the validation boundary")
    if catalog_extension:
        require(not first.keys() & catalog_extension.keys(), "Catalog extension tries to replace an established first view")
        first.update(catalog_extension)
    catalog = Catalog((str(item), when) for item, when in first.items())
    cooccurrence = Ranker(Cooccurrence(support, pairs, c1_fit_id, published), popularity, catalog)
    sessions = [(v, start, tuple(json.loads(items))) for v, start, items in db.execute(
        "SELECT visitor,session_ms,items FROM train_sessions ORDER BY visitor,session_ms")]
    neighbors = Neighbors(sessions, {int(item): count for item, count in popularity.items()}, first, k1_fit_id)
    require({str(item): len(postings) for item, postings in neighbors.postings.items()} == support,
            "Rebuilt K1 postings differ from the frozen browse support")
    return BrowseRankers(neighbors, cooccurrence, first)


def development_queries(records, first_seen):
    start, end = AUGUST
    for visitor, session, when, through, history, targets, recent in records:
        require(start <= when < through < end and session <= when and through <= when + HORIZON <= end,
                "Browse query lies outside the frozen mature August development window")
        context, target_items = json.loads(history), json.loads(targets)
        require(context and len(context) == len(set(context))
                and all(i in first_seen and first_seen[i] <= when for i in context), "Browse history includes an unavailable item")
        require(target_items and len(target_items) == len(set(target_items))
                and all(i in first_seen and first_seen[i] <= through for i in target_items), "Browse targets differ from the query window")
        require(recent is None or (recent in context and first_seen[recent] < when), "Browse recency slot is not eligible")
        yield visitor, session, when, context, target_items, recent


def ranked_development(records, rankers, progress=lambda _count: None):
    first = rankers.first_seen
    for number, (visitor, session, when, context, target_items, recent) in enumerate(development_queries(records, first), start=1):
        candidate, baseline = rankers.rank(visitor, session, when, context, recent)
        for slots in (candidate, baseline):
            require(len(slots) == len({i for i, _ in slots}) == 10 and all(first[i] < when for i, _ in slots),
                    "Rebuilt browse arm did not return ten eligible items")
        yield (visitor, session, when), set(target_items), candidate, baseline
        progress(number)


def verify(root=ROOT, progress=lambda _count: None):
    db_path, receipt = load(root)
    policy = rebuilt_index.read_json(root / FREEZE.relative_to(ROOT))
    expected = rebuilt_index.read_json(root / PUBLISHED)
    roster = policy["scenarios"]["browse"]["development_roster"]
    with rebuilt_index.connect_readonly(db_path) as db:
        training = training_evidence(db)
        require(training == receipt["training"], "Rebuilt K1 identity differs from the data receipt")
        rankers = load_rankers(db, training["fit_id"], root)
        records = db.execute("""SELECT visitor,session_ms,query_ms,through_ms,history,targets,recent_item
                                FROM august_queries ORDER BY ordinal""")
        result = score(ranked_development(records, rankers, progress), "browse", policy,
                       (roster["coverage_queries"], roster["scorable_queries"]))
    require(result == expected["scenarios"]["browse"], "Rebuilt August browse comparison differs from the published report")
    load(root)
    return {"role": expected["role"], "window_utc_ms": list(AUGUST), "scenario": "browse",
            "frozen_training_commit": policy["frozen_git_commit"], "published_results_match": True,
            "formal_scored_queries": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0, **result}


def progress_log(count):
    if count % 25000 == 0:
        print(f"Recomputed {count:,} August browse query pairs", file=sys.stderr, flush=True)


def main(argv=None):
    verification_cli(__doc__, lambda: verify(progress=progress_log), argv, browse=True)


if __name__ == "__main__":
    main()
