"""Measure sensitivity to ties while holding daily list sizes and assigned review seats fixed."""

from collections import defaultdict

from scripts.olist_queue_reference import reference_values


def tied_groups(approvals, rank):
    """Index equal scores within the same approval day, including unselected orders."""
    scores = approvals['prediction_time']
    if rank == 'longest_approval_wait':
        scores = scores - approvals['order_purchase_timestamp']
    elif rank not in ('earliest_approval', 'latest_approval'):
        raise ValueError('Unknown approval ranking')
    groups = defaultdict(set)
    for key, day, score in zip(approvals['order_id'], approvals['prediction_time'].dt.date, scores, strict=True):
        groups[day, score].add(key)
    return {key: group for group in groups.values() if len(group) > 1 for key in group}


def prefix_bounds(batches, ties, available, plan=None):
    """Only the score group split by the last occupied seat can change a prefix count."""
    actual = fixed = low = high = seats = replaceable = 0
    draws = []
    for day, selected in batches.items():
        n = len(selected) if plan is None else plan[day][1]
        if not 0 <= n <= len(selected):
            raise ValueError('Review prefix exceeds the daily list')
        if not n:
            continue
        seats += n
        hits = available.get(day, set())
        prefix = selected[:n]
        observed = len(hits.intersection(prefix))
        actual += observed
        tied = ties.get(prefix[-1])
        if not tied:
            fixed += observed
            continue
        inside = tied.intersection(prefix)
        if len(inside) == len(tied):
            fixed += observed
            continue
        fixed += observed - len(inside & hits)
        size, positives, take = len(tied), len(tied & hits), len(inside)
        low += max(0, take - (size - positives))
        high += min(take, positives)
        replaceable += min(take, size - take)
        draws.append((size, positives, take))
    mean, p025, p975 = reference_values(tuple(sorted(draws)))
    return {
        'seats': seats, 'boundary_tied_days': len(draws), 'maximum_replacements': replaceable,
        'actual_hits': actual, 'minimum_hits': fixed + low, 'maximum_hits': fixed + high,
        'random_tie_break': {'expected_hits': round(fixed + mean, 6), 'p025': fixed + p025, 'p975': fixed + p975},
    }


def tie_sensitivity(lists, ties, available, plans):
    return {
        rank: {
            'selected': prefix_bounds(batches, ties[rank], available),
            'reviewed': {order: prefix_bounds(batches, ties[rank], available, plan)
                         for order, plan in plans.items()},
        }
        for rank, batches in lists.items()
    }
