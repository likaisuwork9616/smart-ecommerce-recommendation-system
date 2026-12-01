"""Score the frozen purchase candidate at cart time on the existing July/August prospective-order ledgers."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts import evaluate_first_cart_next_purchase as cart
from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph
from scripts.score_recommendation_acceptance import Arm


OUTPUT = ROOT / 'reports/mainline/recommendation_first_cart_cross_purchase_20261201.json'
SPEC_COMMIT = 'b937f4940ddb329da0f781f8a899d75d720a790d'
REFERENCES = ('purchase_fill', 'cart_fill')
UNUSABLE_ANCHORS = {'multiple_first_cart_items', 'incomplete_follow_up'}


def compare(records, graph, reference_lists, lookup, observe=None):
    coverage = Counter()
    scopes = {scope: {name: PairedQueries() for name in REFERENCES} for scope in ('all', 'inside_catalog')}
    composition = {outcome: Counter() for outcome in cart.SCORED}
    states, cross = Counter(), Arm()
    digest = sha256()
    for row in records:
        if row.outcome in UNUSABLE_ANCHORS:
            continue
        seed = row.added[0]
        in_catalog = seed in graph.registry
        _, purchase, coadd = reference_lists(seed)
        category, state, version = None, 'outside_catalog', None
        candidate = []
        if in_catalog:
            category, state, version = lookup(seed, row.first)
            if version is not None and version >= row.first:
                raise ValueError('Seed category postdates the cart request')
            current, _, candidate = graph.rankings(seed, category)
            if tuple(item for item, _ in current) != purchase:
                raise ValueError('Current purchase ranking differs from the previously scored reference')
        items = tuple(item for item, _ in candidate)
        count = TOP_K if in_catalog else 0
        if (not len(items) == len(purchase) == len(coadd) == count or len(set(items)) != count
                or seed in items):
            raise ValueError('Cart-time rankings disagree on serving eligibility or distinct products')
        coverage['eligible'] += 1
        coverage['eligible_inside'] += in_catalog
        states[state] += 1
        targets = tuple(item for item in row.purchased if item != seed) if row.outcome in cart.SCORED else None
        hit = cross.add(candidate, targets)
        digest_row(digest, [row.visitor, row.first, seed, in_catalog, category, state, version, candidate, targets, hit])
        if targets is None:
            continue
        if not targets:
            raise ValueError('Missing other purchased items in a scorable observation')
        coverage['scored'] += 1
        coverage['scored_inside'] += in_catalog
        segment = composition[row.outcome]
        segment['visitors'] += 1
        segment['inside_catalog'] += in_catalog
        segment['cross_purchase'] += hit is not None
        prior = {}
        for name, seats in zip(REFERENCES, (purchase, coadd), strict=True):
            rank = first_hit(seats, targets)
            prior[name] = rank
            segment[name] += rank is not None
            scopes['all'][name].add(row.visitor, rank, hit, seats != items)
            if in_catalog:
                scopes['inside_catalog'][name].add(row.visitor, rank, hit, seats != items)
        if observe is not None:
            observe(row, targets, candidate, prior, hit)
    n = coverage['eligible']
    return {
        'eligible_first_carts': n, 'eligible_inside_catalog': coverage['eligible_inside'],
        'eligible_outside_catalog': n - coverage['eligible_inside'],
        'scored_visitors': coverage['scored'], 'scored_inside_catalog': coverage['scored_inside'],
        'scored_outside_catalog': coverage['scored'] - coverage['scored_inside'],
        'seed_category_states_at_cart': dict(sorted(states.items())),
        'cart_time_rankings_sources_targets_sha256': digest.hexdigest(), 'candidate': cross.summary(n)[0],
        'composition': {outcome: {k: group[k] for k in ('visitors', 'inside_catalog', *REFERENCES, 'cross_purchase')}
                        for outcome, group in sorted(composition.items())},
        'paired': {scope: {name: pair.report() for name, pair in arms.items()} for scope, arms in scopes.items()},
    }


def score_month(db, month, reference, *, observe=None):
    if month not in cart.MONTHS:
        raise ValueError('Expected the fixed July or August cart roster')
    bounds = cart.MONTHS[month]
    role, start, end = bounds
    graph = FrozenPurchaseGraph.load(db, month)
    rank, purchases, cart_items, trained_orders, fit = cart.frozen_lists(db, month, start)
    events = db.execute("""SELECT v,t,e,i,x FROM qualified WHERE role=? AND t>=? AND t<?
                          AND e IN ('addtocart','transaction') ORDER BY v,t,i,x""", bounds)
    records = list(cart.observations(events, end))
    order_keys = set(db.execute("""SELECT DISTINCT v,x FROM qualified WHERE role=? AND e='transaction'
                                   AND t>=? AND t<?""", bounds))
    if fit != reference['training'] or trained_orders.intersection(order_keys):
        raise ValueError('Training receipt or training/observation separation differs')
    original = cart.score(records, rank, purchase_items=purchases, cart_items=cart_items)
    if (any(value != reference[key] for key, value in original.items())
            or original['roster'] != cart.raw_roster(db, (role, start, end))):
        raise ValueError('Original three-list scores, ranking fingerprint or independent SQL labels differ')
    result = compare(records, graph, rank, lambda item, when: category_as_of(db, item, when), observe)
    if (result['eligible_first_carts'] != reference['eligible_first_carts']
            or result['scored_visitors'] != reference['with_other_purchased_items']):
        raise ValueError('Frozen label denominator differs')
    for name in REFERENCES:
        pair = result['paired']['all'][name]
        arm = reference['arms'][name]
        if (arm['hits_at_10'] != pair['both_hit'] + pair['baseline_only_lost']
                or arm['all_eligible_with_ten'] != result['eligible_inside_catalog']
                or arm['scorable_with_ten'] != result['scored_inside_catalog']
                or result['candidate']['hit_queries'] != pair['both_hit'] + pair['candidate_only_gained']):
            raise ValueError('Paired hits or common catalog coverage do not reconcile')
    return {'development_ms': [start, end],
            'training': graph.receipt, 'original_roster_sha256': original['roster']['sha256'],
            'original_three_rankings_and_target_sha256': original['three_rankings_and_target_sha256'],
            **result}


def study():
    original = json.loads(cart.OUTPUT.read_bytes())
    uri = (ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        months = {m: score_month(db, m, original['months'][m]) for m in cart.MONTHS}
    return {'role': 'Historical July/August development. One prospective order label per eligible monthly first cart.',
            'specification_commit': SPEC_COMMIT, 'original_reference': cart.OUTPUT.relative_to(ROOT).as_posix(),
            'paired_convention': 'Candidate minus named reference. All labelled visitors include unservable seeds as misses.',
            'months': months, 'formal_scored_visitors': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('First-cart cross-purchase scores differ')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    for m, row in result['months'].items():
        print(m, row['scored_visitors'], row['candidate']['hit_queries'],
              {k: p['net_hits'] for k, p in row['paired']['all'].items()})


if __name__ == '__main__':
    main()
