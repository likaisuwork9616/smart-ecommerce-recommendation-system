"""Check rebuilt browse responses against the frozen model with independent or synchronized clients."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import random
from threading import Barrier, BrokenBarrierError

from scripts.benchmark_local_recommendation_api import (
    AS_OF, ROOT, SOURCES, WarmConnection, distribution, fetch, fetch_on, server,
)


CLIENTS = 4
HOT_ITEMS = 32
SEED = 1712
BENCHMARK_SOURCES = (*SOURCES, "api/rebuilt_index.py", "scripts/benchmark_local_recommendation_api.py",
                     "scripts/benchmark_rebuilt_browse_cache.py")


def source_hashes():
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in BENCHMARK_SOURCES}


def reference_digest(expected):
    # The product order determines the seeded workloads. Keep it even when canonicalizing field names.
    payload = json.dumps(list(expected.items()), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode("ascii")).hexdigest()


def reference(model):
    """Compute each expected ranking once, independently of the HTTP catalog cache."""
    items = {row["item_id"]: row["views"] for prefix in ("", "1", "2", "7")
             for row in model.search(prefix, limit=256)}
    if len(items) <= HOT_ITEMS:
        raise ValueError("The rebuilt catalog has too few products for the comparison")
    expected = {}
    for item in sorted(items, key=lambda key: (-items[key], key)):
        ranking = model.recommend(item)["recommendations"]
        expected[item] = {
            "as_of": AS_OF, "scenario": "browse", "item_id": item, "strategy": "also_viewed",
            "recommendations": [{key: row[key] for key in ("rank", "item_id", "source")} for row in ranking],
        }
    return expected


def schedules(items, index):
    rng = random.Random(SEED + index)
    unique = list(items)
    rng.shuffle(unique)
    rest = items[HOT_ITEMS:]
    mixed = rest + rng.choices(items[:HOT_ITEMS], k=4 * len(rest))
    rng.shuffle(mixed)
    return {"distinct": unique, "twice": unique * 2, "concentrated": mixed}


def synchronized_schedules(items, index):
    """Use the same number of cold batches, with or without repeated items inside a batch."""
    unique = list(items)
    random.Random(SEED + index).shuffle(unique)
    size = len(unique) // CLIENTS * CLIENTS
    if not size:
        raise ValueError("Not enough products for a synchronized batch")
    distinct = unique[:size]
    same = [item for item in distinct[::CLIENTS] for _ in range(CLIENTS)]
    return {"same_item": same, "distinct": distinct}


def run_schedule(sequence, expected, *, synchronized=False):
    if synchronized and (not sequence or len(sequence) % CLIENTS):
        raise ValueError("Expected complete synchronized batches")
    with server("rebuilt") as (port, _):
        if fetch(port, "/api/popular-products?scenario=browse")[1] != 200:
            raise ValueError("Could not load the rebuilt index")
        start = Barrier(CLIENTS, timeout=30)

        def run_client(client):
            samples = []
            try:
                with closing(WarmConnection("127.0.0.1", port, timeout=30)) as connection:
                    if synchronized:
                        if fetch_on(connection, "/api/popular-products?scenario=browse")[1] != 200:
                            raise ValueError("Could not warm up the client connection")
                    else:
                        start.wait()
                    for item in sequence[client::CLIENTS]:
                        if synchronized:
                            start.wait()
                        ms, status, body = fetch_on(connection, "/api/recommendations/also-viewed/" + item)
                        if status != 200 or body != expected[item]:
                            raise ValueError("Browse response differs from the frozen model")
                        samples.append(ms)
                    if connection.opened != 1:
                        raise ValueError("Expected one uninterrupted connection per client")
            except BrokenBarrierError:
                # Let the failing peer report the original cause. A timeout also fails the count below.
                return []
            except Exception:
                start.abort()
                raise
            return samples

        with ThreadPoolExecutor(max_workers=CLIENTS) as pool:
            samples = [ms for group in pool.map(run_client, range(CLIENTS)) for ms in group]
    if len(samples) != len(sequence):
        raise ValueError("Incomplete browse measurements")
    return samples


def compare_catalog(original, candidate, items, outside):
    """Compare complete model responses in item order, keeping only aggregate evidence."""
    counts = {"products": 0, "seats": 0, "positive_candidates": 0, "popular_only": 0,
              "partial_fill": 0, "all_paired": 0, "outside_browse": 0}
    digest = sha256()
    for item in items:
        expected = original.recommend(item)
        if candidate.recommend(item) != expected:
            raise ValueError(f"Browse catalog differs at position {counts['products'] + 1}")
        size = expected["positive_candidates"]
        counts["products"] += 1
        counts["seats"] += len(expected["recommendations"])
        counts["positive_candidates"] += size
        category = "popular_only" if not size else "partial_fill" if size < 10 else "all_paired"
        counts[category] += 1
        digest.update(json.dumps(expected, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii"))
        digest.update(b"\n")
    for item in outside:
        for model in (original, candidate):
            try:
                model.recommend(item)
            except KeyError as exc:
                if exc.args != (item,):
                    raise
            else:
                raise ValueError("Unexpected recommendation for an item outside the browse catalog")
        counts["outside_browse"] += 1
    return {**counts, "rankings_sha256": digest.hexdigest()}


def check_catalog():
    from api.main import RebuiltCatalog
    from api.rebuilt_index import DIRECTORY, PackedBrowseModel, connect_readonly, load, manifest

    hashes = source_hashes()
    index = load()
    candidate = RebuiltCatalog().browse_model()
    if not isinstance(candidate, PackedBrowseModel) or isinstance(index.browse, PackedBrowseModel):
        raise ValueError("Expected distinct serving and reference readers")
    with connect_readonly(index.database) as db:
        items = db.execute("SELECT item FROM browsing ORDER BY item")
        outside = db.execute("SELECT i FROM qualified EXCEPT SELECT item FROM browsing")
        counts = compare_catalog(index.browse, candidate, (item for item, in items), (item for item, in outside))
    verified = manifest(ROOT, ROOT / DIRECTORY)["verification"]
    if (counts["products"] != verified["browse_items"] or counts["seats"] != 10 * verified["browse_items"]
            or counts["positive_candidates"] != 2 * verified["browse_pairs"]):
        raise ValueError("Catalog coverage differs from the verified training index")
    if source_hashes() != hashes:
        raise ValueError("Sources changed during catalog verification")
    return {"status": "verified", "scope": "training_catalog", "sources_sha256": hashes, **counts}


def benchmark(rounds, *, synchronized=False):
    from api.rebuilt_index import load

    hashes = source_hashes()
    expected = reference(load().browse)
    digest = reference_digest(expected)
    results = {}
    patterns = synchronized_schedules if synchronized else schedules
    for index in range(rounds):
        for name, sequence in patterns(list(expected), index).items():
            results.setdefault(name, []).extend(run_schedule(sequence, expected, synchronized=synchronized))
    if source_hashes() != hashes or reference_digest(expected) != digest:
        raise ValueError("Benchmark sources or reference rankings changed during the run")
    return {
        "api_main_sha256": hashes["api/main.py"], "sources_sha256": hashes, "reference_sha256": digest,
        "rounds": rounds, "clients_per_process": CLIENTS,
        "sampled_products": len(expected), "first_seed": SEED,
        **({"synchronized_batches_per_pattern_per_round": len(expected) // CLIENTS,
            "products_per_round": {"same_item": len(expected) // CLIENTS,
                                   "distinct": len(expected) // CLIENTS * CLIENTS}}
           if synchronized else {"hot_products": HOT_ITEMS}),
        "checked_responses": sum(map(len, results.values())),
        "patterns": {name: distribution(values) for name, values in results.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, help="New process per pattern and round (default 1)")
    parser.add_argument("--check-catalog", action="store_true",
                        help="Compare all training products locally without starting HTTP benchmarks")
    parser.add_argument("--synchronized", action="store_true",
                        help="Synchronize every batch of four cold requests to the same or distinct products")
    args = parser.parse_args()
    if args.check_catalog:
        if args.rounds is not None or args.synchronized:
            parser.error("--check-catalog cannot be combined with HTTP benchmark options")
        print(json.dumps(check_catalog(), indent=2, allow_nan=False))
        return
    if args.rounds is not None and args.rounds < 1:
        parser.error("Use at least one round")
    print(json.dumps(benchmark(args.rounds or 1, synchronized=args.synchronized), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
