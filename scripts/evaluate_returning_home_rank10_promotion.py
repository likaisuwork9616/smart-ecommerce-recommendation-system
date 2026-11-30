"""Replay two development months with the last-view item promoted only from tenth to first."""
import argparse
from collections import Counter
import hashlib
import json

from scripts.evaluate_august_returning_home import candidate_ranking
from scripts.evaluate_august_returning_home_paired_slots import OUTPUT as AUGUST, slotted, study as august_study
from scripts.evaluate_august_returning_home_slot import rank_summary
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import ROOT, TOP_K, digest_row
from scripts.evaluate_july_returning_home_paired_slots import OUTPUT as JULY, study as july_study


OUTPUT = ROOT / "reports/mainline/recommendation_returning_home_rank10_promotion_20261130.json"
ARMS = ("baseline", "candidate")
ROSTER = "scored_visitor_first_view_targets_sha256"
ORIGINAL = "paired_best_ranks_sha256"
PROMOTED = "promoted_paired_best_ranks_sha256"


def promote_rank_ten(ranking, seed):
    if len(ranking) != TOP_K or len(set(ranking)) != TOP_K:
        raise ValueError("Expected ten distinct items")
    if seed is not None and ranking[-1] == seed:
        return [seed, *ranking[:-1]]
    return list(ranking)


def summarize(pairs):
    """Compare paired best ranks; a miss has zero reciprocal rank at every cutoff."""
    result = rank_summary(pairs)
    hits_at_k = {}
    for k in (1, 3, 10):
        gained = lost = both = 0
        for (old, new), n in pairs.items():
            old_hit = old is not None and old <= k
            new_hit = new is not None and new <= k
            gained += n * (new_hit and not old_hit)
            lost += n * (old_hit and not new_hit)
            both += n * (old_hit and new_hit)
        hits_at_k[str(k)] = {
            "before": both + lost, "after": both + gained,
            "gained": gained, "lost": lost, "net": gained - lost,
        }
    shared = [(old, new, n) for (old, new), n in pairs.items() if old is not None and new is not None]
    return {
        "hits_at_k": hits_at_k,
        "mrr_at_10": {
            "before": result["baseline"]["mrr_at_10"], "after": result["candidate"]["mrr_at_10"],
            "delta": result["mrr_at_10_delta"],
        },
        "movement": {
            "earlier": sum(n for old, new, n in shared if new < old),
            "later": sum(n for old, new, n in shared if new > old),
            "same_hit": sum(n for old, new, n in shared if new == old),
            "both_missed": result["both_missed"],
            "gained_hit": result["candidate_only_gained"], "lost_hit": result["baseline_only_lost"],
        },
    }


def score_visitors(visitors, popular, model, *, rank_audit=None):
    roster, original_pairs, promoted_pairs = (hashlib.sha256() for _ in range(3))
    unslotted, previous_slot = hashlib.sha256(), hashlib.sha256()
    before_pairs, after_pairs = Counter(), Counter()
    changed = Counter()
    transitions = {arm: Counter() for arm in ARMS}
    rankings, seen = {}, set()
    for visitor, _, seed, when, targets in visitors:
        if visitor in seen or not targets:
            raise ValueError("Expected one nonempty first-view target set per visitor")
        seen.add(visitor)
        if seed not in rankings:
            _, candidate, _ = candidate_ranking(seed, popular, model)
            arms = {}
            for arm, ranking in zip(ARMS, (popular, candidate), strict=True):
                before, _ = slotted(ranking, seed)
                arms[arm] = before, promote_rank_ten(before, seed)
            rankings[seed] = candidate, arms
        candidate, arms = rankings[seed]
        old, new = {}, {}
        for arm in ARMS:
            before, after = arms[arm]
            old[arm], new[arm] = first_hit(before, targets), first_hit(after, targets)
            transitions[arm][old[arm], new[arm]] += 1
            changed[arm] += before != after
        if rank_audit is not None:
            promoted = {arm for arm, (before, after) in arms.items() if before != after}
            rank_audit(visitor, seed, old, new, promoted)
        old_pair = old["baseline"], old["candidate"]
        new_pair = new["baseline"], new["candidate"]
        before_pairs[old_pair] += 1
        after_pairs[new_pair] += 1
        record = [visitor, when, sorted(targets, key=int)]
        digest_row(roster, record)
        digest_row(original_pairs, [*record, *old_pair])
        digest_row(promoted_pairs, [*record, *new_pair])
        # The original month loaders also cross-check the two preceding slot experiments.
        candidate_unslotted_rank = first_hit(candidate, targets)
        digest_row(unslotted, [*record, first_hit(popular, targets), candidate_unslotted_rank])
        digest_row(previous_slot, [*record, candidate_unslotted_rank, old["candidate"]])
    arms = {arm: {"promoted_visitors": changed[arm], **summarize(transitions[arm])} for arm in ARMS}
    for arm in arms.values():
        at_ten = arm["hits_at_k"]["10"]
        if at_ten["gained"] or at_ten["lost"]:
            raise ValueError("Promotion changed which visitors hit the top ten")
    return {
        "overall": rank_summary(before_pairs), ROSTER: roster.hexdigest(), ORIGINAL: original_pairs.hexdigest(),
        PROMOTED: promoted_pairs.hexdigest(), "unslotted_paired_best_ranks_sha256": unslotted.hexdigest(),
        "previous_slot_paired_best_ranks_sha256": previous_slot.hexdigest(),
        "arms": arms, "promoted_candidate_vs_baseline": summarize(after_pairs),
    }


def replay(path, study_month):
    archive = json.loads(path.read_bytes())
    result = study_month(score=score_visitors)
    for field in (ROSTER, ORIGINAL, "utc_windows_start_inclusive_end_exclusive"):
        if result[field] != archive[field]:
            raise ValueError(f"Development replay differs from {path.name}: {field}")
    if any(result["overall"][arm] != archive["overall"][arm] for arm in ARMS):
        raise ValueError(f"Original ranking metrics differ from {path.name}")
    return {
        "archive": path.relative_to(ROOT).as_posix(),
        "utc_windows_start_inclusive_end_exclusive": result["utc_windows_start_inclusive_end_exclusive"],
        "scored_visitors": result["overall"]["scored_visitors"],
        ROSTER: result[ROSTER], ORIGINAL: result[ORIGINAL], PROMOTED: result[PROMOTED],
        "arms": result["arms"], "promoted_candidate_vs_baseline": result["promoted_candidate_vs_baseline"],
    }


def study():
    return {
        "role": "July and August 2015 returning-visitor development backtests",
        "rules": {
            "promotion": "Within each original ten-item slotted list, move the last pre-month viewed item from rank ten to one only when it occupies rank ten. Preserve the order of all other items.",
            "arms": "Baseline: popularity with a last-view slot. Candidate: co-browse, popular fill, and the same last-view slot. Each arm is evaluated against its own promoted version.",
            "target": "One observation per returning visitor; best rank of any distinct item at the earliest view timestamp in the month.",
            "metrics": "Hit counts at ranks 1, 3 and 10. MRR@10 includes all scored visitors, with reciprocal rank zero for a miss. Movement counts compare best hits; both misses are separate.",
            "promoted_candidate_vs_baseline": "Before is promoted popularity; after is promoted co-browse.",
        },
        "months": {"2015-07": replay(JULY, july_study), "2015-08": replay(AUGUST, august_study)},
        "homepage_default": "original browse popularity", "formal_acceptance": "pending independent roster",
        "formal_scored_visitors": 0, "reserved_test": "locked", "reserved_test_ranked_queries": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="rebuild and compare the published report")
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Returning-home promotion results differ from the published report")
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, row in result["months"].items():
        for arm, summary in row["arms"].items():
            print(f"{month} {arm}: {summary['promoted_visitors']:,} promotions; "
                  f"Hit@1 {summary['hits_at_k']['1']['net']:+,}, MRR@10 {summary['mrr_at_10']['delta']:+.5f}")


if __name__ == "__main__":
    main()
