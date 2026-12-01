"""Explain where in-catalog hits appear or disappear as same-category and cross-category fills are introduced."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts.audit_purchase_catalog_coverage_monthly import OUTPUT as CATALOG_REPORT, training_registry
from scripts.compare_purchase_cross_to_predecessors import (
    CROSS, CROSS_REPORT, DB, JUNE_REPORT, JULY_AUGUST, OUTPUT as PREDECESSORS, PERIODS, ROOT, month_result,
)
from scripts.evaluate_cart_recommendations import digest_row
from scripts.verify_purchase_category_to_item import first
from scripts.verify_purchase_cross_acceptance_development import OUTPUT as SERVED


OUTPUT = ROOT / 'reports/mainline/purchase_served_hit_paths_20261201.json'
ARMS = ('purchase_popular', 'category_fill', CROSS)
PATTERNS = ('none', 'cross_only', 'same_only', 'same_and_cross', 'current_only', 'current_and_cross',
            'current_and_same', 'all_three')


class HitPaths:
    def __init__(self, registry):
        self.registry = registry
        self.patterns = Counter()
        self.gains, self.losses = Counter(), Counter()
        self.digest = sha256()

    def observe(self, key, when, targets, rankings):
        if targets is None or str(key[2]) not in self.registry:
            return
        arms = [rankings[name] for name in ARMS]
        current, same, cross = ranks = [first(arm, targets) for arm in arms]
        pattern = 4 * (current is not None) + 2 * (same is not None) + (cross is not None)
        self.patterns[PATTERNS[pattern]] += 1
        if current is None and cross is not None:
            self.gains[arms[2][cross - 1][1]] += 1
        if current is not None and cross is None:
            self.losses[arms[0][current - 1][1]] += 1
        digest_row(self.digest, [key, when, sorted(targets, key=int), *arms, ranks])

    def report(self, reference, earlier):
        c = self.patterns
        same_gain = c['same_only'] + c['same_and_cross']
        same_loss = c['current_only'] + c['current_and_cross']
        cross_gain = c['cross_only'] + c['current_and_cross']
        cross_loss = c['same_only'] + c['current_and_same']
        final_gain = c['cross_only'] + c['same_and_cross']
        final_loss = c['current_only'] + c['current_and_same']
        if (sum(c.values()) != reference['scored_queries'] or self.gains.total() != final_gain
                or self.losses.total() != final_loss or self.losses.get('cobuy') or self.gains.get('cobuy')
                or (cross_gain, cross_loss) != (earlier['gained'], earlier['lost'])
                or (final_gain, final_loss) != (reference['candidate_only_gained'], reference['baseline_only_lost'])
                or same_gain - same_loss + cross_gain - cross_loss != reference['net_hits']):
            raise ValueError('In-catalog gain/loss attribution differs from the two earlier paired studies')
        return {'scored_queries': sum(c.values()), 'hit_pattern': {p: c[p] for p in PATTERNS},
                'current_to_same': {'gained': same_gain, 'lost': same_loss, 'net': same_gain - same_loss},
                'same_to_cross': {'gained': cross_gain, 'lost': cross_loss, 'net': cross_gain - cross_loss},
                'current_to_cross': {'gained': final_gain, 'lost': final_loss, 'net': final_gain - final_loss,
                                     'gained_by_first_candidate_source': dict(sorted(self.gains.items())),
                                     'lost_by_first_current_source': dict(sorted(self.losses.items()))},
                'three_rankings_targets_first_hits_sha256': self.digest.hexdigest()}


def study():
    old_lists = {'2015-06': json.loads(JUNE_REPORT.read_bytes())['june'],
                 **json.loads(JULY_AUGUST.read_bytes())['months']}
    model = json.loads(CROSS_REPORT.read_bytes())['months']
    frozen = json.loads(PREDECESSORS.read_bytes())['months']
    served = json.loads(SERVED.read_bytes())['months']
    catalog = json.loads(CATALOG_REPORT.read_bytes())['months']
    months = {}
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        for month, (_, cutoff, _) in PERIODS.items():
            registry, description = training_registry(db, cutoff)
            paths = HitPaths(registry)
            rebuilt = month_result(db, month, old_lists[month], model[month], observe=paths.observe)
            if description != catalog[month]['training_catalog'] or rebuilt != frozen[month]:
                raise ValueError('Frozen training catalog or four-list transaction ledger differs')
            months[month] = paths.report(served[month]['inside_catalog']['paired'], catalog[month]['groups']['inside'])
    return {'scope': 'Only multi-item in-catalog transaction seeds, one vote per seed/transaction; development only.',
            'arms_in_order': ['current global purchase fill', 'same-category fill', 'cross then same then global fill'],
            'interpretation': 'Query membership in the three top tens and the first matching item source are separate facts. A query can match different targets in different lists.',
            'months': months, 'formal_scored_queries': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Three-list in-catalog purchase attribution differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    for month, row in result['months'].items():
        print(month, row['hit_pattern'], row['current_to_cross'])


if __name__ == '__main__':
    main()
