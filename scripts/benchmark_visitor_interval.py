"""Compare the original and current visitor bootstrap on two frozen August development rosters."""
import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
import platform
import sqlite3
from statistics import median
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np

from scripts.audit_retailrocket_cart_support import DB, ROOT
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import digest_row
from scripts.evaluate_single_product_next_view import OUTPUT as PAGE_REPORT, evaluate_month
from scripts import score_home_first_view_acceptance as home
from scripts.score_recommendation_acceptance import visitor_interval
from scripts import verify_home_first_view_acceptance_august as homepage_check


OUTPUT = ROOT / "reports/mainline/recommendation_visitor_bootstrap_benchmark_20261201.json"
ROUNDS = (("legacy", "current"), ("current", "legacy"), ("legacy", "current"))


def legacy_interval(clusters, settings):
    """Original two-dimensional row gather, as used through commit 287b295."""
    totals = np.asarray([clusters[v] for v in sorted(clusters)], dtype=np.int64)
    rng = np.random.Generator(np.random.PCG64(settings["seed"]))
    draws = np.empty(settings["replicates"])
    for index in range(len(draws)):
        selected = rng.integers(len(totals), size=len(totals))
        n, delta = totals[selected].sum(axis=0)
        draws[index] = delta / n
    return {
        "visitors": len(totals), "replicates": len(draws), "seed": settings["seed"],
        "hit_rate_delta_95_percentile": np.percentile(
            draws, settings["percentiles"], method=settings["quantile_method"]
        ).tolist(),
    }


def capture(function, clusters, settings):
    """Fingerprint the actual full float64 draw vector passed to the original percentile calculation."""
    hashes = []
    percentile = np.percentile

    def record(draws, *args, **kwargs):
        hashes.append(hashlib.sha256(np.asarray(draws, dtype="<f8").tobytes()).hexdigest())
        return percentile(draws, *args, **kwargs)

    with patch.object(np, "percentile", record):
        result = function(clusters, settings)
    (digest,) = hashes
    return {"interval": result, "ordered_little_endian_float64_draws_sha256": digest}


def august_clusters():
    month = "2015-08"
    reference = json.loads(PAGE_REPORT.read_bytes())["months"][month]
    clusters = defaultdict(lambda: [0, 0])

    def make_observer(*_):
        def collect(visitor, timestamp, seed, targets, popular, c1):
            row = clusters[visitor]
            row[0] += 1
            row[1] += int(first_hit(c1, targets) is not None) - int(first_hit(popular, targets) is not None)
        return collect

    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        if evaluate_month(db, month, observer_factory=make_observer) != reference:
            raise ValueError("Frozen August single-product roster or rankings changed")
    archived = reference["single_product_pages"]
    n = sum(row[0] for row in clusters.values())
    net = sum(row[1] for row in clusters.values())
    if (n, len(clusters), net) != (archived["queries"], archived["distinct_visitors"], archived["paired"]["net_hits"]):
        raise ValueError("Core visitors, query counts or net hits differ from the August archive")
    digest = hashlib.sha256()
    for visitor in sorted(clusters):
        digest_row(digest, [visitor, *clusters[visitor]])
    return clusters, {
        "report": PAGE_REPORT.relative_to(ROOT).as_posix(),
        "single_product_roster_sha256": archived["roster_sha256"],
        "visitor_query_counts_and_net_hits_sha256": digest.hexdigest(),
        "archived_hit_rate_delta_95_percentile": archived["paired"]["visitor_bootstrap"]["hit_rate_delta_95_percentile"],
        "queries": n, "visitors": len(clusters),
        "visitors_with_multiple_queries": sum(row[0] > 1 for row in clusters.values()),
        "largest_cluster_queries": max(row[0] for row in clusters.values()),
        "visitors_with_positive_delta": sum(row[1] > 0 for row in clusters.values()),
        "visitors_with_negative_delta": sum(row[1] < 0 for row in clusters.values()),
        "net_c1_hits": net,
    }


def checked_homepage(variant):
    function = legacy_interval if variant == "legacy" else visitor_interval
    captured = []

    def traced(clusters, settings):
        evidence = capture(function, clusters, settings)
        captured.append(evidence)
        return evidence["interval"]

    with patch.object(home, "visitor_interval", traced), patch.object(sys, "argv", [homepage_check.__name__, "--check"]):
        homepage_check.main()
    (result,) = captured
    print(json.dumps(result, sort_keys=True))


def timed_comparison(run):
    times = {"legacy": [], "current": []}
    expected = None
    for order in ROUNDS:
        for variant in order:
            start = perf_counter()
            result = run(variant)
            elapsed = perf_counter() - start
            if expected is not None and result != expected:
                raise ValueError("Bootstrap draw order, percentile bounds or scorer metadata differ")
            expected = result
            times[variant].append(round(elapsed, 3))
    medians = {variant: median(values) for variant, values in times.items()}
    return {"seconds": times, "median_seconds": medians,
            "ratio_of_medians": medians["legacy"] / medians["current"], "same_result_on_all_six_runs": expected}


def study():
    clusters, population = august_clusters()
    core = timed_comparison(lambda v: capture(legacy_interval if v == "legacy" else visitor_interval,
                                              clusters, home.BOOTSTRAP))
    bounds = core["same_result_on_all_six_runs"]["interval"]["hit_rate_delta_95_percentile"]
    if bounds != population["archived_hit_rate_delta_95_percentile"]:
        raise ValueError("Measured bootstrap bounds differ from the published August product-page report")

    def check(variant):
        command = [sys.executable, "-B", "-m", "scripts.benchmark_visitor_interval", "--child-check", variant]
        output = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)
        return json.loads(output.stdout.splitlines()[-1])

    complete = timed_comparison(check)
    return {
        "role": "August 2015 development-only replay and local performance measurement",
        "reference_implementation_commit": "287b295d4f6ac3b556bad69f058584a14191b10e",
        "runtime": {"python": platform.python_version(), "numpy": np.__version__, "os": platform.system(),
                    "architecture": platform.machine()},
        "round_order": ROUNDS, "bootstrap": home.BOOTSTRAP, "core_population": population, "core": core,
        "full_check": {"module": homepage_check.__name__, "arguments": ["--check"],
                       "archived_report_sha256": hashlib.sha256(homepage_check.OUTPUT.read_bytes()).hexdigest(), **complete},
        "timing_notes": "The kernel includes visitor sorting, the complete seeded bootstrap, percentile and draw hash. "
                        "Each full run starts a fresh Python process and invokes the existing August homepage --check "
                        "entry with the selected bootstrap; the complete archived JSON must match. Timing depends on "
                        "this workstation, co-running tasks and filesystem caches.",
        "formal_scored_queries": 0, "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child-check", choices=("legacy", "current"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child_check:
        checked_homepage(args.child_check)
        return
    report = study()
    OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for key in ("core", "full_check"):
        print(key, report[key]["median_seconds"])


if __name__ == "__main__":
    main()
