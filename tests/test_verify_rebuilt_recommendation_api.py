from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx

from scripts.verify_rebuilt_recommendation_api import ResponseFingerprint, main, read_expected_report


class TestResponseFingerprint(unittest.TestCase):
    def fingerprint(self, body, *, port=8000, path='/ranking?basis=current', status=200):
        receipt = ResponseFingerprint()

        def respond(request):
            if request.url.path == '/':
                return httpx.Response(200, text='<h1>Ranking</h1>', headers={'Content-Type': 'text/html'})
            return httpx.Response(status, content=body, headers={'Content-Type': 'application/json; charset=utf-8'})

        with httpx.Client(base_url=f'http://127.0.0.1:{port}', transport=httpx.MockTransport(respond),
                          event_hooks={'response': [receipt.observe]}) as client:
            client.get('/')
            client.get(path)
        return receipt.summary()

    def test_body_object_order_and_service_port_do_not_affect_fingerprint(self):
        first = self.fingerprint(b'{"seats":[7,2],"kind":"purchase"}')
        second = self.fingerprint(b'{\r\n "kind": "purchase", "seats": [7, 2] }', port=8766)
        self.assertEqual(first['json_responses'], 1)
        self.assertEqual(first, second)

    def test_equal_length_ranks_with_different_order_have_distinct_fingerprints(self):
        original = self.fingerprint(b'{"seats":[7,2]}')
        self.assertNotEqual(self.fingerprint(b'{"seats":[2,7]}'), original)
        self.assertNotEqual(self.fingerprint(b'{"seats":[7,2]}', path='/ranking?basis=same'), original)
        self.assertNotEqual(self.fingerprint(b'{"seats":[7,2]}', status=422), original)


class TestExpectedReport(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'report.json'
        self.expected = {
            'status': 'verified',
            'response_fingerprints': {
                'product': {'json_responses': 49, 'sha256': 'a' * 64},
                'replay': {'json_responses': 3, 'sha256': 'b' * 64},
            },
        }

    def test_expected_report_accepts_saved_json_and_published_receipt(self):
        for document in (self.expected, {'verification': self.expected}):
            self.path.write_text(json.dumps(document), encoding='utf-8')
            self.assertEqual(read_expected_report(self.path), self.expected)
        self.expected['response_fingerprints']['product']['json_responses'] = True
        self.path.write_text(json.dumps(self.expected), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Invalid expected product'):
            read_expected_report(self.path)

    def test_cli_reports_which_service_fingerprint_differs(self):
        self.path.write_text(json.dumps(self.expected), encoding='utf-8')
        actual = deepcopy(self.expected)
        actual['response_fingerprints']['replay']['sha256'] = 'c' * 64
        args = ['verify_rebuilt', '--expect-report', str(self.path)]
        with (patch('sys.argv', args),
              patch('scripts.verify_rebuilt_recommendation_api.verify_services', return_value=actual) as verify,
              redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as errors):
            with self.assertRaises(SystemExit) as raised:
                main()
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(output.getvalue(), '')
        self.assertIn('response_fingerprints.replay', errors.getvalue())
        self.assertNotIn('response_fingerprints.product', errors.getvalue())
        self.assertTrue(verify.call_args.kwargs['collect_fingerprints'])
