"""Conditional bounds for opportunities when Olist outcomes or handoff clocks are missing."""


def opportunity_bounds(known_late, unknown, confirmed, possible, candidates, fitting):
    """Stress both numerator and denominator without promoting an unknown to a confirmed hit."""
    # The lower endpoint lets every unknown order be late and missed. For the upper
    # endpoint, add only reachable unknowns and give the missing handoff clocks their best case.
    worst_total = known_late + unknown
    best_hits = possible + fitting
    best_total = known_late + fitting
    # If no late order is known and no unknown can be reached, any nonempty
    # late population has zero recall. Use one missed order to witness that case.
    if worst_total and not best_total:
        best_total = 1
    required = (3 * best_total + 9) // 10 if best_total else None
    return {
        'confirmed_hits': confirmed, 'possible_known_hits': possible,
        'unknown_candidates': candidates, 'unknown_fitting': fitting,
        'adverse_late': worst_total, 'adverse_recall': confirmed / worst_total if worst_total else None,
        'favorable_late': best_total, 'favorable_hits': best_hits,
        'favorable_recall': best_hits / best_total if best_total else None,
        'favorable_required_for_30_percent': required,
        'favorable_shortfall': max(0, required - best_hits) if required is not None else None,
    }


def compare_unknowns(lists, plans, confirmed, possible, unknown, known_late):
    """Keep reviewed prefixes fixed. Separately bound a hindsight choice within their full union."""
    result = {name: {} for name in lists}
    pooled = {day: set().union(*(batches[day] for batches in lists.values()))
              for day in next(iter(lists.values()))}
    result['pooled_hindsight'] = {}
    for order, plan in plans.items():
        for name, batches in lists.items():
            certain = favorable = missing = 0
            for day, (_, seats) in plan.items():
                reviewed = set(batches[day][:seats])
                certain += len(reviewed.intersection(confirmed.get(day, ())))
                favorable += len(reviewed.intersection(possible.get(day, ())))
                missing += len(reviewed & unknown)
            result[name][order] = opportunity_bounds(
                known_late, len(unknown), certain, favorable, missing, missing,
            )

        certain = favorable = missing = fitting = 0
        for day, (_, seats) in plan.items():
            members = pooled[day]
            certain += min(seats, len(members.intersection(confirmed.get(day, ()))))
            # For a tied number of hits, known late orders give a smaller denominator.
            reachable = min(seats, len(members.intersection(possible.get(day, ()))))
            available = len(members & unknown)
            favorable += reachable
            missing += available
            fitting += min(seats - reachable, available)
        result['pooled_hindsight'][order] = opportunity_bounds(
            known_late, len(unknown), certain, favorable, missing, fitting,
        )
    return result
