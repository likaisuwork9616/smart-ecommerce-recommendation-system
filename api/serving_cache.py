"""Prepare or verify the optional private training-mode popularity and basket indexes."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from typing import NamedTuple

from scripts.basket_demo_model import BasketDemoModel, CART_REPORT, PURCHASE_REPORT
from scripts.c1_demo_model import POPULARITY, RELEASE
from scripts.evaluate_cart_recommendations import DB, ROOT, WINDOWS, digest_row, sha
from scripts.export_home_popularity import verified_rankings


CACHE = Path('.runtime/recommendation-serving-v1/popularity-basket.json')
MANIFEST = Path('reports/mainline/local_recommendation_serving_manifest_v1.json')


class PreparedIndexes(NamedTuple):
    popularity: dict
    baskets: BasketDemoModel


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n').encode('ascii')


def inputs(root):
    release = json.loads((root / RELEASE).read_bytes())
    cart = json.loads((root / CART_REPORT).read_bytes())
    purchase = json.loads((root / PURCHASE_REPORT).read_bytes())
    paths = {}
    for path, key in ((DB, 'external_dependencies'), (POPULARITY, 'sources')):
        row = next(r for r in release[key] if r['path'] == path)
        paths[path] = {'bytes': row['bytes'], 'sha256': row['sha256']}
    for report in (cart, purchase):
        if report['source_database'] != {'path': DB, **paths[DB]}:
            raise ValueError('Basket and popularity releases refer to different event databases')
    return {'train_window_ms': list(WINDOWS['train']), 'files': paths,
            'cart_training_sha256': sha256(canonical(cart['training'])).hexdigest(),
            'purchase_training_sha256': sha256(canonical(purchase['training'])).hexdigest()}


def identity(content):
    return {'bytes': len(content), 'sha256': sha256(content).hexdigest()}


def verify_rankings(reference, restored):
    if reference.item_ids != restored.item_ids:
        raise ValueError('Prepared basket catalog differs from the original')
    outside = '999999999999999'
    if outside in reference.item_ids:
        raise ValueError('Missing-item fixture overlaps the actual basket catalog')
    digest = sha256()
    for seed in [*sorted(reference.item_ids, key=int), outside]:
        for scenario in ('cart', 'purchase'):
            expected = reference.recommend(scenario, seed)
            actual = restored.recommend(scenario, seed)
            if expected != actual:
                raise ValueError('Prepared item ranking differs from the full reconstruction')
            digest_row(digest, [seed, scenario, [[r['rank'], r['item_id'], r['source']] for r in actual['recommendations']]])
    return {'basket_catalog_items': len(reference.item_ids), 'outside_catalog_probes': 1,
            'basket_rankings_compared': 2 * (1 + len(reference.item_ids)), 'basket_rankings_sha256': digest.hexdigest()}


def rebuild(root):
    sources = inputs(root)
    popularity = verified_rankings(root)  # Includes both full source SHA-256 checks.
    basket = BasketDemoModel.load(root)
    content = canonical({'version': 1, 'inputs': sources, 'popular': popularity, 'basket': basket.serving_state()})
    stored = json.loads(content)
    if canonical(stored['popular']) != canonical(popularity):
        raise ValueError('Prepared homepage rankings differ from the full reconstruction')
    equivalence = verify_rankings(basket, BasketDemoModel.from_serving_state(stored['basket']))
    equivalence['popular_slots_compared'] = sum(map(len, popularity.values()))
    return content, {'version': 1, 'inputs': sources, 'artifact': identity(content), 'equivalence': equivalence}


def retry_file_access(operation):
    for attempt in range(4):
        try:
            return operation()
        except PermissionError:
            # On Windows, a read and an atomic replacement may briefly conflict.
            if attempt == 3:
                raise
            time.sleep(0.05 * (attempt + 1))


def read_artifact(path, limit):
    def read():
        with path.open('rb') as stream:
            return stream.read(limit)

    return retry_file_access(read)


def trusted_content(root, manifest):
    # Check the bytes actually read. Replacing an artifact concurrently cannot mix two versions.
    content = read_artifact(root / CACHE, manifest['artifact']['bytes'] + 1)
    if identity(content) != manifest['artifact']:
        raise ValueError('Prepared file differs from the versioned serving manifest')
    return content


def load_if_prepared(root):
    if not (root / CACHE).exists():
        return None
    manifest = json.loads((root / MANIFEST).read_bytes())
    sources = inputs(root)
    if manifest['version'] != 1 or sources != manifest['inputs']:
        raise ValueError('Original training receipts differ from the versioned serving manifest')
    content = trusted_content(root, manifest)
    for path, expected in sources['files'].items():
        local = root / path
        if local.stat().st_size != expected['bytes'] or sha(local) != expected['sha256']:
            raise ValueError('Original sources differ from the frozen release')
    state = json.loads(content)
    if state['version'] != 1 or state['inputs'] != sources:
        raise ValueError('Prepared indexes do not match the verified original sources')
    return PreparedIndexes(state['popular'], BasketDemoModel.from_serving_state(state['basket']))


def install(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix='.preparing-', suffix='.tmp', delete=False) as stream:
        partial = Path(stream.name)
    try:
        with partial.open('wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        retry_file_access(lambda: os.replace(partial, path))
    finally:
        partial.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--prepare', action='store_true', help='Verify a full rebuild and atomically install the local artifact.')
    action.add_argument('--check', action='store_true', help='Rebuild and compare the installed artifact to the published manifest.')
    args = parser.parse_args()
    manifest = json.loads((ROOT / MANIFEST).read_bytes())
    content, rebuilt = rebuild(ROOT)
    if rebuilt != manifest:
        raise ValueError('Full reconstruction differs from the versioned serving manifest')
    if args.prepare:
        install(ROOT / CACHE, content)
    trusted_content(ROOT, manifest)
    print(f"Verified {manifest['equivalence']['basket_rankings_compared']} basket rankings and 30 popularity seats.")


if __name__ == '__main__':
    main()
