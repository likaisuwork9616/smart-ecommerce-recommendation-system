"""Test directed view-to-next-cart pairs as a prefix to the existing product-page browse list."""
import argparse
from collections import Counter, defaultdict, deque
from contextlib import closing
from functools import lru_cache
import hashlib
from itertools import groupby
import json
from operator import itemgetter
import sqlite3

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.basket_demo_model import CART_REPORT
from scripts.evaluate_august_returning_home_product_journey import rate
from scripts.evaluate_august_returning_home_slot import hit_rate_interval, rank_summary
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import DB, MIN_VISITORS, ROOT, TOP_K, activity_rows, digest_row
from scripts.evaluate_product_view_next_cart import MONTHS, OUTPUT as BASELINE, TRAIN_START, evaluate_month
from scripts.score_home_first_view_acceptance import BOOTSTRAP
from scripts.score_recommendation_acceptance import RECIPROCAL_SCALE, visitor_interval


OUTPUT = ROOT / "reports/mainline/recommendation_directional_view_cart_20261201.json"


def train_pairs(rows, start, end):
    """Give each distinct training visitor one vote per ordered (viewed item, later cart item)."""
    support = Counter()
    popularity = Counter()
    event_counts = Counter()
    for _, events in groupby(rows, key=itemgetter(0)):
        pending = deque()
        person_pairs = set()
        for timestamp, moment in groupby(events, key=itemgetter(1)):
            if not start <= timestamp < end:
                raise ValueError("Event outside the pre-month training window")
            viewed, carted = set(), set()
            for _, _, event, item in moment:
                event_counts[event] += 1
                if event == "view":
                    viewed.add(item)
                elif event == "addtocart":
                    carted.add(item)
                    popularity[item] += 1
            while pending and timestamp - pending[0][0] > GAP_MS:
                pending.popleft()
            if carted:
                for _, seed in pending:
                    person_pairs.update((seed, item) for item in carted if item != seed)
                pending.clear()  # Even a seed-only first cart consumes that anchor.
            if len(viewed) == 1 and timestamp + GAP_MS < end:
                pending.append((timestamp, next(iter(viewed))))
        support.update(person_pairs)

    by_seed = defaultdict(list)
    for (seed, item), votes in support.items():
        if votes >= MIN_VISITORS:
            by_seed[seed].append(item)
    signature = hashlib.sha256()
    prefixes = {}
    for seed in sorted(by_seed, key=int):
        ordered = sorted(by_seed[seed], key=lambda item: (-support[seed, item], -popularity[item], int(item)))
        for item in ordered:
            digest_row(signature, [seed, item, support[seed, item], popularity[item]])
        prefixes[seed] = tuple(ordered[:TOP_K])
    return prefixes, {
        "view_events": event_counts["view"], "cart_events": event_counts["addtocart"],
        "distinct_pairs_before_support_threshold": len(support), "qualified_directed_pairs": sum(map(len, by_seed.values())),
        "qualified_seeds": len(prefixes), "seeds_with_at_least_ten_pairs": sum(len(v) == TOP_K for v in prefixes.values()),
        "qualified_pair_ranking_sha256": signature.hexdigest(),
    }


def prefix_ranking(original, prefix):
    if not original or not prefix:
        return original
    seen = set(prefix)
    return (*prefix, *(item for item in original if item not in seen))[:TOP_K]


def paired_summary(pairs):
    summary = rank_summary(pairs)
    shared = [(a, b, count) for (a, b), count in pairs.items() if a is not None and b is not None]
    summary["both_hit_rank_changes"] = {
        "earlier": sum(count for a, b, count in shared if b < a),
        "unchanged": sum(count for a, b, count in shared if a == b),
        "later": sum(count for a, b, count in shared if b > a),
    }
    return summary


def measure_policy(prefixes, replay):
    all_eligible, labeled = Counter(), Counter()
    pairs = {"with_directed_prefix": Counter(), "without_directed_prefix": Counter()}
    hit_clusters, rank_clusters = {}, {}
    ranked = hashlib.sha256()

    @lru_cache(maxsize=None)
    def candidate(seed, original):
        return prefix_ranking(original, prefixes.get(seed, ()))

    def observe(visitor, seed, targets, lists):
        has_pair = seed in prefixes
        # Unlabeled anchors without a learned pair cannot change the list.
        original = lists(seed)[0] if has_pair or targets else ()
        revised = candidate(seed, original) if has_pair else original
        used_prefix = bool(original and has_pair)
        changed = original != revised
        cohorts = (all_eligible, labeled) if targets else (all_eligible,)
        for counts in cohorts:
            counts["visitors"] += 1
            counts["seed_has_training_pair"] += has_pair
            counts["with_directed_prefix"] += used_prefix
            counts["ranking_changed"] += changed
        if not targets:
            return
        before, after = first_hit(original, targets), first_hit(revised, targets)
        key = "with_directed_prefix" if used_prefix else "without_directed_prefix"
        pairs[key][before, after] += 1
        hit_clusters[visitor] = (1, int(after is not None) - int(before is not None))
        before_units = RECIPROCAL_SCALE // before if before else 0
        after_units = RECIPROCAL_SCALE // after if after else 0
        rank_clusters[visitor] = (RECIPROCAL_SCALE, after_units - before_units)
        digest_row(ranked, [visitor, seed, sorted(targets, key=int), original, revised, before, after])

    original_study = replay(observe)
    population, reference = original_study["all_eligible"], original_study["with_other_cart_items"]
    overall = paired_summary(pairs["with_directed_prefix"] + pairs["without_directed_prefix"])
    if (all_eligible["visitors"] != population["visitors"] or labeled["visitors"] != reference["visitors"]
            or len(hit_clusters) != labeled["visitors"] or overall["scored_visitors"] != labeled["visitors"]
            or overall["baseline"]["first_hit_counts_rank_1_to_10"] != reference["arms"]["browse"]["first_hit_counts_rank_1_to_10"]
            or any(a != b for a, b in pairs["without_directed_prefix"])):
        raise ValueError("Directed-pair comparison differs from the archived roster or browse ranks")

    def coverage(counts):
        names = ("visitors", "seed_has_training_pair", "with_directed_prefix", "ranking_changed")
        return {**{name: counts[name] for name in names},
                "directed_prefix_rate": rate(counts["with_directed_prefix"], counts["visitors"]),
                "ranking_changed_rate": rate(counts["ranking_changed"], counts["visitors"])}

    interval = hit_rate_interval(hit_clusters)
    if interval is not None:
        # The same visitor draws divide the exact reciprocal-rank difference by its 1/2520 scale.
        interval["mrr_at_10_delta_95_percentile"] = visitor_interval(rank_clusters, BOOTSTRAP)["hit_rate_delta_95_percentile"]
    return {
        "eligible_anchor_and_first_cart_sha256": original_study["eligible_anchor_and_first_cart_sha256"],
        "archived_scored_targets_and_rankings_sha256": original_study["scored_targets_and_rankings_sha256"],
        "directed_comparison_rankings_and_first_hits_sha256": ranked.hexdigest(),
        "all_eligible": coverage(all_eligible), "labeled": coverage(labeled),
        "paired_vs_browse": {**overall, "visitor_bootstrap": interval},
        "labeled_by_pair_coverage": {group: paired_summary(counts) for group, counts in pairs.items()},
    }


def study():
    archive = json.loads(BASELINE.read_bytes())["months"]
    cart_reference = json.loads((ROOT / CART_REPORT).read_bytes())
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    months = {}
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for month, (_, start, _) in MONTHS.items():
            prefixes, training = train_pairs(activity_rows(db, "train", TRAIN_START, start), TRAIN_START, start)
            expected = archive[month]
            counts = expected["training"]["cart"]["events"]
            if training["view_events"] != counts["view"] or training["cart_events"] != counts["addtocart"]:
                raise ValueError("Direction-pair events disagree with the original training counts")

            def replay(observer):
                result = evaluate_month(db, month, cart_reference, observe_anchor=observer)
                if result != expected:
                    raise ValueError(f"{month} cross-intent roster or reference rankings changed")
                return result

            months[month] = {"windows_ms": expected["utc_windows_ms_start_inclusive_end_exclusive"],
                             "training": training, **measure_policy(prefixes, replay)}
    return {
        "role": "July and August 2015 retrospective development evaluation",
        "reference": BASELINE.relative_to(ROOT).as_posix(),
        "rules": {
            "train": "Each single-item training view time with the full next 30 minutes inside training is an anchor. "
                     "Take the first strictly later add-to-cart time within 30 minutes inclusive, and all its other "
                     "items. A seed-only cart consumes the anchor. Count each visitor once per directed pair.",
            "rank": f"Require at least {MIN_VISITORS} distinct visitors. Order by visitor support descending, "
                    "qualified training cart-event count descending, then numeric target ID ascending. Prepend up to "
                    "ten targets to the C1 list, keeping C1 order for the remaining distinct items. An empty C1 list "
                    "remains empty. Without any supported pair the C1 list is unchanged.",
            "evaluate": "Use the archived monthly first-view-to-first-cart roster (one anchor per visitor). Coverage "
                        "uses all eligible anchors or the separately identified labeled participants. HR@10 and MRR@10 "
                        "include every labeled anchor, even when its baseline list is empty.",
            "interval": "2,000 paired visitor-bootstrap draws on the labeled roster for HR@10 and MRR@10 differences. "
                        "Use the same sampled visitors for both, accumulating reciprocal ranks in exact units of 1/2520.",
        },
        "months": months, "product_default": "existing C1 browse list", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Recomputed directional view-to-cart evaluation differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, result in report["months"].items():
        comparison = result["paired_vs_browse"]
        print(month, result["labeled"]["visitors"], "labeled visitors; net hits", comparison["net_hits"])


if __name__ == "__main__":
    main()
