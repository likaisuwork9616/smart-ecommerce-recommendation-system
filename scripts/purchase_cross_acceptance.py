"""Paired scoring for the existing purchase page and its fixed cross-category candidate."""
from fractions import Fraction
from hashlib import sha256
import json

from scripts.evaluate_cart_recommendations import ROOT, TOP_K, digest_row
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.score_home_first_view_acceptance import BOOTSTRAP
from scripts.score_recommendation_acceptance import Arm, RECIPROCAL_SCALE


POLICY_FILE = ROOT / 'reports/mainline/purchase_cross_served_policy_20261201.json'
POLICY_COMMIT = 'c483ae64742748d4013fce6e6fd0d12da1d14c57'
POLICY_SHA256 = '47933c6de1a8395620a1586302e665b3151e2e02329f95012d7380b35764ac91'


def load_policy():
    raw = POLICY_FILE.read_bytes().replace(b'\r\n', b'\n')
    if sha256(raw).hexdigest() != POLICY_SHA256:
        raise ValueError('Published purchase acceptance policy changed')
    policy = json.loads(raw)
    if policy['top_k'] != TOP_K or any(policy['bootstrap'][key] != BOOTSTRAP[key]
                                       for key in ('replicates', 'seed', 'percentiles', 'quantile_method')):
        raise ValueError('Bootstrap or top-ten implementation differs from the fixed policy')
    return policy


def reciprocal_units(summary):
    return sum(n * (RECIPROCAL_SCALE // rank)
               for rank, n in enumerate(summary['first_hit_counts_rank_1_to_10'], 1))


def decision(group, policy):
    """Use integer counts for policy boundaries. The CI is kept at its computed precision."""
    opportunities, scored = group['opportunities'], group['paired']['scored_queries']
    old, new = group['baseline'], group['candidate']
    ci = group['paired']['visitor_bootstrap']
    min_full = Fraction(str(policy['minimum_full_ten_rate_each_arm']))
    full = (all(Fraction(arm['with_ten'], opportunities) >= min_full for arm in (old, new))
            if opportunities else None)
    gates = {'both_arms_full_ten': full, 'hit_at_10_gain': None, 'positive_hit_interval': None,
             'mrr_gain': None, 'rank_one_noninferior': None}
    if scored:
        gates['hit_at_10_gain'] = Fraction(new['hit_queries'] - old['hit_queries'], scored) >= Fraction(policy['minimum_hit_rate_delta'])
        gates['mrr_gain'] = (Fraction(reciprocal_units(new) - reciprocal_units(old), scored * RECIPROCAL_SCALE)
                             >= Fraction(policy['minimum_mrr_delta']))
        gates['rank_one_noninferior'] = new['rank_one_hits'] - old['rank_one_hits'] >= policy['minimum_rank_one_net_hits']
    if ci is not None:
        gates['positive_hit_interval'] = ci['hit_rate_delta_95_percentile'][0] > policy['bootstrap']['lower_bound_strictly_greater_than']
    passed = None if None in gates.values() else all(gates.values())
    return {'gates': gates, 'all_gates_pass': passed}


class PurchaseGroup:
    """One population, with single-item baskets included only in coverage."""

    def __init__(self):
        self.opportunities = 0
        self.visitors = set()
        self.baseline, self.candidate = Arm(), Arm()
        self.paired = PairedQueries()

    def add(self, visitor, targets, baseline, candidate):
        self.opportunities += 1
        self.visitors.add(visitor)
        old = self.baseline.add(baseline, targets)
        new = self.candidate.add(candidate, targets)
        if targets is not None:
            changed = [item for item, _ in baseline] != [item for item, _ in candidate]
            self.paired.add(visitor, old, new, changed)

    def report(self, policy):
        paired = self.paired.report()
        if paired['distinct_visitors'] < policy['minimum_scorable_visitors_for_interval']:
            paired['visitor_bootstrap'] = None
        return {'opportunities': self.opportunities, 'all_visitors': len(self.visitors),
                'baseline': self.baseline.summary(self.opportunities)[0],
                'candidate': self.candidate.summary(self.opportunities)[0], 'paired': paired}


class ServedPurchaseComparison:
    def __init__(self, registry):
        self.registry = registry
        self.inside, self.outside = PurchaseGroup(), PurchaseGroup()
        self.roster = sha256()
        self.rankings = sha256()

    def add(self, key, when, targets, baseline, candidate):
        seed = str(key[2])
        for ranking, sources in ((baseline, ('cobuy', 'popular')),
                                 (candidate, ('cobuy', 'cross_category', 'category', 'popular'))):
            items = [item for item, _ in ranking]
            if len(items) > TOP_K or seed in items or len(items) != len(set(items)):
                raise ValueError('Invalid purchase seats for this seed')
            layers = [sources.index(source) for _, source in ranking]
            if layers != sorted(layers):
                raise ValueError('Purchase evidence layers are out of order')
        if [s for s in baseline if s[1] == 'cobuy'] != [s for s in candidate if s[1] == 'cobuy']:
            raise ValueError('Both arms must preserve the same directly supported seats')
        served = seed in self.registry
        group = self.inside if served else self.outside
        group.add(int(key[0]), targets, baseline, candidate)
        record = [key, when, sorted(targets or (), key=int), served]
        digest_row(self.roster, record)
        digest_row(self.rankings, [*record, baseline, candidate])

    def report(self, policy, *, role):
        if role not in ('development', 'synthetic', 'independent'):
            raise ValueError('Unknown scoring role')
        inside, outside = self.inside.report(policy), self.outside.report(policy)
        gates = decision(inside, policy)
        return {
            'role': role, 'policy_commit': POLICY_COMMIT,
            'roster_and_catalog_eligibility_sha256': self.roster.hexdigest(),
            'paired_rankings_sources_and_targets_sha256': self.rankings.hexdigest(),
            'all_opportunities': inside['opportunities'] + outside['opportunities'],
            'all_scorable_queries': inside['paired']['scored_queries'] + outside['paired']['scored_queries'],
            'inside_catalog': inside, 'outside_catalog_offline': outside,
            'inside_catalog_checks': gates,
            'independent_gates_met': gates['all_gates_pass'] if role == 'independent' else None,
        }
