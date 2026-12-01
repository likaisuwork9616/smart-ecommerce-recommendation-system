"""Reconstruct the two same-transaction recommendation lists from the raw event ledger."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, groupby
from operator import itemgetter

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_cart_recommendations import MIN_VISITORS, TOP_K, digest_row
from scripts.evaluate_product_view_next_cart import MONTHS, TRAIN_START


def raw_orders(db, role, start, stop):
    rows = db.execute("""
        SELECT v,x,GROUP_CONCAT(DISTINCT i) FROM raw WHERE bad='' AND e='transaction'
        AND role=? AND t>=? AND t<? GROUP BY v,x ORDER BY v,x
    """, (role, start, stop))
    for visitor, transaction, values in rows:
        yield visitor, transaction, sorted(values.split(','), key=int)


def pair_table(votes):
    edges = defaultdict(list)
    signature = sha256()
    for (left, right), count in sorted(votes.items(), key=lambda pair: tuple(map(int, pair[0]))):
        if count >= MIN_VISITORS:
            edges[left].append((right, count))
            edges[right].append((left, count))
            digest_row(signature, [left, right, count])
    return {seed: [item for item, n in sorted(rows, key=lambda row: (-row[1], int(row[0])))[:TOP_K]]
            for seed, rows in edges.items()}, signature.hexdigest()


def raw_cart_pairs(db, cutoff):
    events = db.execute("""
        SELECT v,t,e,i FROM raw WHERE role='train' AND bad='' AND t>=? AND t<?
        AND e IN ('view','addtocart') ORDER BY v,t
    """, (TRAIN_START, cutoff))
    votes = Counter()
    for _, visitor_events in groupby(events, itemgetter(0)):
        seen = set()
        basket = set()
        previous = None
        for _, when, kind, item in visitor_events:
            if previous is not None and when - previous > GAP_MS:
                seen.update(combinations(sorted(basket, key=int), 2))
                basket.clear()
            if kind == 'addtocart':
                basket.add(item)
            previous = when
        seen.update(combinations(sorted(basket, key=int), 2))
        votes.update(seen)
    return pair_table(votes)


def raw_rank(seed, layers):
    used = {seed}
    slots = []
    for source, items in layers:
        for item in items:
            if item not in used:
                slots.append((item, source))
                if len(slots) == TOP_K:
                    return slots
                used.add(item)
    return slots


def raw_reconstruction(db, month):
    role, cutoff, end = MONTHS[month]
    purchases = Counter()
    votes = Counter()
    for _, visitor_orders in groupby(raw_orders(db, 'train', TRAIN_START, cutoff), itemgetter(0)):
        seen = set()
        for _, _, items in visitor_orders:
            purchases.update(items)
            seen.update(combinations(items, 2))
        votes.update(seen)
    cobuy, buy_signature = pair_table(votes)
    coadd, cart_signature = raw_cart_pairs(db, cutoff)
    popular = sorted(purchases, key=lambda item: (-purchases[item], int(item)))
    original, candidate = sha256(), sha256()
    opportunities = scorable = 0
    for visitor, transaction, items in raw_orders(db, role, cutoff, end):
        for seed in items:
            targets = [item for item in items if item != seed]
            baseline_edges = cobuy.get(seed, ())
            baseline_popular = [i for i in popular[:TOP_K + 1] if i != seed][:TOP_K]
            layers = [('cobuy', baseline_edges), ('popular', baseline_popular)]
            baseline = raw_rank(seed, layers)
            alternative = raw_rank(seed, [layers[0], ('coadd', coadd.get(seed, ())), layers[1]])
            digest_row(original, [visitor, transaction, seed, targets, baseline_edges, baseline_popular])
            digest_row(candidate, [[int(visitor), int(transaction), int(seed)], targets, baseline, alternative])
            opportunities += 1
            scorable += bool(targets)
    return {'coverage_queries': opportunities, 'scorable_queries': scorable,
            'qualifying_cobuy_pairs_sha256': buy_signature, 'qualifying_coadd_pairs_sha256': cart_signature,
            'original_opportunities_targets_and_ranks_sha256': original.hexdigest(),
            'paired_query_targets_slots_sources_sha256': candidate.hexdigest()}
