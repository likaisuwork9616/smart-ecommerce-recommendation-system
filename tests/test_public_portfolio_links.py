import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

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
