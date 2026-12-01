"""Check the public next-order examples against the earlier published monthly summaries, without raw events."""
from hashlib import sha256
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'docs/view-to-cart'
REPORTS = ROOT / 'reports/mainline'
SOURCES = {'current': ('cobuy','popular'), 'cart': ('coadd','popular'),
           'same': ('cobuy','category','popular'), 'cross': ('cobuy','cross_category','category','popular')}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_case(name, case):
    prefix = 'G' if name == 'gain' else 'L'
    def valid(item):
        return isinstance(item,str) and re.fullmatch(prefix + r'[0-9]{2,}',item)
    seed, targets = case['cart_item'], case['other_purchased']
    require(valid(seed) and targets and all(map(valid,targets)) and len(set(targets)) == len(targets)
            and seed not in targets and type(case['also_bought_cart_item']) is bool, 'Invalid cart or transaction targets')
    start, end = case['next_order_after_ms'], case['last_line_after_ms']
    require(type(start) is int and type(end) is int and 0 < start <= end <= 1_800_000, 'Invalid transaction window')
    require(set(case['rankings']) == SOURCES.keys(), 'Expected four original rankings')
    for arm, allowed in SOURCES.items():
        ranking = case['rankings'][arm]
        seats = ranking['seats']
        require(len(seats) == len({s['item'] for s in seats}) == 10, 'Expected ten distinct products')
        previous, first_hit = -1, None
        for index, seat in enumerate(seats,1):
            item, source = seat['item'], seat['source']
            require(type(seat['rank']) is int and seat['rank'] == index and valid(item) and item != seed
                    and source in allowed and allowed.index(source) >= previous, 'Invalid rank, alias or source order')
            previous = allowed.index(source)
            fields = {'item','rank','source','hit'}
            if source == 'cross_category':
                fields.update(('supporting_visitors','category'))
                require(type(seat.get('supporting_visitors')) is int and seat['supporting_visitors'] >= 2
                        and all(isinstance(c,str) and re.fullmatch(r'C[0-9]{2,}',c)
                                for c in (case['cart_category'],seat.get('category')))
                        and seat['category'] != case['cart_category'], 'Invalid cross-category training support')
            require(set(seat) == fields and seat['hit'] is (item in targets), 'Unexpected seat or purchase marker')
            if seat['hit'] and first_hit is None:
                first_hit = index
        stored = ranking['first_hit']
        require(first_hit == stored and (stored is None or type(stored) is int), 'First hit disagrees with the transaction')
    rankings = case['rankings']
    gain = name == 'gain'
    require((rankings['current']['first_hit'] is None) == gain and (rankings['cross']['first_hit'] is not None) == gain,
            'Case gain or loss disagrees with the current ranking')
    if gain:
        require(rankings['cross']['seats'][rankings['cross']['first_hit']-1]['source'] == 'cross_category',
                'Gained transaction must first hit in a cross-category seat')


def verify():
    def read(path):
        return json.loads(path.read_bytes())
    data = read(FOLDER / 'next-order-replays.json')
    receipt = read(REPORTS / 'first_cart_purchase_replays_20261201.json')
    month = '2015-08'
    population = data['population']
    require(data['month'] == receipt['development_month'] == month and data['schema_version'] == 1
            and set(data['cases']) == {'gain','loss'}, 'Unexpected replay cohort')
    for name, case in data['cases'].items():
        check_case(name, case)
    summary = read(FOLDER / 'cross-purchase-summary.json')['months'][month]
    intermediate = read(REPORTS / 'first_cart_purchase_category_increment_20261201.json')['months'][month]['cross_vs_same']
    for arm, ref in (('current','purchase_fill'),('cart','cart_fill'),('same',None)):
        if ref is None:
            gained, lost = intermediate['candidate_only_gained'], intermediate['baseline_only_lost']
        else:
            scored = summary['vs_reference'][ref]
            gained, lost = scored['gained'], scored['lost']
        require(data['comparisons'][arm] == dict(baseline_hits=summary['hits']-gained+lost,candidate_hits=summary['hits'],
                                                gained=gained,lost=lost), 'Public paired numbers differ from the development reports')
    canonical = json.dumps(data,sort_keys=True,separators=(',', ':'),allow_nan=False)
    require(sha256(canonical.encode()).hexdigest() == receipt['public_snapshot_sha256'] and receipt['reserved_test_ranked_queries'] == 0
            and summary['scored'] == population['scored'] == receipt['scored_visitors']
            and population['gain'] == receipt['cross_only'] == data['comparisons']['current']['gained']
            and population['loss'] == population['eligible_loss'] == receipt['current_only'] == data['comparisons']['current']['lost']
            and 0 < population['eligible_gain'] == receipt['cross_only_with_first_hit_from_cross_seat'] <= population['gain'],
            'Replay publication receipt or sample pool differs')
    return {'cases': len(data['cases']), 'scored_visitors': population['scored'], 'ranked_lists': 8, 'ranked_seats': 80}


if __name__ == '__main__':
    print(json.dumps(verify(),indent=2))
