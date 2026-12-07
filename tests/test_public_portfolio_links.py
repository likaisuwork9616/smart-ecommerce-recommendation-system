import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from scripts.verify_public_portfolio import static_files


class PortfolioLinksTests(unittest.TestCase):
    def test_offline_check_follows_page_json_and_its_report(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            presentation = root / 'docs/category-fill'
            presentation.mkdir(parents=True)
            (root / 'README.md').write_text('# Intro', encoding='utf-8')
            (root / 'docs/index.html').write_text('<a href="category-fill/evidence.html">Results</a>', encoding='utf-8')
            (presentation / 'evidence.html').write_text('<script src="evidence.js"></script>', encoding='utf-8')
            (presentation / 'evidence.js').write_text('fetch("./scores.json")', encoding='utf-8')
            data = presentation / 'scores.json'
            data.write_text(json.dumps({'warm': {'2015-07': {'report': 'reports/check.json'}}}), encoding='utf-8')
            report = root / 'reports/check.json'
            with self.assertRaisesRegex(ValueError, 'check.json'):
                static_files(root)
            report.parent.mkdir()
            report.write_text('{}', encoding='utf-8')
            self.assertEqual(static_files(root)['linked_report_json_files'], 1)
            data.write_text('invalid JSON', encoding='utf-8')
            with self.assertRaises(ValueError):
                static_files(root)

    def test_deployed_check_follows_directory_routes_and_compares_content(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            docs = root / 'docs'
            (docs / 'products').mkdir(parents=True)
            (root / 'README.md').write_text('# Intro', encoding='utf-8')
            home = b'<a href="products/?item=11">Products</a>'
            products = b'<script src="data.json"></script>'
            (docs / 'index.html').write_bytes(home + b'\r\n')
            (docs / 'products/index.html').write_bytes(products)
            (docs / 'products/data.json').write_bytes(b'{"ranks": [1, 2]}')
            base_url = 'https://example.test/portfolio'
            content = {'/': home + b'\n', '/products/': products, '/products/data.json': b'{"ranks": [1, 2]}'}

            def open_page(url, timeout):
                response = MagicMock()
                response.__enter__.return_value.status = 200
                response.__enter__.return_value.read.return_value = content[url.removeprefix(base_url)]
                return response

            with patch('scripts.verify_public_portfolio.urlopen', side_effect=open_page):
                self.assertEqual(static_files(root, base_url)['deployed_files'], 3)
                content['/products/data.json'] = b'{"ranks": [2, 1]}'
                with self.assertRaisesRegex(ValueError, 'Deployed Pages content differs for products/data.json'):
                    static_files(root, base_url)
