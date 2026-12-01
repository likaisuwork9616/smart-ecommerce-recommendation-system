"""Separate same-category fallback from the added cross-category layer at the first cart of each month."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts import evaluate_first_cart_next_purchase as cart
from scripts.audit_first_cart_cross_gains import raw_rows
from scripts.evaluate_cart_recommendations import DB, ROOT, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_first_cart_cross_purchase import OUTPUT as JULY_AUGUST
from scripts.evaluate_june_first_cart_cross_purchase import OUTPUT as JUNE
from scripts.evaluate_single_product_category_fill import PairedQueries
from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph
from scripts.score_recommendation_acceptance import Arm


OUTPUT = ROOT / 'reports/mainline/first_cart_purchase_category_increment_20261201.json'
NAMES = ('current', 'same_category', 'cross_category')


def study_month(db, month, scored, original):
    graph = FrozenPurchaseGraph.load(db, month)
    receipts = {'original': original['training'], 'candidate': graph.receipt}
    if scored['training'] != graph.receipt:
        raise ValueError('The cart-time study used a different training graph')
    arms = [Arm() for _ in NAMES]
    pairs = [PairedQueries(), PairedQueries()]
    sources, gain_items, counts, loss_sources = Counter(), Counter(), Counter(), Counter()
    previous, fingerprint = sha256(), sha256()
    for record in raw_rows(db, month, receipts):
        row, served, version = record.row, record.served, record.version
        seed = row.added[0]
        if (seed in graph.registry) != served or (served and category_as_of(db, seed, row.first) != version):
            raise ValueError('Independent catalog membership or cart-time seed category differs')
        listings = graph.rankings(seed, version[0]) if served else ([], [], [])
        if listings != (record.current, record.same, record.candidate):
            raise ValueError('Independent raw comparison differs on item, source or order')
        targets = tuple(i for i in row.purchased if i != seed) if row.outcome in cart.SCORED else None
        ranks = [arm.add(slots, targets) for arm, slots in zip(arms, listings, strict=True)]
        current, same, cross = ranks
        digest_row(previous, [row.visitor, row.first, seed, served, *version, listings[2], targets, cross])
        digest_row(fingerprint, [row.visitor, row.first, seed, served, version, targets, *listings, ranks])
        counts['opportunities'] += 1
        counts['served'] += served
        if targets is None:
            continue
        counts['scored'] += 1
        counts['scored_served'] += served
        counts['scored_with_cross_seats'] += any(source == 'cross_category' for _, source in listings[2])
        items = [[i for i,_ in seats] for seats in listings]
        pairs[0].add(row.visitor, current, same, items[0] != items[1])
        pairs[1].add(row.visitor, same, cross, items[1] != items[2])
        if same is None and cross is not None:
            item, source = listings[2][cross - 1]
            if source != 'cross_category':
                raise ValueError('A newly inserted item must come from the cross-category layer')
            gain_items[item] += 1
            sources[source] += 1
        if same is not None and cross is None:
            loss_sources[listings[1][same-1][1]] += 1
    n = counts['opportunities']
    results = {name: arm.summary(n)[0] for name, arm in zip(NAMES, arms, strict=True)}
    first, second = (pair.report() for pair in pairs)
    previous_net = scored['paired']['all']['purchase_fill']['net_hits']
    if (previous.hexdigest() != scored['cart_time_rankings_sources_targets_sha256']
            or results['cross_category'] != scored['candidate']
            or results['current']['hit_queries'] != original['arms']['purchase_fill']['hits_at_10']
            or n != scored['eligible_first_carts'] or counts['scored'] != scored['scored_visitors']
            or first['net_hits'] + second['net_hits'] != previous_net
            or sum(loss_sources.values()) != second['baseline_only_lost']
            or sum(sources.values()) != second['candidate_only_gained']):
        raise ValueError('Three-list decomposition does not reproduce the prior cart-time study')
    return {'counts': dict(sorted(counts.items())), 'arms': results, 'same_vs_current': first, 'cross_vs_same': second,
            'extra_cross_gains': {'distinct_first_hit_products': len(gain_items),
                                  'top_five_first_product_counts': sorted(gain_items.values(), reverse=True)[:5]},
            'cross_losses_by_original_first_hit_source': dict(sorted(loss_sources.items())),
            'three_ranks_sources_targets_sha256': fingerprint.hexdigest()}


def study():
    june = json.loads(JUNE.read_bytes())
    original = {'2015-06': june['original'], **json.loads(cart.OUTPUT.read_bytes())['months']}
    cross = {'2015-06': june['cross_purchase'], **json.loads(JULY_AUGUST.read_bytes())['months']}
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        months = {m: study_month(db, m, cross[m], original[m]) for m in cart.CART_MONTHS}
    return {'role': 'Earlier June and July/August retrospective first-cart development cohorts, one visitor each month.',
            'question': 'Net change from current to same-category fill, then from same-category to cross-first fill. '
                        'All directly supported cobuy ranks and training cutoffs are shared.',
            'months': months, 'formal_scored_visitors': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Cart-time category increment differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    for m, row in result['months'].items():
        print(m, [row['arms'][arm]['hit_queries'] for arm in NAMES], row['cross_vs_same']['net_hits'])


if __name__ == '__main__':
    main()
