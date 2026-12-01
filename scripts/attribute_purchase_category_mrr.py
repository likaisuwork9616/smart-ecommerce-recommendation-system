"""Attribute the July/August purchase category-fill MRR changes to exact first-rank transitions."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json

from scripts import evaluate_basket_category_fill as august
from scripts import evaluate_july_basket_category_fill as july
from scripts.evaluate_cart_recommendations import ROOT, digest_row
from scripts.score_recommendation_acceptance import RECIPROCAL_SCALE


OUTPUT = ROOT / 'reports/mainline/recommendation_purchase_category_mrr_attribution_20261201.json'
OUTCOMES = ('gained', 'lost', 'earlier', 'later', 'same_rank_hit', 'both_miss')
WEIGHTS = ('gained_hits', 'lost_hits', 'positive_reciprocal_units', 'negative_reciprocal_units')


def rank_outcome(before, after):
    if before is None:
        return 'both_miss' if after is None else 'gained'
    if after is None:
        return 'lost'
    if before == after:
        return 'same_rank_hit'
    return 'earlier' if after < before else 'later'


def reciprocal_units(rank):
    return RECIPROCAL_SCALE // rank if rank is not None else 0


def weight_concentration(values):
    weights = sorted((value for value in values if value), reverse=True)
    total = sum(weights)
    accumulated = 0
    half = None
    for count, weight in enumerate(weights, 1):
        accumulated += weight
        if 2 * accumulated >= total:
            half = count
            break
    top = {}
    for k in (1, 3, 5, 10):
        summed = sum(weights[:k])
        top[str(k)] = {'weight': summed, 'share': summed / total if total else None}
    return {'contributors': len(weights), 'total_weight': total, 'contributors_covering_half': half, 'top': top}


class PurchaseAttribution:
    def __init__(self):
        self.transitions = Counter()
        self.groups = {unit: defaultdict(Counter) for unit in ('visitor', 'visitor_transaction', 'seed_product')}
        self.digest = hashlib.sha256()

    def observe(self, key, _targets, _original, _candidate, before, after):
        self.transitions[before, after] += 1
        gain = reciprocal_units(after) - reciprocal_units(before)
        digest_row(self.digest, [key, before, after, gain])
        visitor, transaction, seed = key
        for unit, entity in (('visitor', visitor), ('visitor_transaction', (visitor, transaction)), ('seed_product', seed)):
            weights = self.groups[unit][entity]
            weights['gained_hits'] += before is None and after is not None
            weights['lost_hits'] += before is not None and after is None
            weights['positive_reciprocal_units'] += max(gain, 0)
            weights['negative_reciprocal_units'] += max(-gain, 0)

    def report(self, source):
        n = self.transitions.total()
        denominator = n * RECIPROCAL_SCALE
        counts, units = Counter(), Counter()
        changes = []
        for (before, after), count in sorted(self.transitions.items(), key=lambda pair: tuple(k or 0 for k in pair[0])):
            outcome = rank_outcome(before, after)
            delta = count * (reciprocal_units(after) - reciprocal_units(before))
            changes.append({'before': before, 'after': after, 'queries': count, 'net_reciprocal_units': delta})
            counts[outcome] += count
            units[outcome] += delta
        net = units.total()
        for name, outcome in (('gain', 'gained'), ('loss', 'lost'), ('earlier', 'earlier'), ('later', 'later'),
                              ('same', 'same_rank_hit'), ('both_miss', 'both_miss')):
            if source['rank_changes']['paired_first_hit_changes'][name] != counts[outcome]:
                raise ValueError('Purchase first-hit transitions disagree with the original paired report')
        arms = source['arms']
        expected = sum((new - old) * reciprocal_units(rank) for rank, (old, new) in enumerate(
            zip(arms['popular_fill']['first_hit_counts_rank_1_to_10'], arms['category_fill']['first_hit_counts_rank_1_to_10'],
                strict=True), 1))
        if expected != net or n != source['scorable_queries']:
            raise ValueError('Integer rank attribution does not reproduce the published MRR and denominator')
        concentration = {}
        for unit, entities in self.groups.items():
            metrics = {key: weight_concentration(weights[key] for weights in entities.values()) for key in WEIGHTS}
            net_by_entity = [w['positive_reciprocal_units'] - w['negative_reciprocal_units'] for w in entities.values()]
            if sum(net_by_entity) != net:
                raise ValueError(f'{unit} contributions do not sum to the overall change')
            remaining = [net - delta for delta in net_by_entity]
            concentration[unit] = {
                'entities': len(entities), **metrics,
                'net_units_after_removing_one_entity_min_max': [min(remaining), max(remaining)] if remaining else None,
                'entities_whose_removal_reverses_net_sign': sum(net * value < 0 for value in remaining),
            }
        return {
            'queries': n, 'reciprocal_scale': RECIPROCAL_SCALE, 'common_mrr_denominator': denominator,
            'net_reciprocal_units': net, 'mrr_at_10_delta': net / denominator if n else None,
            'by_outcome': {key: {'queries': counts[key], 'net_reciprocal_units': units[key],
                                 'contribution_to_overall_mrr_delta': units[key] / denominator if n else None}
                           for key in OUTCOMES},
            'first_rank_transitions': changes, 'concentration': concentration,
            'query_rank_transition_sha256': self.digest.hexdigest(),
        }


def study():
    months = {}
    for month, module in (('2015-07', july), ('2015-08', august)):
        path = module.OUTPUTS['purchase']
        source = json.loads(path.read_bytes())
        audit = PurchaseAttribution()
        if module.study('purchase', on_scorable=audit.observe) != source:
            raise ValueError(f'{month} frozen purchase-category rankings or targets changed during replay')
        months[month] = {'reference': path.relative_to(ROOT).as_posix(), **audit.report(source)}
    return {
        'role': 'July and August retrospective purchase rank attribution with the original fixed recommendation lists',
        'rules': {
            'units': 'Each scorable seed in a transaction contributes new reciprocal rank minus old reciprocal rank; a miss contributes zero. At ranks 1–10 all reciprocals are exact integer multiples of 1/2520. All outcome contributions use the same monthly query denominator.',
            'concentration': 'Positive and negative units are separate absolute-weight distributions, including gained/lost and earlier/later hits. Group by visitor, visitor and transaction together, or current seed product. Also count gained/lost queries separately. No identifiers are published.',
            'removals': 'Subtract each individual entity’s signed contribution from the monthly net. The sign is unchanged by a positive remaining query denominator. Only strict reversals count.',
        },
        'months': months, 'formal_acceptance': 'pending independent roster', 'formal_scored_queries': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Recomputed purchase MRR attribution differs from the published report')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print({month: row['net_reciprocal_units'] for month, row in result['months'].items()})


if __name__ == '__main__':
    main()
