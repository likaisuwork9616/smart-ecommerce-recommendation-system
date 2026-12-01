"""Publish three anonymous August single-product category-fill examples."""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3

from scripts.evaluate_cart_popular_fill import first_hit
from scripts.evaluate_cart_recommendations import DB, ROOT, TOP_K, digest_row
from scripts.evaluate_cold_product_categories import category_as_of, training_catalog
from scripts.evaluate_single_product_category_fill import OUTPUT as CATEGORY_REPORT, category_policies
from scripts.evaluate_single_product_next_view import MONTHS, OUTPUT as PAGE_REPORT, TRAIN_START, evaluate_month


OUTPUT = ROOT / 'docs/category-fill/data.json'
MONTH = '2015-08'
CASE_PREFIX = {'cold_gain': 'A', 'warm_gain': 'B', 'warm_loss': 'C'}


def encode_case(kind, seed, targets, baseline, candidate, direct_count, category_seats):
    ordered = dict.fromkeys((seed, *sorted(targets, key=int), *baseline, *candidate))
    aliases = {item: f'{CASE_PREFIX[kind]}{n:02d}' for n, item in enumerate(ordered, 1)}

    def arm(items, name, same_category):
        slots = []
        for rank, item in enumerate(items, 1):
            source = 'global_popularity'
            if rank <= direct_count:
                source = 'direct_co_view'
            elif rank <= direct_count + same_category:
                source = 'category_popularity'
            slots.append({'rank': rank, 'item': aliases[item], 'source': source, 'is_target': item in targets})
        return {'kind': name, 'hit_rank': first_hit(items, targets), 'slots': slots}

    return {
        'seed': aliases[seed], 'targets': [aliases[item] for item in sorted(targets, key=int)],
        'category_known_at_query': True, 'protected_direct_count': direct_count, 'category_seats': category_seats,
        'baseline': arm(baseline, 'global_on_cold' if kind == 'cold_gain' else 'original_c1', 0),
        'candidate': arm(candidate, 'category_on_cold_and_warm', category_seats),
    }


class AugustCases:
    def __init__(self, popular, by_category, query_category, direct_count):
        self.popular = popular
        self.by_category = by_category
        self.query_category = query_category
        self.direct_count = direct_count
        self.signature = hashlib.sha256()
        self.cases = {}

    def observe(self, visitor, at, seed, targets, _, original):
        direct = self.direct_count(seed) if original else 0
        category = self.query_category(seed, at) if direct < TOP_K else None
        lists, seats = category_policies(seed, original, direct, category, self.popular, self.by_category)
        ranks = tuple(first_hit(items, targets) for items in lists)
        digest_row(self.signature, [visitor, at, seed, sorted(targets, key=int), direct, category,
                                    *lists[1:], seats, ranks])
        if category is None or not seats:
            return
        # Warm examples keep at least one direct seat visible in both rankings.
        if not original and ranks[1] is None and ranks[3] is not None:
            kind = 'cold_gain'
        elif direct and ranks[0] is None and ranks[3] is not None:
            kind = 'warm_gain'
        elif direct and ranks[0] is not None and ranks[3] is None:
            kind = 'warm_loss'
        else:
            return
        if kind not in self.cases:
            baseline = original if original else lists[1]
            self.cases[kind] = encode_case(kind, seed, targets, baseline, lists[3], direct, seats)


def export():
    study = json.loads(CATEGORY_REPORT.read_bytes())['months'][MONTH]
    reference = json.loads(PAGE_REPORT.read_bytes())['months'][MONTH]
    _, start, _ = MONTHS[MONTH]
    uri = (ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        _, popular, by_category, training = training_catalog(db, (TRAIN_START, start))
        if training != study['training']:
            raise ValueError('The August item categories or training popularity differ from the frozen report')
        cases = None

        def factory(month, source, model):
            nonlocal cases
            if month != MONTH or model.direct_count is None:
                raise ValueError('Expected the August product-page pair model')
            cases = AugustCases(popular, by_category, lambda seed, t: category_as_of(source, seed, t)[0],
                                model.direct_count)
            return cases.observe

        scored = evaluate_month(db, MONTH, observer_factory=factory)
    if scored != reference or cases.signature.hexdigest() != study['fallback_rankings_first_hits_and_sources_sha256']:
        raise ValueError('The August visitor roster, rankings, first hits or slot sources differ from the report')
    if cases.cases.keys() != CASE_PREFIX.keys():
        raise ValueError('The August replay did not supply all three requested examples')
    return {'schema_version': 1, 'month': MONTH, 'cases': {kind: cases.cases[kind] for kind in CASE_PREFIX}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = export()
    if args.check:
        if json.loads(OUTPUT.read_bytes()) != data:
            raise SystemExit('Recomputed August category examples differ from the public data')
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    for name, case in data['cases'].items():
        print(name, case['baseline']['hit_rank'], case['candidate']['hit_rank'])


if __name__ == '__main__':
    main()
