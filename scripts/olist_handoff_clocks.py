"""Diagnose exported carrier timestamps after ranking, without changing labels or filling dates."""

import pandas as pd

from scripts.audit_daily_close_timing import CARRIER, MONTHS, late_clocks


DELIVERY = 'order_delivered_customer_date'
STATES = ('missing', 'unparseable', 'before_purchase', 'before_approval_after_or_at_purchase',
          'after_delivery', 'no_comparable_delivery', 'within_interval')


def audit_handoff_clocks(approvals, outcomes, raw, calendar):
    """Assign one reason per order and reconcile the known-late subset with the decision audit."""
    orders = approvals[['order_id', 'order_purchase_timestamp', 'prediction_time']].merge(
        raw[['order_id', CARRIER, DELIVERY]], on='order_id', how='left', validate='one_to_one', indicator=True)
    if not orders['_merge'].eq('both').all():
        raise ValueError('Missing carrier source row for an approval')
    orders = orders.set_index('order_id')
    labels = outcomes.set_index('order_id')
    if not labels.index.is_unique or not labels.index.isin(orders.index).all():
        raise ValueError('Duplicate outcome or outcome outside approval snapshot')
    purchase = orders['order_purchase_timestamp']
    approval = orders['prediction_time']
    carrier = pd.to_datetime(orders[CARRIER], errors='coerce', format='ISO8601')
    delivery = pd.to_datetime(orders[DELIVERY], errors='coerce', format='ISO8601')
    state = pd.Series('within_interval', index=orders.index, dtype='object')
    state.loc[delivery.isna()] = 'no_comparable_delivery'
    state.loc[carrier > delivery] = 'after_delivery'
    state.loc[carrier < approval] = 'before_approval_after_or_at_purchase'
    state.loc[carrier < purchase] = 'before_purchase'
    state.loc[carrier.isna()] = 'unparseable'
    state.loc[orders[CARRIER].fillna('').eq('')] = 'missing'
    late = late_clocks(labels)
    comparable = carrier.loc[late.index].where(state.loc[late.index].eq('within_interval'))
    if not (comparable.eq(late['carrier']) | (comparable.isna() & late['carrier'].isna())).all():
        raise ValueError('Late handoff clocks differ from the frozen timing audit')

    def counts(mask):
        selected = state[mask]
        totals = selected.value_counts()
        return {
            'orders': len(selected),
            'carrier_before_approval': int(totals.get('before_purchase', 0)
                                           + totals.get('before_approval_after_or_at_purchase', 0)),
            'reasons': {key: int(totals.get(key, 0)) for key in STATES},
        }

    def summarize(mask):
        return {
            'all_approvals': counts(mask),
            'known_late': counts(mask & state.index.isin(late.index)),
            'unknown_outcome': counts(mask & ~state.index.isin(labels.index)),
        }

    days = approval.dt.strftime('%Y-%m-%d')
    gaps = {}
    for item in calendar['first_observation_after_gap_within_month']:
        day = item['approval_day']
        since = pd.Timestamp(day) - pd.Timedelta(days=item['preceding_days_without_rows'])
        from_gap = days.eq(day) & purchase.ge(since) & purchase.lt(pd.Timestamp(day))
        if days.eq(day).sum() != item['eligible'] or from_gap.sum() != item['purchased_on_preceding_days_without_rows']:
            raise ValueError('Carrier and gap summaries disagree')
        gaps[day] = {**summarize(days.eq(day)), 'purchased_during_gap': summarize(from_gap)}
    return {
        'method': 'Post-selection audit only. Before approval includes before purchase. Reasons are '
                  'exclusive, with purchase and approval checked before delivery. Equal endpoints are valid. '
                  'Known late and unknown outcomes are subsets of all approvals.',
        'totals': summarize(days.notna()),
        'months': {month: summarize(days.str.startswith(month)) for month in MONTHS},
        'first_observation_after_gap': gaps,
    }
