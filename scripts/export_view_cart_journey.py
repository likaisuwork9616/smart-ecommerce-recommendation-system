"""Publish development funnel metrics and two anonymized August browse-to-cart replays."""
import argparse
from contextlib import closing
import json
import sqlite3

from scripts.audit_development_item_funnel import OUTPUT as FUNNEL_REPORT, check_sql
from scripts.basket_demo_model import CART_REPORT
from scripts.c1_demo_model import C1DemoModel
from scripts.evaluate_cart_popular_fill import first_hit, popular_fill
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, WINDOWS, activity_rows, build_model
from scripts.evaluate_product_view_next_cart import ARMS, MONTHS, OUTPUT as CART_JOURNEY_REPORT, evaluate_month


OUTPUT = ROOT / 'docs/recommendation-demo/view-cart-journey.json'
FIRST_VIEW_COUNTS = ('with_qualified_view', 'multiple_first_view_items', 'incomplete_follow_up', 'eligible',
                     'no_observed_next_cart', 'next_cart_only_seed', 'next_cart_contains_other_items')


def month_summary(funnel, journey):
    n = journey['with_other_cart_items']['visitors']
    return {
        'funnel': {horizon: dict(funnel['horizons'][horizon]['visitor_item_pairs'])
                   for horizon in ('30_minutes', '24_hours')},
        'first_view': {key: journey['visitors'][key] for key in FIRST_VIEW_COUNTS},
        'arms': {
            arm: {'hits': row['hits'], 'denominator': n, 'hr_at_10': row['hr_at_10'], 'mrr_at_10': row['mrr_at_10']}
            for arm, row in journey['with_other_cart_items']['arms'].items()
        },
    }


def select_cases(examples, provenance, *, on_case=None):
    """Prefer the first exclusive hit from a direct pair in frozen visitor order."""
    cases = {}
    for label, arm, direct_source, prefix in (('browse_only', 'browse', 'co_browse', 'A'),
                                              ('cart_only', 'cart_fill', 'co_add', 'B')):
        chosen = None
        for seed, targets, browsed, carted in examples[label]:
            annotated = provenance(seed)
            if any(tuple(item for item, _ in annotated[name]) != ranking
                   for name, ranking in (('browse', browsed), ('cart_fill', carted))):
                raise ValueError('The annotated product lists do not match the scored August rankings')
            rank = first_hit([item for item, _ in annotated[arm]], targets)
            if rank is None:
                raise ValueError('The selected winning list must contain an actual next-cart target')
            observed = seed, targets, annotated
            if annotated[arm][rank - 1][1] == direct_source:
                chosen = observed
                break
            if label == 'cart_only' and chosen is None:
                chosen = observed
        if chosen is None:
            raise ValueError(f'No eligible {label} example in the August replay')
        seed, targets, annotated = chosen
        cases[label] = encode_case(prefix, seed, targets, annotated)
        if on_case is not None:
            on_case(prefix, seed, targets, annotated)
    return cases


def case_aliases(prefix, seed, targets, annotated):
    ordered_targets = sorted(targets, key=int)
    items = [seed, *ordered_targets, *(item for slots in annotated.values() for item, _ in slots)]
    return {item: f'{prefix}{index:02d}' for index, item in enumerate(dict.fromkeys(items), 1)}


def encode_case(prefix, seed, targets, annotated):
    aliases = case_aliases(prefix, seed, targets, annotated)
    result = {'seed': aliases[seed], 'targets': [aliases[target] for target in sorted(targets, key=int)]}
    for arm, slots in annotated.items():
        result[arm] = {
            'hit_rank': first_hit([item for item, _ in slots], targets),
            'slots': [{'rank': index, 'item': aliases[item], 'source': source}
                      for index, (item, source) in enumerate(slots, 1)],
        }
    return result


def export(*, on_case=None):
    funnel = json.loads(FUNNEL_REPORT.read_bytes())['months']
    journeys = json.loads(CART_JOURNEY_REPORT.read_bytes())['months']
    cart_reference = json.loads((ROOT / CART_REPORT).read_bytes())
    examples = {'browse_only': [], 'cart_only': []}

    def capture(visitor, seed, targets, lists):
        if not targets:
            return
        browsed, carted, _ = lists(seed)
        if len(browsed) == len(carted) == TOP_K:
            browse_hit, cart_hit = first_hit(browsed, targets), first_hit(carted, targets)
            if (browse_hit is None) != (cart_hit is None):
                label = 'browse_only' if browse_hit else 'cart_only'
                examples[label].append((seed, targets, browsed, carted))

    months = {}
    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        for month, name in zip(MONTHS, ('july', 'august'), strict=True):
            check_sql(db, month, funnel[name])
            expected = journeys[month]
            actual = evaluate_month(db, month, cart_reference, observe_anchor=capture if month == '2015-08' else None)
            if actual != expected:
                raise ValueError(f'{month} cohort, ranked target fingerprint or metrics differ from the published study')
            months[month] = month_summary(funnel[name], expected)
        cart = build_model(activity_rows(db, 'train', *WINDOWS['train']))
    if cart.training != cart_reference['training']:
        raise ValueError('August cart training differs from the published reference')
    browse = C1DemoModel.load(ROOT)

    def provenance(seed):
        slots = browse.recommend(seed)['recommendations']
        browse_sources = {'cooccurrence': 'co_browse', 'popularity': 'popular_browse'}
        cart_sources = {'coadd': 'co_add', 'popular': 'popular_cart'}
        return {
            'browse': [(row['item_id'], browse_sources[row['source']]) for row in slots],
            'cart_fill': [(item, cart_sources[source]) for item, source in popular_fill(*cart.rank(seed))],
        }

    return {'schema_version': 1, 'months': months, 'cases': select_cases(examples, provenance, on_case=on_case)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = export()
    if args.check:
        if data != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Recomputed view-cart public snapshot differs from the published data')
    else:
        OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for label, case in data['cases'].items():
        print(label, {arm: case[arm]['hit_rank'] for arm in ARMS[:2]})


if __name__ == '__main__':
    main()
