"""Check trained local purchase comparisons against the frozen August cohort and request the two actual examples."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
import json
import sqlite3
from urllib.parse import urlencode

from api.main import Catalog, create_app
from scripts.audit_purchase_fallback_misses import OUTPUT as MISSES
from scripts.compare_purchase_fallbacks import OUTPUT as EARLIER
from scripts.evaluate_cart_recommendations import DB, ROOT, digest_row
from scripts.evaluate_purchase_category_to_item import CROSS, OUTPUT as SOURCE, study_month
from scripts.export_purchase_cross_category_examples import DEST, Selection
from scripts.verify_purchase_cross_acceptance_development import OUTPUT as SERVED
from tests.http_fixture import local_server, request


OUTPUT = ROOT / 'reports/mainline/local_purchase_cross_category_verification_20261201.json'
ROUTE = '/api/recommendations/also-bought/'


def verify():
    month = '2015-08'
    frozen = json.loads(SOURCE.read_bytes())['months'][month]
    archive = json.loads(EARLIER.read_bytes())['months'][month]
    misses = json.loads(MISSES.read_bytes())['months'][month]
    catalog = Catalog()
    model = catalog.purchase_category_model()
    signature = sha256()
    selector = Selection()
    chosen = {}
    transactions = []
    queries = cross_seats = 0

    def observe(**details):
        nonlocal queries, cross_seats
        key, when, raw = details['key'], details['when'], details['original']
        seed = str(key[2])
        category, baseline, candidate = model.rank(seed, when, raw)
        if any(source != 'cobuy' for _, source in raw) and category != details['category']:
            raise ValueError('Different query-time seed category on an August comparison')
        for returned, name in ((baseline, 'baseline'), (candidate, 'candidate')):
            if [(row['item_id'], row['source']) for row in returned] != details[name]:
                raise ValueError('Local ranking or seat source differs from the frozen August query')
            for i, row in enumerate(returned, 1):
                if row['rank'] != i:
                    raise ValueError('Unexpected seat rank')
                if row['source'] == CROSS:
                    item = row['item_id']
                    if (row['supporting_training_visitors'] != details['cross_support'][category, item]
                            or row['target_training_category'] != details['training_categories'][item]):
                        raise ValueError('Cross-category seat support or label differs')
                    cross_seats += 1
        digest_row(signature, [key, when, category, baseline, candidate])
        before = selector.priorities.copy()
        selector.observe(**details)
        for name, priority in selector.priorities.items():
            if priority != before.get(name):
                chosen[name] = key
        current = [{'rank': i, 'item_id': item, 'source': source} for i, (item, source) in enumerate(raw, 1)]
        transactions.append((key, when, category, baseline, candidate, current, details['targets']))
        queries += 1

    with closing(sqlite3.connect((ROOT / DB).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        rebuilt = study_month(db, month, archive, misses, frozen['frozen_purchase_counts_and_categories_sha256'], observe=observe)
    if (rebuilt != frozen or queries != frozen['scorable_queries']
            or cross_seats != frozen['cross_category_usage']['scorable_cross_seats']):
        raise ValueError('Incomplete August query ledger or source counts')
    cases, missing = {}, set()
    current_digest, outcomes = sha256(), Counter()
    served = outside = 0
    with local_server(create_app(catalog)) as port:
        selected = {key: name for name, key in chosen.items()}
        for key, when, category, baseline, candidate, current, targets in transactions:
            seed = str(key[2])
            clock = datetime.fromtimestamp(when / 1000, UTC).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
            route = ROUTE + seed + '/compare-cross-category?' + urlencode({'as_of': clock})
            status, answer = request(port, route)
            current_status, current_answer = request(port, route + '&basis=current')
            name = selected.get(key)
            if current_status != status:
                raise ValueError('Changing the reference ranking changed product availability')
            if status == 404:
                if name is not None or (seed not in missing and request(port, ROUTE + seed)[0] != 404):
                    raise ValueError('Comparison rejected an item in the existing product catalog or a published example')
                outside += 1
                missing.add(seed)
                continue
            if (status != 200 or answer != {'as_of': clock, 'training_end_exclusive': '2015-08-01T00:00:00Z',
                                            'item_id': seed, 'seed_query_category': category,
                                            'baseline': baseline, 'candidate': candidate}):
                raise ValueError('HTTP comparison differs from the matched August transaction')
            if current_answer != {**answer, 'baseline': current}:
                raise ValueError('HTTP current reference differs from the frozen product-page ranking')
            hits = tuple(next((r['rank'] for r in current_answer[arm] if r['item_id'] in targets), None)
                         for arm in ('baseline', 'candidate'))
            outcomes[hits[0] is not None, hits[1] is not None] += 1
            digest_row(current_digest, [key, when, current, candidate, sorted(targets, key=int), hits])
            served += 1
            if name is None:
                continue
            saved = json.loads((DEST / (name + '.json')).read_bytes())
            saved.pop('development_month')
            if saved != selector.examples[name]:
                raise ValueError('HTTP verification did not use the published case')
            cases[name] = {'http_status': status, 'baseline_first_hit': saved['baseline']['first_hit_rank'],
                           'candidate_first_hit': saved['candidate']['first_hit_rank']}
        status, homepage = request(port, '/api/popular-products?scenario=purchase')
        if status != 200 or len(homepage['recommendations']) != 10:
            raise ValueError('Expected the ten original homepage purchase items')
        for row in homepage['recommendations']:
            status, answer = request(port, ROUTE + row['item_id'] + '/compare-cross-category')
            if (status != 200 or answer['as_of'] != '2015-08-01T00:00:00.000Z'
                    or not len(answer['candidate']) == len(answer['baseline']) == 10):
                raise ValueError('A homepage item failed the default-time HTTP comparison')
    if set(cases) != {'cross-gain', 'cross-loss'}:
        raise ValueError('Missing an August HTTP replay case')
    matched = {'both_hit': outcomes[True, True], 'candidate_only_gained': outcomes[False, True],
               'baseline_only_lost': outcomes[True, False], 'both_missed': outcomes[False, False]}
    expected = json.loads(SERVED.read_bytes())['months'][month]['inside_catalog']['paired']
    if served != expected['scored_queries'] or any(expected[name] != count for name, count in matched.items()):
        raise ValueError('The HTTP current-versus-cross hit pairs differ from the scored in-catalog roster')
    return {'scope': 'Local training-mode QA on the frozen August development roster; no exposure or sales labels.',
            'scorable_august_queries_compared_at_transaction_time': queries, 'baseline_and_candidate_seats_compared': queries * 20,
            'historical_queries_http_200_with_matching_rankings_and_support': served,
            'historical_queries_http_404_also_absent_from_original_product_catalog': outside,
            'current_reference_http_comparison': {'matched_ranked_seats': served * 20, 'unknown_product_responses': outside,
                                                  **matched, 'rankings_targets_and_first_hits_sha256': current_digest.hexdigest()},
            'distinct_outside_catalog_seeds_http_404': len(missing),
            'cross_seats_with_matching_support_and_target_category': cross_seats, 'homepage_products_verified_via_http': 10,
            'http_cases': cases, 'frozen_candidate_sha256': frozen['category_baseline_and_cross_candidate_slots_sources_targets_sha256'],
            'local_rankings_and_support_sha256': signature.hexdigest(), 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = verify()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit('Local purchase category verification differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(result['scorable_august_queries_compared_at_transaction_time'], result['http_cases'])


if __name__ == '__main__':
    main()
