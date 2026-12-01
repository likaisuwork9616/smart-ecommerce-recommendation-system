"""Compare product-page browse and cart recommendations against the next observed cart after a first view."""
import argparse
from collections import Counter
from contextlib import closing
from functools import lru_cache
import hashlib
from itertools import groupby
import json
from operator import itemgetter
import sqlite3

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.basket_demo_model import CART_REPORT
from scripts.c1_demo_model import C1DemoModel, RELEASE, SUPPORT, read_counts
from scripts.evaluate_august_returning_home_product_journey import product_top_ten, rate
from scripts.evaluate_august_returning_home_slot import hit_rate_interval, rank_summary
from scripts.evaluate_cart_popular_fill import first_hit, popular_fill
from scripts.evaluate_cart_recommendations import DB, MIN_VISITORS, ROOT, TOP_K, WINDOWS, activity_rows, build_model, digest_row
from scripts.evaluate_july_returning_home_product_journey import JULY_HOME, july_product_top_ten
from scripts.fit_july_returning_home import JULY_CUTOFF_MS, fit_model


OUTPUT = ROOT / 'reports/mainline/recommendation_product_view_next_cart_20261201.json'
ARMS = ('browse', 'cart_fill', 'cart_popular')
TRAIN_START, AUGUST_START = WINDOWS['train']
MONTHS = {'2015-07': ('train', JULY_CUTOFF_MS, AUGUST_START), '2015-08': ('validation', *WINDOWS['validation'])}


def first_view_and_next_cart(events):
    """Return the earliest distinct view basket and earliest strictly later cart basket within 30 minutes."""
    first = None
    seed_items = set()
    for timestamp, simultaneous in groupby(events, key=itemgetter(1)):
        if first is None:
            seed_items = {item for _, _, event, item in simultaneous if event == 'view'}
            if seed_items:
                first = timestamp
        elif timestamp > first + GAP_MS:
            break
        else:
            cart_items = {item for _, _, event, item in simultaneous if event == 'addtocart'}
            if cart_items:
                return first, seed_items, timestamp, cart_items
    return first, seed_items, None, set()


def product_lists(seed, browse_catalog, store_catalog, browse_lookup, cart):
    browse = tuple(browse_lookup(seed)) if seed in browse_catalog else ()
    if seed not in store_catalog:
        return browse, (), ()
    related, popular = cart.rank(seed)
    filled = tuple(item for item, source in popular_fill(related, popular))
    return browse, filled, tuple(popular)


def score(rows, month_end, browse_catalog, store_catalog, browse_lookup, cart, *, observe_anchor=None,
          observe_timed_anchor=None):
    partition = Counter()
    cold = Counter()
    all_coverage = Counter()
    scored_coverage = Counter()
    positions = {arm: Counter() for arm in ARMS}
    pairs = Counter()
    clusters = {}
    roster = hashlib.sha256()
    ranked = hashlib.sha256()

    @lru_cache(maxsize=None)
    def lists(seed):
        arms = product_lists(seed, browse_catalog, store_catalog, browse_lookup, cart)
        for arm, items in zip(ARMS, arms, strict=True):
            can_serve = seed in (browse_catalog if arm == 'browse' else store_catalog)
            if len(items) != TOP_K * can_serve or len(items) != len(set(items)) or (arm != 'browse' and seed in items):
                raise ValueError(f'{arm} lists differ from the product page catalog or ranking contract')
        return arms

    for visitor, events in groupby(rows, key=itemgetter(0)):
        first, viewed, next_time, added = first_view_and_next_cart(events)
        if first is None:
            continue
        partition['with_qualified_view'] += 1
        if len(viewed) != 1:
            partition['multiple_first_view_items'] += 1
            continue
        if first + GAP_MS >= month_end:
            partition['incomplete_follow_up'] += 1
            continue
        seed = next(iter(viewed))
        partition['eligible'] += 1
        known = (seed in browse_catalog, seed in store_catalog, seed in store_catalog)
        all_coverage.update(dict(zip(ARMS, map(int, known), strict=True)))
        digest_row(roster, [visitor, first, seed, next_time, sorted(added, key=int)])
        targets = added - {seed}
        if observe_anchor is not None:
            observe_anchor(visitor, seed, targets, lists)
        if observe_timed_anchor is not None:
            observe_timed_anchor(visitor, first, seed, targets, lists)
        if not targets:
            partition['next_cart_only_seed' if added else 'no_observed_next_cart'] += 1
            continue
        partition['next_cart_contains_other_items'] += 1
        partition['next_cart_contains_seed_and_other_items'] += seed in added
        partition['next_cart_has_multiple_other_items'] += len(targets) > 1
        cold['all_targets_outside_training_view_items'] += targets.isdisjoint(browse_catalog)
        cold['all_targets_outside_training_cart_items'] += targets.isdisjoint(cart.cart_items)
        cold['all_targets_outside_store_catalog'] += targets.isdisjoint(store_catalog)
        rankings = lists(seed)
        ranks = []
        for arm, items in zip(ARMS, rankings, strict=True):
            scored_coverage[arm] += bool(items)
            rank = first_hit(items, targets)
            positions[arm][rank] += 1
            ranks.append(rank)
        baseline, candidate, _ = ranks
        pairs[baseline, candidate] += 1
        clusters[visitor] = (1, int(candidate is not None) - int(baseline is not None))
        digest_row(ranked, [visitor, first, seed, sorted(targets, key=int), *rankings])

    eligible, observed = partition['eligible'], partition['next_cart_contains_other_items']
    if (partition['with_qualified_view'] != partition['multiple_first_view_items'] + partition['incomplete_follow_up'] + eligible
            or eligible != partition['no_observed_next_cart'] + partition['next_cart_only_seed'] + observed
            or len(clusters) != observed):
        raise ValueError('First-view visitor and outcome partitions disagree')
    arms = {}
    population = {}
    for arm, counts in positions.items():
        hits = observed - counts[None]
        histogram = [counts[rank] for rank in range(1, TOP_K + 1)]
        if counts.total() != observed or sum(histogram) != hits:
            raise ValueError(f'{arm} first-hit ranks do not reconcile')
        arms[arm] = {'with_recommendations': scored_coverage[arm], 'coverage': rate(scored_coverage[arm], observed),
                     'hits': hits, 'hr_at_10': rate(hits, observed), 'first_hit_counts_rank_1_to_10': histogram,
                     'mrr_at_10': rate(sum(count / rank for rank, count in enumerate(histogram, 1)), observed)}
        population[arm] = {'with_recommendations': all_coverage[arm], 'coverage': rate(all_coverage[arm], eligible),
                           'matched_visitors': hits, 'observed_matches_per_eligible_anchor': rate(hits, eligible)}
    comparison = rank_summary(pairs)
    if comparison['baseline']['hits_at_10'] != arms['browse']['hits'] or comparison['candidate']['hits_at_10'] != arms['cart_fill']['hits']:
        raise ValueError('Paired outcomes disagree with the individual rankings')
    categories = ('with_qualified_view', 'multiple_first_view_items', 'incomplete_follow_up', 'eligible',
                  'no_observed_next_cart', 'next_cart_only_seed', 'next_cart_contains_other_items',
                  'next_cart_contains_seed_and_other_items', 'next_cart_has_multiple_other_items')
    return {
        'visitors': {key: partition[key] for key in categories},
        'eligible_anchor_and_first_cart_sha256': roster.hexdigest(), 'scored_targets_and_rankings_sha256': ranked.hexdigest(),
        'all_eligible': {'visitors': eligible, 'seed_outside_store_catalog': eligible - all_coverage['cart_fill'],
                         'seed_outside_browse_catalog': eligible - all_coverage['browse'], 'arms': population},
        'with_other_cart_items': {
            'visitors': observed, 'seed_outside_store_catalog': observed - scored_coverage['cart_fill'],
            'seed_outside_browse_catalog': observed - scored_coverage['browse'],
            **{key: cold[key] for key in ('all_targets_outside_training_view_items', 'all_targets_outside_training_cart_items',
                                          'all_targets_outside_store_catalog')}, 'arms': arms,
            'cart_fill_vs_browse': {**comparison, 'visitor_bootstrap': hit_rate_interval(clusters)},
        },
    }


def evaluate_month(db, month, cart_reference, *, observe_anchor=None, timed_observer_factory=None):
    role, start, end = MONTHS[month]
    train = (TRAIN_START, start)
    if month == '2015-07':
        _, browse, training = fit_model(db, train)
        if training != json.loads(JULY_HOME.read_bytes())['training']:
            raise ValueError('July C1 training differs from the frozen homepage study')
        browse_catalog = set(browse.model.support)
        lookup = july_product_top_ten
        direct_count = lambda seed: min(TOP_K, len(browse.neighbors.get(seed, ())))
        browse_reference = JULY_HOME.relative_to(ROOT).as_posix()
    else:
        browse = C1DemoModel.load(ROOT)
        browse_catalog = set(read_counts(ROOT / SUPPORT, 'support'))
        lookup = product_top_ten
        direct_count = lambda seed: min(TOP_K, len(browse.ranked_pairs(seed)))
        browse_reference = RELEASE
    cart = build_model(activity_rows(db, 'train', *train))
    if month == '2015-08' and cart.training != cart_reference['training']:
        raise ValueError('August cart training differs from the frozen product page study')
    purchased = {row[0] for row in db.execute("""
        SELECT DISTINCT i FROM qualified WHERE role='train' AND e='transaction' AND t>=? AND t<?
    """, train)}
    store_catalog = browse_catalog | cart.cart_items | purchased
    timed_observer = timed_observer_factory(month, db, browse_catalog, direct_count) if timed_observer_factory else None
    return {
        'utc_windows_ms_start_inclusive_end_exclusive': {'train': list(train), 'observed': [start, end]},
        'event_ledger_roles': {'train': 'train', 'observed': role},
        'training': {'browse_reference': browse_reference, 'browse_items': len(browse_catalog),
                     'store_catalog_items': len(store_catalog), 'purchase_items': len(purchased), 'cart': cart.training},
        **score(activity_rows(db, role, start, end), end, browse_catalog, store_catalog,
                lambda seed: lookup(browse, seed), cart, observe_anchor=observe_anchor, observe_timed_anchor=timed_observer),
    }


def study():
    cart_reference = json.loads((ROOT / CART_REPORT).read_bytes())
    source = cart_reference['source_database']
    database = ROOT / DB
    if source['path'] != DB or database.stat().st_size != source['bytes']:
        raise ValueError('The local development ledger does not match the frozen source metadata')
    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        months = {month: evaluate_month(db, month, cart_reference) for month in MONTHS}
    return {
        'role': 'July and August 2015 retrospective development backtest of product recommendations for later cart actions',
        'rules': {
            'cohort': 'One earliest qualified view timestamp per visitor per calendar month including new and returning visitors. Exclude multiple distinct first-view products, then anchors without the entire subsequent 30 minutes inside the month.',
            'next_cart': 'Take all distinct products at the earliest strictly later qualified addtocart timestamp within 30 minutes inclusive. Exclude the viewed product from the target. A seed-only first cart is recorded as such; later carts are not substituted.',
            'browse': 'The existing product-page C1 positive co-view ordering followed by training popular views. An untrained view seed returns no browse list. The deployed browse fallback can include the seed; observed targets always exclude it.',
            'cart': f'Preserve existing co-add ranking trained on pairs added in a session by at least {MIN_VISITORS} distinct visitors. Fill to ten with training popular-cart items. Reference uses only popular-cart items. Both exclude the seed and apply the product-page training catalog gate (viewed, carted or purchased items).',
            'denominators': 'Score HR@10, MRR@10 and paired gains/losses on every eligible visitor whose next cart contains another product, including empty rankings and previously unseen targets. Across all eligible anchors, report observed matches per anchor separately; the absence of a later cart supplies no relevance label.',
            'uncertainty': 'Monthly 95% percentile bootstrap for cart-fill minus browse HR@10, paired by visitor with one scored anchor per person.',
        },
        'cart_training_reference_august': CART_REPORT, 'months': months,
        'limits': 'Offline matches to recorded cart events; recommendation exposures, causal lift and independent acceptance are unavailable.',
        'formal_acceptance': 'pending independent roster', 'formal_scored_visitors': 0,
        'reserved_test': 'locked', 'reserved_test_ranked_queries': 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Cross-intent development results differ from the published report')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for month, row in report['months'].items():
        scored = row['with_other_cart_items']
        print(month, row['visitors'], {arm: metrics['hits'] for arm, metrics in scored['arms'].items()})


if __name__ == '__main__':
    main()
