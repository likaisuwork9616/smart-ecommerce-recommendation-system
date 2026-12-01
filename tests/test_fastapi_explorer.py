from http.client import HTTPConnection
from html.parser import HTMLParser
import json
import unittest

from api.main import create_app
from tests.test_local_recommendation_api import local_server


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.styles = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "link" and props.get("rel") == "stylesheet":
            self.styles.append(props["href"])
        if tag == "script" and "src" in props:
            self.scripts.append(props["src"])


class ExplorerRoutesTests(unittest.TestCase):
    def test_local_page_serves_its_assets_without_loading_any_training_data(self):
        class EmptyCatalog:
            pass
        with local_server(create_app(EmptyCatalog())) as port:
            def get(path):
                connection = HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200, path)
                    return response.getheader("Content-Type"), response.read().decode()
                finally:
                    connection.close()

            mime, page = get("/?scenario=cart&item_id=123")
            self.assertTrue(mime.startswith("text/html"))
            assets = Assets()
            assets.feed(page)
            self.assertEqual(len(assets.styles), 2)
            self.assertEqual(len(assets.scripts), 1)
            for url in assets.styles:
                self.assertTrue(get(url)[0].startswith("text/css"))
            script_mime, script = get(assets.scripts[0])
            self.assertIn("javascript", script_mime)
            for route in ("also-viewed", "also-added", "also-bought", "/api/popular-products"):
                self.assertIn(route, script)
            self.assertNotIn("/", json.loads(get("/openapi.json")[1])["paths"])
