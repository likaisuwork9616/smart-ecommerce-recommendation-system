"""Check rebuilt browse responses against the frozen model across three local request patterns."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import random
from threading import Barrier

from scripts.benchmark_local_recommendation_api import (
    AS_OF, ROOT, WarmConnection, distribution, fetch, fetch_on, server,
)


CLIENTS = 4
HOT_ITEMS = 32
SEED = 1712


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


def run_schedule(sequence, expected):
    with server("rebuilt") as (port, _):
        if fetch(port, "/api/popular-products?scenario=browse")[1] != 200:
            raise ValueError("Could not load the rebuilt index")
        start = Barrier(CLIENTS, timeout=30)

        def run_client(client):
            samples = []
            with closing(WarmConnection("127.0.0.1", port, timeout=30)) as connection:
                start.wait()
                for item in sequence[client::CLIENTS]:
                    ms, status, body = fetch_on(connection, "/api/recommendations/also-viewed/" + item)
                    if status != 200 or body != expected[item]:
                        raise ValueError("Browse response differs from the frozen model")
                    samples.append(ms)
                if connection.opened != 1:
                    raise ValueError("Expected one uninterrupted connection per client")
            return samples

        with ThreadPoolExecutor(max_workers=CLIENTS) as pool:
            samples = [ms for group in pool.map(run_client, range(CLIENTS)) for ms in group]
    if len(samples) != len(sequence):
        raise ValueError("Incomplete browse measurements")
    return samples


def benchmark(rounds):
    from api.main import RebuiltCatalog

    source = ROOT / "api/main.py"
    digest = sha256(source.read_bytes()).hexdigest()
    expected = reference(RebuiltCatalog().browse_model())
    results = {}
    for index in range(rounds):
        for name, sequence in schedules(list(expected), index).items():
            results.setdefault(name, []).extend(run_schedule(sequence, expected))
    if sha256(source.read_bytes()).hexdigest() != digest:
        raise ValueError("API changed during the run")
    return {
        "api_main_sha256": digest, "rounds": rounds, "clients_per_process": CLIENTS,
        "sampled_products": len(expected), "hot_products": HOT_ITEMS, "first_seed": SEED,
        "checked_responses": sum(map(len, results.values())),
        "patterns": {name: distribution(values) for name, values in results.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=1, help="New process per pattern and round")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("Use at least one round")
    print(json.dumps(benchmark(args.rounds), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
