"""Exact reference distribution for independent draws within each approval day."""

from functools import lru_cache
from math import comb


def draw_weights(population, reachable, seats):
    """Integer counts indexed by number of reachable late orders drawn without replacement."""
    if not (0 <= reachable <= population and 0 <= seats <= population):
        raise ValueError("Expected valid within-day counts")
    return [comb(reachable, hits) * comb(population - reachable, seats - hits)
            for hits in range(min(reachable, seats) + 1)]


def combine_weights(counts, daily):
    result = [0] * (len(counts) + len(daily) - 1)
    for offset, coefficient in enumerate(daily):
        if coefficient:
            for hits, value in enumerate(counts):
                result[offset + hits] += coefficient * value
    return result


@lru_cache(maxsize=512)
def reference_values(batches):
    """Combine independent daily draws. Keep all counts integral through the quantile cutoffs."""
    weights = [1]
    for population, reachable, seats in batches:
        daily = draw_weights(population, reachable, seats)
        # A day with no possible hit has a constant factor in every count.
        if len(daily) > 1:
            weights = combine_weights(weights, daily)
    total = sum(weights)
    expected = sum(hits * n for hits, n in enumerate(weights)) / total

    def quantile(fortieths):
        cumulative = 0
        for hits, n in enumerate(weights):
            cumulative += n
            if cumulative * 40 >= fortieths * total:
                return hits
        raise ValueError("Empty reference distribution")

    return round(expected, 6), quantile(1), quantile(39)


def random_reference(populations, plan, available):
    """Keep assigned seats and clocks fixed. Draw from the whole day, even orders without labels."""
    batches = tuple(sorted((populations[day], len(available.get(day, ())), n)
                           for day, (_, n) in plan.items()))
    expected, low, high = reference_values(batches)
    return {"expected_hits": expected, "p025": low, "p975": high}
