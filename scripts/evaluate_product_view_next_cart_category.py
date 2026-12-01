"""Test the frozen product-page category fill against other items in the first observed later cart."""
import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import sqlite3

from scripts.basket_demo_model import CART_REPORT
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of, training_catalog
from scripts.evaluate_product_view_next_cart import MONTHS, OUTPUT as JOURNEY, TRAIN_START, evaluate_month
from scripts.evaluate_single_product_category_fill import (
    OUTPUT as POLICY, PairedQueries, QueryGroup, category_policies,
)


OUTPUT = ROOT / 'reports/mainline/recommendation_product_view_next_cart_category_20261201.json'
COMPARISONS = {'category_vs_original_c1': 0, 'category_vs_global_on_cold': 1}
SCOPES = ('all', 'cold', 'warm')


class CartOutcomeAudit:
    def __init__(self, catalog, popular, by_category, category_lookup, direct_count):
        self.catalog = catalog
        self.popular = popular
        self.by_category = by_category
        self.category_lookup = category_lookup
        self.direct_count = lru_cache(maxsize=None)(direct_count)
        self.anchors = Counter()
        self.groups = {scope: QueryGroup() for scope in SCOPES}
        self.pairs = {key: {scope: PairedQueries() for scope in SCOPES} for key in COMPARISONS}
        self.fingerprint = hashlib.sha256()

    def observe(self, visitor, first, seed, targets, original_lists):
        cold = seed not in self.catalog
        scope = 'cold' if cold else 'warm'
        self.anchors[scope] += 1
        if not targets:
            return
        original = original_lists(seed)[0]
        if bool(original) == cold:
            raise ValueError('Original C1 list coverage differs from the frozen browse catalog')
        direct = 0 if cold else self.direct_count(seed)
        category = self.category_lookup(seed, first) if direct < TOP_K else None
        listings, seats = category_policies(seed, original, direct, category, self.popular, self.by_category)
        if any(len(items) != TOP_K or len(set(items)) != TOP_K for items in listings[1:]):
            raise ValueError('Expected full distinct fallback lists for eligible cart targets')
        ranks = tuple(first_hit(items, targets) for items in listings)
        digest_row(self.fingerprint, [visitor, first, seed, sorted(targets, key=int), direct, category,
                                      *listings[1:], seats, ranks])
        for group in ('all', scope):
            self.groups[group].add(visitor, listings, ranks, direct, category, seats, cold)
            for key, base in COMPARISONS.items():
                self.pairs[key][group].add(visitor, ranks[base], ranks[3], listings[base] != listings[3])

    def report(self, reference):
        scopes = {scope: group.report() for scope, group in self.groups.items()}
        scored = reference['with_other_cart_items']
        baseline = scopes['all']['arms']['original_c1']
        if (self.anchors.total() != reference['all_eligible']['visitors']
                or self.anchors['cold'] != reference['all_eligible']['seed_outside_browse_catalog']
                or scopes['all']['queries'] != scored['visitors']
                or scopes['cold']['queries'] != scored['seed_outside_browse_catalog']
                or scopes['all']['distinct_visitors'] != scored['visitors']
                or baseline['hits'] != scored['arms']['browse']['hits']
                or baseline['with_ten'] != scored['arms']['browse']['with_recommendations']
                or baseline['mrr_at_10'] != scored['arms']['browse']['mrr_at_10']):
            raise ValueError('Cross-intent category evaluation differs from the frozen next-cart cohort or C1 ranks')
        for scope, total in (('all', self.anchors.total()), ('cold', self.anchors['cold']), ('warm', self.anchors['warm'])):
            scopes[scope]['all_eligible_anchors'] = total
            scopes[scope]['anchors_without_other_cart_target'] = total - scopes[scope]['queries']
        comparisons = {key: {scope: pair.report() for scope, pair in groups.items()} for key, groups in self.pairs.items()}
        return {'eligible_anchor_and_first_cart_sha256': reference['eligible_anchor_and_first_cart_sha256'],
                'original_scored_targets_and_rankings_sha256': reference['scored_targets_and_rankings_sha256'],
                'category_rankings_targets_and_sources_sha256': self.fingerprint.hexdigest(),
                'first_view_partition': reference['visitors'], 'scopes': scopes, 'comparisons': comparisons}


def study():
    journeys = json.loads(JOURNEY.read_bytes())['months']
    policies = json.loads(POLICY.read_bytes())['months']
    cart_reference = json.loads((ROOT / CART_REPORT).read_bytes())
    months = {}
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        for month, (_, start, _) in MONTHS.items():
            categories, popular, category_items, training = training_catalog(db, (TRAIN_START, start))
            if training != policies[month]['training']:
                raise ValueError('Category ranking or catalog differs from the published product-page policy')
            audit = None

            def observer(scored_month, source, catalog, direct_count):
                nonlocal audit
                if month != scored_month or categories.keys() != catalog:
                    raise ValueError('C1 and the category fallback must share their monthly training catalog')
                audit = CartOutcomeAudit(catalog, popular, category_items,
                                         lambda seed, at: category_as_of(source, seed, at)[0], direct_count)
                return audit.observe

            replay = evaluate_month(db, month, cart_reference, timed_observer_factory=observer)
            if replay != journeys[month]:
                raise ValueError(f'{month} anchor, target, rankings or scores differ from the next-cart reference')
            months[month] = {'windows_ms': replay['utc_windows_ms_start_inclusive_end_exclusive'],
                             'frozen_training_category_sha256': training['ranked_items_views_and_categories_sha256'],
                             **audit.report(replay)}
    return {
        'role': 'July and August 2015 retrospective cross-intent development backtest',
        'product_page_rule': POLICY.relative_to(ROOT).as_posix(), 'next_cart_reference': JOURNEY.relative_to(ROOT).as_posix(),
        'rules': {
            'cohort': 'All eligible first monthly single-view anchors with 30 minutes observable under the published next-cart protocol. Only a strictly later first cart basket containing another item supplies a target. Score its entire other-item set. Anchors without such a label are counted separately.',
            'rankings': 'Reuse the exact four frozen single-product category policies and first-hit seat sources. The original C1 is unavailable for cold seeds. The global-on-cold arm has the same full-list coverage as category-on-cold-and-warm and preserves original C1 on warm seeds.',
            'time': 'Use the actual first-view timestamp from the frozen next-cart stream. Candidate categories and training popularity are frozen before the month; query item category uses the latest valid state strictly before this view under the product-page policy.',
            'uncertainty': 'Each labelled visitor contributes one paired observation in its month and scope. Resample visitors 2,000 times for hit-rate difference and exact reciprocal-rank difference.',
        },
        'months': months,
        'limits': 'Matches to observed other-item carts are not exposure, incremental cart conversion or purchase outcomes.',
        'formal_acceptance': 'pending independent roster', 'formal_scored_visitors': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Cross-intent category results differ from the published report')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, result in report['months'].items():
        print(month, {key: groups['all']['net_hits'] for key, groups in result['comparisons'].items()})


if __name__ == '__main__':
    main()
