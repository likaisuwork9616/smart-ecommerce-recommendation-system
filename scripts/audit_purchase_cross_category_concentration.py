"""Attribute changed purchase hits to one visitor, one first-hit product, and its pre-month category."""
import argparse
from collections import Counter
from hashlib import sha256
import json

from scripts import evaluate_purchase_category_to_item as scoring
from scripts.evaluate_cart_recommendations import ROOT, digest_row


OUTPUT = ROOT / 'reports/mainline/recommendation_purchase_cross_category_concentration_20261201.json'
DIMENSIONS = ('visitor', 'first_hit_product', 'first_hit_product_category')


def concentration(counts):
    frequencies = sorted(counts.values(), reverse=True)
    total = sum(frequencies)
    result = {'attributed_queries': total, 'distinct_groups': len(counts)}
    for size in (1, 3):
        values = frequencies[:size]
        result['top_' + str(size)] = {
            'groups_counted': len(values), 'queries': sum(values), 'share': sum(values) / total if total else None,
            'groups_tied_at_last_included_count': frequencies.count(values[-1]) if values else 0}
    return result


def remove_one(gains, losses):
    if not gains:
        return None
    peak = max(gains.values())
    leaders = [key for key in gains if gains[key] == peak]
    low, high = min(losses[key] for key in leaders), max(losses[key] for key in leaders)
    total_gains, total_losses = gains.total(), losses.total()
    net = total_gains - total_losses
    return {'max_gains_by_one_group': peak, 'number_tied_at_max_gains': len(leaders),
            'selected_group_gains': peak, 'selected_group_losses': low,
            'remaining_gains': total_gains - peak, 'remaining_losses': total_losses - low,
            'remaining_net': net - peak + low,
            'remaining_net_range_over_gross_gain_ties': [net - peak + low, net - peak + high],
            'remaining_net_if_largest_net_contributor_removed': net - max(gains[k] - losses[k] for k in gains)}


class Month:
    def __init__(self):
        self.query_keys = set()
        self.visitors = set()
        self.outcomes = Counter()
        self.attribution = {side: {key: Counter() for key in DIMENSIONS} for side in ('gain', 'loss')}
        self.sources = {'gain': Counter(), 'loss': Counter()}
        self.popular_ranks = {}
        self.signature = sha256()

    def observe(self, *, key, targets, training_categories, training_popular, baseline, candidate, old, new, **unused):
        key = tuple(key)
        if not targets or key in self.query_keys:
            raise ValueError('Expected one observation per unique scorable visitor/transaction/seed')
        self.query_keys.add(key)
        visitor = key[0]
        self.visitors.add(visitor)
        before = next((i for i, (item, _) in enumerate(baseline, 1) if item in targets), None)
        after = next((i for i, (item, _) in enumerate(candidate, 1) if item in targets), None)
        if (old, new) != (before, after):
            raise ValueError('The reported first hit differs from the full ordered list or actual targets')
        if not self.popular_ranks:
            self.popular_ranks = {item: rank for rank, item in enumerate(training_popular, 1)}
            if len(self.popular_ranks) != len(training_popular) or self.popular_ranks.keys() != training_categories.keys():
                raise ValueError('Training popularity and the frozen category catalog must cover the same items')
        side, product, category = None, None, None
        if old is None and new is not None:
            side, (product, source) = 'gain', candidate[new - 1]
        elif old is not None and new is None:
            side, (product, source) = 'loss', baseline[old - 1]
        if side:
            category = training_categories[product]  # Unknown category remains a counted group.
            for dimension, group in zip(DIMENSIONS, (visitor, product, category), strict=True):
                self.attribution[side][dimension][group] += 1
            self.sources[side][source] += 1
        outcome = side or ('both_hit' if old is not None else 'both_missed')
        self.outcomes[outcome] += 1
        digest_row(self.signature, [key, old, new, outcome, product, category])

    def report(self, archive):
        paired = archive['paired']
        expected = {'gain': paired['candidate_only_gained'], 'loss': paired['baseline_only_lost'],
                    'both_hit': paired['both_hit'], 'both_missed': paired['both_missed']}
        old_sources = archive['cross_category_usage']
        if (any(self.outcomes[k] != n for k, n in expected.items())
                or len(self.visitors) != archive['scorable_visitors'] or len(self.query_keys) != archive['scorable_queries']
                or self.sources['gain'] != old_sources['gains_by_first_candidate_hit_source']
                or self.sources['loss'] != old_sources['losses_by_first_baseline_hit_source']):
            raise ValueError('Attribution does not reconstruct the original four outcomes, roster or hit sources')
        sides = {}
        for side, dimensions in self.attribution.items():
            if any(counts.total() != expected[side] for counts in dimensions.values()):
                raise ValueError('Gains or losses did not partition into one group per attribution dimension')
            products = dimensions['first_hit_product']
            hot = {f'top_{k}': sum(n for item, n in products.items() if self.popular_ranks[item] <= k)
                   for k in (1, 10, 100)}
            peak = max(products.values(), default=0)
            leader_ranks = [self.popular_ranks[item] for item, n in products.items() if n == peak]
            sides[side] = {dimension: concentration(counts) for dimension, counts in dimensions.items()}
            sides[side].update({'unknown_category_queries': dimensions['first_hit_product_category'][None],
                                'first_hit_source': dict(sorted(self.sources[side].items())),
                                'queries_by_first_product_training_purchase_popularity': hot,
                                'training_popularity_rank_range_of_most_attributed_products':
                                [min(leader_ranks), max(leader_ranks)] if leader_ranks else None})
        gains, losses = self.attribution['gain'], self.attribution['loss']
        g, l = gains['visitor'], losses['visitor']
        positive = sum(g[v] > l[v] for v in self.visitors)
        negative = sum(g[v] < l[v] for v in self.visitors)
        tied = len(self.visitors) - positive - negative
        unavailable = archive['all_opportunity_visitors'] - len(self.visitors)
        return {'scorable_queries': len(self.query_keys), 'scorable_visitors': len(self.visitors),
                'all_opportunity_visitors': archive['all_opportunity_visitors'], 'gains': g.total(), 'losses': l.total(),
                'net_hits': g.total() - l.total(), 'visitor_net_hit_outcomes': {
                    'more_hits': positive, 'fewer_hits': negative, 'same_hits_among_scorable': tied,
                    'same_hits_with_gains_and_losses': sum(g[v] == l[v] > 0 for v in self.visitors),
                    'coverage_only_visitors_without_other_items': unavailable,
                    'zero_observed_difference_including_coverage_only': tied + unavailable},
                'attribution': sides,
                'remove_one_max_gain_group': {d: remove_one(gains[d], losses[d]) for d in DIMENSIONS},
                'verified_original_pair_rows_sha256': archive['category_baseline_and_cross_candidate_slots_sources_targets_sha256'],
                'verified_pre_month_purchase_counts_and_categories_sha256': archive['frozen_purchase_counts_and_categories_sha256'],
                'scorable_first_hit_attribution_sha256': self.signature.hexdigest()}


def study():
    months = {}
    def callback(month):
        months[month] = Month()
        return months[month].observe

    frozen = json.loads(scoring.OUTPUT.read_bytes())
    if scoring.study(observer_factory=callback) != frozen:
        raise ValueError('Complete reconstructed frozen ranking, coverage, fit or development scores differ')
    return {'source': scoring.OUTPUT.relative_to(ROOT).as_posix(), 'fixed_spec': scoring.SPEC,
            'unit': 'One scorable visitor/transaction/seed query. Attribute a gained hit to the first actual other item '
                    'in the candidate, a lost hit to the first in the baseline. A multi-target query counts once. '
                    'Both hit and both missed contribute zero net hits for that visitor.',
            'categories': 'Use the target product category frozen strictly before month start. An unknown category is '
                          'a separate group. Popularity is the existing training purchase order ranked by basket count.',
            'ranking_of_groups': 'Count the largest one or three groups in each dimension and side separately. A tie at '
                                 'the cutoff leaves the summed count unchanged. No item, visitor or category IDs are published.',
            'remove_one': 'Among maximum gross-gain groups select one with the fewest own losses, giving the least remaining '
                          'net. Remove that same group’s gains AND losses. Also give the range over all tied leaders, '
                          'and remaining net when instead removing the largest net contributor.',
            'months': {m: a.report(frozen['months'][m]) for m, a in months.items()},
            'limitations': 'This is a breakdown of existing same-transaction development hits. An order with one item has '
                           'no other target. Retrospective recovery does not measure actual recommendation exposure or sales.',
            'new_ranking_policies': 0, 'formal_scored_queries': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = study()
    if args.check:
        if data != json.loads(OUTPUT.read_bytes()):
            raise ValueError('Published concentration results differ')
    else:
        OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for m, row in data['months'].items():
        print(m, row['gains'], row['losses'], row['visitor_net_hit_outcomes'])


if __name__ == '__main__':
    main()
