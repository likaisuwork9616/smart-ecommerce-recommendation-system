from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from api import serving_cache as cache
from api.main import Catalog
from fastapi import HTTPException
from scripts.basket_demo_model import BasketDemoModel
from scripts.evaluate_cart_recommendations import CartModel


def make_fixture(root):
    def write(path, content):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    db, counts = b'source database', b'source popularity'
    records = {path: {'path': path, 'bytes': len(body), 'sha256': sha256(body).hexdigest()}
               for path, body in ((cache.DB, db), (cache.POPULARITY, counts))}
    write(cache.DB, db)
    write(cache.POPULARITY, counts)
    write(cache.RELEASE, cache.canonical({'sources': [records[cache.POPULARITY]], 'external_dependencies': [records[cache.DB]]}))
    for report in (cache.CART_REPORT, cache.PURCHASE_REPORT):
        write(report, cache.canonical({'source_database': records[cache.DB], 'training': {'checked': True}}))
    basket = BasketDemoModel(CartModel({'1': ['3']}, ['3', '2'], {'1', '2'}, {'checked': True}), {'1': ['2']}, ['2', '4'])
    sources = cache.inputs(root)
    state = {'version': 1, 'inputs': sources, 'popular': {s: [['2', 9]] for s in ('browse', 'cart', 'purchase')},
             'basket': basket.serving_state()}
    content = cache.canonical(state)
    write(cache.MANIFEST, cache.canonical({'version': 1, 'inputs': sources, 'artifact': cache.identity(content)}))
    cache.install(root / cache.CACHE, content)
    return content


class ServingCacheTests(unittest.TestCase):
    def test_installed_artifact_reuses_verified_models_and_same_length_corruption_is_rejected(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertIsNone(cache.load_if_prepared(root))
            expected = make_fixture(root)
            with patch('api.serving_cache.sha', wraps=cache.sha) as source_hashes:
                catalog = Catalog(root)
                self.assertEqual(catalog.popular('browse', 1)[0]['count'], 9)
                self.assertEqual(catalog.for_product('cart', '1', 2)[0]['source'], 'coadd')
                self.assertEqual(catalog.for_product('purchase', '1', 2)[0]['source'], 'cobuy')
                self.assertEqual(source_hashes.call_count, 2)  # one full hash per original source, shared across both groups
            for name in (cache.CACHE, cache.DB, cache.POPULARITY):
                path = root / name
                original = path.read_bytes()
                path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                broken = Catalog(root)
                with self.assertRaises(HTTPException) as failure:
                    broken.popular('browse', 1)
                self.assertEqual(failure.exception.status_code, 503)
                path.write_bytes(original)
                self.assertEqual(broken.popular('browse', 1)[0]['count'], 9)
            with patch('api.main.load_if_prepared', side_effect=AssertionError('cache used')), \
                    patch('api.main.verified_rankings', return_value={'browse': [('8', 3)]}):
                self.assertEqual(Catalog(root, use_prepared=False).popular('browse', 1)[0]['item_id'], '8')
            # The original verified training reports remain a prerequisite too.
            report = json.loads((root / cache.CART_REPORT).read_bytes())
            report['training']['checked'] = False
            (root / cache.CART_REPORT).write_bytes(cache.canonical(report))
            with self.assertRaises(ValueError):
                cache.load_if_prepared(root)
            self.assertEqual((root / cache.CACHE).read_bytes(), expected)

    def test_interrupted_or_concurrent_install_preserves_complete_artifacts(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'private.json'
            cache.install(path, b'initial')
            with patch('api.serving_cache.os.replace', side_effect=OSError('simulated failure')), self.assertRaises(OSError):
                cache.install(path, b'partial')
            self.assertEqual(path.read_bytes(), b'initial')
            payloads = [bytes([i]) * 65536 for i in range(1, 8)]
            with ThreadPoolExecutor(max_workers=5) as pool:
                def read_during_writes():
                    for _ in range(64):
                        self.assertIn(cache.read_artifact(path, len(payloads[0]) + 1), [b'initial', *payloads])
                readers = [pool.submit(read_during_writes) for _ in range(2)]
                list(pool.map(lambda content: cache.install(path, content), payloads))
                for reader in readers:
                    reader.result()
            self.assertIn(path.read_bytes(), payloads)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_verified_read_retries_a_transient_sharing_conflict(self):
        body = b'complete artifact bytes'
        manifest = {'artifact': cache.identity(body)}
        with patch.object(Path, 'open', side_effect=[PermissionError('sharing conflict'), BytesIO(body)]) as open_file, \
                patch('api.serving_cache.time.sleep') as waited:
            self.assertEqual(cache.trusted_content(Path('temporary'), manifest), body)
            self.assertEqual(open_file.call_count, 2)
            waited.assert_called_once_with(0.05)
        with patch.object(Path, 'open', side_effect=PermissionError('permanently denied')) as open_file, \
                patch('api.serving_cache.time.sleep'):
            with self.assertRaises(PermissionError):
                cache.trusted_content(Path('temporary'), manifest)
            self.assertEqual(open_file.call_count, 4)
