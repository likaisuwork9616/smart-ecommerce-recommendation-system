"""Select real August first-cart to next-order gain/loss cases and publish their anonymous ranks."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from scripts import evaluate_first_cart_next_purchase as cart
from scripts import evaluate_first_cart_cross_purchase as scored
from scripts.audit_first_cart_cross_gains import raw_rows
from scripts.evaluate_cart_recommendations import DB, ROOT, digest_row
from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph
from scripts.verify_purchase_category_to_item import first


OUTPUT = ROOT / 'docs/view-to-cart/next-order-replays.json'
REPORT = ROOT / 'reports/mainline/first_cart_purchase_replays_20261201.json'
INCREMENT = ROOT / 'reports/mainline/first_cart_purchase_category_increment_20261201.json'
MONTH = '2015-08'
ARMS = ('current','cart','same','cross')


def anonymous_case(name, record, graph):
    row, category = record.row, record.version[0]
    seed = row.added[0]
    targets = tuple(i for i in row.purchased if i != seed)
    arms = [record.current, record.basket, record.same, record.candidate]
    ordered = dict.fromkeys([seed, *targets, *(i for slots in arms for i,_ in slots)])
    prefix = 'G' if name == 'gain' else 'L'
    aliases = {item: f'{prefix}{i:02d}' for i,item in enumerate(ordered, 1)}
    categories = {category: 'C01'} if category is not None else {}
    result = {}
    for arm, slots in zip(ARMS, arms, strict=True):
        public = []
        for rank, (item, source) in enumerate(slots, 1):
            seat = {'rank': rank, 'item': aliases[item], 'source': source, 'hit': item in targets}
            if source == 'cross_category':
                other, count = graph.target_categories[item], graph.support[category,item]
                if category is None or other in (None,category) or count < 2:
                    raise ValueError('Cross seat lacks a qualified other-category purchase')
                seat.update(category=categories.setdefault(other, f'C{len(categories)+1:02d}'), supporting_visitors=count)
            public.append(seat)
        result[arm] = {'first_hit': first(slots, targets), 'seats': public}
    return {'cart_item': aliases[seed], 'cart_category': categories.get(category), 'other_purchased': [aliases[i] for i in targets],
            'also_bought_cart_item': seed in row.purchased, 'next_order_after_ms': row.order_time-row.first,
            'last_line_after_ms': row.last_line_time-row.first, 'rankings': result}, aliases


def build_with_bindings():
    reference = json.loads(cart.OUTPUT.read_bytes())['months'][MONTH]
    frozen = json.loads(scored.OUTPUT.read_bytes())['months'][MONTH]
    receipts = {'original': reference['training'], 'candidate': frozen['training']}
    unique, chosen, population = {}, {}, Counter()
    tallies = {key: Counter() for key in ('current','cart','same')}
    reference_hash = sha256()
    def observe(row, targets, slots, prior, hit):
        key = (row.visitor, row.first)
        if key in unique:
            raise ValueError('Multiple observations for one August visitor and cart time')
        unique[key] = (row.evidence(), tuple(targets), slots, prior['purchase_fill'], prior['cart_fill'], hit)

    uri = (ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if scored.score_month(db, MONTH, reference, observe=observe) != frozen:
            raise ValueError('Canonical August cart-time scores differ from the published study')
        graph = FrozenPurchaseGraph.load(db, MONTH)
        for record in raw_rows(db, MONTH, receipts):
            row = record.row
            if row.outcome not in cart.SCORED:
                continue
            seed, targets = row.added[0], tuple(i for i in row.purchased if i != row.added[0])
            old, cart_rank, new = [first(slots, targets) for slots in (record.current,record.basket,record.candidate)]
            if unique.pop((row.visitor,row.first)) != (row.evidence(), targets, record.candidate, old, cart_rank, new):
                raise ValueError('Raw events and accepted cart-time scores disagree on the transaction, targets or first hit')
            refs = (record.popular, record.current, record.basket)
            digest_row(reference_hash, [row.visitor, row.first, seed, row.order_time, row.orders[0], targets,
                                        *[[i for i,_ in slots] for slots in refs], [first(s,targets) for s in refs]])
            population['scored'] += 1
            for arm, prior_rank in (('current',old),('cart',cart_rank),('same',first(record.same,targets))):
                scores = tallies[arm]
                scores['baseline_hits'] += prior_rank is not None
                scores['candidate_hits'] += new is not None
                scores['gained'] += prior_rank is None and new is not None
                scores['lost'] += prior_rank is not None and new is None
            if (old is None) == (new is None):
                continue
            name = 'gain' if old is None else 'loss'
            population[name] += 1
            # Exhibit a genuine cross-category hit among gains; count all gains before restricting the sample.
            if name == 'gain' and record.candidate[new-1][1] != 'cross_category':
                continue
            population['eligible_' + name] += 1
            priority = (len(targets), row.first, int(row.visitor))
            if name not in chosen or priority < chosen[name][0]:
                if graph.rankings(seed,record.version[0]) != (record.current,record.same,record.candidate):
                    raise ValueError('Case rankings differ from the frozen purchase graph')
                case, aliases = anonymous_case(name, record, graph)
                chosen[name] = priority, case, aliases
    pair = frozen['paired']['all']['purchase_fill']
    if (unique or population['scored'] != frozen['scored_visitors'] or population['gain'] != pair['candidate_only_gained']
            or population['loss'] != pair['baseline_only_lost'] or reference_hash.hexdigest() != frozen['original_three_rankings_and_target_sha256']
            or set(chosen) != {'gain','loss'}):
        raise ValueError('Case pools must reconstruct all scored August visitors and both discordant arms')
    increment = json.loads(INCREMENT.read_bytes())['months'][MONTH]
    comparisons = {'current': pair, 'cart': frozen['paired']['all']['cart_fill'], 'same': increment['cross_vs_same']}
    for arm, evidence in comparisons.items():
        gained, lost, both = (evidence[key] for key in ('candidate_only_gained','baseline_only_lost','both_hit'))
        if tallies[arm] != dict(baseline_hits=both+lost,candidate_hits=both+gained,gained=gained,lost=lost):
            raise ValueError('Four-arm replay totals differ from the original paired reports')
    public = {'schema_version': 1, 'month': MONTH, 'population': dict(sorted(population.items())), 'comparisons': tallies,
              'cases': {name: chosen[name][1] for name in ('gain','loss')}}
    canonical = json.dumps(public, sort_keys=True, separators=(',', ':'), allow_nan=False)
    receipt = {'development_month': MONTH, 'scored_visitors': population['scored'], 'current_only': population['loss'],
               'cross_only': population['gain'], 'cross_only_with_first_hit_from_cross_seat': population['eligible_gain'],
               'public_rankings': 8, 'public_ranked_seats': 80, 'public_snapshot_sha256': sha256(canonical.encode()).hexdigest(),
               'selection': 'Among gains require an actual cross-category first hit; take fewest other ordered items, then earliest cart, '
                            'then visitor numeric tie. Same simple/early ordering among all losses. Alias namespace per case.',
               'reserved_test_ranked_queries': 0}
    return public, receipt, {name: chosen[name][2] for name in chosen}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    public, receipt, _ = build_with_bindings()
    for path, data in ((OUTPUT,public),(REPORT,receipt)):
        if args.check:
            if data != json.loads(path.read_bytes()):
                raise SystemExit('First cart to order public cases or receipt differ')
        else:
            path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf8', newline='\n')
    print(receipt)


if __name__ == '__main__':
    main()
