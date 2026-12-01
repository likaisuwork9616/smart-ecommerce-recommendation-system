"""Compare visitor-equal and query-weighted hit-rate gains on the frozen G/W development packets."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.audit_retailrocket_cart_support import ROOT
from scripts.evaluate_cart_recommendations import digest_row
from scripts.score_home_first_view_acceptance import BOOTSTRAP
from scripts.score_product_page_category_development import FREEZE, MONTHS, load_freeze, manifest_header, score_packet


OUTPUT = ROOT / "reports/mainline/recommendation_category_visitor_concentration_20261201.json"
ORIGINAL = ROOT / "reports/mainline/recommendation_product_page_category_scoring_development_20261201.json"
PACKETS = ROOT / ".runtime/product_page_category_development"


def equal_visitor_interval(rates, settings=BOOTSTRAP):
    if not len(rates):
        return None
    rng = np.random.Generator(np.random.PCG64(settings["seed"]))
    draws = np.empty(settings["replicates"])
    for i in range(len(draws)):
        sampled = rng.integers(len(rates), size=len(rates))
        draws[i] = rates[sampled].mean()
    return np.percentile(draws, settings["percentiles"], method=settings["quantile_method"]).tolist()


def group_stats(counts, net):
    visitors = len(counts)
    queries, total = int(counts.sum()), int(net.sum())
    return {
        "visitors": visitors, "queries": queries, "net_hits": total,
        "query_weighted_hr_delta": total / queries if queries else None,
        "equal_visitor_hr_delta": float((net / counts).mean()) if visitors else None,
        "visitors_gained": int((net > 0).sum()), "visitors_lost": int((net < 0).sum()),
        "visitors_tied": int((net == 0).sum()),
    }


def summarize(clusters, archived):
    visitors = sorted(clusters)
    counts = np.asarray([clusters[v][0] for v in visitors], dtype=np.int64)
    net = np.asarray([clusters[v][1] for v in visitors], dtype=np.int64)
    if np.any(counts <= 0) or np.any(np.abs(net) > counts):
        raise ValueError("Expected nonempty visitor query counts and valid paired hit deltas")
    overall = group_stats(counts, net)
    if (overall["queries"], overall["visitors"], overall["net_hits"]) != (
            archived["scored_queries"], archived["distinct_visitors"], archived["net_hits"]):
        raise ValueError("Visitor groups do not sum to the frozen paired queries and net hits")
    digest = sha256()
    for v in visitors:
        digest_row(digest, [v, *clusters[v][:2]])

    # Include every visitor tied at the ceiling(1% of visitors) cutoff; no ID decides membership.
    requested = (len(visitors) + 99) // 100
    cutoff = int(np.partition(counts, len(counts) - requested)[-requested]) if requested else None
    heavy = counts >= cutoff if requested else np.zeros(0, dtype=bool)
    most_active = group_stats(counts[heavy], net[heavy])
    others = group_stats(counts[~heavy], net[~heavy])
    delta = overall["net_hits"]
    n = overall["visitors"]
    return {
        **overall, "signed_visitor_queries_and_net_hits_sha256": digest.hexdigest(),
        "query_weighted_hit_rate_95": (archived["visitor_bootstrap"]["hit_rate_delta_95_percentile"] if n else None),
        "equal_visitor_hit_rate_95": equal_visitor_interval(net / counts) if n else None,
        "activity_top_one_percent": {
            "nominal_visitors_rounded_up": requested, "inclusive_query_count_cutoff": cutoff,
            "visitors_tied_at_cutoff": int((counts == cutoff).sum()) if n else 0,
            **most_active, "share_of_visitors": most_active["visitors"] / n if n else None,
            "share_of_queries": most_active["queries"] / overall["queries"] if n else None,
            "signed_share_of_net_hits": most_active["net_hits"] / delta if delta else None,
        },
        "other_visitors": others,
    }


def current_manifest(packet_root, month, freeze):
    expected = manifest_header(month, freeze)
    for file in sorted(Path(packet_root).glob(month + "-*/manifest.json")):
        header = json.loads(file.read_bytes())
        if (isinstance(header, dict) and header.keys() == {*expected, "pairs"}
                and all(header[key] == value for key, value in expected.items())):
            return file
    raise FileNotFoundError(f"No packet matching the frozen {month} development contract under {packet_root}")


def study(packet_root=PACKETS):
    freeze = load_freeze()
    original = json.loads(ORIGINAL.read_bytes())["months"]
    months = {}
    for month in MONTHS:
        file = current_manifest(packet_root, month, freeze)
        groups = {}

        def observe(scored_month, verified):
            if scored_month != month:
                raise ValueError("Unexpected development month in the packet")
            for scope, clusters in verified.items():
                groups[scope] = summarize(clusters, original[month]["paired"][scope])

        scored_month, scores = score_packet(file, freeze, observe_verified_clusters=observe)
        if scored_month != month or scores != original[month]:
            raise ValueError("Paired development packet differs from the frozen component report")
        months[month] = {**{k: scores[k] for k in (
            "single_page_roster_sha256", "query_temperature_sha256", "fallback_rankings_first_hits_and_sources_sha256"
        )}, "scopes": groups}
    return {
        "role": "June, July and August 2015 development-only visitor concentration analysis of frozen product-page G/W",
        "references": [p.relative_to(ROOT).as_posix() for p in (FREEZE, ORIGINAL)], "bootstrap": BOOTSTRAP,
        "weighting": "Each visitor contributes candidate hits minus baseline hits divided by their own eligible query "
                     "count. Average those rates equally within each month/scope. For the original query-weighted "
                     "rate, sum hit deltas and divide by total queries. Positive/negative/tied counts are visitors "
                     "with a positive/negative/zero net change, including visitors whose personal gains and losses tie.",
        "activity": "Within each month and scope rank visitors by eligible query count only. Find the query count at "
                    "ceil(1% of visitors) and include everyone tied there. Compute signed heavy-group net hits / all "
                    "net hits; zero total net gives null. Cold/warm queries are disjoint; a visitor can occur in both.",
        "uncertainty": "Within each month and scope sort visitors by their string identifier, draw the same number "
                       "with replacement, and average their personal rate differences. The original query-weighted "
                       "interval is carried from the verified archive; all its queries travel with each sampled visitor.",
        "months": months, "limits": "Observed subsequent views only. The unit is the anonymized visitor ID in the data. "
                                   "The development groups do not establish independent or online performance.",
        "product_default": "existing C1 browse list", "formal_acceptance": "pending independent roster",
        "formal_scored_queries": 0,
        "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet-root", type=Path, default=PACKETS)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = study(args.packet_root)
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Visitor concentration differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, result in report["months"].items():
        all_visitors = result["scopes"]["all"]
        print(month, all_visitors["visitors"], "visitors; equal-weighted delta", all_visitors["equal_visitor_hr_delta"])


if __name__ == "__main__":
    main()
