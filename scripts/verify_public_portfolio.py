"""Verify the public recommendation release on loopback using only the API dependencies."""
from collections import Counter
from html.parser import HTMLParser
import json
import re
from urllib.parse import unquote, urlsplit

from scripts.benchmark_local_recommendation_api import ROOT, ROUTES, fetch, server
from scripts.export_public_api_reference import capture_at


REPO = '/likaisuwork9616/smart-ecommerce-recommendation-system'
CARD_GROUPS = ('popular-products', 'returning-home-products', 'returning-home-promotion-products')


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_cards(port, snapshots):
    cards = {card['item']: card for card in read(snapshots / 'cases.json').values()}
    for name in CARD_GROUPS:
        group = read(snapshots / (name + '.json'))
        require(not cards.keys() & group.keys(), f'Conflicting public aliases in {name}')
        cards.update(group)
    _, status, info = fetch(port, '/api/catalog-info')
    ids = info['product_ids']
    require(status == 200 and info['mode'] == 'public_demo' and '匿名代號' in info['description']
            and len(cards) == info['product_count'] == len(ids) == 63
            and {'pub-' + key for key in cards} == set(ids), 'Published catalog aliases differ')
    homepage = read(snapshots / 'popularity.json')
    end = homepage['training_window_utc']['end_exclusive']
    ranking_count = product_seats = popularity_seats = 0
    for scenario, route in ROUTES.items():
        popular_source = 'popularity' if scenario == 'browse' else 'popular'
        _, status, body = fetch(port, '/api/popular-products?scenario=' + scenario)
        rows = [{'rank': n, 'item_id': 'pub-' + row['item'], 'count': row['count'], 'source': popular_source}
                for n, row in enumerate(homepage['rankings'][scenario], 1)]
        require(status == 200 and len(rows) == 10 and body == {
            'as_of': end, 'strategy': 'popular', 'scenario': scenario, 'item_id': None, 'recommendations': rows
        }, f'Homepage counts, ranks or sources differ in {scenario}')
        popularity_seats += len(rows)
        for alias, card in cards.items():
            item = 'pub-' + alias
            _, status, body = fetch(port, f'/api/recommendations/{route}/{item}')
            rows = [{'rank': n, 'item_id': 'pub-' + target, 'source': popular_source if source == 'popular' else source}
                    for n, (target, source) in enumerate(card['rankings'][scenario], 1)]
            require(status == 200 and len(rows) == 10 and body == {
                'as_of': end, 'strategy': route.replace('-', '_'), 'scenario': scenario, 'item_id': item,
                'recommendations': rows
            }, f'Product ranks or sources differ in {scenario}/{item}')
            ranking_count += 1
            product_seats += len(rows)
    return {'catalog_aliases': len(ids), 'product_rankings': ranking_count, 'product_seats': product_seats,
            'popularity_seats_with_counts': popularity_seats}


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if 'id' in values:
            self.ids.add(values['id'])
        key = {'a': 'href', 'link': 'href', 'script': 'src', 'img': 'src'}.get(tag)
        if key in values:
            self.urls.append(values[key])


def static_files(root):
    """Check the local href/src graph, JSON data literals and the evidence page's report destinations."""
    docs = root / 'docs'
    pending = [docs / 'index.html']
    visited, assets, reports, readme_fragments = set(), set(), set(), set()
    referenced_ids = []
    page_ids = {}
    while pending:
        page = pending.pop()
        if page in visited:
            continue
        visited.add(page)
        links = Links()
        links.feed(page.read_text(encoding='utf-8'))
        page_ids[page] = links.ids
        for raw in links.urls:
            url = urlsplit(raw)
            path, fragment = unquote(url.path), unquote(url.fragment)
            if url.netloc or url.scheme:
                if url.netloc == 'github.com' and path == REPO and fragment:
                    readme_fragments.add(fragment)
                if url.netloc == 'github.com' and path.startswith(REPO + '/blob/main/reports/'):
                    reports.add(root / path.removeprefix(REPO + '/blob/main/'))
                continue
            target = (page.parent / path).resolve() if path else page
            if target.is_dir():
                target /= 'index.html'
            require(target.is_relative_to(docs) and target.is_file(), f'Missing local destination on {page.name}: {raw}')
            if target.suffix == '.html':
                pending.append(target)
                if fragment:
                    referenced_ids.append((target, fragment))
                continue
            assets.add(target)
            if target.suffix == '.js':
                script = target.read_text(encoding='utf-8')
                for spec in re.findall(r'''["']([.\w/-]+\.json)["']''', script):
                    # Product-page cards use the shared snapshot directory plus a selected filename.
                    folder = target.parent if target == docs / 'recommendation-demo/demo.js' else page.parent
                    resource = (folder / spec).resolve()
                    require(resource.is_relative_to(docs), f'Unexpected JSON path in {target.name}: {spec}')
                    assets.add(resource)
    for page, fragment in referenced_ids:
        require(fragment in page_ids[page], f'Missing local HTML fragment {page.name}#{fragment}')
    readme = (root / 'README.md').read_text(encoding='utf-8')
    for fragment in readme_fragments:
        require(f'id="{fragment}"' in readme or re.search(r'^#{1,6} +' + re.escape(fragment) + r'\s*$', readme, re.M),
                f'Missing repository README section: {fragment}')
    scores = docs / 'category-fill/scores.json'
    if scores in assets:
        for months in read(scores).values():
            for entry in months.values():
                reports.add(root / entry['report'])
    for target in sorted(assets | reports):
        require(target.is_relative_to(root) and target.is_file() and target.stat().st_size > 0, f'Missing resource: {target.name}')
        if target in reports:
            require(target.resolve().is_relative_to(root / 'reports'), f'Unexpected report path: {target.name}')
        if target.suffix == '.json':
            read(target)
        if target.suffix == '.png':
            with target.open('rb') as stream:
                require(stream.read(8) == b'\x89PNG\r\n\x1a\n', f'Invalid image: {target.name}')
    counts = Counter(p.suffix for p in assets)
    return {'reachable_html_pages': len(visited), 'javascript_files': counts['.js'], 'stylesheets': counts['.css'],
            'images': counts['.png'], 'public_json_files': counts['.json'], 'linked_report_json_files': len(reports),
            'repository_readme_fragments': len(readme_fragments)}


def verify():
    with server('public_demo') as (port, _):
        result = verify_cards(port, ROOT / 'docs/recommendation-demo')
        reference = capture_at(port)
        for name, actual in reference.items():
            require(actual == read(ROOT / 'docs/api' / name), f'Published API reference differs from HTTP: {name}')
        result.update(http_examples=len(reference['examples.json']), openapi_paths=len(reference['openapi.json']['paths']))
    result['local_published_links'] = static_files(ROOT)
    return result


if __name__ == '__main__':
    print(json.dumps(verify(), indent=2))
