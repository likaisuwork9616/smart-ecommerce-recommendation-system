"""Verify both purchase rankings for every frozen basket item over loopback HTTP."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.client import HTTPConnection
import json

from api.main import AS_OF
from api.serving_cache import MANIFEST, load_if_prepared
from scripts.benchmark_local_recommendation_api import fetch, server
from scripts.c1_demo_model import C1DemoModel
from scripts.evaluate_cart_recommendations import ROOT, TOP_K, digest_row
from scripts.verify_purchase_coadd_fallback import raw_rank


OUTPUT = ROOT / 'reports/mainline/local_purchase_comparison_api_verification_20261201.json'
ROUTE = '/api/recommendations/also-bought/'


def reference(seed, state):
    # Independent raw-ledger oracle builds each list directly from its priority layers.
    direct = ('cobuy', state['purchase_neighbors'].get(seed, ()))
    cart = ('coadd', state['cart_neighbors'].get(seed, ()))
    popular = ('popular', state['popular_purchases'])
    return [raw_rank(seed, layers) for layers in ((direct, popular), (direct, cart, popular))]


def check_rows(data, seed, expected, limit):
    def rows(slots):
        return [{'rank': i, 'item_id': item, 'source': source} for i, (item, source) in enumerate(slots[:limit], 1)]

    if any(len(slots) != TOP_K for slots in expected) or data != {
            'as_of': AS_OF, 'item_id': seed, 'baseline': rows(expected[0]), 'candidate': rows(expected[1])}:
        raise ValueError('HTTP response differs from independent layer-by-layer purchase ranking')


def verify_batch(port, seeds, state):
    digest = sha256()
    changes, sources = Counter(), Counter()
    connection = HTTPConnection('127.0.0.1', port, timeout=180)
    try:
        for seed in seeds:
            expected = reference(seed, state)
            connection.request('GET', ROUTE + seed + '/compare-coadd')
            response = connection.getresponse()
            actual = json.loads(response.read())
            if response.status != 200:
                raise ValueError('A frozen basket product failed its HTTP lookup')
            check_rows(actual, seed, expected, TOP_K)
            digest_row(digest, [seed, *expected])
            old, new = expected
            old_ids, new_ids = [item for item, _ in old], [item for item, _ in new]
            changes['any_coadd'] += any(s == 'coadd' for _, s in new)
            changes['ranked_product_ids_change'] += old_ids != new_ids
            changes['product_membership_changes'] += set(old_ids) != set(new_ids)
            changes['only_sources_change'] += old_ids == new_ids and old != new
            sources.update(s for _, s in new)
    finally:
        connection.close()
    return digest.hexdigest(), changes, sources


def study():
    prepared = load_if_prepared(ROOT)
    if prepared is None:
        raise ValueError('Prepare the verified local serving index first: python -m api.serving_cache --prepare')
    basket = prepared.baskets
    state = basket.serving_state()
    seeds = sorted(basket.item_ids, key=int)
    browse = C1DemoModel.load(ROOT)
    browse_only = next(row['item_id'] for row in browse.search(prefix='1', limit=TOP_K * 10)
                       if row['item_id'] not in basket.item_ids)
    missing = '999999999999999'
    if missing in basket.item_ids or browse.search(missing, 1):
        raise ValueError('The missing catalog control is a trained product')
    digest = sha256()
    changes, sources = Counter(), Counter()
    with server('training') as (port, _):
        # Each contiguous group commits its ascending seeds; the final hash commits those group hashes in order.
        batches = [seeds[i:i + 256] for i in range(0, len(seeds), 256)]
        with ThreadPoolExecutor(max_workers=6) as workers:
            for group_hash, group_changes, group_sources in workers.map(lambda group: verify_batch(port, group, state), batches):
                digest_row(digest, group_hash)
                changes.update(group_changes)
                sources.update(group_sources)
        _, status, homepage = fetch(port, '/api/popular-products?scenario=purchase')
        if status != 200 or [(s['item_id'], s['count']) for s in homepage['recommendations']] != [
                tuple(pair) for pair in prepared.popularity['purchase']]:
            raise ValueError('Purchase homepage differs from the frozen popularity list')
        paired_homepage_ranks = [s['rank'] for s in homepage['recommendations']
                                 if any(layer == 'coadd' for _, layer in reference(s['item_id'], state)[1])]
        controls = [browse_only, next(seed for seed in seeds if any(s == 'coadd' for _, s in reference(seed, state)[1]))]
        for seed in controls:
            expected = reference(seed, state)
            for length in (1, 4, TOP_K):
                _, status, body = fetch(port, ROUTE + seed + '/compare-coadd?top_k=' + str(length))
                if status != 200:
                    raise ValueError('Training catalog control could not be queried')
                check_rows(body, seed, expected, length)
            _, status, original = fetch(port, ROUTE + seed)
            if status != 200 or original['recommendations'] != body['baseline']:
                raise ValueError('Default purchase product page differs from the unchanged baseline')
        bad = [(ROUTE + missing + '/compare-coadd', 404), (ROUTE + 'pub-06/compare-coadd', 422),
               (ROUTE + controls[0] + '/compare-coadd?top_k=0', 422), (ROUTE + controls[1] + '/compare-coadd?top_k=11', 422)]
        if any(fetch(port, url)[1] != expected for url, expected in bad):
            raise ValueError('Unexpected boundary response from the training service')
    with server('public_demo') as (port, _):
        if fetch(port, ROUTE + 'pub-06/compare-coadd')[1] != 404:
            raise ValueError('Experimental route is exposed on the public catalog')
    manifest = json.loads((ROOT / MANIFEST).read_bytes())
    if len(seeds) != manifest['equivalence']['basket_catalog_items'] or sum(sources.values()) != len(seeds) * TOP_K:
        raise ValueError('Full training basket catalog was not checked')
    return {'scope': 'All distinct products in the verified pre-August cart/purchase index, each checked once. '
                     'Counts describe possible rankings per product, not visitor queries or historical conversions.',
            'input_manifest': MANIFEST.as_posix(), 'prepared_artifact_sha256': manifest['artifact']['sha256'],
            'as_of': AS_OF, 'basket_products_checked': len(seeds), 'rankings_checked': len(seeds) * 2,
            'rank_item_source_seats_checked': len(seeds) * TOP_K * 2,
            'frozen_basket_product_counts': dict(sorted(changes.items())), 'candidate_seat_sources': dict(sorted(sources.items())),
            'ordered_groups_of_256_all_products_and_both_rankings_sha256': digest.hexdigest(),
            'homepage_popular_purchase_ranks_that_open_a_product_with_coadd_seats': paired_homepage_ranks,
            'additional_controls': {'browse_only_products': 1, 'direct_coadd_products': 1,
                                    'checked_top_k': [1, 4, 10], 'default_purchase_lists_compared': 2,
                                    'missing_training_product_404': 1, 'invalid_training_requests_422': 3,
                                    'public_mode_comparison_route_404': 1},
            'formal_scored_queries': 0, 'reserved_test_ranked_queries': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise ValueError('Published purchase comparison HTTP verification differs')
    else:
        OUTPUT.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(result['basket_products_checked'], 'basket products;', result['rank_item_source_seats_checked'], 'verified seats.')


if __name__ == '__main__':
    main()
