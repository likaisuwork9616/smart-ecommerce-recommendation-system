"""Measure category-level reach on three-list misses using only the frozen monthly purchase catalog."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from itertools import combinations, groupby
import json
from operator import itemgetter
import sqlite3

from scripts import evaluate_purchase_baskets as purchase
from scripts.audit_purchase_fallback_misses import OUTPUT as MISSES, PERIODS, pair_key, pre_month_training
from scripts.evaluate_basket_category_fill import category_ranking, training_lists
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_product_view_next_cart import TRAIN_START
from scripts.evaluate_purchase_coadd_fallback import fill_with_coadd
from scripts.verify_recommendation_acceptance_august import purchase_opportunities, ranked_basket_rows


OUTPUT = ROOT / 'reports/mainline/recommendation_purchase_category_pair_reach_20261201.json'
MIN_USERS = 2
REASONS = ('unknown_seed', 'no_purchased_target', 'no_known_target_category', 'neither', 'same_only', 'cross_only', 'both')


def category_votes(baskets, training_categories):
    votes = Counter()
    for _, orders in groupby(baskets, itemgetter(0)):
        visitor_pairs = set()
        for _, _, items in orders:
            categories = Counter(training_categories[item] for item in set(items) if training_categories[item] is not None)
            visitor_pairs.update(pair_key(a, b) for a, b in combinations(categories, 2))
            # A self-edge needs two distinct products from that category in one transaction.
            visitor_pairs.update((category, category) for category, n in categories.items() if n >= 2)
        votes.update(visitor_pairs)
    return votes


def flags_for_targets(seed_category, evidence):
    eligible = [row for row in evidence if row[2] is not None]
    same = seed_category is not None and any(row[2] == seed_category for row in eligible)
    supported_same = same and any(row[2] == seed_category and row[3] >= MIN_USERS for row in eligible)
    cross = seed_category is not None and any(row[2] != seed_category and row[3] >= MIN_USERS for row in eligible)
    if seed_category is None:
        reason = 'unknown_seed'
    elif not any(row[1] for row in evidence):
        reason = 'no_purchased_target'
    elif not eligible:
        reason = 'no_known_target_category'
    elif same:
        reason = 'both' if cross else 'same_only'
    else:
        reason = 'cross_only' if cross else 'neither'
    return reason, same, supported_same, cross


class CategoryReach:
    def __init__(self, training_categories, votes):
        self.training_categories = training_categories
        self.votes = votes
        self.visitors = defaultdict(set)
        self.counts = Counter()
        self.flags = Counter()
        self.inventory = Counter()
        self.signature = sha256()

    def add(self, key, when, seed_category, targets):
        if not targets:
            raise ValueError('The frozen missed query requires other items')
        evidence = []
        for item in sorted(targets, key=int):
            in_training = item in self.training_categories
            target_category = self.training_categories.get(item)
            support = (self.votes[pair_key(seed_category, target_category)]
                       if target_category is not None and seed_category is not None else 0)
            evidence.append([item, in_training, target_category, support])
        digest_row(self.signature, [key, when, seed_category, evidence])
        reason, same, supported_same, cross = flags_for_targets(seed_category, evidence)
        self.counts[reason] += 1
        self.visitors[reason].add(key[0])
        self.flags[same, supported_same, cross] += 1
        purchased = any(row[1] for row in evidence)
        eligible = any(row[2] is not None for row in evidence)
        self.inventory.update({'known_seed_category': seed_category is not None, 'has_training_purchase_target': purchased,
                               'has_eligible_target_regardless_of_seed': eligible,
                               'known_seed_and_eligible_target': seed_category is not None and eligible})

    def report(self):
        misses = self.counts.total()
        available = self.inventory['known_seed_and_eligible_target']

        def summary(n):
            return {'queries': n, 'share_of_triple_misses': n / misses if misses else None,
                    'share_among_known_seed_and_eligible_target': n / available if available else None}

        same = sum(n for (s, _, _), n in self.flags.items() if s)
        strong = sum(n for (_, s, _), n in self.flags.items() if s)
        cross = sum(n for (_, _, c), n in self.flags.items() if c)
        observed_both = self.flags[True, True, True]
        return {'triple_miss_queries': misses, 'distinct_triple_miss_visitors': len(set().union(*self.visitors.values())),
                'eligibility_query_counts': {k: self.inventory[k] for k in ('known_seed_category',
                                             'has_training_purchase_target', 'has_eligible_target_regardless_of_seed',
                                             'known_seed_and_eligible_target')},
                'exclusive_reasons': {k: {'queries': self.counts[k], 'distinct_visitors': len(self.visitors[k]),
                                          'share_of_all_misses': self.counts[k] / misses if misses else None} for k in REASONS},
                'links': {key: summary(n) for key, n in (
                    ('same_category_without_support_requirement', same), ('same_category_with_two_visitor_self_pair', strong),
                    ('cross_category_with_two_visitors', cross), ('same_and_supported_cross', self.counts['both']),
                    ('at_least_same_or_supported_cross', same + cross - self.counts['both']),
                    ('supported_cross_without_same', self.counts['cross_only']),
                    ('supported_same_and_supported_cross', observed_both),
                    ('supported_same_or_supported_cross', strong + cross - observed_both))},
                'query_target_category_and_support_sha256': self.signature.hexdigest()}


def study_month(db, month, previous):
    role, start, end = PERIODS[month]
    window = (TRAIN_START, start)
    audit, popularity, _, _ = pre_month_training(db, start)
    training_baskets, _ = purchase.build_baskets(purchase.purchase_rows(db, 'train', window=window))
    categories = {item: category_as_of(db, item, start)[0] for item in popularity}
    votes = category_votes(training_baskets, categories)
    digest = sha256()
    for (left, right), count in sorted(votes.items(), key=lambda x: (int(x[0][0]), int(x[0][1]))):
        digest_row(digest, [left, right, count])
    study = CategoryReach(categories, votes)
    prefix, by_category, _ = training_lists(db, 'purchase', window)
    events = purchase.purchase_rows(db, role, window=(start, end))
    dev, _ = purchase.build_baskets(events)
    clocks = {}
    for visitor, transaction, _, t in events:
        key = int(visitor), int(transaction)
        clocks[key] = min(clocks.get(key, t), t)
    listings_sha = sha256()
    rows = purchase_opportunities(dev, audit.buy_neighbors, popularity)
    for key, targets, original, _ in ranked_basket_rows(rows, 'cobuy', sha256(), sha256()):
        when, seed = clocks[key[:2]], str(key[2])
        coadd, direct, _ = fill_with_coadd(seed, original, audit.cart_neighbors.get(seed, ()))
        old_category = category_as_of(db, seed, when)[0] if direct < TOP_K else None
        old_category_slots, _ = category_ranking(seed, original, 'cobuy', prefix, by_category.get(old_category, ()))
        digest_row(listings_sha, [key, when, sorted(targets or (), key=int), old_category, original, coadd, old_category_slots])
        if targets and all(targets.isdisjoint(i for i, _ in slots) for slots in (original, coadd, old_category_slots)):
            audit.add(key, targets)
            # The old fallback skipped its lookup for a full direct list. This reach audit needs the real seed category.
            seed_category = old_category if direct < TOP_K else category_as_of(db, seed, when)[0]
            study.add(key, when, seed_category, targets)
    result = study.report()
    if (listings_sha.hexdigest() != previous['joint_slots_sources_and_targets_sha256']
            or audit.digest.hexdigest() != previous['triple_miss_evidence_sha256']
            or result['triple_miss_queries'] != previous['triple_miss_queries']
            or result['distinct_triple_miss_visitors'] != previous['triple_miss_visitors']
            or result['eligibility_query_counts']['has_training_purchase_target'] !=
               previous['by_highest_pre_month_evidence']['purchased']['queries']):
        raise ValueError('The frozen triple misses, training purchase catalog or rankings differ')
    return {'training_utc_ms_start_inclusive_end_exclusive': list(window),
            'development_utc_ms_start_inclusive_end_exclusive': [start, end], 'scorable_queries': previous['scorable_queries'],
            'source_triple_miss_sha256': audit.digest.hexdigest(), 'frozen_three_list_sha256': listings_sha.hexdigest(),
            'fit': {'known_category_purchased_products': sum(c is not None for c in categories.values()),
                    'distinct_training_purchase_products':len(categories), 'all_observed_category_pairs':len(votes),
                    'qualified_category_pairs':sum(n>=MIN_USERS for n in votes.values()),
                    'qualified_same_category_pairs':sum(a==b and n>=MIN_USERS for (a,b),n in votes.items()),
                    'qualified_cross_category_pairs':sum(a!=b and n>=MIN_USERS for (a,b),n in votes.items()),
                    'all_observed_pairs_and_distinct_support_sha256':digest.hexdigest()}, **result}


def study():
    previous = json.loads(MISSES.read_bytes())['months']
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        months = {m: study_month(db, m, previous[m]) for m in PERIODS}
    return {'role':'Category-pair reach among the frozen June through August same-transaction development misses',
            'source_report':MISSES.relative_to(ROOT).as_posix(),
            'time_and_catalog':'At model fit, take the latest category strictly before month start for each training purchase product. This frozen category dictionary labels distinct products in all pre-month training transactions and any evaluation target. At query time only the seed uses its latest category strictly before the earliest transaction timestamp. Missing, invalid and orphan categories remain unknown.',
            'pairs':'An undirected category pair requires two distinct products in one training visitor-transaction group. Each visitor supports a pair at most once across all orders. A self-pair requires two distinct products of that category and also needs at least two visitors to qualify.',
            'denominator':'Each triple-missed seed and its entire set of other purchased products count once. Known seed and eligible target means at least one target both purchased in training and assigned a known month-start category. Missing seed takes priority in the exclusive partition. Marginal eligibility counts also include queries lacking a seed category.',
            'reach':'Unrestricted same-category reach matches the existing category candidate before ranking/truncation. Supported cross-category reach needs at least two distinct training visitors. A transaction with several other products can meet both. Supported self-pair reach is also reported independently.',
            'months':months,'limits':'Reach only tests whether a training-catalog product with the true category could be linked. It does not measure top-ten hits, precision, exposure, incremental orders or revenue.',
            'new_rankings':0,'formal_scored_queries':0,'reserved_test':'locked','reserved_test_ranked_queries':0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Purchase category reach differs from the published report')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n', encoding='utf-8', newline='\n')
    for month, row in result['months'].items():
        print(month, row['triple_miss_queries'], {k: v['queries'] for k, v in row['exclusive_reasons'].items()})


if __name__ == '__main__':
    main()
