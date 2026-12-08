import unittest

import httpx

from scripts.verify_rebuilt_recommendation_api import ResponseFingerprint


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
