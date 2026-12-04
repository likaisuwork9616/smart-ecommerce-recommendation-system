"""Check the rebuilt recommendation API through the application's real route handlers."""
from fastapi.testclient import TestClient

from api.main import create_rebuilt_app


ROUTES = {'browse': 'also-viewed', 'cart': 'also-added', 'purchase': 'also-bought'}
DIRECT = {'browse': 'cooccurrence', 'cart': 'coadd', 'purchase': 'cobuy'}


def verify(client):
    info = client.get('/api/catalog-info').raise_for_status().json()
    if info['mode'] != 'training' or info['product_count'] != 198_946:
        raise ValueError('Unexpected rebuilt browsing catalog')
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
    missing = client.get('/api/recommendations/also-viewed/999999999999999')
    invalid = client.get('/api/popular-products', params={'top_k': 11})
    if (missing.status_code, invalid.status_code) != (404, 422):
        raise ValueError('Unexpected rebuilt recommendation error response')


def main():
    with TestClient(create_rebuilt_app()) as client:
        verify(client)
    print('Verified three popularity lists, three product lists, the purchase comparison, 404 and 422.')


if __name__ == '__main__':
    main()
