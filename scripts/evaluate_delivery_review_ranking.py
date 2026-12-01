"""Compare approval-time scores and signed delivery days on the same unanswered Olist orders."""
import argparse
import json

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from scripts import audit_delivery_review_roster as delivery
from scripts import freeze_review_dataset as frozen
from scripts import reproduce_review_star_separation as approval


OUTPUT = frozen.ROOT / 'reports/mainline/olist_delivery_review_ranking_20261201.json'
ROSTER_SHA = 'd11f2311c15d1ce8f92673eb7aff5471c6bc1d12509460511dcac46813d44505'
APPROVAL_SHA = 'b9b9cbcfd33468b8f771b5c16628247d868b443f82f551a2f79fcc7d73dad082'
METRICS = ('average_precision', 'roc_auc')
RESAMPLES = 2000


class TiedRanking:
    """Sort once, then measure weighted AP and AUC at distinct score thresholds."""
    def __init__(self, scores, low):
        self.order = np.argsort(-np.asarray(scores, dtype=float), kind='stable')
        sorted_scores = np.asarray(scores, dtype=float)[self.order]
        self.positive = np.asarray(low, dtype=bool)[self.order]
        self.starts = np.r_[0, np.flatnonzero(np.diff(sorted_scores)) + 1]
        if not len(sorted_scores) or not np.isfinite(sorted_scores).all():
            raise ValueError('An order score must be finite at every rank')

    def measure(self, weights):
        weight = np.asarray(weights)[self.order]
        group = np.add.reduceat(weight, self.starts)
        positive = np.add.reduceat(weight * self.positive, self.starts)
        negative = group - positive
        n_pos, n_neg = positive.sum(), negative.sum()
        if n_pos <= 0 or n_neg <= 0:
            raise ValueError('Both classes are required in each customer draw')
        cumulative = np.cumsum(group)
        precisions = np.divide(np.cumsum(positive), cumulative, out=np.zeros(len(group)), where=cumulative > 0)
        ap = np.dot(positive, precisions) / n_pos
        below = n_neg - np.cumsum(negative)
        auc = np.dot(positive, below + 0.5 * negative) / (float(n_pos) * n_neg)
        return np.array([ap, auc])


def paired_measures(low, customer_keys, base, candidate, *, resamples=RESAMPLES):
    if not len(low) or not (len(low) == len(customer_keys) == len(base) == len(candidate)):
        raise ValueError('The two score arrays must use the same nonempty order and customer roster')
    keys, index = np.unique(customer_keys, return_inverse=True)
    rankers = [TiedRanking(s, low) for s in (base, candidate)]
    def measure(weights, explicit_check):
        results = np.array([r.measure(weights) for r in rankers])
        if explicit_check:
            expected = [[average_precision_score(low, s, sample_weight=weights),
                         roc_auc_score(low, s, sample_weight=weights)] for s in (base, candidate)]
            if not np.allclose(results, expected, rtol=0, atol=1e-13):
                raise ValueError('Weighted tie-aware scores differ from the reference metrics')
        return results

    ones = np.ones(len(low), dtype=np.int64)
    absolute = measure(ones, True)
    rng = np.random.default_rng(42)
    deltas = np.empty((resamples, len(METRICS)))
    for position in range(resamples):
        sampled = rng.integers(len(keys), size=len(keys))
        weights = np.bincount(sampled, minlength=len(keys))[index]
        original, later = measure(weights, position < 3)
        deltas[position] = later - original
    lo, hi = np.quantile(deltas, [.025,.975], axis=0, method='linear')
    low_fraction = float(np.mean(low))
    def arm(values):
        result = dict(zip(METRICS, map(float, values), strict=True))
        result['ap_above_constant'] = result['average_precision'] - low_fraction
        return result
    return {'orders': len(low), 'low_orders': int(np.count_nonzero(low)), 'distinct_customers': len(keys),
            'low_fraction': low_fraction, 'approval_carried_forward': arm(absolute[0]), 'signed_delivery_days': arm(absolute[1]),
            'paired_difference': {k: {'estimate': float(absolute[1,i] - absolute[0,i]),
                                       'customer_percentile_95': [float(lo[i]),float(hi[i])]} for i,k in enumerate(METRICS)}}


def study():
    for path, digest in ((delivery.OUTPUT, ROSTER_SHA), (approval.OUTPUT, APPROVAL_SHA)):
        if frozen.descriptor(path, frozen.ROOT)['sha256'] != digest:
            raise ValueError('Frozen delivery cohort rules or the approval reproduction report changed')
    rosters, _ = delivery.load_rosters()
    reference = frozen.read_json(delivery.OUTPUT)['months']
    previous = frozen.read_json(approval.OUTPUT)['months']
    raw, cohort, reviews, context = approval.inputs()
    original = frozen.read_json(frozen.ROOT / delivery.plan.historical.REPORT)['results']['outer_folds']
    months = {}
    for old in original:
        month = old['outer_fold']
        e = rosters[month]
        if delivery.describe(e) != reference[month]:
            raise ValueError('The delivery-time analysis roster differs from the pre-score audit')
        train = approval.outer_role(cohort, reviews, month, 'outer_train_pool')
        query = approval.outer_role(cohort, reviews, month, 'outer_evaluation')
        scores = approval.reproduce_outer_scores(raw, context, train, query, old)
        if list(scores.index) != list(e.index):
            raise ValueError('The original approval queries do not match the complete delivery audit')
        all_strict = e.stars.loc[e.stars.notna() & e.stars.ne(3)]
        if approval.rank_metrics(scores, all_strict) != previous[month]['without_three']:
            raise ValueError('Original strict-target readout differs before looking at delivery eligibility')
        strict = e.loc[e.reason.eq('eligible_at_delivery') & e.stars.isin([1,2,4,5])]
        result = paired_measures(strict.stars.le(2).to_numpy(dtype=bool), strict.customer.to_numpy(dtype=str),
                                 scores.loc[strict.index].to_numpy(), strict.late_days.to_numpy(dtype=int))
        if (result['orders'] != reference[month]['strict_scored_orders'] or result['low_orders'] != reference[month]['eligible_known_low_1_2']
                or result['distinct_customers'] != reference[month]['strict_distinct_customers']):
            raise ValueError('Scored delivery orders, customer clusters or binary labels differ')
        months[month] = result
    return {'scope': 'Three retrospective Olist approval months, scored only for later first reviews after recorded delivery. '
                     'Strict 1-2 versus 4-5 first answer within the original approval-based 60-day window.',
            'roster_protocol_sha256': ROSTER_SHA, 'approval_reproduction_sha256': APPROVAL_SHA,
            'paired_interval': {'unit': 'customer_unique_id within month, replacement, same draws for both rankings',
                                'replicates': RESAMPLES, 'numpy_default_rng_seed_per_month': 42, 'quantile_method': 'linear percentile'},
            'months': months, 'delivery_rule_fits': 0, 'reproduced_approval_outer_fits': len(months), 'holdout_orders_scored': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Published delivery review rank comparison differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    for month, row in result['months'].items():
        print(month, row['orders'], row['paired_difference'])


if __name__ == '__main__':
    main()
