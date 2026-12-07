"""Check the rebuilt recommendation API through the application's real route handlers."""
import argparse

from fastapi.testclient import TestClient

from api.main import create_rebuilt_app


ROUTES = {'browse': 'also-viewed', 'cart': 'also-added', 'purchase': 'also-bought'}
DIRECT = {'browse': 'cooccurrence', 'cart': 'coadd', 'purchase': 'cobuy'}


def verify_purchase_categories(client, popular):
    cross_slots = 0
    for slot in popular:
        path = f"/api/recommendations/also-bought/{slot['item_id']}"
        original = client.get(path).raise_for_status().json()['recommendations']
        same = client.get(f'{path}/compare-cross-category', params={'basis': 'same'}).raise_for_status().json()
        current = client.get(f'{path}/compare-cross-category', params={'basis': 'current'}).raise_for_status().json()
        rankings = [same['baseline'], current['baseline'], current['candidate']]
        if (same['item_id'] != slot['item_id'] or current['item_id'] != slot['item_id']
                or same['candidate'] != current['candidate']
                or any([row['rank'] for row in ranking] != list(range(1, 11))
                       or len({row['item_id'] for row in ranking}) != 10 for ranking in rankings)
                or [(row['item_id'], row['source']) for row in current['baseline']]
                != [(row['item_id'], row['source']) for row in original]):
            raise ValueError('Unexpected category comparison for a popular purchase product')
        for row in current['candidate']:
            if row['source'] == 'cross_category':
                if not row.get('target_training_category') or row.get('supporting_training_visitors', 0) < 2:
                    raise ValueError('Expected training support for the cross-category seat')
                cross_slots += 1
    if cross_slots == 0:
        raise ValueError('No cross-category candidates among the ten popular purchase products')
    return cross_slots


def verify(client, *, with_categories=False):
    info = client.get('/api/catalog-info').raise_for_status().json()
    if info['mode'] != 'training' or info['product_count'] != 198_946:
        raise ValueError('Unexpected rebuilt browsing catalog')
    if with_categories and not info.get('cross_category_lookup'):
        raise ValueError('Rebuilt product categories are missing')
    cross_slots = None
    for scenario, route in ROUTES.items():
        popular = client.get('/api/popular-products', params={'scenario': scenario}).raise_for_status().json()
        item = popular['recommendations'][0]['item_id']
        response = client.get(f'/api/recommendations/{route}/{item}').raise_for_status().json()
        rows = response['recommendations']
        if (len(popular['recommendations']) != 10 or len({row['item_id'] for row in rows}) != 10
                or [row['rank'] for row in rows] != list(range(1, 11))
                or {row['source'] for row in rows} - {DIRECT[scenario], 'popularity', 'popular'}):
            raise ValueError(f'Unexpected rebuilt {scenario} recommendations')
        if scenario == 'purchase':
            comparison = client.get(f'/api/recommendations/{route}/{item}/compare-coadd').raise_for_status().json()
            if comparison['baseline'] != rows or len(comparison['candidate']) != 10:
                raise ValueError('Unexpected purchase comparison')
            if with_categories:
                cross_slots = verify_purchase_categories(client, popular['recommendations'])
    missing = client.get('/api/recommendations/also-viewed/999999999999999')
    invalid = client.get('/api/popular-products', params={'top_k': 11})
    if (missing.status_code, invalid.status_code) != (404, 422):
        raise ValueError('Unexpected rebuilt recommendation error response')
    return cross_slots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--with-categories', action='store_true', help='Verify current and same-category purchase comparisons.')
    args = parser.parse_args()
    with TestClient(create_rebuilt_app()) as client:
        cross_slots = verify(client, with_categories=args.with_categories)
    print('Verified three popularity lists, three product lists, the purchase comparison, 404 and 422.')
    if args.with_categories:
        print(f'Verified both category comparisons for the ten popular purchase products and {cross_slots} cross-category seats.')


if __name__ == '__main__':
    main()
