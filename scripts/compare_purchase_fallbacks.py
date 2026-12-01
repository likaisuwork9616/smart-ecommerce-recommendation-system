"""Compare two frozen purchase-basket fallback policies on identical July and August opportunities."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts import evaluate_cart_recommendations as cart
from scripts import evaluate_purchase_baskets as purchase
from scripts.evaluate_basket_category_fill import OUTPUTS as AUGUST, category_ranking, training_lists
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_july_basket_category_fill import OUTPUTS as JULY
from scripts.evaluate_product_view_next_cart import MONTHS, TRAIN_START
from scripts.evaluate_purchase_coadd_fallback import BANDS, OUTPUT as COADD_REPORT, fill_with_coadd
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.score_recommendation_acceptance import Arm
from scripts.verify_recommendation_acceptance_august import purchase_opportunities, ranked_basket_rows


OUTPUT = ROOT / 'reports/mainline/recommendation_purchase_fallbacks_comparison_20261201.json'
ARMS = ('purchase_popular', 'coadd_fill', 'category_fill')
PAIRS = (('purchase_popular', 'coadd_fill'), ('purchase_popular', 'category_fill'), ('category_fill', 'coadd_fill'))


class Comparison:
    def __init__(self):
        self.arms = {name: Arm() for name in ARMS}
        self.pairs = {pair: {band: PairedQueries() for band in BANDS} for pair in PAIRS}
        self.visitors = {band: set() for band in BANDS}
        self.coverage = Counter()
        self.outcomes = {band: Counter() for band in BANDS}
        self.seen = set()
        self.coadd_digest, self.category_digest, self.joint_digest = (sha256() for _ in range(3))

    def add(self, key, time, targets, category, direct, listings):
        if key in self.seen:
            raise ValueError('Same-transaction query occurs twice')
        self.seen.add(key)
        ordered_targets = sorted(targets or (), key=int)
        baseline, coadd, by_category = (listings[name] for name in ARMS)
        digest_row(self.coadd_digest, [key, ordered_targets, baseline, coadd])
        digest_row(self.category_digest, [key, time, ordered_targets, category, baseline, by_category])
        digest_row(self.joint_digest, [key, time, ordered_targets, category, baseline, coadd, by_category])
        ranks = {name: self.arms[name].add(listings[name], targets) for name in ARMS}
        product_ids = {name: tuple(item for item, _ in slots) for name, slots in listings.items()}
        band = 'empty' if not direct else 'full' if direct == TOP_K else 'short'
        for group in ('all', band):
            self.visitors[group].add(key[0])
            self.coverage[group] += 1
            if not targets:
                continue
            hits = tuple(name for name in ARMS if ranks[name] is not None)
            self.outcomes[group]['+'.join(hits) or 'none'] += 1
            for before, after in PAIRS:
                self.pairs[before, after][group].add(key[0], ranks[before], ranks[after],
                                                     product_ids[before] != product_ids[after])

    def report(self):
        return {'all_opportunities': len(self.seen),
                'arms': {key: arm.summary(len(self.seen))[0] for key, arm in self.arms.items()},
                'by_original_direct_purchase_list': {band: {
                    'all_opportunities': self.coverage[band], 'all_opportunity_visitors': len(self.visitors[band]),
                    'scorable_queries': sum(self.outcomes[band].values()),
                    'query_counts_by_hit_combination': dict(sorted(self.outcomes[band].items())),
                    'paired': {f'{before}_to_{after}': self.pairs[before, after][band].report() for before, after in PAIRS},
                } for band in BANDS}, 'joint_slots_sources_and_targets_sha256': self.joint_digest.hexdigest(),
                'reconstructed_slot_fingerprints': {'coadd_fill': self.coadd_digest.hexdigest(),
                                                    'category_fill': self.category_digest.hexdigest()}}


def verify_archive(summary, original_rows, coadd, category):
    result = summary['arms']
    fingerprints = summary['reconstructed_slot_fingerprints']
    if (original_rows != category['development_roster']['all_queries_targets_and_rankings_sha256']
            or original_rows != coadd['independent_raw_ledger_check']['original_opportunities_targets_and_ranks_sha256']
            or fingerprints['coadd_fill'] != coadd['paired_query_targets_slots_sources_sha256']
            or fingerprints['category_fill'] != category['all_category_and_original_rankings_sha256']
            or result['purchase_popular'] != coadd['arms']['purchase_popular_fill']
            or result['purchase_popular'] != category['arms']['popular_fill']
            or result['coadd_fill'] != coadd['arms']['purchase_then_coadd_then_popular']
            or result['category_fill'] != category['arms']['category_fill']):
        raise ValueError('An archived roster, opportunity, target, source, rank or arm score differs')
    for band, stats in summary['by_original_direct_purchase_list'].items():
        old = coadd['by_original_direct_purchase_list'][band]
        if (stats['all_opportunities'] != old['changes']['all_opportunities']['queries']
                or stats['all_opportunity_visitors'] != old['all_opportunity_visitors']
                or stats['paired']['purchase_popular_to_coadd_fill'] != old['paired']
                or stats['paired']['purchase_popular_to_category_fill'] != category['paired_by_original_direct_list'][band]):
            raise ValueError('An archived population or paired result differs')


def study_month(db, month, coadd_reference):
    role, start, end = MONTHS[month]
    window = (TRAIN_START, start)
    archive_path = (JULY if month == '2015-07' else AUGUST)['purchase']
    archive = json.loads(archive_path.read_bytes())
    buy_training, _ = purchase.build_baskets(purchase.purchase_rows(db, 'train', window=window))
    neighbors, popular_order, _ = purchase.build_lists(buy_training)
    cart_neighbors = cart.build_model(cart.activity_rows(db, 'train', *window)).neighbors
    popular, by_category, fit = training_lists(db, 'purchase', window)
    if fit != archive['training']:
        raise ValueError('Purchase popularity or month-start candidate category differs')
    events = purchase.purchase_rows(db, role, window=(start, end))
    baskets, _ = purchase.build_baskets(events)
    clocks = {}
    for visitor, transaction, _, when in events:
        key = int(visitor), int(transaction)
        clocks[key] = min(clocks.get(key, when), when)
    original_rows = sha256()
    opportunities = purchase_opportunities(baskets, neighbors, popular_order)
    comparison = Comparison()
    for key, targets, original, _ in ranked_basket_rows(opportunities, 'cobuy', original_rows, sha256()):
        seed, when = str(key[2]), clocks[key[:2]]
        coadd, direct, _ = fill_with_coadd(seed, original, cart_neighbors.get(seed, ()))
        category = category_as_of(db, seed, when)[0] if direct < TOP_K else None
        category_slots, _ = category_ranking(seed, original, 'cobuy', popular, by_category.get(category, ()))
        comparison.add(key, when, targets, category, direct,
                       {'purchase_popular': original, 'coadd_fill': coadd, 'category_fill': category_slots})
    summary = comparison.report()
    verify_archive(summary, original_rows.hexdigest(), coadd_reference, archive)
    return {'training_utc_ms_start_inclusive_end_exclusive': list(window),
            'development_utc_ms_start_inclusive_end_exclusive': [start, end],
            'archived_category_report': archive_path.relative_to(ROOT).as_posix(),
            'original_opportunities_targets_rankings_sha256': original_rows.hexdigest(), **summary}


def study():
    coadd = json.loads(COADD_REPORT.read_bytes())['months']
    uri = (ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        months = {month: study_month(db, month, coadd[month]) for month in MONTHS}
    return {'role': 'Retrospective July and August same-transaction development cohorts',
            'archived_coadd_report': COADD_REPORT.relative_to(ROOT).as_posix(),
            'comparison': 'Each list keeps the direct purchase prefix, excludes the seed and duplicates, and fills ten places. The baseline then uses purchase popularity. The cart candidate first takes frozen direct cart pairs. The category candidate first uses training purchase popularity in the seed category known strictly before the earliest event of the transaction. Candidate product categories are frozen at month start.',
            'query': 'Each distinct product per visitor and transaction is one opportunity. Single-item baskets only count for coverage. All other items in a multi-item transaction form one unordered target set per seed.',
            'comparisons': 'Candidate minus baseline, with the arrow pointing to the candidate. The direct contrast measures coadd minus category. Bootstrap resamples visitors in numeric order with replacement 2,000 times and retains all queries of each sampled visitor. The both-missed outcomes count scored queries only.',
            'verification': 'Both previously published reports must reproduce their all-query item/source/target fingerprints, full arm aggregates and all monthly paired statistics by original direct-purchase band.',
            'months': months, 'formal_acceptance': 'pending independent roster', 'formal_scored_queries': 0,
            'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
            'limits': 'Baskets supply unordered historical co-purchase evidence. No recommendation impressions, experimental traffic, revenue attribution or independent acceptance outcomes.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Same-transaction fallback comparison differs from the published report')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, row in result['months'].items():
        pair = row['by_original_direct_purchase_list']['all']['paired']['category_fill_to_coadd_fill']
        print(month, pair['scored_queries'], pair['candidate_only_gained'], pair['baseline_only_lost'], pair['net_hits'])


if __name__ == '__main__':
    main()
