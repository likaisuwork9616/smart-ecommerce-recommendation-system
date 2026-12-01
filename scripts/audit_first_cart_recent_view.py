"""Rebuild first-cart timing from raw views and partition untouched misses by whether an eligible view contained the answer."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
import math
import sqlite3
from statistics import median

from scripts import evaluate_first_cart_next_purchase as cart
from scripts import evaluate_first_cart_recent_view as study
from scripts.evaluate_cart_recommendations import DB, ROOT, digest_row
from scripts.evaluate_cold_product_categories import category_as_of
from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph
from scripts.verify_purchase_category_to_item import first, interval


OUTPUT = ROOT / 'reports/mainline/first_cart_recent_view_reach_20261201.json'
GROUPS = ('outside_catalog','protected_tenth','no_recent_target','rescued_at_ten','tie_includes_target','only_older_target')
BANDS = ('within_one_minute','one_to_five_minutes','five_to_fifteen_minutes','fifteen_to_thirty_minutes')


def age_band(milliseconds):
    for limit, name in zip((60_000,300_000,900_000,study.WINDOW),BANDS,strict=True):
        if milliseconds <= limit:
            return name
    raise ValueError('Pre-cart view too old')


def raw_histories(db, records, start, end, registry):
    """Collapse repeated raw views to the latest eligible clock per visitor and product, independent of source row order."""
    anchors = {r.visitor:(r.first,r.added[0]) for r in records}
    by_visitor = defaultdict(dict)
    rows = db.execute("""SELECT v,t,i FROM raw WHERE e='view' AND bad='' AND role IN ('train','validation')
                         AND t>=? AND t<?""",(start-study.WINDOW,end))
    for visitor, clock, item in rows:
        point = anchors.get(visitor)
        if point is None:
            continue
        at, seed = point
        if at-study.WINDOW <= clock < at and item != seed and item in registry:
            history = by_visitor[visitor]
            history[item] = max(clock,history.get(item,clock))
    return by_visitor


def replay(slots, history):
    if not slots:
        return slots,'outside_catalog',None,set()
    if slots[9][1] not in ('popular','category'):
        return slots,'protected_tenth',None,set()
    if not history:
        return slots,'no_qualifying_view',None,set()
    clock = max(history.values())
    tied = {item for item,t in history.items() if t == clock}
    if len(tied) > 1:
        return slots,'simultaneous_last_views',clock,tied
    pick = next(iter(tied))
    if pick in {item for item,_ in slots}:
        return slots,'already_ranked',clock,tied
    return slots[:9]+[(pick,'recent_view')],'replaced',clock,tied


def miss_group(reason, history, latest, targets, new_rank):
    if reason in ('outside_catalog','protected_tenth'):
        return reason
    if not targets.intersection(history):
        return 'no_recent_target'
    if new_rank is not None:
        return 'rescued_at_ten'
    if latest.intersection(targets):
        if reason != 'simultaneous_last_views':
            raise ValueError('A unique latest target must be recovered when the baseline missed')
        return 'tie_includes_target'
    return 'only_older_target'


def month_audit(db,month,expected,observe=None,compare_served=None):
    bounds = cart.CART_MONTHS[month]
    role,start,end = bounds
    graph = FrozenPurchaseGraph.load(db,month)
    events = db.execute("""SELECT v,t,e,i,x FROM qualified WHERE role=? AND t>=? AND t<?
                           AND e IN ('addtocart','transaction') ORDER BY v,t,i,x""", (role,start,end))
    records = [r for r in cart.observations(events,end) if r.outcome not in ('multiple_first_cart_items','incomplete_follow_up')]
    histories = raw_histories(db,records,start,end,graph.registry)
    groups, all_reasons, scored_reasons = Counter(), Counter(), Counter()
    age_table = {name:Counter() for name in BANDS}
    gain_ages, purchase_delays, clusters = [], [], {}
    old_hash, new_hash = sha256(),sha256()
    for r in records:
        seed = r.added[0]
        served = seed in graph.registry
        version = category_as_of(db,seed,r.first) if served else (None,'outside_catalog',None)
        served_slots, _, old = graph.rankings(seed,version[0]) if served else ([],[],[])
        history = histories.get(r.visitor,{})
        new, why, clock, latest = replay(old,history)
        answers = tuple(i for i in r.purchased if i != seed) if r.outcome in cart.SCORED else None
        previous, current = (first(old,answers),first(new,answers)) if answers is not None else (None,None)
        digest_row(old_hash,[r.visitor,r.first,seed,served,*version,old,answers,previous])
        digest_row(new_hash,[r.visitor,r.first,seed,why,clock,new,answers,current])
        if observe is not None:
            observe(r,new,why,answers,current)
        if compare_served is not None:
            compare_served(r,served_slots,new,why,answers)
        all_reasons[why] += 1
        if answers is None:
            continue
        scored_reasons[why] += 1
        if r.visitor in clusters:
            raise ValueError('Repeated monthly visitor')
        gained,lost = previous is None and current is not None, previous is not None and current is None
        clusters[r.visitor] = (1,int(gained)-int(lost),(2520//current if current else 0)-(2520//previous if previous else 0))
        if previous is None:
            groups[miss_group(why,history,latest,set(answers),current)] += 1
        if why == 'replaced':
            age = r.first-clock
            band = age_table[age_band(age)]
            band['scored_with_replacement'] += 1
            band['gain'] += gained
            band['loss'] += lost
            if gained:
                gain_ages.append(age)
                purchase_delays.append(r.order_time-r.first)
    pair = expected['paired']
    intervals = interval(clusters)
    for here,previous in (('hit_rate_delta','hit_rate_delta_95_percentile'),('mrr_delta','mrr_at_10_delta_95_percentile')):
        if not all(math.isclose(a,b,abs_tol=1e-14) for a,b in zip(intervals[here],pair['visitor_bootstrap'][previous],strict=True)):
            raise ValueError('Independent visitor-paired interval differs')
    if (len(records) != expected['opportunities'] or len(clusters) != expected['scored'] or
            old_hash.hexdigest() != expected['original_sha256'] or new_hash.hexdigest() != expected['recent_sha256'] or
            all_reasons != Counter(expected['reasons_all']) or scored_reasons != Counter(expected['reasons_scored']) or
            sum(groups.values()) != expected['scored']-expected['baseline']['hit_queries'] or
            groups['rescued_at_ten'] != pair['candidate_only_gained'] or
            sum(b['loss'] for b in age_table.values()) != pair['baseline_only_lost']):
        raise ValueError('Raw event timing, original lists, scored targets, coarsened misses or gained/lost counts differ')
    return {'opportunities':len(records), 'scored':len(clusters),'baseline_misses':sum(groups.values()),
            'misses_by_reason':{k:groups[k] for k in GROUPS},
            'misses_with_mutable_tenth_and_any_recent_target':sum(groups[k] for k in GROUPS[-3:]),
            'replacement_by_view_age':{k:{j:v[j] for j in ('scored_with_replacement','gain','loss')} for k,v in age_table.items()},
            'median_seconds_view_to_cart_among_gains':median(gain_ages)/1000 if gain_ages else None,
            'median_seconds_cart_to_order_among_gains':median(purchase_delays)/1000 if purchase_delays else None,
            'original_sha256':old_hash.hexdigest(),'recent_sha256':new_hash.hexdigest(),'independent_paired_intervals':intervals}


def build():
    expected = json.loads(study.OUTPUT.read_bytes())['months']
    with closing(sqlite3.connect((ROOT/DB).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        months = {m:month_audit(db,m,expected[m]) for m in cart.CART_MONTHS}
    return {'role':'Historical June–August development. Hindsight reach is diagnostic.', 'months':months,
            'formal_scored_visitors':0,'reserved_test_ranked_queries':0}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--check',action='store_true')
    args = cli.parse_args()
    data = build()
    if args.check:
        if data != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('First-cart recency reach audit differs')
    else:
        OUTPUT.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf8',newline='\n')
    for m,row in data['months'].items():
        print(m,row['baseline_misses'],row['misses_by_reason'],row['median_seconds_view_to_cart_among_gains'])


if __name__ == '__main__':
    main()
