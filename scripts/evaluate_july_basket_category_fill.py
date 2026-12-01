"""Validate the frozen basket category-fill rules in July with training ending before July."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3

from scripts import evaluate_cart_recommendations as cart
from scripts import evaluate_purchase_baskets as buy
from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_basket_category_fill import OUTPUTS as AUGUST, SCENARIOS, evaluate, training_lists
from scripts.evaluate_cart_recommendations import DB, ROOT, WINDOWS, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.fit_july_returning_home import JULY_CUTOFF_MS
from scripts.verify_recommendation_acceptance_august import cart_opportunities, purchase_opportunities, ranked_basket_rows


TRAIN = (WINDOWS['train'][0], JULY_CUTOFF_MS)
JULY = (JULY_CUTOFF_MS, WINDOWS['train'][1])
OUTPUTS = {name: ROOT / f'reports/mainline/recommendation_july_{name}_category_fill_20261201.json' for name in SCENARIOS}


def raw_baskets(db, scenario, bounds):
    if scenario == 'purchase':
        rows = db.execute("""
            SELECT v,x,GROUP_CONCAT(DISTINCT i) FROM raw
            WHERE bad='' AND role='train' AND e='transaction' AND t>=? AND t<? GROUP BY v,x ORDER BY v,x
        """, bounds)
        for visitor, transaction, members in rows:
            items = sorted(members.split(','), key=int)
            yield visitor, transaction, items, items
    else:
        rows = db.execute("""
            WITH events AS (
                SELECT DISTINCT v,t,e,i FROM raw WHERE bad='' AND role='train'
                    AND e IN ('view','addtocart') AND t>=? AND t<?
            ), moments AS (
                SELECT v,t, GROUP_CONCAT(DISTINCT CASE WHEN e='addtocart' THEN i END) AS basket
                FROM events GROUP BY v,t
            ), gaps AS (
                SELECT *, LAG(t) OVER (PARTITION BY v ORDER BY t) AS previous FROM moments
            ), sessions AS (
                SELECT *, SUM(CASE WHEN previous IS NULL OR t-previous>? THEN 1 ELSE 0 END)
                    OVER (PARTITION BY v ORDER BY t) AS session FROM gaps
            )
            SELECT v,t,basket,LEAD(basket) OVER (PARTITION BY v,session ORDER BY t) FROM sessions
            WHERE basket IS NOT NULL ORDER BY v,t
        """, (*bounds, GAP_MS))
        for visitor, t, current, following in rows:
            yield visitor, t, sorted(current.split(','), key=int), sorted(following.split(','), key=int) if following else []


def raw_roster(db, scenario, bounds):
    fingerprint = hashlib.sha256()
    total = scored = 0
    for visitor, anchor, current, following in raw_baskets(db, scenario, bounds):
        for seed in current:
            targets = [other for other in following if other != seed]
            digest_row(fingerprint, [visitor, anchor, seed, targets])
            total += 1
            scored += bool(targets)
    return {'coverage_queries': total, 'scorable_queries': scored, 'query_targets_sha256': fingerprint.hexdigest()}


def study(scenario, *, on_scorable=None):
    august = json.loads(AUGUST[scenario].read_bytes())
    direct = SCENARIOS[scenario][0]
    all_rows, scored_rows, roster = (hashlib.sha256() for _ in range(3))
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        popular, categories, category_fit = training_lists(db, scenario, TRAIN)
        if scenario == 'cart':
            fitted = cart.build_model(cart.activity_rows(db, 'train', *TRAIN))
            if category_fit['ranked_item_counts_sha256'] != fitted.training['popular_counts_sha256']:
                raise ValueError('Pre-July cart frequency order differs between C1 and category inputs')
            training = fitted.training
            opportunities = cart_opportunities(cart.activity_rows(db, 'train', *JULY), fitted)
            query_time = lambda key: key[1]
        else:
            history, counts = buy.build_baskets(buy.purchase_rows(db, 'train', window=TRAIN))
            july_events = buy.purchase_rows(db, 'train', window=JULY)
            current, _ = buy.build_baskets(july_events)
            if {b[:2] for b in history}.intersection(b[:2] for b in current):
                raise ValueError('A transaction group spans the training and July observation windows')
            pairs, ranked_popular, support = buy.build_lists(history)
            if ranked_popular[:len(popular)] != popular or len(ranked_popular) != category_fit['distinct_items']:
                raise ValueError('Pre-July transaction-group popularity differs between ranking inputs')
            training = {**counts, **support}
            opportunities = purchase_opportunities(current, pairs, ranked_popular)
            clocks = {}
            for visitor, transaction, _, t in july_events:
                key = (int(visitor), int(transaction))
                clocks[key] = min(t, clocks.get(key, t))
            query_time = lambda key: clocks[key[:2]]
        rows = ranked_basket_rows(opportunities, direct, all_rows, scored_rows, roster_digest=roster)
        result = evaluate(rows, direct, popular, categories, query_time, lambda seed, t: category_as_of(db, seed, t)[0],
                          on_scorable=on_scorable)
        independent = raw_roster(db, scenario, JULY)
        if independent != {'coverage_queries': result['all_opportunities'], 'scorable_queries': result['scorable_queries'],
                            'query_targets_sha256': roster.hexdigest()}:
            raise ValueError('July qualified and independently rebuilt raw query rosters disagree')
    comparison = august['paired_by_original_direct_list']['all']
    return {
        'role': 'July 2015 retrospective replication of the fixed August basket category rules', 'scenario': scenario,
        'august_reference': AUGUST[scenario].relative_to(ROOT).as_posix(), 'rules': august['rules'],
        'utc_windows_ms_start_inclusive_end_exclusive': {'training': list(TRAIN), 'development': list(JULY)},
        'ledger_roles': {'training': 'train', 'development': 'train'},
        'original_pair_training': training, 'training': category_fit,
        'development_roster': {**independent, 'all_queries_targets_and_rankings_sha256': all_rows.hexdigest(),
                               'scorable_queries_targets_and_rankings_sha256': scored_rows.hexdigest()},
        'independent_raw_check': 'Raw valid activity is grouped in SQL. For cart seeds, view and cart clocks define session boundaries before selecting the next cart basket. Purchase seeds use distinct items in the visitor and transaction group.',
        **result, 'august_comparison': {
            'scorable_queries': august['scorable_queries'], 'existing_hits': comparison['baseline']['hits_at_10'],
            'candidate_hits': comparison['candidate']['hits_at_10'], 'net_hits': comparison['net_hits'],
            'mrr_at_10_delta': comparison['mrr_at_10_delta'],
        }, 'limits': 'July contributes training observations to the August fit. Both periods are retrospective development cohorts.',
        'formal_acceptance': 'pending independent roster', 'formal_scored_queries': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', choices=SCENARIOS, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study(args.scenario)
    path = OUTPUTS[args.scenario]
    if args.check:
        if result != json.loads(path.read_bytes()):
            raise SystemExit('July basket category replication differs from the published report')
    else:
        path.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print('July', args.scenario, result['scorable_queries'], {arm: row['hit_queries'] for arm, row in result['arms'].items()})


if __name__ == '__main__':
    main()
