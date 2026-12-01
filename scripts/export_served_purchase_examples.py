"""Export two anonymous August transactions from the in-catalog three-list purchase comparison."""
import argparse
from collections import Counter
from contextlib import closing
import json
import sqlite3

from scripts.audit_purchase_catalog_coverage_monthly import training_registry
from scripts.audit_purchase_fallback_misses import OUTPUT as MISSES
from scripts.audit_served_purchase_hit_paths import OUTPUT as PATHS
from scripts.compare_purchase_fallbacks import OUTPUT as EARLIER
from scripts.evaluate_cart_recommendations import DB, ROOT, WINDOWS
from scripts.evaluate_purchase_category_to_item import OUTPUT as SOURCE, study_month
from scripts.export_purchase_cross_category_examples import DEST, public_case
from scripts.verify_purchase_category_to_item import first
from scripts.verify_purchase_cross_acceptance_development import OUTPUT as SCORED


def export():
    month = '2015-08'
    source = json.loads(SOURCE.read_bytes())['months'][month]
    paths = json.loads(PATHS.read_bytes())['months'][month]
    served = json.loads(SCORED.read_bytes())['months'][month]
    pair = served['inside_catalog']['paired']
    expected = {'served-gain': paths['hit_pattern']['cross_only'], 'served-loss': paths['hit_pattern']['current_only']}
    eligible, selected, priorities = Counter(), {}, {}
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        registry, receipt = training_registry(db, WINDOWS['train'][1])
        if receipt != served['training_catalog']:
            raise ValueError('August serving catalog differs')

        def visit(*, key, when, targets, original, baseline, candidate, category, training_categories,
                  cross_support, old, new, **_):
            seed = str(key[2])
            if seed not in registry or old is not None:
                return
            current = first(original, targets)
            if current is None and new is not None:
                name = 'served-gain'
            elif current is not None and new is None:
                name = 'served-loss'
            else:
                return
            eligible[name] += 1
            priority = len(targets), when, key
            if name not in priorities or priority < priorities[name]:
                priorities[name] = priority
                selected[name] = public_case(name, seed, targets, category, training_categories, cross_support,
                                             original, candidate, current, new, middle=baseline, middle_hit=old)

        rebuilt = study_month(db, month, json.loads(EARLIER.read_bytes())['months'][month],
                              json.loads(MISSES.read_bytes())['months'][month],
                              source['frozen_purchase_counts_and_categories_sha256'], observe=visit)
    if rebuilt != source or dict(eligible) != expected:
        raise ValueError('Three-list cases do not match the scored gains and losses')
    for name, record in selected.items():
        record['development_month'] = {'scored_queries': pair['scored_queries'],
                                       'gained': pair['candidate_only_gained'], 'lost': pair['baseline_only_lost'],
                                       'same_to_cross': paths['same_to_cross'],
                                       'eligible_examples': expected[name],
                                       'three_rankings_targets_first_hits_sha256': paths['three_rankings_targets_first_hits_sha256']}
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    for name, record in export().items():
        path = DEST / (name + '.json')
        if args.check:
            if json.loads(path.read_bytes()) != record:
                raise SystemExit('Served purchase case differs: ' + name)
        else:
            path.write_text(json.dumps(record, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
        print(name, [record[a]['first_hit_rank'] for a in ('baseline', 'same_category', 'candidate')])


if __name__ == '__main__':
    main()
