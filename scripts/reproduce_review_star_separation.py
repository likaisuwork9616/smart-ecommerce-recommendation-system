"""Rebuild three archived outer models and compare two review star definitions on identical scores."""
import argparse
import json
from math import isclose
from statistics import mean

import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from scripts import freeze_review_dataset as frozen
from scripts import review_baseline_evaluation as evaluation
from scripts import review_star_separation_protocol as plan
from scripts.audit_review_three_star_denominators import known_first_stars
from scripts.review_baseline_pipeline import ApprovalRosterContext, GuardedReviewBaseline, RAW_COLUMNS
from scripts.review_baseline_sources import FUTURE_QUERY_COLUMNS


PROTOCOL_SHA = '068af5a32299aadf38c98feb06ef7ebcec0644428c0fe2800256e00bb885e97f'
OUTPUT = frozen.ROOT / 'reports/mainline/olist_review_star_separation_reproduction_20261201.json'
METRICS = ('roc_auc', 'average_precision', 'low_fraction', 'ap_above_constant')


def inputs():
    if (frozen.descriptor(plan.OUTPUT, frozen.ROOT)['sha256'] != PROTOCOL_SHA
            or plan.protocol() != frozen.read_json(plan.OUTPUT)):
        raise ValueError('The committed review reproduction protocol or its source bindings differ')
    orders = pd.read_csv(frozen.ROOT / frozen.ORDERS, usecols=frozen.ORDER_COLUMNS, dtype='string')
    orders = orders.loc[frozen.parse_clock(orders.order_approved_at).lt(frozen.COHORT_CUTOFF)].copy()
    cohort, _ = frozen.approval_cohort(orders)
    if len(cohort) != frozen.read_json(frozen.ROOT / frozen.SPEC)['expected_existing_cohort_orders']:
        raise ValueError('Reconstructed historical approval cohort differs')
    reviews = pd.read_csv(frozen.ROOT / frozen.REVIEWS, usecols=frozen.REVIEW_COLUMNS, dtype='string')
    reviews, _ = frozen.prepare_reviews(reviews.loc[reviews.order_id.isin(cohort.order_id)])
    context = ApprovalRosterContext(cohort[['order_id','prediction_time']], context_version='stage5-h60-' + plan.baseline.OLD_SPEC_SHA)
    return orders.loc[:, list(RAW_COLUMNS)], cohort, reviews, context


def outer_role(cohort, reviews, month, role):
    fit_at = pd.Timestamp(month + '-01')
    mask = cohort.prediction_time.lt(fit_at)
    cutoff = fit_at
    if role == 'outer_evaluation':
        mask = ~mask & cohort.prediction_time.lt(fit_at + pd.offsets.MonthBegin(1))
        cutoff = frozen.OBSERVATION_CUTOFF
    elif role != 'outer_train_pool':
        raise ValueError('Only outer development roles are allowed')
    if month not in frozen.OUTER_MONTHS:
        raise ValueError('Fold outside the frozen review study')
    truth, _ = frozen.label_asof(cohort.loc[mask], reviews, cutoff)
    return truth.assign(outer_fold=month, role=role, fit_at=fit_at).loc[:, frozen.MEMBERSHIP_COLUMNS].reset_index(drop=True)


def without_truth(block):
    result = block.copy()
    for column in FUTURE_QUERY_COLUMNS:
        result[column] = pd.NA
    return result


def matches_archived(actual, archived):
    if actual['coverage'] != archived['coverage'] or actual['metrics'].keys() != archived['metrics'].keys():
        raise ValueError('Reconstructed original coverage, label states or metric fields differ')
    for name, reference in archived['metrics'].items():
        value = actual['metrics'][name]
        if type(reference) is float:
            equal = value is not None and isclose(value, reference, rel_tol=0, abs_tol=1e-10)
        else:
            equal = type(value) is type(reference) and value == reference
        if not equal:
            raise ValueError('Reconstructed historical metric differs: ' + name)


def rank_metrics(scores, stars):
    if (not scores.index.is_unique or not stars.index.is_unique or stars.empty
            or not stars.index.isin(scores.index).all() or not stars.isin([1,2,3,4,5]).all()):
        raise ValueError('Star readout needs unique known first answers joined to scored orders')
    y = stars.le(2)
    if y.nunique() != 2:
        raise ValueError('Both low and other ratings are needed for ranking metrics')
    probabilities = scores.loc[stars.index]
    if probabilities.isna().any() or not probabilities.between(0, 1).all():
        raise ValueError('Probabilities must be finite and in range')
    ap, rate = float(average_precision_score(y, probabilities)), float(y.mean())
    return {'known_orders': len(y), 'low_orders': int(y.sum()), 'roc_auc': float(roc_auc_score(y, probabilities)),
            'average_precision': ap, 'low_fraction': rate, 'ap_above_constant': ap - rate}


def reproduce_outer_scores(raw, context, train, query, old):
    month = old['outer_fold']
    model = GuardedReviewBaseline(old['selection']['selected_C'], context=context)
    model.fit_orders(raw, train, outer_fold=month, role='outer_train_pool')
    scores = model.predict_orders(raw, without_truth(query), outer_fold=month, role='outer_evaluation')
    baseline = pd.Series(evaluation.constant_reference_probability(train), index=scores.index, dtype='float64')
    matches_archived(evaluation.evaluate_role(scores, query), old['outer_selected'])
    matches_archived(evaluation.evaluate_role(baseline, query), old['outer_reference'])
    return scores


def study():
    raw, cohort, reviews, context = inputs()
    original = frozen.read_json(frozen.ROOT / plan.historical.REPORT)['results']
    counts = frozen.read_json(plan.DENOMINATORS)['months']
    fit_summaries = {r['outer_fold']: r for r in original['fit_context_audits'] if r['role'] == 'outer_train_pool'}
    months = {}
    for old in original['outer_folds']:
        month = old['outer_fold']
        train = outer_role(cohort, reviews, month, 'outer_train_pool')
        query = outer_role(cohort, reviews, month, 'outer_evaluation')
        fit = fit_summaries[month]
        support = evaluation.require_both_classes(train)
        if (support['full_orders'], support['known_labels'], support['known_low_1_2']) != (
                fit['train_pool_orders'], fit['eligible_orders'], fit['eligible_low_1_2']):
            raise ValueError('Historical outer training coverage differs')
        scores = reproduce_outer_scores(raw, context, train, query, old)
        stars, query_support = known_first_stars(query, reviews)
        full, strict = rank_metrics(scores, stars), rank_metrics(scores, stars.loc[stars.ne(3)])
        n = counts[month]
        if (full['known_orders'] != n['known_orders_1_2_vs_3_5'] or strict['known_orders'] != n['known_orders_1_2_vs_4_5']
                or full['low_orders'] != strict['low_orders'] or full['low_orders'] != n['low_1_2']
                or any(not isclose(full[k], old['outer_selected']['metrics'][k], rel_tol=0, abs_tol=1e-10)
                       for k in ('roc_auc','average_precision'))):
            raise ValueError('Independent star join changed original ranking readout or its denominator')
        months[month] = {'outer_orders_scored': len(query), 'training_eligible': support['known_labels'],
                         'selected_C': old['selection']['selected_C'], 'unknown_orders': query_support['unknown_or_ineligible_labels'],
                         'known_three_star_orders_removed': full['known_orders'] - strict['known_orders'],
                         'matched_all_original_model_and_reference_metrics': True, 'original': full, 'without_three': strict}
    if list(months) != list(frozen.OUTER_MONTHS):
        raise ValueError('Expected all three original development months')
    macro = {arm: {k: mean(r[arm][k] for r in months.values()) for k in METRICS} for arm in ('original','without_three')}
    return {'scope': 'New Olist development reproduction; no individual historical ledger obtained. '
                     'Same reconstructed probabilities with two evaluation label sets; no strict-target retraining.',
            'protocol_sha256': PROTOCOL_SHA, 'months': months, 'equal_month_macro': macro,
            'new_outer_fits': len(months), 'new_inner_fits': 0, 'full_outer_orders_scored': sum(r['outer_orders_scored'] for r in months.values()),
            'individual_scores_published': 0, 'holdout_orders_scored': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('New review reproduction differs from the published aggregate')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(result['equal_month_macro']))


if __name__ == '__main__':
    main()
