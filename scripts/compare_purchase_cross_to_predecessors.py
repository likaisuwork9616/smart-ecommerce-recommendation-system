"""Compare the frozen cross-category purchase list to the display default and coadd-filled lists."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts.audit_purchase_fallback_misses import PERIODS
from scripts.compare_purchase_fallbacks import OUTPUT as JULY_AUGUST
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_june_purchase_fallbacks import OUTPUT as JUNE_REPORT
from scripts.evaluate_product_view_next_cart import TRAIN_START
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.score_recommendation_acceptance import Arm
from scripts.verify_purchase_category_to_item import PUBLISHED as CROSS_REPORT, orders, raw_category, raw_cart_pairs, raw_rank, train


OUTPUT = ROOT / 'reports/mainline/recommendation_purchase_cross_vs_predecessors_20261201.json'
ACCEPTANCE_FREEZE = ROOT / 'reports/mainline/recommendation_default_freeze_20261120.json'
ORIGINAL_ARMS = ('purchase_popular', 'coadd_fill', 'category_fill')
CROSS = 'cross_category_candidate'


class FourLists:
    def __init__(self):
        self.arms = {name: Arm() for name in (*ORIGINAL_ARMS, CROSS)}
        self.pairs = {name: PairedQueries() for name in ORIGINAL_ARMS}
        self.visitors = set()
        self.scored = self.coverage = self.triple_misses = self.rescued = 0
        self.old_digest = sha256()
        self.cross_digest = sha256()

    def add(self, key, when, targets, category, rankings):
        self.coverage += 1
        self.visitors.add(key[0])
        old, coadd, same, cross = (rankings[name] for name in (*ORIGINAL_ARMS, CROSS))
        ordered_targets = sorted(targets or (), key=int)
        digest_row(self.old_digest, [key, when, ordered_targets, category, old, coadd, same])
        digest_row(self.cross_digest, [key, when, ordered_targets, category, same, cross])
        hits = {name: self.arms[name].add(rankings[name], targets) for name in self.arms}
        if targets is None:
            return
        self.scored += 1
        for name in ORIGINAL_ARMS:
            changed = any(a != b for (a,_), (b,_) in zip(rankings[name], cross, strict=True))
            self.pairs[name].add(key[0], hits[name], hits[CROSS], changed)
        if all(hits[name] is None for name in ORIGINAL_ARMS):
            self.triple_misses += 1
            self.rescued += int(hits[CROSS] is not None)

    def report(self):
        return {'all_opportunities': self.coverage, 'all_opportunity_visitors': len(self.visitors),
                'scorable_queries': self.scored, 'arms': {name: arm.summary(self.coverage)[0] for name, arm in self.arms.items()},
                'candidate_minus': {name: pair.report() for name, pair in self.pairs.items()},
                'old_three_list_slots_sources_targets_sha256': self.old_digest.hexdigest(),
                'old_category_and_cross_slots_sources_targets_sha256': self.cross_digest.hexdigest(),
                'previous_three_misses': self.triple_misses, 'rescued_from_previous_three_misses': self.rescued}


def validate(summary, original, cross):
    if (summary['old_three_list_slots_sources_targets_sha256'] != original['joint_slots_sources_and_targets_sha256']
            or summary['old_category_and_cross_slots_sources_targets_sha256'] != cross['category_baseline_and_cross_candidate_slots_sources_targets_sha256']
            or summary['all_opportunities'] != cross['all_opportunities']
            or summary['all_opportunity_visitors'] != cross['all_opportunity_visitors']
            or summary['scorable_queries'] != cross['scorable_queries']
            or any(summary['arms'][arm] != original['arms'][arm] for arm in ORIGINAL_ARMS)
            or summary['arms'][CROSS] != cross['arms'][CROSS]
            or summary['candidate_minus']['category_fill'] != cross['paired']
            or summary['previous_three_misses'] != cross['previous_three_list_misses']['queries']
            or summary['rescued_from_previous_three_misses'] != cross['previous_three_list_misses']['rescued']):
        raise ValueError('A frozen original list, source, target, paired score or recovered cohort differs')


def month_result(db, month, original, cross_archive, *, observe=None):
    role, start, end = PERIODS[month]
    buys, popular, same, cross, training_hash = train(orders(db, 'train', TRAIN_START, start),
                                                      lambda item: raw_category(db, item, start))
    if training_hash != cross_archive['training']['qualified_direction_support_and_target_purchase_counts_sha256']:
        raise ValueError('Frozen directional training differs')
    coadds, _ = raw_cart_pairs(db, start)
    accum = FourLists()
    for visitor, transaction, when, items in orders(db, role, start, end):
        for seed in items:
            direct = buys.get(seed, ())
            category = raw_category(db, seed, when) if len(direct) < TOP_K else None
            top = 'cobuy', direct
            fallback = 'popular', popular
            local = 'category', same.get(category, ())
            rankings = {
                'purchase_popular': raw_rank(seed, [top, fallback]),
                'coadd_fill': raw_rank(seed, [top, ('coadd', coadds.get(seed, ())), fallback]),
                'category_fill': raw_rank(seed, [top, local, fallback]),
                CROSS: raw_rank(seed, [top, ('cross_category', cross.get(category, ())), local, fallback]),
            }
            targets = set(items) - {seed}
            key = [int(visitor), int(transaction), int(seed)]
            accum.add(key, when, targets or None, category, rankings)
            if observe is not None:
                observe(key, when, targets or None, rankings)
    summary = accum.report()
    validate(summary, original, cross_archive)
    return {'training_utc_ms_start_inclusive_end_exclusive': [TRAIN_START, start],
            'development_utc_ms_start_inclusive_end_exclusive': [start, end],
            'scorable_visitors': cross_archive['scorable_visitors'], **summary}


def study():
    original = {'2015-06': json.loads(JUNE_REPORT.read_bytes())['june'], **json.loads(JULY_AUGUST.read_bytes())['months']}
    cross = json.loads(CROSS_REPORT.read_bytes())['months']
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        result = {month: month_result(db, month, original[month], cross[month]) for month in PERIODS}
    frozen = json.loads(ACCEPTANCE_FREEZE.read_bytes())
    purchase = frozen['scenarios']['purchase']
    return {'role': 'Same-transaction June, July and August 2015 retrospective purchase-policy comparisons',
            'references': [p.relative_to(ROOT).as_posix() for p in (JUNE_REPORT, JULY_AUGUST, CROSS_REPORT, ACCEPTANCE_FREEZE)],
            'arms': {'purchase_popular': 'Display default: direct co-purchase, then global purchase popularity.',
                     'coadd_fill': 'Direct co-purchase, then direct coadd, then global purchase popularity.',
                     'category_fill': 'Previously tested comparator: direct co-purchase, then same-category purchases, then global.',
                     CROSS: 'Unchanged preregistered order: direct co-purchase, cross-category to item, same category, global.'},
            'unit': 'Each distinct product per visitor and transaction. An order with one product only counts for coverage. The other distinct products in a multi-item order form the target set; use the first matching rank.',
            'uncertainty': 'All deltas are the frozen cross-category candidate minus the indicated comparator. Each monthly paired percentile interval resamples entire visitors using the original 2,000 draws in numeric visitor order. Different rows are separate retrospective comparisons.',
            'acceptance': {'official_frozen_commit': frozen['frozen_git_commit'], 'formal_candidate': purchase['candidate'],
                           'formal_comparator': purchase['comparison'], 'applies_to_these_comparisons': False,
                           'reason': 'The frozen acceptance pair compares popularity fill of short or empty purchase lists against filling empty lists only. No formal threshold was specified for this cross-category candidate against either comparator.'},
            'months': result, 'formal_scored_queries': 0, 'reserved_test': 'locked', 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Frozen purchase predecessor comparisons differ from the published report')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, row in result['months'].items():
        print(month, {name: paired['net_hits'] for name, paired in row['candidate_minus'].items()})


if __name__ == '__main__':
    main()
