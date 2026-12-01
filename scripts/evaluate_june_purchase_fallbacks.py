"""Replicate the three fixed same-transaction purchase lists using May training and June orders."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from itertools import combinations, groupby
import json
from operator import itemgetter
import sqlite3

from scripts import evaluate_cart_recommendations as cart
from scripts import evaluate_purchase_baskets as purchase
from scripts.audit_available_at_commerce_events import OUTPUT as COMMERCE_AUDIT
from scripts.compare_purchase_fallbacks import Comparison, OUTPUT as JULY_AUGUST
from scripts.evaluate_basket_category_fill import category_ranking, training_lists
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.evaluate_june_single_product_category_fill import OUTPUT as JUNE_PAGE
from scripts.evaluate_purchase_coadd_fallback import fill_with_coadd
from scripts.score_recommendation_acceptance import window_ms
from scripts.verify_purchase_coadd_fallback import pair_table, raw_cart_pairs, raw_rank
from scripts.verify_recommendation_acceptance_august import purchase_opportunities, ranked_basket_rows


OUTPUT = ROOT / 'reports/mainline/recommendation_june_purchase_fallbacks_20261201.json'
MAY = (1430697600000, 1433116800000)
JUNE = (1433116800000, 1435708800000)


def raw_orders_with_clock(db, window):
    rows = db.execute("""
        SELECT v,x,MIN(t),GROUP_CONCAT(DISTINCT i)
        FROM raw WHERE bad='' AND role='train' AND e='transaction' AND t>=? AND t<?
        GROUP BY v,x ORDER BY v,x
    """, window)
    for visitor, transaction, when, values in rows:
        yield visitor, transaction, when, sorted(values.split(','), key=int)


def raw_category(db, item, before):
    """Use the one latest property version strictly before the cutoff, including invalid versions."""
    result = db.execute("""
        SELECT state, value, orphan FROM versions WHERE i=? AND p='categoryid'
        AND t=(SELECT MAX(t) FROM versions WHERE i=? AND p='categoryid' AND t<?)
    """, (item, item, before)).fetchone()
    if result is None:
        return None
    state, value, orphan = result
    return value if state == 'known' and not orphan else None


def independent_june(db):
    support, popularity = Counter(), Counter()
    order_ids = set()
    for visitor, orders in groupby(raw_orders_with_clock(db, MAY), itemgetter(0)):
        visitor_pairs = set()
        for _, transaction, _, items in orders:
            order_ids.add((visitor, transaction))
            visitor_pairs.update(combinations(items, 2))
            popularity.update(items)
        support.update(visitor_pairs)
    buys, buy_digest = pair_table(support)
    adds, add_digest = raw_cart_pairs(db, JUNE[0])
    catalog = sorted(popularity, key=lambda item: (-popularity[item], int(item)))
    category_items = defaultdict(list)
    property_digest, original_digest, rankings_digest = (sha256() for _ in range(3))
    for item in catalog:
        category = raw_category(db, item, JUNE[0])
        digest_row(property_digest, [item, popularity[item], category])
        if category is not None:
            category_items[category].append(item)
    count = scored = transaction_count = 0
    visitors, labelled_visitors = set(), set()
    for visitor, transaction, when, items in raw_orders_with_clock(db, JUNE):
        if (visitor, transaction) in order_ids:
            raise ValueError('May and June share a visitor-transaction key')
        transaction_count += 1
        visitors.add(visitor)
        for seed in items:
            targets = [item for item in items if item != seed]
            direct = buys.get(seed, [])
            category = raw_category(db, seed, when) if len(direct) < TOP_K else None
            first = 'cobuy', direct
            last = 'popular', catalog
            original = raw_rank(seed, [first, last])
            coadd = raw_rank(seed, [first, ('coadd', adds.get(seed, [])), last])
            similar = raw_rank(seed, [first, ('category', category_items.get(category, [])), last])
            digest_row(original_digest, [visitor, transaction, seed, targets, direct,
                                         [i for i in catalog[:TOP_K + 1] if i != seed][:TOP_K]])
            key = int(visitor), int(transaction), int(seed)
            digest_row(rankings_digest, [key, when, targets, category, original, coadd, similar])
            count += 1
            if targets:
                scored += 1
                labelled_visitors.add(visitor)
    return {'all_opportunities': count, 'scorable_queries': scored, 'all_opportunity_visitors': len(visitors),
            'scorable_visitors': len(labelled_visitors), 'transaction_groups': transaction_count,
            'cobuy_pairs_sha256': buy_digest, 'coadd_pairs_sha256': add_digest,
            'purchase_counts_and_categories_sha256': property_digest.hexdigest(),
            'original_opportunities_targets_rankings_sha256': original_digest.hexdigest(),
            'joint_slots_sources_and_targets_sha256': rankings_digest.hexdigest()}


def study():
    windows = json.loads(JUNE_PAGE.read_bytes())['windows_utc_start_inclusive_end_exclusive']
    if (window_ms(windows['train']), window_ms(windows['validation'])) != (MAY, JUNE):
        raise ValueError('Expected the frozen May training and June development windows')
    commerce = json.loads(COMMERCE_AUDIT.read_bytes())['months']['2015-06']
    if (commerce['ledger_role'], tuple(commerce['development_ms'])) != ('train', JUNE):
        raise ValueError('June commerce audit window differs')
    reference = json.loads(JULY_AUGUST.read_bytes())
    uri = (ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        fit, _ = purchase.build_baskets(purchase.purchase_rows(db, 'train', window=MAY))
        buys, order, buy_fit = purchase.build_lists(fit)
        add_model = cart.build_model(cart.activity_rows(db, 'train', *MAY))
        popular, by_category, category_fit = training_lists(db, 'purchase', MAY)
        events = purchase.purchase_rows(db, 'train', window=JUNE)
        baskets, counts = purchase.build_baskets(events)
        archived_transactions = commerce['transaction']
        for current, archived in [('canonical_transaction_rows', 'qualified_events'),
                                  ('transaction_groups', 'distinct_visitor_transaction_pairs'),
                                  ('anonymous_visitors', 'distinct_visitors'), ('distinct_items', 'distinct_items')]:
            if counts[current] != archived_transactions[archived]:
                raise ValueError('June transaction context differs from the frozen commerce audit')
        earliest = {}
        for visitor, order_id, _, timestamp in events:
            k = int(visitor), int(order_id)
            earliest[k] = min(earliest.get(k, timestamp), timestamp)
        roster = sha256()
        stats = Comparison()
        rows = purchase_opportunities(baskets, buys, order)
        for key, targets, original, _ in ranked_basket_rows(rows, 'cobuy', roster, sha256()):
            seed, when = str(key[2]), earliest[key[:2]]
            add_slots, direct, _ = fill_with_coadd(seed, original, add_model.neighbors.get(seed, ()))
            category = category_as_of(db, seed, when)[0] if direct < TOP_K else None
            category_slots, _ = category_ranking(seed, original, 'cobuy', popular, by_category.get(category, ()))
            stats.add(key, when, targets, category, direct,
                      {'purchase_popular': original, 'coadd_fill': add_slots, 'category_fill': category_slots})
        result = stats.report()
        raw = independent_june(db)
    all_queries = result['by_original_direct_purchase_list']['all']
    if raw != {'all_opportunities': result['all_opportunities'], 'scorable_queries': all_queries['scorable_queries'],
               'all_opportunity_visitors': all_queries['all_opportunity_visitors'],
               'scorable_visitors': all_queries['paired']['category_fill_to_coadd_fill']['distinct_visitors'],
               'transaction_groups': counts['transaction_groups'], 'cobuy_pairs_sha256': buy_fit['qualified_pairs_sha256'],
               'coadd_pairs_sha256': add_model.training['qualifying_pairs_sha256'],
               'purchase_counts_and_categories_sha256': category_fit['ranked_item_counts_and_categories_sha256'],
               'original_opportunities_targets_rankings_sha256': roster.hexdigest(),
               'joint_slots_sources_and_targets_sha256': result['joint_slots_sources_and_targets_sha256']}:
        raise ValueError('June raw and qualified paths disagree on training, roster, labels or emitted slots')
    return {'role': 'June 2015 retrospective replication of the frozen July and August three-list purchase comparison',
            'reference_reports': {name: path.relative_to(ROOT).as_posix() for name, path in
                                  [('fixed_policies', JULY_AUGUST), ('frozen_windows', JUNE_PAGE),
                                   ('june_transaction_volume', COMMERCE_AUDIT)]},
            'training_utc_ms_start_inclusive_end_exclusive': list(MAY),
            'development_utc_ms_start_inclusive_end_exclusive': list(JUNE),
            'comparison': reference['comparison'], 'query': reference['query'], 'comparisons': reference['comparisons'],
            'source_checks': 'The prior June product-page study fixes the May/June boundaries. The separate June commerce audit verifies the transaction-event, transaction-group, visitor and product counts. A second raw reconstruction checks both pair graphs, training purchase frequencies and categories, and each seed, target, slot and source for every opportunity.',
            'training_pair_counts': {'cobuy': buy_fit['qualified_pairs'], 'coadd': add_model.training['qualifying_pairs']},
            'development_transaction_counts': counts, 'independent_raw_ledger_check': raw, 'june': result,
            'limits': reference['limits'], 'formal_acceptance': 'pending independent roster', 'formal_scored_queries': 0,
            'reserved_test': 'locked', 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('June purchase fallback reproduction differs from the published report')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print('2015-06', result['june']['all_opportunities'], {k: a['hit_queries'] for k, a in result['june']['arms'].items()})


if __name__ == '__main__':
    main()
