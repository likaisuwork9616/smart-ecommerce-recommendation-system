"""Repeat the fixed first-cart-to-next-order study on June visitors using May-only model fits."""
import argparse
from contextlib import closing
from functools import lru_cache
import json
import sqlite3

from scripts import evaluate_first_cart_next_purchase as cart
from scripts.audit_first_cart_cross_gains import study_month as raw_audit
from scripts.evaluate_cart_popular_fill import popular_fill
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, activity_rows, build_model
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_first_cart_cross_purchase import SPEC_COMMIT, compare
from scripts.evaluate_june_purchase_fallbacks import MAY, OUTPUT as JUNE_PURCHASE
from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph


OUTPUT = ROOT / 'reports/mainline/recommendation_june_first_cart_cross_purchase_20261201.json'
MONTH = '2015-06'


def study(db):
    bounds = cart.CART_MONTHS[MONTH]
    role, start, end = bounds
    if tuple(MAY) != (cart.TRAIN_START, start):
        raise ValueError('June replication requires the frozen May-only training interval')
    graph = FrozenPurchaseGraph.load(db, MONTH)
    add = build_model(activity_rows(db, role, *MAY))
    archived = json.loads(JUNE_PURCHASE.read_bytes())['independent_raw_ledger_check']
    if add.training['qualifying_pairs_sha256'] != archived['coadd_pairs_sha256']:
        raise ValueError('Direct cart pairs differ from the verified May-only training')
    observed = db.execute("""SELECT v,t,e,i,x FROM qualified WHERE role=? AND t>=? AND t<?
                             AND e IN ('addtocart','transaction') ORDER BY v,t,i,x""", bounds)
    cohort = list(cart.observations(observed, end))
    if cohort != list(cart.raw_observations(db, bounds)):
        raise ValueError('Every June observation must reconcile with the independently grouped raw SQL label')
    observed_orders = {(int(v),int(x)) for v,x in db.execute("""SELECT DISTINCT v,x FROM qualified
                         WHERE role=? AND t>=? AND t<? AND e='transaction'""", bounds)}
    if graph.training_orders & observed_orders:
        raise ValueError('Training orders overlap June')

    @lru_cache(maxsize=None)
    def reference(seed):
        if seed not in graph.registry:
            return (), (), ()
        popular = tuple(item for item in graph.popular if item != seed)[:TOP_K]
        current = popular_fill(graph.neighbors.get(seed, ()), popular, original='cobuy')
        basket = popular_fill(*add.rank(seed), original='coadd')
        return popular, tuple(i for i,_ in current), tuple(i for i,_ in basket)

    original = cart.score(cohort, reference, purchase_items=set(graph.target_categories), cart_items=add.cart_items)
    original['training'] = {'store_catalog_items': len(graph.registry), 'cart_pair_sha256': add.training['qualifying_pairs_sha256'],
                            'cart_popularity_sha256': add.training['popular_counts_sha256']}
    scored = compare(cohort, graph, reference, lambda seed, clock: category_as_of(db, seed, clock))
    scored['training'] = graph.receipt
    independent = raw_audit(db, MONTH, scored, original)
    return {'role': 'June-only earlier historical development replication. Each visitor contributes at most once.',
            'specification_commit': SPEC_COMMIT, 'training_ms': list(MAY), 'evaluation_ms': [start, end],
            'original': original, 'cross_purchase': scored, 'raw_reconstruction_and_single_target_stress': independent,
            'formal_scored_visitors': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        result = study(db)
    if args.check:
        if json.loads(OUTPUT.read_bytes()) != result:
            raise SystemExit('June cart-to-next-order replication differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    cohort, cross = result['original'], result['cross_purchase']
    print(cohort['eligible_first_carts'], cross['scored_visitors'],
          {k: v['hits_at_10'] for k,v in cohort['arms'].items()}, cross['candidate']['hit_queries'])


if __name__ == '__main__':
    main()
