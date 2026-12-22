"""Audit simulated day-close timing and daily capacity on historical Olist approvals."""

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import timedelta
from functools import lru_cache, partial
import json
from pathlib import Path

import pandas as pd

from scripts.audit_daily_data_contract import EVENT, PINNED_EVENT, ROOT, descriptor, immutable_write, read_json, verify_sources
from scripts.delay_features import CSV_FILES, add_delay_target, build_order_features, load_olist_tables


RAW_DIR = Path('data/raw/olist')
OUTPUT = Path('reports/mainline/olist_daily_close_timing_20261207.json')
BUDGET_OUTPUT = Path('reports/mainline/olist_daily_budget_capacity_20261207.json')
HANDOFF_OUTPUT = Path('reports/mainline/olist_daily_budget_before_handoff_20261208.json')
MONTHS = ('2017-12', '2018-02', '2018-04')
HOURS = (0, 12, 24, 48)
CARRIER = 'order_delivered_carrier_date'
PROMISE = 'order_estimated_delivery_date'


def late_clocks(outcomes):
    late = outcomes.loc[outcomes['delayed'].eq(1)]
    delivery = late['label_available_time']
    # An ISO date in the first row must not discard later timestamps containing a time.
    carrier = pd.to_datetime(late[CARRIER], errors='coerce', format='ISO8601')
    consistent_carrier = carrier.ge(late['prediction_time']) & carrier.le(delivery)
    return pd.DataFrame({
        'approval_day': late['prediction_time'].dt.normalize(),
        'promise_deadline': pd.to_datetime(late[PROMISE], format='ISO8601').dt.normalize() + pd.Timedelta(days=1),
        'delivery': delivery, 'carrier': carrier.where(consistent_carrier),
    })


def summarize(approvals, outcomes):
    late = late_clocks(outcomes)
    midnight = late['approval_day'] + pd.Timedelta(days=1)
    cutoffs = []
    for hour in HOURS:
        cutoff = midnight + pd.Timedelta(hours=hour)
        still_open = late['delivery'].gt(cutoff)
        cutoffs.append({
            'hours_after_approval_day_end': hour,
            'late_orders_still_undelivered': int(still_open.sum()),
            'late_orders_before_promise_deadline': int((still_open & late['promise_deadline'].gt(cutoff)).sum()),
            'late_orders_before_observed_carrier_handoff': int(late['carrier'].gt(cutoff).sum()),
        })
    return {
        'snapshot_approvals': len(approvals), 'labelled_deliveries': len(outcomes),
        'late_orders': len(late), 'late_orders_with_consistent_carrier_clock': int(late['carrier'].notna().sum()),
        'cutoffs': cutoffs,
    }


def summarize_budgets(approvals, outcomes):
    all_orders = approvals['prediction_time'].dt.normalize().value_counts()
    labelled = outcomes['prediction_time'].dt.normalize().value_counts()
    dates = {month: pd.date_range(f'{month}-01', periods=pd.Period(month, freq='M').days_in_month)
             for month in MONTHS}

    def summarize_days(days):
        counts = all_orders.reindex(days, fill_value=0)
        labelled_counts = labelled.reindex(days, fill_value=0)
        orders = int(counts.sum())
        return {
            'calendar_days': len(days), 'days_below_ten_approvals': int(counts.lt(10).sum()),
            'minimum_daily_approvals': int(counts.min()), 'maximum_daily_approvals': int(counts.max()),
            'snapshot_approvals': orders, 'labelled_deliveries': int(labelled_counts.sum()),
            'slots_summed_by_day': int((counts // 10).sum()), 'slots_if_period_pooled': orders // 10,
            'daily_slots_using_only_labelled_deliveries': int((labelled_counts // 10).sum()),
        }

    by_month = {month: summarize_days(days) for month, days in dates.items()}
    all_days = pd.DatetimeIndex(day for days in dates.values() for day in days)
    return by_month, summarize_days(all_days)


def capped_expiries(days, handoff_after_close, capacity, *, earliest=False):
    # Filter first: handoffs at or before midnight cannot occupy any of a day's K slots.
    available = handoff_after_close.where(handoff_after_close.gt(pd.Timedelta(0)))
    rank = available.groupby(days).rank(method='first', ascending=earliest)
    return available[rank.le(days.map(capacity))].sort_values()


def first_below(expiries, required):
    """At equality the target is still met. The next expiry crosses it, including ties."""
    start = len(expiries)
    t = expiries.iloc[start - required]
    return {
        'first_below_after_seconds': t.total_seconds(),
        'immediately_before': int(start - expiries.searchsorted(t, side='left')),
        'at_handoff': int(start - expiries.searchsorted(t, side='right')),
    }


def ceiling_loss_times(expiries):
    """Find when the daily capped total falls below each share of its midnight value."""
    start = len(expiries)
    thresholds = []
    if start:
        for percent in (100, 99, 95, 90, 75, 50):
            thresholds.append({
                'percent_of_midnight_ceiling': percent,
                **first_below(expiries, (start * percent + 99) // 100),
            })
    return {'midnight_ceiling': start, 'thresholds': thresholds}


def recall_target_window(expiries, required):
    start = len(expiries)
    if not required:
        return {'status': 'no_late_orders', 'midnight_ceiling': start}
    if start < required:
        return {'status': 'below_at_midnight', 'midnight_ceiling': start, 'shortfall': required - start}
    return {'status': 'possible_at_midnight', 'midnight_ceiling': start, **first_below(expiries, required)}


def fixed_midnight_selection(initial, selected, reachable):
    """Bound retention across all daily selections attaining the confirmed midnight ceiling."""
    # First spend the original slots on the earliest or latest handoffs, independently for each day.
    earliest = (selected - (initial - reachable)).clip(lower=0)
    latest = reachable.clip(upper=selected)
    return {
        'selected_at_midnight': int(selected.sum()),
        'minimum_still_before_handoff': int(earliest.sum()),
        'maximum_still_before_handoff': int(latest.sum()),
        'minimum_lost': int((selected - latest).sum()),
        'maximum_lost': int((selected - earliest).sum()),
        'days_where_selection_matters': int(earliest.ne(latest).sum()),
    }


def review_counts(counts, review_dates):
    """Combine counts by scheduled date only after enforcing each approval day's budget."""
    slots = Counter()
    for day, count in counts.items():
        if count:
            slots[review_dates[day]] += int(count)
    return slots


def minimum_review_limit(opportunities, required):
    """Smallest common per-review-date cap that can still cover the target with perfect selection."""
    def ceiling(limit):
        return sum(min(count, limit) for count in opportunities.values())

    return first_reaching_limit(ceiling, max(opportunities.values(), default=0), required)


def first_reaching_limit(ceiling, maximum, required):
    """Find the first adequate prefix of a fixed queue. Extending a prefix cannot remove hits."""
    if not required:
        return {'status': 'no_known_late'}
    if ceiling(maximum) < required:
        return {'status': 'insufficient_even_without_limit'}
    low, high = 0, maximum
    while high - low > 1:
        middle = (low + high) // 2
        if ceiling(middle) >= required:
            high = middle
        else:
            low = middle
    return {'status': 'reachable', 'minimum_slots_per_review_date': high,
            'ceiling_at_minimum': ceiling(high), 'ceiling_with_one_fewer': ceiling(low)}


def weekday_review_load(capacity, review_dates, slots):
    sources = Counter(review_dates[day] for day, count in capacity.items() if count)
    rollover = sum(int(capacity.at[day]) for day, review in review_dates.items()
                   if (review.year, review.month) != (day.year, day.month))
    peak = max(slots.values(), default=0)
    return {
        'review_dates_with_slots': len(slots),
        'dates_combining_approval_days': sum(n > 1 for n in sources.values()),
        'daily_slots_before_deferral_peak': int(capacity.max()) if len(capacity) else 0,
        'daily_slots_after_deferral_peak': peak,
        'peak_review_dates': [day.isoformat() for day in sorted(slots) if slots[day] == peak],
        'slots_reviewed_after_approval_month': rollover,
    }


def capped_review(limits, slots, confirmed, optimistic, required):
    """Do not move unused review capacity or unhandled work to another date."""
    def covered(counts):
        return sum(min(n, limits[day]) for day, n in counts.items())

    processed = covered(slots)
    ceiling = covered(confirmed)
    possible = covered(optimistic)
    return {
        'review_dates_over_limit': sum(n > limits[day] for day, n in slots.items()),
        'slots_processed': processed,
        'slots_over_limit': sum(slots.values()) - processed,
        'maximum_late_orders': ceiling,
        'maximum_if_missing_handoffs_were_later': possible,
        'ceiling_loss_vs_unlimited_review': sum(confirmed.values()) - ceiling,
        'shortfall_on_consistent_clocks': max(0, required - ceiling) if required else None,
        'optimistic_shortfall': max(0, required - possible) if required else None,
    }


def review_limit_scenarios(limits, slots, confirmed, optimistic, required):
    return [
        {'slots_per_review_date': limit,
         **capped_review(dict.fromkeys(slots, limit), slots, confirmed, optimistic, required)}
        for limit in sorted(set(limits))
    ]


def review_allocations(slots, limit, *, rotate):
    """Allocate seats without outcomes. Skip whole rounds, resolving any remainder in input order."""
    assigned = [0] * len(slots)
    active = [i for i, n in enumerate(slots) if n]
    while active and limit:
        chunk = max(1, limit // len(active)) if rotate else limit
        for i in active:
            used = min(slots[i] - assigned[i], chunk, limit)
            assigned[i] += used
            limit -= used
        active = [i for i in active if assigned[i] < slots[i]]
    return assigned


def ordered_review(limits, batches, required, *, rotate=False):
    """Allocate the shared review capacity before counting late orders inside each batch."""
    by_date = {}
    for review, slots, known, optimistic in batches:
        by_date.setdefault(review, []).append((slots, known, optimistic))
    processed = confirmed = possible = skipped = partial_days = 0
    for review, rows in by_date.items():
        assigned = review_allocations([row[0] for row in rows], limits[review], rotate=rotate)
        for used, (slots, known, optimistic) in zip(assigned, rows, strict=True):
            processed += used
            skipped += used == 0
            partial_days += 0 < used < slots
            # Even within the admitted part of one batch this remains a hindsight ceiling.
            confirmed += min(used, known)
            possible += min(used, optimistic)
    return {
        'slots_processed': processed,
        'approval_days_skipped': skipped,
        'approval_days_partially_reviewed': partial_days,
        'maximum_late_orders': confirmed,
        'maximum_if_missing_handoffs_were_later': possible,
        'shortfall_on_consistent_clocks': max(0, required - confirmed) if required else None,
        'optimistic_shortfall': max(0, required - possible) if required else None,
    }


def ordered_targets(slots, batches, required, *, rotate=False):
    """Find separate thresholds with confirmed clocks and under favorable missing clocks."""
    maximum = max(slots.values(), default=0)

    @lru_cache(maxsize=None)
    def counts(limit):
        return ordered_review(dict.fromkeys(slots, limit), batches, required, rotate=rotate)

    def threshold(key):
        return first_reaching_limit(lambda limit: counts(limit)[key], maximum, required)

    return {
        'consistent_clocks': threshold('maximum_late_orders'),
        'missing_clocks_at_delivery': threshold('maximum_if_missing_handoffs_were_later'),
    }


def weekday_scenario(schedule, slots, confirmed, optimistic, required, batches):
    """Use the actual review weekday, including reviews after the approval month."""
    limits = {day: schedule[day.weekday()] for day in slots}
    details = {}
    for index, name in enumerate(('mon', 'tue', 'wed', 'thu', 'fri')):
        dates = [day for day in slots if day.weekday() == index]
        details[name] = {
            'limit': schedule[index],
            'review_dates_with_slots': len(dates),
            'slots_due': sum(slots[d] for d in dates),
            'slots_over_limit': sum(max(0, slots[d] - limits[d]) for d in dates),
            'ceiling_loss_vs_unlimited_review': sum(max(0, confirmed[d] - limits[d]) for d in dates),
        }
    return {
        'slots_monday_to_friday': list(schedule),
        'capacity_per_full_week': sum(schedule),
        'capacity_on_review_dates_with_slots': sum(limits.values()),
        'by_weekday': details,
        'approval_day_order': {
            'oldest_first': ordered_review(limits, batches, required),
            'newest_first': ordered_review(limits, reversed(batches), required),
            'round_robin_oldest_first': ordered_review(limits, batches, required, rotate=True),
            'round_robin_newest_first': ordered_review(limits, reversed(batches), required, rotate=True),
        },
        **capped_review(limits, slots, confirmed, optimistic, required),
    }


def weekday_deferral(late, midnight, capacity, offset, reachable, best, review_limits, weekday_slots):
    """Move Saturday/Sunday reviews to Monday without pooling approval-day slots."""
    # Use the review weekday, not the approval weekday. Subtract the deferral
    # from observed intervals so even the largest supported offset stays valid.
    weekday = (capacity.index.dayofweek + 1 + offset // 1440) % 7
    days = pd.Series(weekday, index=capacity.index).map({5: 2, 6: 1}).fillna(0).astype(int)
    extra = pd.to_timedelta(late['approval_day'].map(days), unit='D')
    wait = pd.Timedelta(minutes=offset)

    def by_day(mask):
        return late.loc[mask, 'approval_day'].value_counts().reindex(capacity.index, fill_value=0)

    remaining = by_day((late['carrier'] - midnight - extra).gt(wait))
    missing = by_day(late['carrier'].isna() & (late['delivery'] - midnight - extra).gt(wait))
    capped = remaining.clip(upper=capacity)
    optimistic = (remaining + missing).clip(upper=capacity)
    reviews = {day: day.date() + timedelta(days=1 + offset // 1440 + int(shift)) for day, shift in days.items()}
    slots = review_counts(capacity, reviews)
    confirmed = review_counts(capped, reviews)
    possible = review_counts(optimistic, reviews)
    required = (3 * len(late) + 9) // 10
    result = {
        'approval_days_deferred': int(days.gt(0).sum()),
        'daily_slots_deferred': int(capacity.loc[days.gt(0)].sum()),
        'review_load': weekday_review_load(capacity, reviews, slots),
        'target_review_limit': {
            'required_hits': required,
            'consistent_clocks': minimum_review_limit(confirmed, required),
            'missing_clocks_at_delivery': minimum_review_limit(possible, required),
        },
        'late_handoffs_during_deferral': int((reachable - remaining).sum()),
        'maximum_late_orders_with_daily_slots': int(capped.sum()),
        'ceiling_loss_vs_every_day': int((best - capped).sum()),
        'days_with_lower_ceiling': int(capped.lt(best).sum()),
        'maximum_if_missing_handoffs_were_later': int(optimistic.sum()),
    }
    if review_limits or weekday_slots:
        batches = [
            (reviews[day], int(capacity.at[day]), int(capped.at[day]), int(optimistic.at[day]))
            for day in sorted(capacity.index) if capacity.at[day]
        ]
    if review_limits:
        result['review_limit_scenarios'] = review_limit_scenarios(review_limits, slots, confirmed, possible, required)
        result['target_review_limit']['approval_day_order'] = {
            'oldest_first': ordered_targets(slots, batches, required),
            'newest_first': ordered_targets(slots, batches[::-1], required),
            'round_robin_oldest_first': ordered_targets(slots, batches, required, rotate=True),
            'round_robin_newest_first': ordered_targets(slots, batches[::-1], required, rotate=True),
        }
    if weekday_slots:
        result['weekday_scenarios'] = [
            weekday_scenario(schedule, slots, confirmed, possible, required, batches) for schedule in weekday_slots
        ]
    return result


def summarize_handoff_budget(approvals, outcomes, *, minutes=None, review_limits=(), weekday_slots=()):
    if review_limits and (minutes is None or any(type(n) is not int or n < 0 for n in review_limits)):
        raise ValueError('Review limits require minute offsets and nonnegative integer slots')
    if weekday_slots:
        if minutes is None or any(
            not isinstance(row, (list, tuple)) or len(row) != 5 or any(type(n) is not int or n < 0 for n in row)
            for row in weekday_slots
        ):
            raise ValueError('Weekday schedules require minute offsets and five nonnegative integer slots')
        weekday_slots = tuple(dict.fromkeys(map(tuple, weekday_slots)))
    capacity = approvals['prediction_time'].dt.normalize().value_counts() // 10
    late = late_clocks(outcomes)
    midnight = late['approval_day'] + pd.Timedelta(days=1)
    handoff_after_close = late['carrier'] - midnight
    offsets, unit = (HOURS, 'hours') if minutes is None else (minutes, 'minutes')
    if minutes is not None:
        open_at_midnight = handoff_after_close.gt(pd.Timedelta(0))
        initial = late.loc[open_at_midnight, 'approval_day'].value_counts().reindex(capacity.index, fill_value=0)
        selected = initial.clip(upper=capacity)
    cutoffs = []
    for offset in offsets:
        before_handoff = handoff_after_close.gt(pd.Timedelta(**{unit: offset}))
        reachable = late.loc[before_handoff, 'approval_day'].value_counts().reindex(capacity.index, fill_value=0)
        best = reachable.clip(upper=capacity)
        point = {
            f'{unit}_after_approval_day_end': offset,
            'late_orders_before_observed_carrier_handoff': int(reachable.sum()),
            'maximum_late_orders_with_daily_slots': int(best.sum()),
            'days_with_more_reachable_late_orders_than_slots': int(reachable.gt(capacity).sum()),
        }
        if minutes is not None:
            point['fixed_midnight_selection'] = fixed_midnight_selection(initial, selected, reachable)
            point['weekday_deferral'] = weekday_deferral(
                late, midnight, capacity, offset, reachable, best, review_limits, weekday_slots,
            )
            # Even an unrecorded handoff cannot be later than a completed delivery.
            still_open = (late['delivery'] - midnight).gt(pd.Timedelta(minutes=offset))
            unknown = late.loc[late['carrier'].isna() & still_open, 'approval_day'].value_counts()
            unknown = unknown.reindex(capacity.index, fill_value=0)
            possible = (reachable + unknown).clip(upper=capacity)
            point['carrier_clock_sensitivity'] = {
                'undelivered_late_orders_without_consistent_clock': int(unknown.sum()),
                'maximum_if_missing_handoffs_were_later': int(possible.sum()),
                'additional_slots_with_missing_clocks': int((possible - best).sum()),
                'days_with_higher_ceiling': int(possible.gt(best).sum()),
            }
        cutoffs.append(point)
    result = {'snapshot_approvals': len(approvals), 'daily_slots': int(capacity.sum()), 'late_orders': len(late),
              'late_orders_with_consistent_carrier_clock': int(late['carrier'].notna().sum()), 'cutoffs': cutoffs}
    if minutes is not None:
        confirmed = capped_expiries(late['approval_day'], handoff_after_close, capacity)
        earliest = capped_expiries(late['approval_day'], handoff_after_close, capacity, earliest=True)
        latest = handoff_after_close.fillna(late['delivery'] - midnight)
        optimistic = capped_expiries(late['approval_day'], latest, capacity)
        result['ceiling_loss_times'] = ceiling_loss_times(confirmed)
        required = (3 * len(late) + 9) // 10
        result['target_30_percent_window'] = {
            'required_hits': required,
            'consistent_clocks': recall_target_window(confirmed, required),
            'earliest_fixed_selection': recall_target_window(earliest, required),
            'missing_clocks_at_delivery': recall_target_window(optimistic, required),
        }
    return result


def summarize_months(approvals, outcomes, summarize_scope):
    by_month = {
        month: summarize_scope(approvals.loc[approvals['prediction_time'].dt.strftime('%Y-%m').eq(month)],
                               outcomes.loc[outcomes['prediction_time'].dt.strftime('%Y-%m').eq(month)])
        for month in MONTHS
    }
    return by_month, summarize_scope(approvals, outcomes)


def snapshot_sources(root):
    """Resolve the six required inputs from the pinned event-source receipt."""
    receipt = descriptor(root / EVENT, root)
    if receipt['sha256'] != PINNED_EVENT:
        raise ValueError('Expected the published Olist event source audit')
    files = {(RAW_DIR / name).as_posix() for name in CSV_FILES.values()}
    sources = [record for record in read_json(root / EVENT)['raw_sources'] if record['path'] in files]
    if len(sources) != len(files) or {row['path'] for row in sources} != files:
        raise ValueError('Missing the six source table receipts')
    return receipt, sources


@contextmanager
def verified_snapshot(root):
    receipt, sources = snapshot_sources(root)
    verify_sources([receipt, *sources], root)

    tables = load_olist_tables(root / RAW_DIR)
    orders = tables['orders']
    scoped = pd.to_datetime(orders['order_approved_at'], errors='coerce').dt.strftime('%Y-%m').isin(MONTHS)
    tables['orders'] = orders.loc[scoped]
    approvals = build_order_features(tables)
    approvals = approvals.loc[approvals['prediction_time'].ge(approvals['order_purchase_timestamp'])]
    outcomes = add_delay_target(approvals, tables['orders']).merge(
        tables['orders'][['order_id', CARRIER, PROMISE]], on='order_id', validate='one_to_one')
    yield receipt, sources, approvals, outcomes
    verify_sources([receipt, *sources], root)


def summarize_audit(receipt, sources, approvals, outcomes, *, budget=False, handoff_budget=False, minutes=None,
                    review_limits=(), weekday_slots=()):
    if handoff_budget:
        scope = partial(summarize_handoff_budget, minutes=minutes, review_limits=review_limits,
                        weekday_slots=weekday_slots)
        by_month, totals = summarize_months(approvals, outcomes, scope)
        analysis = 'olist_development_daily_budget_before_observed_carrier_handoff'
        unit = 'hours' if minutes is None else 'minutes'
        method = {
            'approval_clock': 'Original naive Olist timestamp',
            'daily_slots': 'Floor the valid snapshot approval count divided by 10 per approval date',
            'carrier_clock': 'Approval <= observed carrier handoff <= observed delivery',
            'review_time': f'Midnight after the original approval date plus the tested {unit}; carrier clock must be strictly later',
            'maximum': 'For each day take the lesser of slots and eventual late deliveries still before carrier handoff',
            'scope': 'Retrospective upper bound using known outcomes. Operational eligibility and data availability remain unknown.',
        }
        if minutes is not None:
            if weekday_slots or review_limits:
                method['approval_day_order'] = (
                    'Spend review capacity in approval-date order, even if a batch contains no reachable late orders. '
                    'Only positive-slot approval dates count as skipped or partially reviewed. '
                    'Round robin assigns one slot per unfinished batch on each pass in the indicated order. '
                    'The within-batch selection assumes perfect hindsight.'
                )
            if weekday_slots:
                method['weekday_scenarios'] = (
                    'Apply Monday to Friday limits after weekend deferral. No work carries over. '
                    'Only dates with at least one approval-day slot count toward active capacity.'
                )
            method['weekday_deferral'] = (
                'If the simulated review falls on a Saturday or Sunday, move it to Monday at the same '
                'local clock time. Ignore holidays. Each original approval date retains its own daily slots, '
                'including when several dates are reviewed together. An exact handoff tie is too late. '
                'Review load counts only slots from the supplied approval months, even for later review dates.'
            )
            method['target_review_limit'] = (
                'After capping each approval date and deferring weekend reviews, apply a common limit to the '
                'combined workload on each review date. Find the smallest limit still permitting 30% coverage '
                'with perfect hindsight. Excess slots are not carried forward. This is a lower bound, not a staffing plan.'
            )
            method['fixed_midnight_selection'] = (
                'Assume each approval day selected the maximum possible known late orders with confirmed '
                'handoffs after midnight. Keep those IDs fixed. The earliest handoffs retain the fewest '
                'opportunities, and the latest retain the most. No replacements or transfers across dates.'
            )
            method['ceiling_loss_times'] = (
                'First observed handoff time when the daily capped total is strictly below each share of its '
                'midnight value. Use consistent clocks only. No thresholds when the initial ceiling is zero.'
            )
            method['carrier_clock_sensitivity'] = (
                'Treat late orders without a consistent handoff clock as reachable only while undelivered. '
                'Cap the additional opportunities by the remaining slots on each approval day.'
            )
            method['target_30_percent_window'] = (
                'Require at least 30% of all known late orders, rounded up. The end is exclusive. '
                'Compare the earliest and latest confirmed handoffs selected up to each daily limit at midnight. '
                'For the optimistic bound only, substitute delivery time for missing or inconsistent handoffs. '
                'Aggregate thresholds do not imply that every month meets the target.'
            )
    elif budget:
        by_month, totals = summarize_budgets(approvals, outcomes)
        analysis = 'olist_development_approval_daily_budget_capacity'
        method = {
            'approval_clock': 'Original naive Olist timestamp',
            'snapshot_scope': 'Approvals on or after the purchase clock in the three development months',
            'daily_slots': 'Floor approval count / 10 for each calendar day and then sum the daily counts',
            'pooled_slots': 'Floor approval count / 10 once for the entire selected period',
            'labelled_subset': 'Stage 4 completed-delivery calendar date rule, shown as a comparison',
            'scope': 'Retrospective snapshot counts. Operational eligibility, close and data availability remain unknown.',
        }
    else:
        by_month, totals = summarize_months(approvals, outcomes, summarize)
        analysis = 'olist_development_approval_day_close_timing'
        method = {
            'approval_clock': 'Original naive Olist timestamp',
            'day_end': 'Midnight after the original approval date',
            'delivery_label': 'Stage 4 completed-delivery calendar date rule',
            'carrier_clock': 'Approval <= observed carrier handoff <= observed delivery',
            'open_at_cutoff': 'Observed event time strictly after the simulated review time',
            'scope': 'Retrospective observed event clocks. Operational close and data availability remain unknown.',
        }
    return {
        'analysis': analysis,
        'development_months': list(MONTHS), 'event_source_audit': receipt,
        'source_files': [{k: row[k] for k in ('path', 'bytes', 'sha256')} for row in sources],
        'method': method,
        'months': by_month, 'totals': totals,
    }


def audit(root=ROOT, *, budget=False, handoff_budget=False, minutes=None, review_limits=(), weekday_slots=()):
    with verified_snapshot(root) as snapshot:
        return summarize_audit(*snapshot, budget=budget, handoff_budget=handoff_budget, minutes=minutes,
                               review_limits=review_limits, weekday_slots=weekday_slots)


def check_all(root=ROOT):
    reports = ((OUTPUT, {}), (BUDGET_OUTPUT, {'budget': True}), (HANDOFF_OUTPUT, {'handoff_budget': True}))
    with verified_snapshot(root) as snapshot:
        for path, options in reports:
            if summarize_audit(*snapshot, **options) != read_json(root / path):
                raise ValueError(f'The historical counts differ from {path.name}')
    return {'verified_reports': [path.as_posix() for path, _ in reports], 'development_months': list(MONTHS)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    view = parser.add_mutually_exclusive_group()
    view.add_argument('--budget', action='store_true', help='Audit daily capacity')
    view.add_argument('--handoff-budget', action='store_true', help='Audit the daily capacity upper bound before carrier handoff')
    parser.add_argument('--minutes', nargs='+', type=int, metavar='MIN',
                        help='Use custom minute offsets for the read-only handoff-budget report')
    parser.add_argument('--review-limits', nargs='+', type=int, metavar='SLOTS', default=(),
                        help='With --minutes, cap the combined work on each weekday review date')
    parser.add_argument('--weekday-slots', nargs=5, type=int, action='append',
                        metavar=('MON', 'TUE', 'WED', 'THU', 'FRI'),
                        help='With --minutes, compare repeatable workweek schedules on the deferred review dates')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--write', action='store_true', help='Save the aggregate report')
    action.add_argument('--check', action='store_true', help='Compare against the published report')
    action.add_argument('--check-all', action='store_true', help='Verify all three published reports from one source read')
    args = parser.parse_args()
    if args.weekday_slots and (args.minutes is None or any(min(row) < 0 for row in args.weekday_slots)):
        parser.error('--weekday-slots requires --minutes and five nonnegative integer slots')
    if args.review_limits and (args.minutes is None or min(args.review_limits) < 0):
        parser.error('--review-limits requires --minutes and nonnegative integer slots')
    minutes = None
    if args.minutes is not None:
        if not args.handoff_budget or args.write or args.check or args.check_all:
            parser.error('--minutes requires --handoff-budget without --write, --check or --check-all')
        maximum = pd.Timedelta.max // pd.Timedelta(minutes=1)
        if any(not 0 <= offset <= maximum for offset in args.minutes):
            parser.error(f'--minutes values must be between 0 and {maximum}')
        minutes = sorted(set(args.minutes))
    if args.check_all:
        if args.budget or args.handoff_budget:
            parser.error('--check-all already checks each report')
        print(json.dumps(check_all(), indent=2))
        return
    result = audit(budget=args.budget, handoff_budget=args.handoff_budget, minutes=minutes,
                   review_limits=args.review_limits, weekday_slots=args.weekday_slots or ())
    output = ROOT / (HANDOFF_OUTPUT if args.handoff_budget else BUDGET_OUTPUT if args.budget else OUTPUT)
    if args.write:
        immutable_write(output, result)
    elif args.check and result != read_json(output):
        raise ValueError('The historical counts differ from the published report')
    print(json.dumps(result['totals'] if args.write or args.check else result, indent=2))


if __name__ == '__main__':
    main()
