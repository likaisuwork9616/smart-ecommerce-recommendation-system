"""Capture reproducible, installation-free examples from the public FastAPI service."""
import argparse
import json
from pathlib import Path

from scripts.benchmark_local_recommendation_api import ROUTES, fetch, server


OUTPUT = Path(__file__).resolve().parents[1] / 'docs' / 'api'
LABELS = {'browse': '瀏覽', 'cart': '加購', 'purchase': '購買'}


def cases():
    yield 'catalog', '商品名冊', '所有可查商品', '/api/catalog-info', 200
    for scenario, label in LABELS.items():
        yield f'popular-{scenario}', '熱門商品', f'熱門{label}前三名', f'/api/popular-products?scenario={scenario}&top_k=3', 200
    for alias, group in [('A', '商品 A · 有共同配對'), ('B', '商品 B · 熱門補位')]:
        for scenario, route in ROUTES.items():
            yield f'{scenario}-{alias}', group, f'商品 {alias} 的{LABELS[scenario]}前十名', f'/api/recommendations/{route}/pub-{alias}', 200
    yield 'missing', '錯誤回應', '查詢沒有商品卡的代號', '/api/recommendations/also-viewed/pub-missing', 404
    yield 'limit', '錯誤回應', '要求第十一席', '/api/popular-products?top_k=11', 422


def capture_at(port):
    examples = []
    _, status, schema = fetch(port, '/openapi.json')
    if status != 200 or '公開作品集' not in schema['info']['title']:
        raise ValueError('Expected the public API schema')
    for key, group, label, path, expected in cases():
        _, status, body = fetch(port, path)
        if status != expected:
            raise ValueError(f'{path}: expected {expected}, got {status}')
        examples.append({'id': key, 'group': group, 'label': label, 'path': path, 'status': status, 'body': body})
    return {'openapi.json': schema, 'examples.json': examples}


def capture():
    with server('public_demo') as (port, _):
        return capture_at(port)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Compare every saved response with a fresh HTTP call.')
    args = parser.parse_args()
    for name, data in capture().items():
        path = OUTPUT / name
        if args.check:
            if json.loads(path.read_bytes()) != data:
                raise SystemExit('Public API reference differs from HTTP: ' + name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
        print(name)


if __name__ == '__main__':
    main()
