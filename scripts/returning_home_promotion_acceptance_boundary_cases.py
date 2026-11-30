"""Synthetic returning visitors for the four tenth-to-first promotion thresholds."""
from scripts.evaluate_returning_home_promotion_by_recency import DAY_MS
from scripts.score_returning_home_promotion_acceptance import score_promotion


START = 1514764800000  # 2018-01-01 00:00 UTC, generated examples only
POPULAR = [str(i) for i in range(1, 11)]


class SyntheticNeighbors:
    def recommend(self, seed):
        if seed != "81":
            raise KeyError(seed)
        return {"recommendations": [{"item_id": "11", "source": "cooccurrence"}]}


def score_case(near, far, *, seed="80"):
    """Create each cohort from its size and target counts. Remaining visitors miss both lists."""
    visitors, priors = [], {}
    for gap, (size, targets) in ((30 * DAY_MS, near), (30 * DAY_MS + 1, far)):
        misses = size - sum(targets.values())
        if misses < 0:
            raise ValueError("Synthetic targets exceed the cohort size")
        for target, count in [*targets.items(), ("999", misses)]:
            for _ in range(count):
                visitor = f"v{len(visitors):04d}"
                priors[visitor] = seed, START - gap
                visitors.append((visitor, "returning", seed, START, {target}))
    result = score_promotion(visitors, POPULAR, SyntheticNeighbors(),
                             month_start=START, last_view_for=priors.__getitem__)
    return result["promotion_acceptance"]


def one_unit_lower(targets):
    # Two 4→5 displacements cost 2×126 units. Three 6→7, one 7→8 and one
    # 9→10 cost 3×60 + 45 + 28 = 253. Their first-place counts are identical.
    return {**targets, "4": targets["4"] - 2, "6": 3, "7": 1, "9": 1}


def synthetic_cases():
    # Seed 80 gains 0.9 RR, pushing item 1 to second loses 0.5, and pushing
    # item 4 to fifth loses 0.05. Near: 160 net first hits and 140 RR gained.
    # Far: 51 gains minus 11 losses = 40 net, and 45.9 - 5.5 - 0.4 = 40 RR.
    near = {"80": 160, "4": 80}
    far = {"80": 51, "1": 11, "4": 8}
    cases = [
        ("all_four_exact", (1000, near), (1000, far), "80"),
        ("overall_hit_just_below", (1001, {**near, "4": 78}), (1000, far), "80"),
        ("overall_mrr_one_unit_below", (1000, one_unit_lower(near)), (1000, far), "80"),
        ("over_30_hit_just_below", (1000, {**near, "80": 161}), (1001, {**far, "4": 7}), "80"),
        ("over_30_mrr_one_unit_below", (1000, {**near, "4": 79}), (1000, one_unit_lower(far)), "80"),
        ("empty_over_30_days", (10, {"80": 1}), (0, {}), "80"),
        ("empty_roster", (0, {}), (0, {}), "80"),
        # For seed 81, item 11 is first only in co-browse. It moves down one seat.
        ("independent_arm_decisions", (0, {}), (100, {"81": 10, "11": 1}), "81"),
    ]
    results = {}
    for name, near_group, far_group, seed in cases:
        arms = score_case(near_group, far_group, seed=seed)
        compact = {}
        for arm, outcome in arms.items():
            record = {"gates": outcome["gates"], "decision": outcome["decision"]}
            for scope in ("overall", "over_30_days"):
                row = outcome[scope]
                units = row["reciprocal_rank_units"]
                record[scope] = {
                    "visitors": row["scored_visitors"], "net_first_hits": row["hits_at_1"]["net"],
                    "mrr_delta_units": units["after"] - units["before"], "mrr_delta": row["mrr_at_10"]["delta"],
                }
            compact[arm] = record
        results[name] = compact
    return results
