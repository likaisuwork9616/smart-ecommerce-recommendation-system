"""Check the rebuilt recommendation API and optionally a running replay service."""
import argparse
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

import httpx


ROUTES = {'browse': 'also-viewed', 'cart': 'also-added', 'purchase': 'also-bought'}
DIRECT = {'browse': 'cooccurrence', 'cart': 'coadd', 'purchase': 'cobuy'}
REPLAY_COUNTS = {'recency': 2, 'k1': 2, 'k1_recency': 2, 'cart': 2, 'cart_fill': 2, 'purchase_fill': 2}


class ResponseFingerprint:
    def __init__(self):
        self.digest = sha256()
        self.count = 0

    def observe(self, response):
        content_type = response.headers.get('content-type', '').partition(';')[0].strip().lower()
        if content_type != 'application/json':
            return
        response.read()
        request = response.request
        entry = [request.method, request.url.raw_path.decode('ascii'), response.status_code, response.json()]
        self.digest.update(json.dumps(entry, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii'))
        self.digest.update(b'\n')
        self.count += 1

    def summary(self):
        return {'json_responses': self.count, 'sha256': self.digest.hexdigest()}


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
        popular = client.get('/api/popular-products', params={'scenario': scenario}).raise_for_status().json()['recommendations']
        if len(popular) != 10:
            raise ValueError(f'Unexpected rebuilt {scenario} popularity list')
        item = popular[0]['item_id']
        response = client.get(f'/api/recommendations/{route}/{item}').raise_for_status().json()
        rows = response['recommendations']
        if (len({row['item_id'] for row in rows}) != 10
                or [row['rank'] for row in rows] != list(range(1, 11))
                or {row['source'] for row in rows} - {DIRECT[scenario], 'popularity', 'popular'}):
            raise ValueError(f'Unexpected rebuilt {scenario} recommendations')
        if scenario == 'purchase':
            comparison = client.get(f'/api/recommendations/{route}/{item}/compare-coadd').raise_for_status().json()
            if comparison['baseline'] != rows or len(comparison['candidate']) != 10:
                raise ValueError('Unexpected purchase comparison')
            if with_categories:
                cross_slots = verify_purchase_categories(client, popular)
    missing = client.get('/api/recommendations/also-viewed/999999999999999')
    invalid = client.get('/api/popular-products', params={'top_k': 11})
    if (missing.status_code, invalid.status_code) != (404, 422):
        raise ValueError('Unexpected rebuilt recommendation error response')
    return cross_slots


def verify_replay(client, *, with_categories=False):
    page = client.get('/replay').raise_for_status()
    if 'text/html' not in page.headers.get('content-type', ''):
        raise ValueError('Expected the recommendation replay page')
    data = client.get('/api/replay').raise_for_status().json()
    groups = {name: len(data.get(name, {}).get('cases', ())) for name in REPLAY_COUNTS}
    groups['p0_vs_c1'] = len(data.get('cases', ()))
    if groups != {**REPLAY_COUNTS, 'p0_vs_c1': 4}:
        raise ValueError(f'Expected all sixteen rebuilt replay cases, received {groups}')
    catalog = client.get('/api/catalog', params={'scope': 'product'}).raise_for_status().json()
    if catalog['total'] != 199_125 or not catalog['items']:
        raise ValueError('Unexpected rebuilt replay product catalog')
    if with_categories:
        item = catalog['items'][0]['item_id']
        preview = client.get('/api/category-preview', params={'item_id': item, 'at': '2015-08-01T00:00:00Z'})
        result = preview.raise_for_status().json()
        if result['item_id'] != item or any(len(result[name]) != 10 for name in ('baseline', 'candidate')):
            raise ValueError('Unexpected category preview on the replay service')
    return {'groups': groups, 'catalog_items': catalog['total']}


def verify_cart_preview(client):
    purchase = client.get('/api/popular-products', params={'scenario': 'purchase'}).raise_for_status().json()
    browse = client.get('/api/popular-products', params={'scenario': 'browse'}).raise_for_status().json()
    item = purchase['recommendations'][0]['item_id']
    path = f'/api/recommendations/also-bought/{item}'
    original = client.get(path).raise_for_status().json()
    baseline = original['recommendations']
    excluded = {item, *(row['item_id'] for row in baseline)}
    recent = next((row['item_id'] for row in browse['recommendations'] if row['item_id'] not in excluded), None)
    if recent is None or len(baseline) != 10 or baseline[-1]['source'] != 'popular':
        raise ValueError('Expected an available recent product and a replaceable purchase seat')

    direct = sum(row['source'] == 'cobuy' for row in baseline)
    seats = [(row['item_id'], row['source']) for row in baseline]
    candidate = seats[:direct] + [(recent, 'recent_view')] + seats[direct:-1]
    added = 2_000_000
    lookback_ms = 30 * 60 * 1000
    cases = ((added - lookback_ms, True), (added - lookback_ms - 1, False), (added, False))
    for viewed, eligible in cases:
        result = client.post(f'{path}/compare-recent-views', json={
            'added_at_ms': added, 'views': [{'item_id': recent, 'viewed_at_ms': viewed}],
        }).raise_for_status().json()
        expected_ranking = [{'rank': rank, 'item_id': product, 'source': source}
                            for rank, (product, source) in enumerate(candidate if eligible else seats, 1)]
        expected_selection = ('replaced', viewed, direct + 1, baseline[-1]['item_id']) if eligible else (
            'no_qualifying_view', None, None, None)
        selection = tuple(result[key] for key in ('reason', 'recent_viewed_at_ms', 'inserted_rank', 'replaced_item_id'))
        if (result['item_id'] != item or result['as_of'] != original['as_of'] or result['baseline'] != baseline
                or result['candidate'] != expected_ranking or selection != expected_selection):
            raise ValueError(f'Unexpected purchase preview at {added - viewed} ms before cart addition')
    return {'checked_instants': len(cases), 'seats_checked': len(cases) * 2 * len(baseline), 'inserted_rank': direct + 1}


def verify_first_view(client):
    page = client.get('/visitor/').raise_for_status()
    if 'text/html' not in page.headers.get('content-type', ''):
        raise ValueError('Expected the historical visitor page')
    example = client.get('/visitor/examples.json').raise_for_status().json()
    before_clock, first_clock = (datetime.fromisoformat(example[key]) for key in ('before', 'after'))
    visitor = str(example['visitor_id'])
    if not visitor.isascii() or not visitor.isdigit() or first_clock - before_clock != timedelta(milliseconds=1):
        raise ValueError('Unexpected first-view example')

    endpoint = f'/api/recommendations/user/{visitor}'
    before, after = (client.get(endpoint, params={'as_of': example[key]}) for key in ('before', 'after'))
    if (before.status_code, after.status_code) != (200, 200):
        raise ValueError(f'First-view query returned HTTP {before.status_code} and {after.status_code}')
    first, second = before.json(), after.json()
    if ((first['distinct_viewed_items'], first['history_items_with_pairs'], second['distinct_viewed_items'],
         second['history_items_with_pairs']) != (0, 0, 1, 1)
            or (first['as_of'], second['as_of']) != (example['before'], example['after'])):
        raise ValueError('First-view history did not change at the expected observation time')
    baseline, candidate = first['recommendations'], second['recommendations']
    for ranking in (baseline, candidate):
        if [row['rank'] for row in ranking] != list(range(1, 11)):
            raise ValueError('Expected ten ordered seats for each visitor recommendation')
    if ({row['source'] for row in baseline} != {'popularity'}
            or not any(row['source'] == 'cooccurrence' for row in candidate)
            or [row['item_id'] for row in baseline] == [row['item_id'] for row in candidate]):
        raise ValueError('First-view recommendation did not change from the popularity fallback')
    return {'checked_instants': 2, 'seats_checked': len(baseline) + len(candidate),
            'distinct_views_before': first['distinct_viewed_items'], 'distinct_views_at_first_view': second['distinct_viewed_items']}


def api_client(url, *, fingerprint=None):
    if url is not None:
        client = httpx.Client(base_url=url, timeout=60, follow_redirects=True, trust_env=False)
    else:
        from fastapi.testclient import TestClient
        from api.main import create_rebuilt_app

        client = TestClient(create_rebuilt_app())
    if fingerprint is not None:
        client.event_hooks['response'].append(fingerprint.observe)
    return client


def verify_services(api_url, replay_url, *, with_categories, with_visitor, collect_fingerprints):
    product_fingerprint = ResponseFingerprint() if collect_fingerprints else None
    with api_client(api_url, fingerprint=product_fingerprint) as client:
        cross_slots = verify(client, with_categories=with_categories)
        cart_preview = verify_cart_preview(client)
        visitor = verify_first_view(client) if with_visitor else None
    replay = None
    replay_fingerprint = None
    if replay_url is not None:
        replay_fingerprint = ResponseFingerprint() if collect_fingerprints else None
        with api_client(replay_url, fingerprint=replay_fingerprint) as client:
            replay = verify_replay(client, with_categories=with_categories)
    return {'status': 'verified', 'product_routes': len(ROUTES), 'cross_category_seats': cross_slots,
            'cart_preview': cart_preview, 'replay': replay, 'visitor': visitor,
            'response_fingerprints': {'product': product_fingerprint.summary() if product_fingerprint else None,
                                      'replay': replay_fingerprint.summary() if replay_fingerprint else None}}


def read_expected_report(path):
    report = json.loads(path.read_bytes())
    if isinstance(report, dict) and 'verification' in report:
        report = report['verification']
    if not isinstance(report, dict) or report.get('status') != 'verified':
        raise ValueError('Expected a verified HTTP report')
    fingerprints = report.get('response_fingerprints')
    if not isinstance(fingerprints, dict) or fingerprints.keys() != {'product', 'replay'}:
        raise ValueError('Expected product and replay fingerprint fields')
    for service, receipt in fingerprints.items():
        if service == 'replay' and receipt is None:
            continue
        if (not isinstance(receipt, dict) or type(receipt.get('json_responses')) is not int
                or receipt['json_responses'] < 0 or not isinstance(receipt.get('sha256'), str)
                or not re.fullmatch(r'[0-9a-f]{64}', receipt['sha256'])):
            raise ValueError(f'Invalid expected {service} response fingerprint')
    return report


def verification_differences(expected, actual):
    differences = []
    for key in sorted(expected.keys() | actual.keys()):
        if key == 'response_fingerprints':
            for service in ('product', 'replay'):
                if expected[key][service] != actual[key][service]:
                    differences.append(f'{key}.{service}')
        elif key not in expected or key not in actual or (
                json.dumps(expected[key], sort_keys=True) != json.dumps(actual[key], sort_keys=True)):
            differences.append(key)
    return differences


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api-url', help='Base URL of a running rebuilt product API')
    parser.add_argument('--replay-url', help='Base URL of a running rebuilt replay service')
    parser.add_argument('--with-categories', action='store_true', help='Verify both category comparisons and any replay preview')
    parser.add_argument('--with-visitor', action='store_true', help='Verify the same visitor before and at their first view')
    parser.add_argument('--expect-report', type=Path, help='Compare with a previous JSON report or a published verification receipt')
    parser.add_argument('--json', action='store_true', help='Write verified counts and JSON response fingerprints')
    args = parser.parse_args()
    expected = None
    if args.expect_report is not None:
        try:
            expected = read_expected_report(args.expect_report)
        except (OSError, ValueError) as error:
            parser.error(f'Cannot read expected HTTP report: {error}')
    report = verify_services(args.api_url, args.replay_url, with_categories=args.with_categories,
                             with_visitor=args.with_visitor, collect_fingerprints=args.json or expected is not None)
    if expected is not None:
        differences = verification_differences(expected, report)
        if differences:
            parser.exit(1, f"HTTP verification differs in {', '.join(differences)}\n")
    if args.json:
        print(json.dumps(report, indent=2))
        return
    print('Verified three popularity lists, three product lists, the purchase comparison, 404 and 422.')
    print(f"Verified {report['cart_preview']['seats_checked']} seats across three cart preview times.")
    if args.with_categories:
        print(f"Verified both category comparisons for the ten popular purchase products and {report['cross_category_seats']} cross-category seats.")
    replay, visitor = report['replay'], report['visitor']
    if replay is not None:
        print(f"Verified {sum(replay['groups'].values())} replay cases and the {replay['catalog_items']:,}-item catalog.")
    if visitor is not None:
        print(f"Verified {visitor['seats_checked']} visitor seats before and at the first view.")
    if expected is not None:
        print('Matched the expected HTTP verification report.')


if __name__ == '__main__':
    main()
