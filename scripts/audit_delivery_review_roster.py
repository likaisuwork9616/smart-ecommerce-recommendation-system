"""Account for all original outer approval orders before scoring low reviews at recorded delivery."""
import argparse
import json

import pandas as pd

from scripts import freeze_review_dataset as frozen
from scripts import review_star_separation_protocol as plan
from scripts.audit_review_three_star_denominators import known_first_stars


OUTPUT = frozen.ROOT / 'reports/mainline/olist_delivery_review_roster_20261201.json'
DELIVERED = 'order_delivered_customer_date'
PROMISED = 'order_estimated_delivery_date'
REASONS = ('no_delivery_timestamp', 'delivery_before_approval', 'delivery_at_or_after_h60',
           'no_promised_date', 'unpositionable_answer_clock', 'answer_at_or_before_delivery', 'eligible_at_delivery')


def assign_eligibility(events):
    """Use delivery and promise clocks and only whether an answer already existed at delivery."""
    flags = (events.delivered.isna(), events.delivered.lt(events.prediction_time),
             events.delivered.ge(events.window_deadline), events.promised.isna(), events.unpositionable,
             events.first_recorded_answer.le(events.delivered))
    reason = pd.Series(REASONS[-1], index=events.index, dtype='string')
    for name, flag in zip(REASONS[:-1], flags, strict=True):
        reason.loc[reason.eq(REASONS[-1]) & flag] = name
    return reason


def load_rosters(root=frozen.ROOT):
    dataset = frozen.read_json(root / frozen.SPEC)
    denominator_path = root / plan.DENOMINATORS.relative_to(frozen.ROOT)
    if (frozen.descriptor(root / frozen.SPEC, root)['sha256'] != plan.baseline.OLD_SPEC_SHA
            or frozen.descriptor(denominator_path, root)['sha256'] != plan.DENOMINATORS_SHA):
        raise ValueError('Original H60 cohort contract or published star denominators differ')
    paths = {frozen.ORDERS, frozen.REVIEWS, frozen.CUSTOMERS}
    sources = [s for s in dataset['sources'] if s['path'] in paths]
    if {s['path'] for s in sources} != paths:
        raise ValueError('Orders, reviews and customer lookup all require original source receipts')
    frozen.verify_sources(sources, root)
    orders = pd.read_csv(root / frozen.ORDERS, usecols=[*frozen.ORDER_COLUMNS, DELIVERED, PROMISED], dtype='string')
    orders = orders.loc[orders.order_approved_at.str.slice(0,7).isin(frozen.OUTER_MONTHS)].copy()
    cohort, _ = frozen.approval_cohort(orders)
    orders = orders.set_index('order_id')
    customers = pd.read_csv(root / frozen.CUSTOMERS, usecols=['customer_id','customer_unique_id'], dtype='string')
    if customers.customer_id.isna().any() or customers.customer_id.duplicated().any():
        raise ValueError('Customer lookup must have a unique order-side key')
    customers = customers.set_index('customer_id').customer_unique_id
    review_rows = pd.read_csv(root / frozen.REVIEWS, usecols=frozen.REVIEW_COLUMNS, dtype='string')
    reviews, _ = frozen.prepare_reviews(review_rows.loc[review_rows.order_id.isin(cohort.order_id)])
    first = reviews.groupby('order_id').answer_at.min()
    unpositionable = set(reviews.loc[reviews.answer_at.isna(),'order_id'])
    expected = frozen.read_json(denominator_path)['months']
    by_month = {}
    for month in frozen.OUTER_MONTHS:
        subset = cohort.loc[cohort.prediction_time.dt.to_period('M') == pd.Period(month, freq='M')]
        truth, _ = frozen.label_asof(subset, reviews, frozen.OBSERVATION_CUTOFF)
        stars, support = known_first_stars(truth, reviews)
        e = truth.set_index('order_id')[['prediction_time','window_deadline','first_visible_answer_at']].copy()
        e['delivered'] = frozen.parse_clock(orders.loc[e.index, DELIVERED])
        e['promised'] = frozen.parse_clock(orders.loc[e.index, PROMISED])
        e['first_recorded_answer'] = first.reindex(e.index)
        e['unpositionable'] = e.index.isin(unpositionable)
        e['customer'] = orders.loc[e.index, 'customer_id'].map(customers)
        e['reason'] = assign_eligibility(e)
        e['stars'] = stars.reindex(e.index)
        e['late_days'] = (e.delivered.dt.normalize() - e.promised.dt.normalize()).dt.days.astype('Int64')
        prior = expected[month]
        if (support['full_orders'] != prior['full_orders'] or stars.eq(3).sum() != prior['neutral_3']
                or stars.le(2).sum() != prior['low_1_2'] or stars.ge(4).sum() != prior['high_4_5']
                or support['unknown_or_ineligible_labels'] != prior['original_unknown_or_ineligible']):
            raise ValueError('Delivery analysis does not start from the original approval-month orders and stars')
        by_month[month] = e
    frozen.verify_sources(sources, root)
    return by_month, sources


def describe(frame):
    reasons = {name: int(frame.reason.eq(name).sum()) for name in REASONS}
    at_delivery = frame.loc[frame.reason.eq('eligible_at_delivery')]
    known = at_delivery.loc[at_delivery.stars.notna()]
    strict = known.loc[known.stars.ne(3)]
    if (sum(reasons.values()) != len(frame) or at_delivery.customer.isna().any() or at_delivery.late_days.isna().any()
            or not known.first_visible_answer_at.gt(known.delivered).all()
            or not known.first_visible_answer_at.le(known.window_deadline).all()):
        raise ValueError('Delivery eligibility, chronology, signed days or customer identity is incomplete')
    return {'original_approval_orders': len(frame), 'exclusive_order_states': reasons,
            'eligible_known_low_1_2': int(known.stars.le(2).sum()), 'eligible_known_neutral_3': int(known.stars.eq(3).sum()),
            'eligible_known_high_4_5': int(known.stars.ge(4).sum()), 'eligible_unknown': len(at_delivery)-len(known),
            'strict_scored_orders': len(strict), 'strict_distinct_customers': int(strict.customer.nunique())}


def study():
    by_month, sources = load_rosters()
    return {'role': 'Already-inspected Olist approval months; roster audit only, no ranking metric or model fit.',
            'verified_sources': sources, 'months': {m: describe(f) for m,f in by_month.items()},
            'rules_for_following_score': {
                'time': 'At recorded customer delivery, before approval + 60 elapsed days, before any recorded answer. '
                        'Orders with unpositionable answer timestamps are counted separately. Retain unknowns in the opportunity roster.',
                'target': 'Original first usable answer up to approval + 60 days, strictly after delivery. '
                          'Low (1-2) versus high (4-5); neutral and unknown excluded only from rank metrics.',
                'arms': 'Frozen four-feature approval score carried to delivery versus signed calendar days: '
                        'delivery date minus promised date. Larger scores rank earlier in both arms. No fitting of the delivery rule.',
                'metrics': 'For identical orders per approval month report AP, ROC-AUC, prevalence and paired deltas. '
                           'Keep ties; use 2000 paired percentile resamples of customer_unique_id within each month, '
                           'drawing clusters with replacement using NumPy default_rng(42), sorted customer keys. '
                           'Report each month separately. Retain both negative and positive signed day values.',
                'scope': 'Estimate versions and first ingestion times are absent. The recorded delivery analysis describes '
                         'a later decision point on a selected population. It cannot score undelivered orders or measure service intervention effects.'},
            'ranking_metrics_computed': 0, 'new_fits': 0, 'holdout_orders_scored': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Delivery-time review eligibility has changed')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8', newline='\n')
    for month, section in result['months'].items():
        print(month, section['original_approval_orders'], section['exclusive_order_states'], section['strict_scored_orders'])


if __name__ == '__main__':
    main()
