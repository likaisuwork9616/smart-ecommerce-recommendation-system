"""Reconcile the two review target definitions on the three inspected H60 outer months."""
import argparse
import json

import pandas as pd

from scripts import freeze_review_dataset as frozen
from scripts.audit_review_baseline_contract import OLD_SPEC_SHA
from scripts.diagnose_review_scores import PARENTS
from scripts.review_baseline_evaluation import label_support
from scripts.run_review_baseline import REPORT as SCORES_REPORT


OUTPUT = frozen.ROOT / 'reports/mainline/olist_review_three_star_denominators_20261201.json'


def known_first_stars(labels, reviews):
    """Look up only usable labels by their original order and selected first-answer clock."""
    support, usable, _ = label_support(labels)
    known = labels.loc[usable, ['order_id', 'first_visible_answer_at', 'y']]
    answers = reviews[['order_id', 'answer_at', 'score']].rename(columns={'answer_at': 'first_visible_answer_at'})
    match = known.merge(answers, on=['order_id', 'first_visible_answer_at'], how='left', validate='one_to_many')
    if (len(match) != len(known) or not match.score.isin([1, 2, 3, 4, 5]).all()
            or not match.score.le(2).eq(match.y.astype(bool)).all()):
        raise ValueError('Each usable binary label must resolve to exactly one consistent first-answer star')
    return match.set_index('order_id').score, support


def star_counts(labels, reviews):
    stars, support = known_first_stars(labels, reviews)
    results = {'full_orders': len(labels), 'low_1_2': int(stars.le(2).sum()),
               'neutral_3': int(stars.eq(3).sum()), 'high_4_5': int(stars.ge(4).sum()),
               'original_unknown_or_ineligible': support['unknown_or_ineligible_labels']}
    if sum(results[k] for k in ('low_1_2', 'neutral_3', 'high_4_5', 'original_unknown_or_ineligible')) != len(labels):
        raise ValueError('The four mutually exclusive groups do not reconstruct the original outer roster')
    return results, support


def rates(counts):
    low = counts['low_1_2']
    strict = low + counts['high_4_5']
    old = strict + counts['neutral_3']
    return {'known_orders_1_2_vs_3_5': old, 'known_orders_1_2_vs_4_5': strict,
            'fraction_of_previously_known_orders_removed': counts['neutral_3'] / old if old else None,
            'low_fraction_1_2_vs_3_5': low / old if old else None,
            'low_fraction_1_2_vs_4_5': low / strict if strict else None}


def study(root=frozen.ROOT):
    def pinned(path, sha):
        if frozen.descriptor(root / path, root)['sha256'] != sha:
            raise ValueError('Frozen public parent has changed: ' + path)
        return frozen.read_json(root / path)

    spec = pinned(frozen.SPEC, OLD_SPEC_SHA)
    study_report = pinned(SCORES_REPORT, PARENTS[SCORES_REPORT])
    old_folds = {row['outer_fold']: row['outer_selected'] for row in study_report['results']['outer_folds']}
    if list(old_folds) != list(frozen.OUTER_MONTHS) or spec['protocol'] != frozen.protocol():
        raise ValueError('Expected the unchanged H60 method and exactly its three original outer months')
    needed = {frozen.ORDERS, frozen.REVIEWS}
    inputs = [source for source in spec['sources'] if source['path'] in needed]
    if {source['path'] for source in inputs} != needed:
        raise ValueError('The frozen dataset contract must bind both raw input files')
    frozen.verify_sources(inputs, root)
    orders = pd.read_csv(root / frozen.ORDERS, usecols=frozen.ORDER_COLUMNS, dtype='string')
    # Limit the raw snapshot to the three approval months before building any eligibility or labels.
    orders = orders.loc[orders.order_approved_at.str.slice(0, 7).isin(frozen.OUTER_MONTHS)]
    cohort, _ = frozen.approval_cohort(orders)
    reviews = pd.read_csv(root / frozen.REVIEWS, usecols=frozen.REVIEW_COLUMNS, dtype='string')
    reviews, _ = frozen.prepare_reviews(reviews.loc[reviews.order_id.isin(cohort.order_id)])
    months = {}
    for month, original in old_folds.items():
        selected = cohort.loc[cohort.prediction_time.dt.to_period('M') == pd.Period(month, freq='M')]
        labels, _ = frozen.label_asof(selected, reviews, frozen.OBSERVATION_CUTOFF)
        counts, support = star_counts(labels, reviews)
        if support != original['coverage']:
            raise ValueError('Reconstructed monthly support or a frozen label-state count differs')
        months[month] = {**counts, **rates(counts),
                         'original_unknown_by_reason': {k: n for k, n in support['exclusive_label_states'].items()
                                                        if k not in ('known_low_1_2', 'known_other_3_5')},
                         'published_four_feature_1_2_vs_3_5': {
                             k: original['metrics'][k] for k in ('roc_auc', 'average_precision')},
                         'fixed_score_1_2_vs_4_5': {'roc_auc': None, 'average_precision': None}}
    frozen.verify_sources(inputs, root)
    totals = {k: sum(row[k] for row in months.values()) for k in counts}
    return {'scope': 'Three previously inspected Olist outer evaluation months of approved orders; one order per row.',
            'dataset_contract': frozen.SPEC, 'original_four_feature_report': SCORES_REPORT, 'verified_source_files': inputs,
            'rules': {'label': 'Use the original H60 eligibility and the original first-answer timestamp, even if a later review exists. '
                               'Eligible answers lie after approval and at or before approval plus 60 elapsed days. '
                               'Window maturity and answer visibility use the exclusive July 1, 2018 cutoff on the snapshot clock.',
                      'alternative': 'Remove only known, eligible three-star first answers from the comparison. '
                                     'Unknown or originally ineligible orders remain a separate group in both definitions.',
                      'metrics': 'Original ROC-AUC and AP are copied from the verified four-feature development report. '
                                 'The private, per-order outer score ledger and its manifest were unavailable in this checkout. '
                                 'Aggregate scores cannot identify the score ranks of three-star orders; alternative metrics are uncomputed.',
                      'limitations': 'This retrospective dataset does not establish ingestion completeness, live eligibility, '
                                     'or true outcomes for nonresponding orders. Positive fractions describe selected labeled orders.'},
            'months': months, 'totals': {**totals, **rates(totals)}, 'fits': 0, 'predictions': 0,
            'private_score_rows_used': 0, 'performance_metrics_recomputed': 0, 'other_outer_months_scored': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise ValueError('Published H60 star-group denominators differ')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print(report['totals'])


if __name__ == '__main__':
    main()
