"""Independently reconstruct the frozen category-to-item purchase study from the raw event ledger."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from itertools import combinations, groupby
import json
from operator import itemgetter
import sqlite3

import numpy as np

from scripts.audit_purchase_fallback_misses import PERIODS
from scripts.compare_purchase_fallbacks import OUTPUT as JULY_AUGUST
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_june_purchase_fallbacks import OUTPUT as JUNE_REPORT, raw_category
from scripts.evaluate_product_view_next_cart import TRAIN_START
from scripts.verify_purchase_coadd_fallback import pair_table, raw_cart_pairs, raw_rank


PUBLISHED = ROOT / 'reports/mainline/recommendation_purchase_category_to_item_20261201.json'


def orders(db, role, start, end):
    for visitor, transaction, when, products in db.execute("""
        SELECT v,x,MIN(t),GROUP_CONCAT(DISTINCT i) FROM raw
        WHERE bad='' AND role=? AND t>=? AND t<? AND e='transaction'
        GROUP BY v,x ORDER BY v,x
    """, (role, start, end)):
        yield visitor, transaction, when, sorted(products.split(','), key=int)


def train(orders_iter, lookup, *, qualified_support=None):
    likes, direct_votes, directions = Counter(), Counter(), Counter()
    catalog = {}
    for _, visitor_orders in groupby(orders_iter, itemgetter(0)):
        direct = set()
        directional = set()
        for _, _, _, items in visitor_orders:
            likes.update(items)
            for item in items:
                if item not in catalog:
                    catalog[item] = lookup(item)
            for left, right in combinations(items, 2):
                direct.add((left, right))
                a, b = catalog[left], catalog[right]
                if a is None or b is None or a == b:
                    continue
                directional.update(((a, right), (b, left)))
        direct_votes.update(direct)
        directions.update(directional)
    buy, _ = pair_table(direct_votes)
    popular = sorted(likes, key=lambda i: (-likes[i], int(i)))
    same, cross = defaultdict(list), defaultdict(list)
    for i in popular:
        if catalog[i] is not None:
            same[catalog[i]].append(i)
    fit_sha = sha256()
    for (category, product), count in sorted(directions.items(), key=lambda pair: tuple(map(int, pair[0]))):
        if count >= 2:
            digest_row(fit_sha, [category, product, count, likes[product]])
            cross[category].append(product)
            if qualified_support is not None:
                qualified_support[category, product] = count
    for category, items in cross.items():
        items.sort(key=lambda item: (-directions[category,item], -likes[item], int(item)))
    return buy, popular, same, cross, fit_sha.hexdigest()


def first(slots, targets):
    return next((position for position, (item, _) in enumerate(slots, 1) if item in targets), None)


def interval(groups):
    if not groups:
        return None
    arr = np.asarray([groups[v] for v in sorted(groups)], dtype=np.int64)
    n = len(arr)
    rng = np.random.Generator(np.random.PCG64(20261120))
    draws = np.empty((2000, 2))
    for j in range(len(draws)):
        q, hits, reciprocal = arr[rng.integers(n, size=n)].sum(axis=0)
        draws[j] = hits / q, reciprocal / (q * 2520)
    low, high = np.percentile(draws, [2.5,97.5], axis=0, method='linear')
    return {'hit_rate_delta': [float(low[0]),float(high[0])], 'mrr_delta': [float(low[1]),float(high[1])]}


def verify_month(db, month):
    role, start, end = PERIODS[month]
    buy, popular, similar, cross, fit_sha = train(orders(db,'train',TRAIN_START,start), lambda i: raw_category(db,i,start))
    legacy_add, _ = raw_cart_pairs(db, start)
    old_hash, candidate_hash = sha256(), sha256()
    counts = Counter()
    visitors = set()
    clusters = defaultdict(lambda:[0,0,0])
    before_hist, after_hist = Counter(), Counter()
    scopes = {key: Counter() for key in ('all_opportunities','scorable')}
    rescue_ranks, rescue_sources, gain_sources, loss_sources = (Counter() for _ in range(4))
    sources = {arm: {metric: Counter() for metric in ('slot', 'query', 'hit')} for arm in ('before', 'after')}
    for visitor, order_key, when, items in orders(db,role,start,end):
        visitors.add(visitor)
        for seed in items:
            targets = [i for i in items if i != seed]
            key = [int(visitor),int(order_key),int(seed)]
            direct = buy.get(seed, ())
            category = raw_category(db,seed,when) if len(direct) < TOP_K else None
            prefix = ('cobuy',direct)
            tail = ('popular',popular)
            base = raw_rank(seed, [prefix, tail])
            coadd = raw_rank(seed, [prefix, ('coadd',legacy_add.get(seed, ())), tail])
            local = ('category',similar.get(category, ()))
            before = raw_rank(seed, [prefix, local, tail])
            after = raw_rank(seed, [prefix, ('cross_category',cross.get(category, ())), local, tail])
            if len(before) != TOP_K or len(after) != TOP_K:
                raise ValueError('Incomplete list in the fixed development cohorts')
            for arm, listing in (('before', before), ('after', after)):
                provenance = [source for _, source in listing]
                sources[arm]['slot'].update(provenance)
                sources[arm]['query'].update(set(provenance))
            digest_row(old_hash,[key,when,targets,category,base,coadd,before])
            digest_row(candidate_hash,[key,when,targets,category,before,after])
            added = sum(src == 'cross_category' for _,src in after)
            changed = [i for i,_ in before] != [i for i,_ in after]
            for scope in ('all_opportunities','scorable') if targets else ('all_opportunities',):
                scopes[scope].update({'queries':1,'with_cross_slots':int(added>0),'cross_slots':added,
                                      'changed_list':int(changed),'before_full':int(len(before)==10),'after_full':int(len(after)==10)})
            if not targets:
                continue
            a, b = first(before,targets), first(after,targets)
            for arm, rank, listing in (('before', a, before), ('after', b, after)):
                if rank is not None:
                    sources[arm]['hit'][listing[rank - 1][1]] += 1
            if a is None and b is not None:
                gain_sources[after[b - 1][1]] += 1
            if b is None and a is not None:
                loss_sources[before[a - 1][1]] += 1
            before_hist[a or 0] += 1
            after_hist[b or 0] += 1
            counts['gained'] += b is not None and a is None
            counts['lost'] += a is not None and b is None
            counts['both'] += a is not None and b is not None
            counts['neither'] += a is None and b is None
            trip = a is None and first(base,targets) is None and first(coadd,targets) is None
            counts['old_triple_missed'] += trip
            if trip and b:
                counts['rescued_from_three'] += 1
                rescue_ranks[b] += 1
                rescue_sources[after[b-1][1]] += 1
            row = clusters[int(visitor)]
            row[0] += 1
            row[1] += int(b is not None) - int(a is not None)
            row[2] += (2520//b if b else 0) - (2520//a if a else 0)
    archive = (json.loads(JUNE_REPORT.read_bytes())['june'] if month=='2015-06'
               else json.loads(JULY_AUGUST.read_bytes())['months'][month])
    if (old_hash.hexdigest() != archive['joint_slots_sources_and_targets_sha256']
            or counts['old_triple_missed'] != archive['by_original_direct_purchase_list']['all']['query_counts_by_hit_combination']['none']
            or [before_hist[i] for i in range(1,11)] != archive['arms']['category_fill']['first_hit_counts_rank_1_to_10']):
        raise ValueError('Independently reconstructed frozen three lists or baseline scores differ')
    return {'fit_sha':fit_sha, 'frozen_three_sha':old_hash.hexdigest(), 'paired_sha':candidate_hash.hexdigest(),
            'all_visitors':len(visitors), 'scored_visitors':len(clusters), 'scopes':scopes,'outcomes':counts,
            'old_rank_counts':[before_hist[i] for i in range(11)], 'new_rank_counts':[after_hist[i] for i in range(11)],
            'rescue_ranks':[rescue_ranks[i] for i in range(1,11)], 'rescue_sources':rescue_sources,
            'gain_sources': gain_sources, 'loss_sources': loss_sources, 'slot_sources': sources,
            'visitor_bootstrap':interval(clusters)}


def verify_report(result, published):
    expected = {
        'fit_sha': published['training']['qualified_direction_support_and_target_purchase_counts_sha256'],
        'frozen_three_sha': published['frozen_three_list_sha256'],
        'paired_sha': published['category_baseline_and_cross_candidate_slots_sources_targets_sha256'],
        'all_visitors': published['all_opportunity_visitors'], 'scored_visitors': published['scorable_visitors'],
    }
    if any(result[key] != value for key, value in expected.items()):
        raise ValueError('A raw training direction, published ranking, roster or visitor count differs')
    all_rows, scored = result['scopes']['all_opportunities'], result['scopes']['scorable']
    usage, triples, pair = published['cross_category_usage'], published['previous_three_list_misses'], published['paired']
    counts = result['outcomes']
    if (all_rows['queries'] != published['all_opportunities'] or scored['queries'] != published['scorable_queries']
            or scored['changed_list'] != pair['changed_rankings']
            or [usage['all_queries_with_cross_seats'], usage['all_cross_seats'],
                usage['scorable_queries_with_cross_seats'], usage['scorable_cross_seats']] !=
               [all_rows['with_cross_slots'], all_rows['cross_slots'], scored['with_cross_slots'], scored['cross_slots']]
            or [pair['candidate_only_gained'], pair['baseline_only_lost'], pair['both_hit'], pair['both_missed']] !=
               [counts['gained'], counts['lost'], counts['both'], counts['neither']]
            or pair['net_hits'] != counts['gained'] - counts['lost']
            or [triples['queries'], triples['rescued'], triples['still_missed']] !=
               [counts['old_triple_missed'], counts['rescued_from_three'], counts['old_triple_missed'] - counts['rescued_from_three']]
            or triples['rescued_by_first_candidate_hit_source'] != result['rescue_sources']
            or usage['gains_by_first_candidate_hit_source'] != result['gain_sources']
            or usage['losses_by_first_baseline_hit_source'] != result['loss_sources']):
        raise ValueError('Published slot usage, paired outcomes or three-list rescues differ')
    mrr = []
    for local, arm, rank_key, n_full in [('before', 'category_baseline', 'old_rank_counts', 'before_full'),
                                         ('after', 'cross_category_candidate', 'new_rank_counts', 'after_full')]:
        stock = published['arms'][arm]
        ranks = result[rank_key][1:]
        sources = result['slot_sources'][local]
        reciprocal = sum(n / rank for rank, n in enumerate(ranks, 1)) / scored['queries']
        mrr.append(reciprocal)
        if (ranks != stock['first_hit_counts_rank_1_to_10'] or sum(ranks) != stock['hit_queries']
                or all_rows[n_full] != stock['with_ten'] or all_rows['queries'] != stock['with_any']
                or not np.isclose(reciprocal, stock['mrr_at_10'], rtol=0, atol=1e-14)
                or sum(ranks) / scored['queries'] != stock['hit_rate_at_10']
                or [sources['slot'], sources['query'], sources['hit']] !=
                   [stock['slots_by_source'], stock['queries_by_source'], stock['first_hits_by_source']]):
            raise ValueError('Published first-hit ranks, sources, HR or MRR differ')
    np.testing.assert_allclose(mrr[1] - mrr[0], pair['mrr_at_10_delta'], rtol=0, atol=1e-14)
    np.testing.assert_allclose((counts['gained'] - counts['lost']) * 100 / scored['queries'],
                               pair['hit_rate_change_percentage_points'], rtol=0, atol=1e-13)
    for raw, official in [('hit_rate_delta','hit_rate_delta_95_percentile'), ('mrr_delta','mrr_at_10_delta_95_percentile')]:
        np.testing.assert_allclose(result['visitor_bootstrap'][raw], pair['visitor_bootstrap'][official], rtol=0, atol=1e-14)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--month', choices=PERIODS, help='Omit to verify all three development months.')
    parser.add_argument('--check', action='store_true', help='Compare each independent result to the published report.')
    args = parser.parse_args()
    published = json.loads(PUBLISHED.read_bytes())['months'] if args.check else None
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        for month in ([args.month] if args.month else PERIODS):
            result = verify_month(db, month)
            if args.check:
                verify_report(result, published[month])
                print(month, 'raw training, slots, source counts, rescues, hits and both visitor intervals matched')
            else:
                print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
