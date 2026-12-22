"""Exact reference distribution for independent draws within each approval day."""

from functools import lru_cache
from fractions import Fraction
from math import ceil, comb, gcd, isqrt, prod


def draw_weights(population, reachable, seats):
    """Integer counts indexed by number of reachable late orders drawn without replacement."""
    if not (0 <= reachable <= population and 0 <= seats <= population):
        raise ValueError("Expected valid within-day counts")
    return [comb(reachable, hits) * comb(population - reachable, seats - hits)
            for hits in range(min(reachable, seats) + 1)]


def combine_weights(days, limit):
    """Keep only sums up to limit. A later draw can never reduce a partial sum."""
    counts = [1]
    for daily in days:
        result = [0] * min(len(counts) + len(daily) - 1, limit + 1)
        for offset, coefficient in enumerate(daily[:limit + 1]):
            if coefficient:
                for hits, value in enumerate(counts[:limit + 1 - offset]):
                    result[offset + hits] += coefficient * value
        counts = result
    return counts


def central_range(days, limit):
    """Require exact coverage of 39/40 of *all* outcomes before reading either cutoff."""
    total = prod(sum(day) for day in days)
    weights = combine_weights(days, limit)
    if sum(weights) * 40 < 39 * total:
        weights = combine_weights(days, sum(len(day) - 1 for day in days))

    def quantile(fortieths):
        cumulative = 0
        for hits, n in enumerate(weights):
            cumulative += n
            if cumulative * 40 >= fortieths * total:
                return hits
        raise ValueError("Empty reference distribution")

    return quantile(1), quantile(39)


@lru_cache(maxsize=512)
def reference_values(batches):
    """Combine independent daily draws. Keep counts integral through both cutoffs."""
    days = []
    expected = Fraction()
    for population, reachable, seats in batches:
        daily = draw_weights(population, reachable, seats)
        if len(daily) > 1:
            # Scale the entire day equally to keep products small.
            divisor = gcd(*daily)
            days.append([weight // divisor for weight in daily])
            expected += Fraction(reachable * seats, population)

    # This estimate only sets the first pass size. Both quantiles use exact counts.
    limit = ceil(expected) + 3 * isqrt(ceil(expected))
    low, high = central_range(days, limit)
    return round(float(expected), 6), low, high


def random_reference(populations, plan, available):
    """Keep assigned seats and clocks fixed. Draw from the whole day, even orders without labels."""
    batches = tuple(sorted((populations[day], len(available.get(day, ())), n)
                           for day, (_, n) in plan.items()))
    expected, low, high = reference_values(batches)
    return {"expected_hits": expected, "p025": low, "p975": high}
