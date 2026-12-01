"""Measure which known low stars were still ahead at delivery and the time remaining until their first answer."""
import argparse
import json

import pandas as pd

from scripts import audit_delivery_review_roster as roster
from scripts import freeze_review_dataset as frozen


OUTPUT = frozen.ROOT / 'reports/mainline/olist_delivery_review_reach_20261201.json'


def response_window(hours):
    if hours.empty or hours.isna().any() or not hours.gt(0).all():
        raise ValueError('Each eligible low-star answer must occur strictly after delivery')
    bins = {'up_to_1_hour': int(hours.le(1).sum()), 'over_1_to_24_hours': int((hours.gt(1) & hours.le(24)).sum()),
            'over_24_to_72_hours': int((hours.gt(24) & hours.le(72)).sum()), 'over_72_hours': int(hours.gt(72).sum())}
    if sum(bins.values()) != len(hours):
        raise ValueError('Response time bins do not partition eligible low-star answers')
    return {'low_orders': len(hours), 'hours_p25': float(hours.quantile(.25)), 'hours_median': float(hours.median()),
            'hours_p75': float(hours.quantile(.75)), 'answer_time_bands': bins}


def describe(frame):
    qualified = frame.reason.eq('eligible_at_delivery')
    low = frame.stars.isin([1,2])
    known = frame.stars.isin([1,2,4,5])
    future_low = frame.loc[qualified & low]
    low_reasons = {r: int((low & frame.reason.eq(r)).sum()) for r in roster.REASONS}
    if sum(low_reasons.values()) != int(low.sum()):
        raise ValueError('Low-star reason totals must reproduce all known low-star orders')
    hours = (future_low.first_visible_answer_at - future_low.delivered).dt.total_seconds() / 3600
    bands = {}
    late = frame.late_days.gt(0).fillna(False)
    for name, mask in (('early_or_promised_day', ~late), ('after_promised_day', late)):
        eligible = qualified & mask
        binary = int((eligible & known).sum())
        positives = int((eligible & low).sum())
        bands[name] = {'delivery_opportunities': int(eligible.sum()), 'low_and_high_orders': binary, 'low_orders': positives,
                       'low_fraction_among_known_binary': positives / binary if binary else None}
    if (sum(row['delivery_opportunities'] for row in bands.values()) != int(qualified.sum())
            or sum(row['low_and_high_orders'] for row in bands.values()) != int((qualified & known).sum())
            or sum(row['low_orders'] for row in bands.values()) != len(future_low)):
        raise ValueError('Early/on-time and late groups must partition the delivery roster and labels')
    return {'approval_known_low': int(low.sum()), 'low_by_exclusive_delivery_state': low_reasons,
            'known_low_observable_at_delivery': len(future_low), 'observable_fraction_of_original_low': len(future_low) / int(low.sum()),
            'future_low_answer_timing': response_window(hours), 'calendar_promise_bands': bands}


def study():
    frames, _ = roster.load_rosters()
    old = frozen.read_json(roster.OUTPUT)['months']
    months = {}
    for month, frame in frames.items():
        if roster.describe(frame) != old[month]:
            raise ValueError('Starting delivery roster or labels have changed')
        months[month] = describe(frame)
    combined = pd.concat(list(frames.values()))
    if not combined.index.is_unique:
        raise ValueError('Each order can belong to only one approval month')
    return {'role': 'Retrospective reach and elapsed time; three previously inspected Olist approval months. '
                    'Pooled counts are across disjoint orders; monthly rates have their own denominators.',
            'definitions': {'observable': 'Same original known low star and strictly subsequent to eligible delivery.',
                            'timing': 'Recorded first visible answer minus recorded delivery. Fixed bands (0,1], (1,24], '
                                      '(24,72], (72,infinity) hours; order-weighted quartiles and median.',
                            'late': 'Delivery on a calendar date after the promised date. Denominator for group low fractions '
                                    'includes only 1-2 and 4-5, separate from all opportunities.',
                            'limitation': 'No committed promise history, ingestion receipt, customer contact or intervention effect.'},
            'months': months, 'all_three_months': describe(combined), 'fits': 0, 'holdout_orders_scored': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Delivery-time review reach differs')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    print(json.dumps(report['all_three_months']))


if __name__ == '__main__':
    main()
