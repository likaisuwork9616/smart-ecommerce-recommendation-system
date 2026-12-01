"""Reconstruct cart-time purchase scores from raw events and test dependence on any one target item."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import math
import sqlite3
from typing import NamedTuple

from scripts import evaluate_first_cart_next_purchase as cart
from scripts.evaluate_cart_recommendations import DB, ROOT, digest_row
from scripts.evaluate_first_cart_cross_purchase import OUTPUT as SCORES, REFERENCES
from scripts.verify_purchase_category_to_item import first, interval, orders, raw_cart_pairs, raw_category, raw_rank, train


OUTPUT = ROOT / 'reports/mainline/first_cart_cross_gain_audit_20261201.json'
DAY_MS = 86_400_000


class RawCartLists(NamedTuple):
    row: cart.Observation
    served: bool
    version: tuple
    popular: list
    current: list
    basket: list
    same: list
    candidate: list


def category_version(db, seed, before):
    row = db.execute("""SELECT t,state,value,orphan FROM versions WHERE i=? AND p='categoryid' AND
                        t=(SELECT MAX(t) FROM versions WHERE i=? AND p='categoryid' AND t<?)""",
                     (seed, seed, before)).fetchone()
    if row is None:
        return None, 'no_prior_version', None
    when, state, value, orphan = row
    if orphan:
        return None, 'orphan', when
    return (value if state == 'known' else None), state, when


def raw_rows(db, month, receipt):
    if month not in cart.CART_MONTHS:
        raise ValueError('Cart observations require a fixed June, July or August development window')
    bounds = cart.CART_MONTHS[month]
    _, cutoff, _ = bounds
    train_bounds = cart.TRAIN_START, cutoff
    registry = {i for i, in db.execute("""SELECT DISTINCT i FROM raw WHERE role='train' AND bad=''
                          AND e IN ('view','transaction','addtocart') AND t>=? AND t<?""", train_bounds)}
    buy, popular, same, cross, direction_hash = train(orders(db, 'train', *train_bounds),
                                                    lambda i: raw_category(db, i, cutoff))
    add, cart_hash = raw_cart_pairs(db, cutoff)
    # The canonical retail event key consists of its original timestamp text, visitor, action, item and order.
    cart_popularity = db.execute("""SELECT i,COUNT(*) FROM
            (SELECT DISTINCT rt,v,e,i,x FROM raw WHERE bad='' AND role='train' AND e='addtocart' AND t>=? AND t<?)
            GROUP BY i ORDER BY COUNT(*) DESC,CAST(i AS INTEGER)""", train_bounds)
    prefix, pop_hash = [], sha256()
    for item, count in cart_popularity:
        digest_row(pop_hash, [item, count])
        if len(prefix) < 11:
            prefix.append(item)
    if (len(registry) != receipt['original']['store_catalog_items']
            or cart_hash != receipt['original']['cart_pair_sha256']
            or pop_hash.hexdigest() != receipt['original']['cart_popularity_sha256']
            or direction_hash != receipt['candidate']['cross_directions_sha256']):
        raise ValueError('Raw store registry, cart/popularity ranks or directional purchase support differ')
    for row in cart.raw_observations(db, bounds):
        if row.outcome in ('multiple_first_cart_items', 'incomplete_follow_up'):
            continue
        seed = row.added[0]
        if seed not in registry:
            yield RawCartLists(row, False, (None, 'outside_catalog', None), [], [], [], [], [])
            continue
        version = category_version(db, seed, row.first)
        cat = version[0]
        direct, global_buy = ('cobuy', buy.get(seed, ())), ('popular', popular)
        original = raw_rank(seed, [direct, global_buy])
        basket = raw_rank(seed, [('coadd', add.get(seed, ())), ('popular', prefix)])
        category_layer = ('category', same.get(cat, ()))
        local = raw_rank(seed, [direct, category_layer, global_buy])
        candidate = raw_rank(seed, [direct, ('cross_category', cross.get(cat, ())), category_layer, global_buy])
        yield RawCartLists(row, True, version, raw_rank(seed, [global_buy]), original, basket, local, candidate)


def dependence(pairs):
    """Remove each distinct target from every visitor's labels, retaining the roster and all list positions."""
    old_single, new_single = Counter(), Counter()
    gain_products, gain_seeds, gain_sources, seen = Counter(), Counter(), Counter(), Counter()
    all_targets = set()
    gains = losses = 0
    for seed, targets, old, new, history in pairs:
        all_targets.update(targets)
        old_hits = {i for i, _ in old if i in targets}
        new_hits = [(i, source) for i, source in new if i in targets]
        if len(old_hits) == 1:
            old_single.update(old_hits)
        if len(new_hits) == 1:
            new_single[new_hits[0][0]] += 1
        if new_hits and not old_hits:
            item, source = new_hits[0]
            gains += 1
            gain_products[item] += 1
            gain_seeds[seed] += 1
            gain_sources[source] += 1
            if history is None:
                seen['incomplete_window'] += 1
            else:
                gained_prior = history.get(item, set())
                seen['any_action'] += bool(gained_prior)
                for action in gained_prior:
                    seen[action] += 1
        losses += bool(old_hits and not new_hits)
    net = gains - losses
    after = [net - new_single[item] + old_single[item] for item in all_targets]
    return {
        'gained': gains, 'lost': losses, 'net': net, 'distinct_actual_other_products': len(all_targets),
        'distinct_first_gained_products': len(gain_products), 'distinct_gained_seeds': len(gain_seeds),
        'largest_five_first_gained_product_counts': sorted(gain_products.values(), reverse=True)[:5],
        'largest_five_gained_seed_counts': sorted(gain_seeds.values(), reverse=True)[:5],
        'gained_first_hit_source': dict(sorted(gain_sources.items())),
        'gained_first_target_seen_in_past_30_days': {k: seen[k] for k in ('any_action','view','addtocart','transaction')},
        'gained_first_target_unseen_in_past_30_days': gains - seen['any_action'] - seen['incomplete_window'],
        **({'gained_first_target_with_incomplete_30_day_history': seen['incomplete_window']} if seen['incomplete_window'] else {}),
        'worst_net_after_excluding_one_actual_product': min(after) if after else None,
        'best_net_after_excluding_one_actual_product': max(after) if after else None,
    }


def study_month(db, month, scored, original):
    signature, expected = sha256(), scored['paired']['all']
    reference_signature = sha256()
    pairs, clusters = {k: [] for k in REFERENCES}, {k: {} for k in REFERENCES}
    ranks, counts = Counter(), Counter()
    for row, served, version, popular, current, coadd, _, candidate in raw_rows(
            db, month, {'candidate': scored['training'], 'original': original['training']}):
        seed = row.added[0]
        targets = tuple(i for i in row.purchased if i != seed) if row.outcome in cart.SCORED else None
        hit = first(candidate, targets) if targets is not None else None
        digest_row(signature, [row.visitor, row.first, seed, served, *version, candidate, targets, hit])
        counts['eligible'] += 1
        counts['served'] += served
        if targets is None:
            continue
        references = (popular, current, coadd)
        digest_row(reference_signature, [row.visitor, row.first, seed, row.order_time, row.orders[0], targets,
                                        *[[item for item, _ in slots] for slots in references],
                                        [first(slots, targets) for slots in references]])
        ranks[hit] += 1
        history = None
        lookback = row.first - 30 * DAY_MS
        if lookback >= cart.TRAIN_START:
            history = {}
            for item, action in db.execute("""SELECT DISTINCT i,e FROM qualified WHERE v=? AND t>=? AND t<?
                                              AND role IN ('train','validation') AND e IN ('view','addtocart','transaction')""",
                                           (row.visitor, lookback, row.first)):
                history.setdefault(item, set()).add(action)
        for name, slots in zip(REFERENCES, (current, coadd), strict=True):
            old = first(slots, targets)
            if row.visitor in clusters[name]:
                raise ValueError('Duplicate first-cart visitor')
            units = (2520 // hit if hit else 0) - (2520 // old if old else 0)
            clusters[name][row.visitor] = [1, int(hit is not None) - int(old is not None), units]
            pairs[name].append((seed, set(targets), slots, candidate, history))
    if (signature.hexdigest() != scored['cart_time_rankings_sources_targets_sha256']
            or reference_signature.hexdigest() != original['three_rankings_and_target_sha256']
            or counts['eligible'] != scored['eligible_first_carts'] or counts['served'] != scored['eligible_inside_catalog']
            or [ranks[i] for i in range(1, 11)] != scored['candidate']['first_hit_counts_rank_1_to_10']):
        raise ValueError('Raw cart-time ranking, label, eligibility or first position differs')
    results = {}
    for name, records in pairs.items():
        audit = dependence(records)
        matched = expected[name]
        if (audit['gained'], audit['lost'], audit['net'], len(records)) != (
                matched['candidate_only_gained'], matched['baseline_only_lost'], matched['net_hits'], matched['scored_queries']):
            raise ValueError('Raw paired visitor results differ')
        bounds = interval(clusters[name])
        for key, field in (('hit_rate_delta','hit_rate_delta_95_percentile'), ('mrr_delta','mrr_at_10_delta_95_percentile')):
            if not all(math.isclose(a, b, rel_tol=0, abs_tol=1e-14)
                       for a, b in zip(bounds[key], matched['visitor_bootstrap'][field], strict=True)):
                raise ValueError('Independent paired visitor interval differs')
        results[name] = audit
    return {'eligible': counts['eligible'], 'scored': sum(ranks.values()),
            'cart_time_rankings_sources_targets_sha256': signature.hexdigest(), 'vs_reference': results}


def study():
    scored = json.loads(SCORES.read_bytes())['months']
    original = json.loads(cart.OUTPUT.read_bytes())['months']
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        months = {m: study_month(db, m, scored[m], original[m]) for m in cart.MONTHS}
    return {'scope': 'First cart to next complete transaction, July and August historical development visitors.',
            'definitions': {'first_gained': 'First ranked candidate hit when the reference missed every other purchased item.',
                            'remove_one': 'Ignore one target product everywhere, retain all rankings and denominators, repeat for every observed target.',
                            'history': 'Canonical events for the same visitor in [cart time minus 30 days, cart time). Action types can overlap.'},
            'months': months, 'formal_queries': 0, 'reserved_test_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = study()
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('First-cart raw reconstruction or gain dependence differs')
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for m, result in report['months'].items():
        print(m, {k: (v['net'], v['worst_net_after_excluding_one_actual_product']) for k, v in result['vs_reference'].items()})


if __name__ == '__main__':
    main()
