"""Evaluate the fixed cross-category purchase fallback on the three development transaction cohorts."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from itertools import groupby
import json
from operator import itemgetter
import sqlite3

from scripts import evaluate_cart_recommendations as cart
from scripts import evaluate_purchase_baskets as purchase
from scripts.audit_purchase_fallback_misses import OUTPUT as MISSES, PERIODS
from scripts.compare_purchase_fallbacks import OUTPUT as JULY_AUGUST
from scripts.evaluate_basket_category_fill import category_ranking
from scripts.evaluate_cart_recommendations import DB, MIN_VISITORS, ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_june_purchase_fallbacks import OUTPUT as JUNE
from scripts.evaluate_product_view_next_cart import TRAIN_START
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.purchase_coadd_ranking import fill_with_coadd
from scripts.score_recommendation_acceptance import Arm
from scripts.verify_recommendation_acceptance_august import purchase_opportunities, ranked_basket_rows


OUTPUT = ROOT / 'reports/mainline/recommendation_purchase_category_to_item_20261201.json'
SPEC = 'docs/PURCHASE_CATEGORY_TO_ITEM_DEVELOPMENT.md'
SPEC_SHA256 = '1e730204d056060bb0db890cb59e1774537fc71a2a9bcace46862581d45a9abb'
CROSS = 'cross_category'


def fit_directions(baskets, categories, counts, *, qualified_support=None):
    """Count each visitor once per source-category/target-product across all of their orders."""
    support = Counter()
    for _, orders in groupby(baskets, itemgetter(0)):
        directions = set()
        for _, _, items in orders:
            known = {item: categories[item] for item in items if categories[item] is not None}
            source_categories = set(known.values())
            directions.update((source, target) for target, own in known.items()
                              for source in source_categories if source != own)
        support.update(directions)

    eligible = sorted(((category, item, n) for (category, item), n in support.items() if n >= MIN_VISITORS),
                      key=lambda row: (int(row[0]), int(row[1])))
    by_category = defaultdict(list)
    fingerprint = sha256()
    for category, item, n in eligible:
        digest_row(fingerprint, [category, item, n, counts[item]])
        by_category[category].append(item)
        if qualified_support is not None:
            qualified_support[category, item] = n
    for category, items in by_category.items():
        items.sort(key=lambda item: (-support[category, item], -counts[item], int(item)))
    return by_category, {
        'observed_directions': len(support), 'qualified_directions': len(eligible),
        'qualified_source_categories': len(by_category),
        'distinct_qualified_targets': len({item for _, item, _ in eligible}),
        'qualified_direction_support_and_target_purchase_counts_sha256': fingerprint.hexdigest(),
    }


def insert_cross_category(seed, baseline, direct, directions):
    """Insert after the fixed direct prefix; the old ten always suffice to complete all remaining seats."""
    if not directions or direct == TOP_K:
        return baseline
    result = list(baseline[:direct])
    used = {seed, *(item for item, _ in result)}
    for item in directions:
        if item not in used:
            result.append((item, CROSS))
            used.add(item)
            if len(result) == TOP_K:
                break
    result.extend((item, source) for item, source in baseline[direct:] if item not in used)
    return result[:TOP_K]


class Comparison:
    def __init__(self):
        self.old, self.new = Arm(), Arm()
        self.pair = PairedQueries()
        self.visitors = set()
        self.all_queries = 0
        self.cross_scored = Counter()
        self.gains, self.losses, self.rescued = Counter(), Counter(), Counter()
        self.triple_misses = 0
        self.original_sha, self.candidate_sha = sha256(), sha256()

    def add(self, key, when, targets, category, original, coadd, baseline, candidate):
        ordered_targets = sorted(targets or (), key=int)
        digest_row(self.original_sha, [key, when, ordered_targets, category, original, coadd, baseline])
        digest_row(self.candidate_sha, [key, when, ordered_targets, category, baseline, candidate])
        self.visitors.add(key[0])
        self.all_queries += 1
        old = self.old.add(baseline, targets)
        new = self.new.add(candidate, targets)
        if targets is None:
            return old, new
        changed = [i for i, _ in baseline] != [i for i, _ in candidate]
        self.pair.add(key[0], old, new, changed)
        cross = sum(s == CROSS for _, s in candidate)
        self.cross_scored.update({'queries': int(cross > 0), 'seats': cross})
        if old is None and new is not None:
            self.gains[candidate[new - 1][1]] += 1
        if new is None and old is not None:
            self.losses[baseline[old - 1][1]] += 1
        if old is None and all(targets.isdisjoint(item for item, _ in slots) for slots in (original, coadd)):
            self.triple_misses += 1
            if new is not None:
                self.rescued[candidate[new - 1][1]] += 1
        return old, new

    def report(self, archive, misses):
        old, new = (arm.summary(self.all_queries)[0] for arm in (self.old, self.new))
        pair = self.pair.report()
        if (self.original_sha.hexdigest() != archive['joint_slots_sources_and_targets_sha256']
                or self.original_sha.hexdigest() != misses['joint_slots_sources_and_targets_sha256']
                or old != archive['arms']['category_fill']
                or self.all_queries != misses['all_opportunities'] or len(self.visitors) != misses['all_opportunity_visitors']
                or pair['scored_queries'] != misses['scorable_queries'] or pair['distinct_visitors'] != misses['scorable_visitors']
                or self.triple_misses != misses['triple_miss_queries']):
            raise ValueError('The frozen three rankings, category baseline or original opportunity and miss cohorts differ')
        if (self.gains.total() != pair['candidate_only_gained'] or self.losses.total() != pair['baseline_only_lost']
                or self.rescued.total() > self.gains.total()):
            raise ValueError('The source-level gain, loss and rescued query counts do not reconcile')
        return {
            'all_opportunities': self.all_queries, 'all_opportunity_visitors': len(self.visitors),
            'scorable_queries': pair['scored_queries'], 'scorable_visitors': pair['distinct_visitors'],
            'frozen_three_list_sha256': self.original_sha.hexdigest(),
            'category_baseline_and_cross_candidate_slots_sources_targets_sha256': self.candidate_sha.hexdigest(),
            'arms': {'category_baseline': old, 'cross_category_candidate': new}, 'paired': pair,
            'cross_category_usage': {
                'all_queries_with_cross_seats': new['queries_by_source'].get(CROSS, 0),
                'all_cross_seats': new['slots_by_source'].get(CROSS, 0),
                'scorable_queries_with_cross_seats': self.cross_scored['queries'],
                'scorable_cross_seats': self.cross_scored['seats'],
                'gains_by_first_candidate_hit_source': dict(sorted(self.gains.items())),
                'losses_by_first_baseline_hit_source': dict(sorted(self.losses.items())),
            },
            'previous_three_list_misses': {
                'queries': self.triple_misses, 'rescued': self.rescued.total(),
                'still_missed': self.triple_misses - self.rescued.total(),
                'rescued_by_first_candidate_hit_source': dict(sorted(self.rescued.items())),
            },
        }


def study_month(db, month, archive, misses, category_hash, *, observe=None):
    role, start, end = PERIODS[month]
    window = (TRAIN_START, start)
    training, _ = purchase.build_baskets(purchase.purchase_rows(db, 'train', window=window))
    buys, popular, _ = purchase.build_lists(training)
    counts = Counter(item for _, _, items in training for item in items)
    categories = {item: category_as_of(db, item, start)[0] for item in popular}
    by_category = defaultdict(list)
    snapshot = sha256()
    for item in popular:
        category = categories[item]
        digest_row(snapshot, [item, counts[item], category])
        if category is not None and len(by_category[category]) < TOP_K + 1:
            by_category[category].append(item)
    if snapshot.hexdigest() != category_hash:
        raise ValueError('Pre-month purchase counts or latest product categories differ from the frozen fit')
    support = {} if observe is not None else None
    directions, fit = fit_directions(training, categories, counts, qualified_support=support)
    coadds = cart.build_model(cart.activity_rows(db, 'train', *window)).neighbors
    events = purchase.purchase_rows(db, role, window=(start, end))
    baskets, _ = purchase.build_baskets(events)
    if {row[:2] for row in training}.intersection(row[:2] for row in baskets):
        raise ValueError('A visitor-transaction group overlaps training and development')
    earliest = {}
    for visitor, transaction, _, timestamp in events:
        key = int(visitor), int(transaction)
        earliest[key] = min(earliest.get(key, timestamp), timestamp)
    comparison = Comparison()
    opportunities = purchase_opportunities(baskets, buys, popular)
    for key, targets, original, _ in ranked_basket_rows(opportunities, 'cobuy', sha256(), sha256()):
        seed, when = str(key[2]), earliest[key[:2]]
        coadd, direct, _ = fill_with_coadd(seed, original, coadds.get(seed, ()))
        category = category_as_of(db, seed, when)[0] if direct < TOP_K else None
        baseline, _ = category_ranking(seed, original, 'cobuy', popular[:TOP_K + 1], by_category.get(category, ()))
        candidate = insert_cross_category(seed, baseline, direct, directions.get(category, ()))
        old, new = comparison.add(key, when, targets, category, original, coadd, baseline, candidate)
        if observe is not None and targets:
            observe(key=key, when=when, targets=targets, category=category, training_categories=categories,
                    training_popular=popular, cross_support=support, original=original, coadd=coadd,
                    baseline=baseline, candidate=candidate, old=old, new=new)
    return {'training_utc_ms_start_inclusive_end_exclusive': list(window),
            'development_utc_ms_start_inclusive_end_exclusive': [start, end],
            'frozen_purchase_counts_and_categories_sha256': snapshot.hexdigest(),
            'training': fit, **comparison.report(archive, misses)}


def study(*, observer_factory=None):
    if sha256((ROOT / SPEC).read_bytes().replace(b'\r\n', b'\n')).hexdigest() != SPEC_SHA256:
        raise ValueError('The published pre-scoring rule has changed')
    june = json.loads(JUNE.read_bytes())
    reference = {'2015-06': june['june'], **json.loads(JULY_AUGUST.read_bytes())['months']}
    misses = json.loads(MISSES.read_bytes())['months']
    category_hashes = {'2015-06': june['independent_raw_ledger_check']['purchase_counts_and_categories_sha256']}
    for month in ('2015-07', '2015-08'):
        source = ROOT / reference[month]['archived_category_report']
        category_hashes[month] = json.loads(source.read_bytes())['training']['ranked_item_counts_and_categories_sha256']
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        months = {}
        for month in PERIODS:
            observe = observer_factory(month) if observer_factory else None
            months[month] = study_month(db, month, reference[month], misses[month], category_hashes[month], observe=observe)
    return {
        'role': 'Retrospective June, July and August same-transaction purchase development comparison',
        'fixed_spec': SPEC, 'fixed_spec_sha256': SPEC_SHA256,
        'reference_reports': [file.relative_to(ROOT).as_posix() for file in (JUNE, JULY_AUGUST, MISSES)],
        'unit': 'Each distinct seed within a visitor-transaction basket is a coverage opportunity. A multi-item basket scores against all other items together. Single-item baskets are coverage only.',
        'training': 'Freeze purchased target categories and popularity strictly before month start. Distinct training visitors vote once per source category and target item observed in different known categories of the same transaction. At least two are needed. Rank by descending visitor support, descending target transaction count, then numeric item ID.',
        'ranking': 'Seed category strictly precedes the earliest event in the transaction. Keep every direct purchase rank, then fill from cross-category targets, original same-category popular items and original global purchase popularity. Exclude the seed and duplicates; an unknown seed retains its original ranking.',
        'uncertainty': 'The candidate-minus-category-baseline differences use the existing query denominator and 2,000 paired whole-visitor bootstrap draws. Hit-rate intervals are shown in both fractions and percentage points.',
        'months': months, 'limits': 'Historical same-transaction recovery does not measure recommendation exposure, additional purchases or revenue.',
        'formal_acceptance': 'pending independent roster', 'formal_scored_queries': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Cross-category purchase results differ from the published report')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, row in result['months'].items():
        pair = row['paired']
        print(month, pair['scored_queries'], pair['candidate_only_gained'], pair['baseline_only_lost'],
              pair['net_hits'], pair['mrr_at_10_delta'], row['previous_three_list_misses']['rescued'])


if __name__ == '__main__':
    main()
