import json
from pathlib import Path
from ssl import SSLCertVerificationError, SSLEOFError
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from scripts.verify_public_portfolio import static_files, verify_deployed_files


class PortfolioLinksTests(unittest.TestCase):
    def test_static_page_references_resolve_forward_and_allow_reuse_on_other_pages(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            docs = root / 'docs'
            docs.mkdir()
            (root / 'README.md').write_text('# Demo', encoding='utf8')
            (docs / 'index.html').write_text(
                '<label for="pick">Pick one</label><select id="pick" aria-controls="first second" '
                'aria-describedby="hint" aria-labelledby="heading"></select><p id="hint">Tip</p>'
                '<section id="first"></section><h1 id="heading">All</h1><div id="second"></div>'
                '<a href="other.html#first">More</a>', encoding='utf8')
            (docs / 'other.html').write_text('<h1 id="first">Other</h1>', encoding='utf8')
            result = static_files(root)
            self.assertEqual((result['html_ids'], result['aria_references'], result['label_targets']), (6, 4, 1))

    def test_static_page_references_reject_missing_and_ambiguous_targets_on_the_same_page(self):
        cases = (
            ('<p id="pick"></p><a id="pick"></a>', 'Duplicate HTML ID'),
            ('<p id=" "></p>', 'Invalid HTML ID'),
            ('<button aria-controls="pick other"></button>', 'aria-controls'),
            ('<p aria-labelledby="text"></p>', 'aria-labelledby'),
            ('<p aria-describedby=""></p>', 'aria-describedby'),
            ('<label for="pick">Title</label>', 'for reference'),
            ('<label for="hidden"></label><input type="HIDDEN" id="hidden">', 'for reference'),
        )
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            docs = root / 'docs'
            docs.mkdir()
            (root / 'README.md').write_text('', encoding='utf8')
            (docs / 'other.html').write_text('<p id="other"></p><p id="text"></p>', encoding='utf8')
            for markup, error in cases:
                with self.subTest(markup=markup):
                    (docs / 'index.html').write_text(
                        '<a href="other.html"></a><div id="pick"></div>' + markup, encoding='utf8')
                    with self.assertRaisesRegex(ValueError, error):
                        static_files(root)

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

    def test_deployed_check_retries_transient_failures_before_comparing_bytes(self):
        base_url = 'https://example.test/portfolio'
        with TemporaryDirectory() as temp:
            docs = Path(temp)
            target = docs / 'item.json'
            target.write_bytes(b'{}')
            response = MagicMock()
            response.__enter__.return_value.status = 200
            response.__enter__.return_value.read.return_value = b'{"different": true}'
            attempts = [URLError(SSLEOFError('connection interrupted')),
                        HTTPError(base_url + '/item.json', 503, 'temporarily unavailable', None, None), response]
            with patch('scripts.verify_public_portfolio.urlopen', side_effect=attempts) as opened, \
                    patch('scripts.verify_public_portfolio.sleep') as waited:
                with self.assertRaisesRegex(ValueError, 'Deployed Pages content differs for item.json'):
                    verify_deployed_files(docs, {target}, base_url)
                self.assertEqual(opened.call_count, 3)
                self.assertEqual(waited.call_count, 2)

    def test_deployed_check_reports_path_on_permanent_or_repeated_failures(self):
        base_url = 'https://example.test/portfolio'
        with TemporaryDirectory() as temp:
            docs = Path(temp)
            target = docs / 'item.json'
            target.write_bytes(b'{}')
            for error, attempts in ((HTTPError(base_url + '/item.json', 404, 'missing', None, None), 1),
                                    (URLError(SSLCertVerificationError('bad certificate')), 1),
                                    (URLError(SSLEOFError('connection interrupted')), 3)):
                with self.subTest(error=error):
                    with patch('scripts.verify_public_portfolio.urlopen', side_effect=error) as opened, \
                            patch('scripts.verify_public_portfolio.sleep'):
                        with self.assertRaisesRegex(ValueError, 'Cannot fetch deployed Pages file item.json'):
                            verify_deployed_files(docs, {target}, base_url)
                        self.assertEqual(opened.call_count, attempts)
