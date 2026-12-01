"""Verify and freeze the source and metric contract for a new four-feature reproduction."""
import argparse
import json

from scripts import audit_review_baseline_contract as baseline
from scripts import freeze_review_dataset as frozen
from scripts import run_review_baseline as historical
from scripts.audit_review_three_star_denominators import OUTPUT as DENOMINATORS
from scripts.diagnose_review_scores import PARENTS


OUTPUT = frozen.ROOT / 'reports/mainline/olist_review_star_separation_protocol_20261201.json'
DENOMINATORS_SHA = 'b36c674b99f17dadabe9290327359f1c28de4b4c30aef0ac083251b65a45233a'


def protocol(root=frozen.ROOT):
    parents = {frozen.SPEC: baseline.OLD_SPEC_SHA, historical.REPORT: PARENTS[historical.REPORT],
               DENOMINATORS.relative_to(frozen.ROOT).as_posix(): DENOMINATORS_SHA}
    descriptors = [frozen.descriptor(root / name, root) for name in parents]
    if any(entry['sha256'] != parents[entry['path']] for entry in descriptors):
        raise ValueError('Original dataset, four-feature development results or star denominators differ')
    dataset = frozen.read_json(root / frozen.SPEC)
    old = frozen.read_json(root / historical.REPORT)
    if dataset['protocol'] != frozen.protocol() or dataset['calendar_split_plan'] != frozen.calendar_split_plan():
        raise ValueError('Original approval cohort or H60 split calendar has changed')
    relevant = {frozen.ORDERS, frozen.REVIEWS, frozen.CODE, 'scripts/review_baseline_evaluation.py',
                'scripts/review_baseline_pipeline.py', 'scripts/review_baseline_sources.py'}
    inputs = [s for s in old['sources'] if s['path'] in relevant]
    if {s['path'] for s in inputs} != relevant:
        raise ValueError('Missing original source binding for raw input or frozen method')
    frozen.verify_sources(inputs, root)
    folds = {f['outer_fold']: f['selection']['selected_C'] for f in old['results']['outer_folds']}
    if list(folds) != list(frozen.OUTER_MONTHS) or set(folds.values()) != {0.1}:
        raise ValueError('Original selected outer configurations differ')
    return {'role': 'New retrospective reproduction from the pinned Olist snapshot; historical private scores unavailable.',
            'public_parents': descriptors, 'reproduction_inputs': inputs, 'software_versions': baseline.software_versions(),
            'development_outer_months_and_C': folds, 'features': baseline.PRIMARY,
            'fit': 'One guarded outer fit per month using the original usable 1-2 versus 3-5 labels. '
                   'Only orders approved before 2018-05-01. Training truth uses each original fit cutoff. '
                   'No inner fitting, new C selection, feature search or calibration.',
            'score': 'Emit scores in memory for the entire original outer order roster after masking the seven future '
                     'columns. First reproduce all archived outer model and constant metrics and coverage by fold. '
                     'Exact counts and nulls; absolute tolerance 1e-10 and zero relative tolerance for real-valued metrics.',
            'readout': 'From those same scores, exclude only usable first answers with three stars. '
                       'Leave unknowns out of both metric denominators. Report monthly and equal-month macro ROC-AUC, '
                       'AP, observed low-star fraction (constant AP), and AP minus this fraction. '
                       'Do not pool months, refit the stricter outcome, or infer calibration under the new definition.',
            'historical_score_identity': 'Reproduced aggregates do not certify historical individual scores.',
            'privacy': 'Only aggregates and public source descriptors; no row identifiers, probabilities, ledger digests or fitted models.',
            'intended_decision': 'Assess whether removing neutral responses exposes consistent ranking signal. '
                                 'Development evidence only; operating policy and external validation remain separate.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = protocol()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Star-separation reproduction protocol differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(result['development_outer_months_and_C'], result['software_versions'])


if __name__ == '__main__':
    main()
