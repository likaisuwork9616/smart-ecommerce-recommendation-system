"""Verify the public recommendation release and optionally compare a deployed Pages site."""
import argparse
from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
from http.client import IncompleteRead
import json
import re
from ssl import SSLCertVerificationError, SSLEOFError
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import urlopen

from api.public_demo import validate_fallback_order
from scripts.benchmark_local_recommendation_api import ROOT, ROUTES, fetch, server
from scripts.export_public_api_reference import capture_at
from scripts.export_first_cart_cross_panel import OUTPUT as CART_CROSS_PANEL, load as first_cart_cross_panel
from scripts import export_public_cross_purchase_cards as cross_cards
from scripts import export_public_product_rank_details as rank_details
from scripts.verify_public_purchase_comparison import verify_public_cards
from scripts.verify_first_cart_purchase_replays import verify as verify_next_order_replays
from scripts import export_first_cart_purchase_products as next_order_products
from scripts import export_first_cart_recent_position_cases as recent_position_cases
from scripts.verify_cart_recency_public_evidence import verify as verify_cart_recency


REPO = '/likaisuwork9616/smart-ecommerce-recommendation-system'
CARD_GROUPS = ('popular-products', 'returning-home-products', 'returning-home-promotion-products')
# Canonical public JSON from the release examples rebuilt against the frozen transaction ledgers.
PURCHASE_REPLAY_SHA256 = {
    'august-gain': 'c99326b4ecd10e299863cc7d279e25131bb70c8511c9429baa455d7723ffd281',
    'july-loss': 'aab8bb0faa23b10ac9013a86f8866e5f724ee58d3d25612c4af5272beee79ea5',
    'cross-gain': '7abb2caa1cfb4476dcd9cfe420a86b98e658e9e4d4ff3b89f8bb8a994466f63c',
    'cross-loss': 'ed55e9fdec7c5c3441c4d1fcc5f0dac670133c158493ad694862706201a5397b',
    'served-gain': 'a476de0e95164efec3fb9eb961c0e08d44c034cabc94368f0f5809fa8ac9047b',
    'served-loss': 'bd7489da8e78d0a9f852f6ddacad997886a6dbc6de741f0db98a8587cdb824c1',
}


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
        self.references = []
        self.label_targets = set()
        self.duplicate_ids = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if 'id' in values:
            key = values['id']
            if key in self.ids:
                self.duplicate_ids.add(key)
            self.ids.add(key)
            if tag in ('button', 'meter', 'output', 'progress', 'select', 'textarea') or (
                    tag == 'input' and (values.get('type') or '').lower() != 'hidden'):
                self.label_targets.add(key)
        if tag == 'label' and 'for' in values:
            self.references.append(('for', values['for']))
        for attribute in ('aria-labelledby', 'aria-controls', 'aria-describedby'):
            if attribute in values:
                tokens = (values[attribute] or '').split()
                self.references.extend((attribute, key) for key in tokens or [''])
        key = {'a': 'href', 'link': 'href', 'script': 'src', 'img': 'src'}.get(tag)
        if key in values:
            self.urls.append(values[key])

    def check_references(self, page):
        """Resolve forward references within the same static page, including every ID in an ARIA list."""
        require(not self.duplicate_ids, f'Duplicate HTML ID on {page}: {self.duplicate_ids}')
        for key in self.ids:
            require(key and not re.search(r'[\t\n\f\r ]', key), f'Invalid HTML ID on {page}')
        for attribute, key in self.references:
            targets = self.label_targets if attribute == 'for' else self.ids
            require(key in targets, f'Invalid {attribute} reference on {page}: {key}')


def fetch_deployed_file(url, path):
    delays = (0, 0.5, 1)
    for attempt, delay in enumerate(delays, start=1):
        if delay:
            sleep(delay)
        try:
            with urlopen(url, timeout=20) as response:
                require(response.status == 200, f'Unexpected HTTP {response.status} for Pages file {path}')
                return response.read()
        except (URLError, TimeoutError, ConnectionError, IncompleteRead, SSLCertVerificationError, SSLEOFError) as error:
            permanent_http = isinstance(error, HTTPError) and error.code not in (408, 429, 500, 502, 503, 504)
            certificate_error = isinstance(error, SSLCertVerificationError) or isinstance(
                getattr(error, 'reason', None), SSLCertVerificationError)
            if permanent_http or certificate_error or attempt == len(delays):
                raise ValueError(f'Cannot fetch deployed Pages file {path}: {error}') from error


def verify_deployed_files(docs, targets, pages_url):
    base = urlsplit(pages_url)
    require(base.scheme in ('http', 'https') and base.hostname and not (base.query or base.fragment),
            'Pages URL must be an HTTP base URL without a query or fragment')
    for target in sorted(targets):
        path = target.relative_to(docs).as_posix()
        route = path.removesuffix('index.html') if target.name == 'index.html' else path
        url = pages_url.rstrip('/') + '/' + quote(route)
        expected = target.read_bytes()
        actual = fetch_deployed_file(url, path)
        if target.suffix in ('.html', '.js', '.css', '.json', '.svg'):
            expected = expected.replace(b'\r\n', b'\n')
            actual = actual.replace(b'\r\n', b'\n')
        require(actual == expected, f'Deployed Pages content differs for {path}')
    return len(targets)


def static_files(root, pages_url=None):
    """Check the local href/src graph, JSON data literals and the evidence page's report destinations."""
    docs = root / 'docs'
    pending = [docs / 'index.html']
    visited, assets, reports, readme_fragments = set(), set(), set(), set()
    referenced_ids = []
    page_ids = {}
    reference_counts = Counter()
    while pending:
        page = pending.pop()
        if page in visited:
            continue
        visited.add(page)
        links = Links()
        links.feed(page.read_text(encoding='utf-8'))
        links.close()
        links.check_references(page.relative_to(docs))
        reference_counts.update(name for name, _ in links.references)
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
    result = {'reachable_html_pages': len(visited), 'javascript_files': counts['.js'], 'stylesheets': counts['.css'],
              'images': counts['.png'], 'public_json_files': counts['.json'], 'linked_report_json_files': len(reports),
              'repository_readme_fragments': len(readme_fragments),
              'html_ids': sum(map(len, page_ids.values())), 'label_targets': reference_counts['for'],
              'aria_references': sum(n for name, n in reference_counts.items() if name.startswith('aria-'))}
    if pages_url is not None:
        result['deployed_files'] = verify_deployed_files(docs, visited | assets, pages_url)
    return result


def check_fill_order(before, after, source):
    direct = [s for s in before if s[1] == 'cobuy']
    inserted = [s for s in after if s[1] == source]
    used = {i for i, _ in direct + inserted}
    expected = (direct + inserted + [pair for pair in before if pair[0] not in used])[:10]
    require(after == expected, 'Candidate must keep the direct prefix and the relative fallback order')
    return direct, inserted


def verify_purchase_replay(example, case, month, aggregate):
    served = case.startswith('served-')
    cross = served or case.startswith('cross-')
    gain = case.endswith('-gain')
    require(example['case'] == case and example['month'] == month and example['schema_version'] == 1
            and example.get('comparison') == ('served_cross' if served else 'cross_category' if cross else None),
            'Purchase case identity differs')
    seed, targets = example['seed'], example['transaction_targets']
    prefix = {'august-gain': 'A', 'july-loss': 'J', 'cross-gain': 'X', 'cross-loss': 'Y',
              'served-gain': 'P', 'served-loss': 'Q'}[case]
    def valid_alias(value):
        return isinstance(value, str) and bool(re.fullmatch(prefix + r'[0-9]{2,}', value))
    require(valid_alias(seed) and isinstance(targets, list) and targets and all(valid_alias(i) for i in targets)
            and len(set(targets)) == len(targets) and seed not in targets, 'Invalid seed or target aliases')
    if cross:
        seed_category = example.get('seed_query_category')
        require(isinstance(seed_category, str) and re.fullmatch(r'C[0-9]{2,}', seed_category), 'Invalid seed category alias')
    simple = ['cobuy', 'popular']
    same_sources = ['cobuy', 'category', 'popular']
    original_sources = same_sources if cross and not served else simple
    insert = 'cross_category' if cross else 'coadd'
    allowed_sources = {'baseline': original_sources,
                       'candidate': ['cobuy', insert, *(same_sources if cross else simple)[1:]]}
    if served:
        allowed_sources['same_category'] = same_sources
    normalized = {}
    ranks = {}
    for arm, allowed in allowed_sources.items():
        slots = example[arm]['slots']
        require(len(slots) == 10 and len({s['item'] for s in slots}) == 10, 'Expected ten distinct purchase items')
        previous, first = -1, None
        for rank, slot in enumerate(slots, 1):
            item, source = slot['item'], slot['source']
            require(type(slot['rank']) is int and slot['rank'] == rank and valid_alias(item) and item != seed
                    and source in allowed and allowed.index(source) >= previous, 'Invalid purchase rank, item or source order')
            previous = allowed.index(source)
            is_target = item in targets
            require(slot['in_transaction_targets'] is is_target, 'Purchase target flag disagrees with the transaction')
            if is_target and first is None:
                first = rank
            fields = {'rank', 'item', 'source', 'in_transaction_targets'}
            if source == 'cross_category':
                category = slot.get('target_training_category')
                count = slot.get('supporting_training_visitors')
                require(type(count) is int and count >= 2 and isinstance(category, str)
                        and re.fullmatch(r'C[0-9]{2,}', category) and category != example['seed_query_category'],
                        'Cross-category evidence requires a different known category and at least two training visitors')
                fields.update(['target_training_category', 'supporting_training_visitors'])
            require(set(slot) == fields, 'Unexpected or missing purchase evidence fields')
        stored = example[arm]['first_hit_rank']
        require(first == stored and (stored is None or type(stored) is int), 'First purchase hit rank differs')
        ranks[arm] = first
        normalized[arm] = [(s['item'], s['source']) for s in slots]
    require((ranks['candidate'] is not None) == gain and (ranks['baseline'] is None) == gain,
            'Purchase replay does not illustrate its named gain or loss')
    old, new = normalized['baseline'], normalized['candidate']
    previous = old
    if served:
        previous = normalized['same_category']
        check_fill_order(old, previous, 'category')
        require(ranks['same_category'] is None, 'The intermediate same-category list must miss in these two cases')
    direct, inserted = check_fill_order(previous, new, insert)
    require(inserted or (served and not gain), 'This example needs an inserted recommendation')
    if gain:
        require(new[ranks['candidate']-1][1] == insert, 'The gained hit must come from the illustrated fallback')
    if case == 'cross-loss':
        require(old[ranks['baseline']-1][1] == 'category', 'Expected a lost same-category purchase hit')
    if case == 'august-gain':
        require(0 < len(direct) < 10, 'Expected the gained hit to occur on a short direct purchase list')
    if served:
        path = 'cross_only' if gain else 'current_only'
        delta = aggregate['current_to_cross']
        pair = {'candidate_only_gained': delta['gained'], 'baseline_only_lost': delta['lost']}
        extra = {'eligible_examples': aggregate['hit_pattern'][path], 'same_to_cross': aggregate['same_to_cross'],
                 'three_rankings_targets_first_hits_sha256': aggregate['three_rankings_targets_first_hits_sha256']}
    elif cross:
        pair = aggregate['paired']
        rescued = aggregate['previous_three_list_misses']['rescued']
        extra = {'eligible_examples': rescued if gain else pair['baseline_only_lost'], 'rescued_three_list_misses': rescued,
                 'paired_roster_rankings_sha256': aggregate['category_baseline_and_cross_candidate_slots_sources_targets_sha256']}
    else:
        require(example['preserved_purchase_seats'] == len(direct) and example['inserted_cart_seats'] == len(inserted),
                'Reported preserved or inserted purchase seat counts differ')
        bands = aggregate['by_original_direct_purchase_list']
        pair = bands['all']['paired']
        extra = {'eligible_examples': bands['short']['paired']['candidate_only_gained'] if gain else pair['baseline_only_lost'],
                 'original_rankings_sha256': aggregate['existing_scorable_ranks_and_sources_sha256'],
                 'paired_roster_rankings_sha256': aggregate['paired_query_targets_slots_sources_sha256']}
    require(example['development_month'] == {
        'scored_queries': aggregate['scored_queries' if served else 'scorable_queries'], 'gained': pair['candidate_only_gained'],
        'lost': pair['baseline_only_lost'], **extra}, 'Scorable population, gains/losses or ranking identity differs')
    canonical = json.dumps(example, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    require(sha256(canonical.encode('ascii')).hexdigest() == PURCHASE_REPLAY_SHA256[case],
            'Purchase replay differs from the frozen case fingerprint: ' + case)
    return sum(map(len, normalized.values()))


def verify_purchase_replays(root):
    folder = root / 'docs/purchase-fallback'
    reports = root / 'reports/mainline'
    files = {'coadd': 'recommendation_purchase_coadd_fallback_20261201.json',
             'cross': 'recommendation_purchase_category_to_item_20261201.json',
             'served': 'purchase_served_hit_paths_20261201.json'}
    scores = {k: read(reports / file)['months'] for k, file in files.items()}
    cases = {'august-gain': ('coadd','2015-08'), 'july-loss': ('coadd','2015-07'),
             'cross-gain': ('cross','2015-08'), 'cross-loss': ('cross','2015-08'),
             'served-gain': ('served','2015-08'), 'served-loss': ('served','2015-08')}
    seats = sum(verify_purchase_replay(read(folder / (case + '.json')), case, month, scores[family][month])
                for case, (family, month) in cases.items())
    return {'cases': len(cases), 'ranked_lists': seats // 10, 'ranked_seats': seats}


def verify(pages_url=None):
    with server('public_demo') as (port, _):
        result = verify_cards(port, ROOT / 'docs/recommendation-demo')
        reference = capture_at(port)
        for name, actual in reference.items():
            require(actual == read(ROOT / 'docs/api' / name), f'Published API reference differs from HTTP: {name}')
        result.update(http_examples=len(reference['examples.json']), openapi_paths=len(reference['openapi.json']['paths']))
    result['local_published_links'] = static_files(ROOT, pages_url)
    cards = verify_public_cards()
    result['purchase_card_comparison'] = {key: cards[key] for key in ('public_cards', 'paired_lists', 'checked_seats_with_rank_and_source', 'card_outcomes')}
    popularity, primary = cross_cards.load_snapshots(cross_cards.SNAPSHOTS)
    alternatives = read(cross_cards.OUTPUT)
    cross = cross_cards.public_receipt(alternatives, primary)
    require(cross == read(cross_cards.REPORT), 'Public cross-purchase cards differ from the frozen training receipt')
    result['purchase_cross_cards'] = cross
    details = read(rank_details.OUTPUT)
    links = rank_details.public_receipt(details, primary, alternatives)
    for alias, card in details['cards'].items():
        for scenario, rows in card['rankings'].items():
            validate_fallback_order(alias, scenario, rows, popularity[scenario])
    require(links == read(rank_details.REPORT), 'Product detail destinations or their ranked seats differ')
    result['linked_product_details'] = links
    result['purchase_replays'] = verify_purchase_replays(ROOT)
    result['first_cart_next_order_replays'] = verify_next_order_replays()
    products = next_order_products.public_receipt(read(next_order_products.OUTPUT), read(next_order_products.REPLAYS))
    require(products == read(next_order_products.REPORT), 'Next-order replay product destinations or ranks differ')
    result['first_cart_next_order_products'] = products
    examples = read(recent_position_cases.OUTPUT)
    require(recent_position_cases.page(examples) == recent_position_cases.PAGE.read_text(encoding='utf8'),
            'Public cart-time rank comparisons differ from the two example transactions')
    result['first_cart_recent_position_cases'] = {name: [case['before']['first_hit'],case['after']['first_hit']]
                                                 for name,case in examples['cases'].items()}
    result['paired_cart_recency_development'] = verify_cart_recency()
    panel = read(CART_CROSS_PANEL)
    require(panel == first_cart_cross_panel(), 'Public first-cart cross-purchase data differs from the scored reports')
    result['first_cart_cross_purchase'] = {month: {'scored': row['scored'], 'hits': row['hits']}
                                         for month, row in panel['months'].items()}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages-url', help='Also compare the published paths to this Pages base URL')
    args = parser.parse_args()
    try:
        result = verify(args.pages_url)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Portfolio verification failed: {error}\n')
    print(json.dumps(result, indent=2))
