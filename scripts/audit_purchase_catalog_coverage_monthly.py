"""Audit in-catalog and outside-catalog purchase results on the three frozen development months."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts.c1_demo_model import SUPPORT, read_counts
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.verify_purchase_category_to_item import PUBLISHED, PERIODS, TRAIN_START, first, orders, raw_cart_pairs, raw_category, raw_rank, train


OUTPUT = ROOT / 'reports/mainline/purchase_catalog_coverage_monthly_20261201.json'


def training_registry(db, cutoff):
    """Return the exact serving population and the separately reproducible membership digest."""
    # Every item in a training view session contributes positive browse support, including singletons.
    browse = {i for i, in db.execute("""
        SELECT DISTINCT i FROM qualified WHERE role='train' AND e='view' AND t>=? AND t<?
    """, (TRAIN_START, cutoff))}
    baskets = {i for i, in db.execute("""
        SELECT DISTINCT i FROM qualified WHERE role='train' AND e IN ('addtocart','transaction') AND t>=? AND t<?
    """, (TRAIN_START, cutoff))}
    if cutoff == PERIODS['2015-08'][1] and browse != set(read_counts(ROOT / SUPPORT, 'support')):
        raise ValueError('August training view IDs differ from the released serving catalog')
    registry = browse | baskets
    catalog_hash = sha256()
    for item in sorted(registry, key=int):
        digest_row(catalog_hash, [item, item in browse, item in baskets])
    return registry, {'browse': len(browse), 'basket': len(baskets), 'union': len(registry),
                      'ids_and_membership_sha256': catalog_hash.hexdigest()}


def month_result(db, month, archive):
    role, start, end = PERIODS[month]
    registry, catalog_summary = training_registry(db, start)
    buy, popular, same, cross, fit_digest = train(orders(db, 'train', TRAIN_START, start),
                                                 lambda i: raw_category(db, i, start))
    if fit_digest != archive['training']['qualified_direction_support_and_target_purchase_counts_sha256']:
        raise ValueError('Independent training directions differ')
    adds, _ = raw_cart_pairs(db, start)
    digest, previous = sha256(), sha256()
    counts = {scope: Counter() for scope in ('inside', 'outside')}
    visitors = {scope: set() for scope in counts}
    seeds = {scope: set() for scope in counts}
    for visitor, tx, when, items in orders(db, role, start, end):
        for seed in items:
            key = [int(visitor), int(tx), int(seed)]
            targets = [i for i in items if i != seed]
            direct = buy.get(seed, ())
            category = raw_category(db, seed, when) if len(direct) < TOP_K else None
            head, tail = ('cobuy', direct), ('popular', popular)
            local = 'category', same.get(category, ())
            old = raw_rank(seed, [head, tail])
            coadd = raw_rank(seed, [head, ('coadd', adds.get(seed, ())), tail])
            baseline = raw_rank(seed, [head, local, tail])
            candidate = raw_rank(seed, [head, ('cross_category', cross.get(category, ())), local, tail])
            digest_row(previous, [key, when, targets, category, old, coadd, baseline])
            digest_row(digest, [key, when, targets, category, baseline, candidate])
            scope = 'inside' if seed in registry else 'outside'
            scope_counts = counts[scope]
            scope_counts['all_opportunities'] += 1
            if not targets:
                continue
            visitors[scope].add(visitor)
            seeds[scope].add(seed)
            a, b = first(baseline, targets), first(candidate, targets)
            actual_category = raw_category(db, seed, when) if len(direct) == TOP_K else category
            scope_counts.update({'scored': 1, 'known_seed_category': actual_category is not None,
                                 'has_cross_seats': any(source == 'cross_category' for _, source in candidate),
                                 'baseline_hits': a is not None, 'candidate_hits': b is not None,
                                 'gained': a is None and b is not None, 'lost': a is not None and b is None,
                                 'both_hit': a is not None and b is not None, 'both_missed': a is None and b is None})
    totals = counts['inside'] + counts['outside']
    pair = archive['paired']
    if (previous.hexdigest() != archive['frozen_three_list_sha256']
            or digest.hexdigest() != archive['category_baseline_and_cross_candidate_slots_sources_targets_sha256']
            or [totals[k] for k in ('all_opportunities','scored','baseline_hits','candidate_hits','gained','lost')] !=
               [archive['all_opportunities'],archive['scorable_queries'],pair['baseline']['hits_at_10'],
                pair['candidate']['hits_at_10'],pair['candidate_only_gained'],pair['baseline_only_lost']]):
        raise ValueError('Frozen four-list roster, ordered rankings, sources or monthly scores differ')
    fields = ('all_opportunities', 'scored', 'known_seed_category', 'has_cross_seats', 'baseline_hits', 'candidate_hits',
              'gained', 'lost', 'both_hit', 'both_missed')
    return {'training_utc_ms': [TRAIN_START, start], 'development_utc_ms': [start, end],
            'training_catalog': catalog_summary,
            'frozen_three_list_sha256': previous.hexdigest(), 'frozen_category_and_cross_sha256': digest.hexdigest(),
            'scorable_queries': totals['scored'], 'scorable_visitors': len(set.union(*visitors.values())),
            'groups': {k: {**{name: z[name] for name in fields}, 'scored_visitors': len(visitors[k]),
                           'scored_seed_items': len(seeds[k]), 'net_hits': z['gained'] - z['lost']} for k,z in counts.items()}}


def study():
    archives = json.loads(PUBLISHED.read_bytes())['months']
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        months = {m: month_result(db, m, archives[m]) for m in PERIODS}
    return {'scope': 'Three retrospective same-transaction development cohorts. Product eligibility is frozen before each month as training view support union training cart/purchase items. June and July reconstruct the same catalog definition retrospectively. August was also checked using the live local HTTP service. Outside-catalog scores are offline opportunity estimates.',
            'source': PUBLISHED.relative_to(ROOT).as_posix(),
            'rules': 'Count each distinct transaction seed once. All opportunities include single-item orders. All other fields describe scorable queries with other items. Baseline keeps direct co-purchases then same-category and popular purchases. The frozen candidate inserts cross-category items before same-category fill.',
            'months': months, 'formal_scored_queries': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Monthly coverage audit differs')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for m,row in report['months'].items():
        print(m, row['groups']['inside'], row['groups']['outside'], flush=True)


if __name__ == '__main__':
    main()
