"""Rebuild the current purchase page, its candidate and the in-catalog adoption checks for June–August."""
import argparse
from contextlib import closing
import json
import sqlite3

from scripts.audit_purchase_catalog_coverage_monthly import OUTPUT as CATALOG_REPORT, training_registry
from scripts.compare_purchase_cross_to_predecessors import (
    CROSS, CROSS_REPORT, DB, JUNE_REPORT, JULY_AUGUST, OUTPUT as PREDECESSORS, PERIODS, ROOT, month_result,
)
from scripts.purchase_cross_acceptance import ServedPurchaseComparison, load_policy


OUTPUT = ROOT / 'reports/mainline/purchase_cross_served_development_20261201.json'


def study():
    policy = load_policy()
    prior = json.loads(PREDECESSORS.read_bytes())['months']
    old_lists = {'2015-06': json.loads(JUNE_REPORT.read_bytes())['june'],
                 **json.loads(JULY_AUGUST.read_bytes())['months']}
    model = json.loads(CROSS_REPORT.read_bytes())['months']
    catalog = json.loads(CATALOG_REPORT.read_bytes())['months']
    results = {}
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        for month, (_, start, _) in PERIODS.items():
            registry, description = training_registry(db, start)
            if description != catalog[month]['training_catalog']:
                raise ValueError('Serving product catalog differs')
            comparison = ServedPurchaseComparison(registry)

            def observe(key, when, targets, lists):
                comparison.add(key, when, targets, lists['purchase_popular'], lists[CROSS])

            verified = month_result(db, month, old_lists[month], model[month], observe=observe)
            if verified != prior[month]:
                raise ValueError('Historical rankings differ from the four-list comparison')
            result = comparison.report(policy, role='development')
            inside, outside = result['inside_catalog'], result['outside_catalog_offline']
            for name, group in (('inside', inside), ('outside', outside)):
                reference = catalog[month]['groups'][name]
                if (group['opportunities'], group['paired']['scored_queries'], group['candidate']['hit_queries']) != (
                        reference['all_opportunities'], reference['scored'], reference['candidate_hits']):
                    raise ValueError('In/out denominator or cross-category hits differ')
            for arm, legacy in (('baseline', 'purchase_popular'), ('candidate', CROSS)):
                if inside[arm]['hit_queries'] + outside[arm]['hit_queries'] != verified['arms'][legacy]['hit_queries']:
                    raise ValueError('All-catalog hits must reconcile with the previous result')
            for metric in ('candidate_only_gained', 'baseline_only_lost', 'net_hits', 'both_hit', 'both_missed'):
                if inside['paired'][metric] + outside['paired'][metric] != verified['candidate_minus']['purchase_popular'][metric]:
                    raise ValueError('Paired hits do not reconcile')
            results[month] = {'training_catalog': description, **result}
    return {'unit': 'One seed per visitor-transaction. All seeds count for coverage; multi-item baskets score.',
            'comparison': 'Current global purchase fill versus the frozen cross-category candidate, on the serving catalog.',
            'months': results, 'formal_scored_queries': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Purchase acceptance development report differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, row in result['months'].items():
        group = row['inside_catalog']
        print(month, group['paired']['scored_queries'], group['baseline']['hit_queries'],
              group['candidate']['hit_queries'], row['inside_catalog_checks'])


if __name__ == '__main__':
    main()
