"""Measure fresh-process and steady-state loopback HTTP for public and training catalogs."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from importlib.metadata import version
import json
from math import ceil
import os
from pathlib import Path
import platform
import random
import socket
import subprocess
import sys
from threading import Barrier
import time


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / 'docs/recommendation-demo'
DEFAULT = ROOT / '.runtime/benchmarks/local-recommendation-api.json'
ROUTES = {'browse': 'also-viewed', 'cart': 'also-added', 'purchase': 'also-bought'}
COLD = ('popular_browse', 'browse_paired', 'cart_paired')
MODULES = {'public_demo': 'api.public_demo:app', 'training': 'api.main:app', 'rebuilt': 'api.main:create_rebuilt_app'}
SOURCES = ('api/main.py', 'api/routes.py', 'api/public_demo.py', 'scripts/c1_demo_model.py',
           'api/serving_cache.py', 'scripts/basket_demo_model.py', 'scripts/export_home_popularity.py')
AS_OF = '2015-08-01T00:00:00Z'


@dataclass
class Request:
    path: str
    expected: dict
    expected_status: int = 200


def missing_product_request(mode):
    if mode == 'public_demo':
        item = 'pub-999999999999999'
        detail = '這個代號沒有公開商品卡。請查詢公開名冊列出的 pub- 代號。'
    else:
        item = '999999999999999'
        detail = '瀏覽訓練目錄中找不到這個 ID。'
    return Request(f'/api/recommendations/also-viewed/{item}', {'detail': detail}, expected_status=404)


def rebuilt_requests():
    from api.main import RebuiltCatalog

    catalog = RebuiltCatalog()
    cold_candidates = [row['item_id'] for row in catalog.browse_model().search('1', limit=256)]
    direct = {'browse': 'cooccurrence', 'cart': 'coadd', 'purchase': 'cobuy'}
    result = {}
    for scenario, route in ROUTES.items():
        popular = catalog.popular(scenario, 10)
        result['popular_' + scenario] = Request('/api/popular-products?scenario=' + scenario, {
            'as_of': AS_OF, 'strategy': 'popular', 'scenario': scenario, 'item_id': None, 'recommendations': popular})
        for case, seeds in [('paired', [row['item_id'] for row in popular]), ('popular', cold_candidates)]:
            for seed in seeds:
                rows = catalog.for_product(scenario, seed, 10)
                if any(row['source'] == direct[scenario] for row in rows) == (case == 'paired'):
                    result[scenario + '_' + case] = Request(f'/api/recommendations/{route}/{seed}', {
                        'as_of': AS_OF, 'strategy': route.replace('-', '_'), 'scenario': scenario,
                        'item_id': seed, 'recommendations': rows})
                    break
            else:
                raise ValueError(f'Could not locate a {scenario}/{case} benchmark product')
    result['lookup_missing_expected_404'] = missing_product_request('rebuilt')
    return result


def requests_for(mode):
    if mode == 'rebuilt':
        return rebuilt_requests()
    popular = json.loads((PUBLIC / 'popularity.json').read_bytes())['rankings']
    cases = json.loads((PUBLIC / 'cases.json').read_bytes())
    if mode == 'public_demo':
        def encode(alias):
            return 'pub-' + alias
    else:
        from scripts.export_popular_product_recommendations import ALIAS_DIGEST, SOURCE_RECEIPT
        aliases = json.loads(SOURCE_RECEIPT.read_bytes())['aliases']
        if sha256(json.dumps(aliases, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != ALIAS_DIGEST:
            raise ValueError('Private case bindings differ from the published verification')
        encode = {alias: item for item, alias in aliases.items()}.__getitem__
    result = {}
    for scenario, route in ROUTES.items():
        source = 'popularity' if scenario == 'browse' else 'popular'
        recommendations = [{'rank': r, 'item_id': encode(row['item']), 'source': source, 'count': row['count']}
                           for r, row in enumerate(popular[scenario], 1)]
        result['popular_' + scenario] = Request('/api/popular-products?scenario=' + scenario, {
            'as_of': AS_OF, 'strategy': 'popular', 'scenario': scenario, 'item_id': None, 'recommendations': recommendations})
        for case_name, card in cases.items():
            seed = encode(card['item'])
            rows = [{'rank': r, 'item_id': encode(alias),
                     'source': 'popularity' if scenario == 'browse' and s == 'popular' else s}
                    for r, (alias, s) in enumerate(card['rankings'][scenario], 1)]
            result[scenario + '_' + case_name] = Request(f'/api/recommendations/{route}/{seed}', {
                'as_of': AS_OF, 'strategy': route.replace('-', '_'), 'scenario': scenario,
                'item_id': seed, 'recommendations': rows})
    result['lookup_missing_expected_404'] = missing_product_request(mode)
    return result


class WarmConnection(HTTPConnection):
    """Count successful TCP opens, including any reconnects initiated by http.client."""
    opened = 0

    def connect(self):
        super().connect()
        self.opened += 1


def fetch_on(connection, path):
    started = time.perf_counter_ns()
    try:
        connection.request('GET', path)
        response = connection.getresponse()
        body = response.read()
        milliseconds = (time.perf_counter_ns() - started) / 1e6
        return milliseconds, response.status, json.loads(body)
    except (OSError, HTTPException, ValueError):
        # Leave a failed request in the report. Only the next request may reconnect.
        connection.close()
        raise


def fetch(port, path, timeout=240):
    with closing(HTTPConnection('127.0.0.1', port, timeout=timeout)) as connection:
        return fetch_on(connection, path)


def worker(mode, training_indexes):
    # Reserve the kernel-selected port before announcing it; no port selection race between workers.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        print(sock.getsockname()[1], flush=True)
        import uvicorn
        app = MODULES[mode]
        if mode == 'training' and training_indexes == 'original':
            from api.main import Catalog, create_app
            app = create_app(Catalog(use_prepared=False))
        uvicorn.Server(uvicorn.Config(app, factory=mode == 'rebuilt', log_level='error', access_log=False)).run(sockets=[sock])


@contextmanager
def server(mode, training_indexes='auto'):
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == 'nt' else 0
    started = time.perf_counter_ns()
    process = subprocess.Popen([sys.executable, '-B', '-m', 'scripts.benchmark_local_recommendation_api', '--worker', mode,
                                '--training-indexes', training_indexes],
                               cwd=ROOT, stdout=subprocess.PIPE, text=True, creationflags=flags)
    try:
        port = int(process.stdout.readline())
        readiness_path = '/openapi.json' if mode == 'rebuilt' else '/api/catalog-info'
        while process.poll() is None and (time.perf_counter_ns() - started) / 1e9 < 120:
            try:
                _, status, info = fetch(port, readiness_path, timeout=5)
            except (OSError, HTTPException):
                time.sleep(0.025)
                continue
            matching = '/api/popular-products' in info.get('paths', {}) if mode == 'rebuilt' else info.get('mode') == mode
            if status != 200 or not matching:
                raise ValueError('Unexpected catalog readiness response')
            yield port, (time.perf_counter_ns() - started) / 1e6
            return
        raise RuntimeError('Worker exited or did not become ready within 120 seconds')
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=15)
        process.stdout.close()


def measure(port, request, samples, reasons=None, connection=None):
    try:
        ms, status, body = fetch(port, request.path) if connection is None else fetch_on(connection, request.path)
    except TimeoutError:
        reason = 'timeout'
    except HTTPException:
        reason = 'http_protocol'
    except OSError as error:
        code = getattr(error, 'winerror', None) or error.errno
        reason = f'connection_error_{code}' if isinstance(code, int) else 'connection_error'
    except ValueError:
        reason = 'invalid_json'
    else:
        if status != request.expected_status:
            reason = f'unexpected_status_{status}'
        elif body != request.expected:
            reason = 'unexpected_content'
        else:
            samples.append(ms)
            return 0
    if reasons is not None:
        reasons[reason] += 1
    return 1


def distribution(samples):
    ordered = sorted(samples)
    def percentile(fraction):
        return round(ordered[ceil(len(ordered) * fraction) - 1], 3) if ordered else None
    return {'n': len(samples), 'p50_ms': percentile(0.50), 'p95_ms': percentile(0.95),
            'min_ms': round(ordered[0], 3) if ordered else None, 'max_ms': round(ordered[-1], 3) if ordered else None}


def warm_samples(port, requests, cycles, index, clients, *, keep_alive=False):
    """Start each client's independent sequence together after the cold calls have finished."""
    start = Barrier(clients, timeout=30) if clients > 1 else None

    def run(client):
        rng = random.Random(72341 + index + 1000003 * client)
        values, failures = defaultdict(list), defaultdict(Counter)
        connection = WarmConnection('127.0.0.1', port, timeout=240) if keep_alive else None
        try:
            if start is not None:
                start.wait()
            for _ in range(cycles):
                sequence = list(requests)
                rng.shuffle(sequence)
                for key in sequence:
                    measure(port, requests[key], values[key], failures[key], connection)
            return values, failures, connection.opened if keep_alive else None
        finally:
            if connection is not None:
                connection.close()

    if clients == 1:
        return [run(0)]
    with ThreadPoolExecutor(max_workers=clients) as pool:
        return list(pool.map(run, range(clients)))


def collect(mode, rounds, cycles, training_indexes='auto', *, warm_clients=1, keep_alive=False):
    requests = requests_for(mode)
    cold, warm = defaultdict(list), defaultdict(list)
    failures = {'cold': defaultdict(Counter), 'warm': defaultdict(Counter)}
    startup = []
    per_round = []
    connections = []
    for index in range(rounds):
        rotate = index % len(COLD)
        cold_order = COLD[rotate:] + COLD[:rotate]
        with server(mode, training_indexes) as (port, ready_ms):
            startup.append(ready_ms)
            cold_ms = {}
            for key in cold_order:
                failure = measure(port, requests[key], cold[key], failures['cold'][key])
                cold_ms[key] = None if failure else round(cold[key][-1], 3)
            batches = warm_samples(port, requests, cycles, index, warm_clients, keep_alive=keep_alive)
            if keep_alive:
                connections.append([opened for _, _, opened in batches])
            for values, missed, _ in batches:
                for key in requests:
                    warm[key].extend(values[key])
                    failures['warm'][key].update(missed[key])
        per_round.append({'ready_ms': round(ready_ms, 3), 'cold_order': list(cold_order), 'cold_ms': cold_ms})
        print(f'{mode} round {index + 1}/{rounds} complete: cold ms {cold_ms}', flush=True)
    return {'readiness': distribution(startup), 'cold_rounds': per_round,
            **({'warm_connections_opened': connections} if keep_alive else {}),
            **{phase: {key: {**distribution(values), 'unexpected_failures': failures[phase][key].total(),
                             'failure_reasons': dict(failures[phase][key])}
                       for key, values in samples.items()} for phase, samples in [('cold', cold), ('warm', warm)]}}


def verify(report):
    rounds, cycles = report['rounds_per_mode'], report['warm_cycles_per_round']
    clients = report.get('warm_clients', 1)
    keep_alive = report.get('keep_alive', False)
    if type(keep_alive) is not bool:
        raise ValueError('Invalid connection mode')
    if type(clients) is not int or clients not in range(1, 9):
        raise ValueError('Expected 1 to 8 warm clients')
    if rounds < 3 or cycles < 1 or not report['modes']:
        raise ValueError('At least three fresh processes and one warm cycle are required')
    warm_keys = {'lookup_missing_expected_404', *('popular_' + s for s in ROUTES),
                 *(s + '_' + case for s in ROUTES for case in ('paired', 'popular'))}
    for mode, data in report['modes'].items():
        if keep_alive:
            opened = data.get('warm_connections_opened')
            if (not isinstance(opened, list) or len(opened) != rounds
                    or any(not isinstance(row, list) or len(row) != clients
                           or any(type(n) is not int or not 1 <= n <= len(warm_keys) * cycles for n in row)
                           for row in opened)):
                raise ValueError('Incomplete warm connection counts')
        elif 'warm_connections_opened' in data:
            raise ValueError('Unexpected connection counts in a fresh-connection report')
        if mode not in MODULES or len(data['cold_rounds']) != rounds or data['readiness']['n'] != rounds:
            raise ValueError('Incomplete startup measurements')
        if set(data['cold']) != set(COLD) or set(data['warm']) != warm_keys:
            raise ValueError('Missing routes')
        for index, row in enumerate(data['cold_rounds']):
            pivot = index % len(COLD)
            if row['cold_order'] != list(COLD[pivot:] + COLD[:pivot]) or set(row['cold_ms']) != set(COLD):
                raise ValueError('Cold index order or per-process measurements missing')
        if distribution([row['ready_ms'] for row in data['cold_rounds']]) != data['readiness']:
            raise ValueError('Readiness summary differs from the per-process timings')
        for key in COLD:
            observed = distribution([row['cold_ms'][key] for row in data['cold_rounds'] if row['cold_ms'][key] is not None])
            if any(data['cold'][key][field] != value for field, value in observed.items()):
                raise ValueError('Cold summary differs from the per-process timings')
        for phase, expected in [('cold', rounds), ('warm', rounds * cycles * clients)]:
            for summary in data[phase].values():
                if (summary['unexpected_failures'] or summary.get('failure_reasons') or summary['n'] != expected
                        or not 0 <= summary['min_ms'] <= summary['p50_ms'] <= summary['p95_ms'] <= summary['max_ms']):
                    raise ValueError(f'{mode} {phase} has failed checks or incomplete measurements')


def compare(base, current):
    verify(base)
    verify(current)
    if base.get('keep_alive', False) != current.get('keep_alive', False):
        raise ValueError('Before/after measurements use different connection modes')
    if base.get('warm_clients', 1) != current.get('warm_clients', 1):
        raise ValueError('Before/after measurements use different warm client counts')
    for field in ('rounds_per_mode', 'warm_cycles_per_round'):
        if base[field] != current[field]:
            raise ValueError('Before/after measurements use different sample sizes')
    if base['modes'].keys() != current['modes'].keys():
        raise ValueError('Before/after measurements cover different modes')
    comparison = {}
    for mode in current['modes']:
        def joint(result):
            rows = result['modes'][mode]['cold_rounds']
            return distribution([r['cold_ms']['popular_browse'] + r['cold_ms']['cart_paired'] for r in rows])
        old, new = joint(base), joint(current)
        comparison[mode] = {'before': old, 'after': new, 'p50_reduction_percent': round(100 * (1 - new['p50_ms'] / old['p50_ms']), 3)}
    return {'metric': 'Per process, sum the first popularity and basket HTTP calls. The prepared artifact is shared between these groups.',
            'baseline_started_utc': base['started_utc'], 'modes': comparison}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', choices=MODULES, help=argparse.SUPPRESS)
    parser.add_argument('--mode', choices=['both', *MODULES], default='both')
    parser.add_argument('--training-indexes', choices=['original', 'prepared', 'auto'], default='original',
                        help='Original is reproducible even when a prepared artifact exists.')
    parser.add_argument('--baseline', type=Path, help='Compare to an earlier measured report with the same cases and sample sizes.')
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--warm-cycles', type=int, default=20)
    parser.add_argument('--keep-alive', action='store_true',
                        help='Reuse one HTTP connection per warm client and record reconnects. Cold requests stay separate.')
    parser.add_argument('--warm-clients', type=int, choices=range(1, 9), default=1,
                        help='Concurrent local clients after startup. Each runs all warm cycles independently.')
    parser.add_argument('--concurrent-work', required=False, help='Describe overlapping workload without machine identifiers.')
    parser.add_argument('--output', type=Path, default=DEFAULT)
    parser.add_argument('--check', action='store_true', help='Verify the counts, zero failures and percentile bounds in the saved run.')
    args = parser.parse_args()
    if args.worker:
        return worker(args.worker, args.training_indexes)
    base = json.loads(args.baseline.read_bytes()) if args.baseline else None
    if args.check:
        report = json.loads(args.output.read_bytes())
        verify(report)
        if base is not None and report.get('comparison') != compare(base, report):
            raise ValueError('Saved before/after comparison differs from the measurements')
        print('Measurement counts, response matches, and percentile bounds verified.')
        return
    if args.rounds < 3 or args.warm_cycles < 1:
        parser.error('Use at least 3 fresh processes per mode and 1 warm cycle per process')
    modes = ('public_demo', 'training') if args.mode == 'both' else [args.mode]
    artifact = None
    if 'training' in modes and args.training_indexes == 'prepared':
        from api.serving_cache import CACHE, MANIFEST, identity
        expected = json.loads((ROOT / MANIFEST).read_bytes())['artifact']
        if identity((ROOT / CACHE).read_bytes()) != expected:
            raise ValueError('Prepare the versioned private artifact before running this benchmark')
        artifact = expected
    sources = (*SOURCES, 'api/rebuilt_index.py', 'api/cart_preview.py') if 'rebuilt' in modes else SOURCES
    hashes = {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in sources}
    report = {'started_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'platform': platform.system(),
              'python': platform.python_version(), 'packages': {p: version(p) for p in ('fastapi', 'uvicorn')},
              'logical_processors': os.cpu_count(), 'rounds_per_mode': args.rounds,
              'warm_cycles_per_round': args.warm_cycles, 'warm_clients': args.warm_clients, 'source_sha256': hashes,
              'training_indexes': args.training_indexes if 'training' in modes else None,
              'private_artifact_identity': artifact,
              'concurrent_work_reported': args.concurrent_work or 'unspecified',
              'keep_alive': args.keep_alive,
              'method': ('Warm clients reuse their own HTTP connections. ' if args.keep_alive else
                         'Each warm request opens a new TCP connection. ') +
                        'Cold requests use fresh connections, sequential subprocesses, OS caches untouched. '
                        'Startup includes interpreter, imports and first successful readiness response. Rebuilt readiness uses OpenAPI, so '
                        'the first ranked request loads the shared index. Other modes use catalog-info. Cold is first HTTP call per index group '
                        'in each fresh process; public snapshots are loaded during startup. A/B are paired/popularity-only products. '
                        'After sequential cold calls, warm clients start together. Each client runs the full set of cycles '
                        'with one request in flight at a time. Each cycle shuffles 3 popularity calls, 6 recommendation '
                        'calls and 1 expected missing ID. Timing stops when the body is read, before content validation. '
                        'Nearest-rank p50 and p95 are calculated from successful requests. '
                        'Local results depend on machine load and do not establish production capacity.',
              'windows_worker_priority': 'below_normal' if os.name == 'nt' else None,
              'modes': {mode: collect(mode, args.rounds, args.warm_cycles, args.training_indexes,
                                      warm_clients=args.warm_clients, keep_alive=args.keep_alive) for mode in modes}}
    if any(sha256((ROOT / p).read_bytes()).hexdigest() != digest for p, digest in hashes.items()):
        raise ValueError('API source changed during the run')
    if artifact is not None and identity((ROOT / CACHE).read_bytes()) != artifact:
        raise ValueError('Private prepared artifact changed during the run')
    if base is not None:
        report['comparison'] = compare(base, report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    verify(report)


if __name__ == '__main__':
    main()
