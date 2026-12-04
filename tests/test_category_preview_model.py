from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

from api import rebuilt_categories, rebuilt_index
from scripts.category_preview_model import AUGUST_START, DB, REPORT, TRAIN_START, CategoryPreview, parse_preview_timestamp
from scripts.evaluate_cold_product_categories import training_catalog
from scripts.serve_c1_demo import handler_for


class CategoryPreviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "versions.sqlite"
        db = sqlite3.connect(path)
        with db:
            db.execute("CREATE TABLE versions(i,p,t,state,value,orphan)")
            db.executemany("INSERT INTO versions VALUES(?, 'categoryid', ?, ?, ?, 0)", [
                (item, AUGUST_START + offset, state, category)
                for item in ("20", "30") for offset, state, category in
                ((0, "known", "1"), (1000, "unknown", None))])
        db.close()
        popular = tuple(str(i) for i in range(1, 12))

        def recommend(item):
            if item not in {"20", "40"}:
                raise KeyError(item)
            return {"recommendations": [{"item_id": seed} for seed in popular[:10]],
                    "positive_candidates": 2 if item == "20" else 12}

        self.model = Mock()
        self.model.recommend.side_effect = recommend
        self.preview = CategoryPreview(self.model, path, popular, {"1": ("1", "2", "20", "70")})

    def test_timestamp_enforces_utc_month_strictly_for_all_offsets(self):
        self.assertEqual(parse_preview_timestamp("2015-08-01T08:00:00+08:00"), AUGUST_START)
        self.assertEqual(parse_preview_timestamp("2015-08-01T00:00:00.001Z"), AUGUST_START + 1)
        for value in ("2015-09-01T00:00Z", "2015-08-01T07:59:59+08:00", "2015-08-11",
                      "2015-08-01T00:00:00.0001Z", "2015-08-11T12:00", "invalid", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_preview_timestamp(value)

    def test_warm_preserves_direct_ranks_removes_duplicates_and_uses_strict_prior_version(self):
        data = self.preview.recommend("20", AUGUST_START + 1000)
        self.assertEqual(data["baseline"][:2], data["candidate"][:2])
        self.assertEqual(data["candidate"][2], {"rank": 3, "item_id": "70", "source": "category_popularity"})
        self.assertEqual(len({s["item_id"] for s in data["candidate"]}), 10)
        self.assertEqual(data["category_seats"], 1)
        for when in (AUGUST_START, AUGUST_START + 1001):
            unknown = self.preview.recommend("20", when)
            self.assertEqual(unknown["baseline"], unknown["candidate"])

    def test_cold_with_and_without_metadata_and_direct_list(self):
        cold = self.preview.recommend("30", AUGUST_START + 1)
        self.assertFalse(cold["in_training"])
        self.assertEqual(cold["category_seats"], 4)
        self.assertEqual(cold["candidate"][2]["item_id"], "20")
        unknown = self.preview.recommend("99", AUGUST_START)
        self.assertEqual(unknown["baseline"], unknown["candidate"])
        self.assertEqual(unknown["category_state"], "no_prior_version")
        direct = self.preview.recommend("40", AUGUST_START)
        self.assertEqual(direct["category_state"], "direct_list_full")
        self.assertEqual(direct["baseline"], direct["candidate"])

    def test_rebuilt_and_original_databases_produce_the_same_category_preview(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        original = root / DB
        training = root / rebuilt_index.DIRECTORY / rebuilt_index.FILES[0]
        categories = root / rebuilt_categories.DIRECTORY / rebuilt_categories.DATABASE
        for path in (original, training, categories):
            path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path)) as db, db:
                if path != categories:
                    db.execute("CREATE TABLE qualified(i TEXT,role TEXT,e TEXT,t INTEGER)")
                    db.executemany("INSERT INTO qualified VALUES(?, 'train', 'view', ?)",
                                   [(str(item), TRAIN_START) for item in range(1, 12)])
                if path != training:
                    db.execute("CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER)")
                    db.executemany("INSERT INTO versions VALUES(?, 'categoryid', ?, 'known', '1', 0)",
                                   [("8", TRAIN_START), ("30", AUGUST_START)])
        with rebuilt_index.connect_readonly(original) as db:
            _, _, _, evidence = training_catalog(db, (TRAIN_START, AUGUST_START))
        report = root / REPORT
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps({"months": {"2015-08": {"training": evidence}}}), encoding="utf-8")
        with patch.object(rebuilt_index, "manifest") as verify_training, patch.object(rebuilt_categories, "check") as verify_categories:
            actual = CategoryPreview.load(root, self.model, rebuilt=True).recommend("30", AUGUST_START + 1)
        verify_training.assert_called_once_with(root, training.parent)
        verify_categories.assert_called_once_with(root, categories.parent)
        expected = CategoryPreview.load(root, self.model).recommend("30", AUGUST_START + 1)
        self.assertEqual(actual, expected)
        self.assertEqual(actual["category_seats"], 1)
        self.assertEqual(actual["candidate"][0]["item_id"], "8")

    def test_http_loads_only_on_valid_preview_and_retries_failed_loading(self):
        factory = Mock(side_effect=[ValueError("mismatch"), self.preview])
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.model, category_factory=factory))
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .01})
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)

        def get(path):
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                client.request("GET", path)
                response = client.getresponse()
                return response.status, response.read()
            finally:
                client.close()

        self.assertEqual(get("/category-preview/")[0], 200)
        self.assertEqual(get("/api/recommendations?item_id=20")[0], 200)
        for query in ("item_id=1&at=2015-09-01T00:00Z", "item_id=20&item_id=30&at=2015-08-02T00:00Z",
                      "item_id=99", "item_id=abc&at=2015-08-01T00:00Z"):
            self.assertEqual(get("/api/category-preview?" + query)[0], 400)
        factory.assert_not_called()
        url = "/api/category-preview?item_id=30&at=2015-08-01T00:00:00.001Z"
        self.assertEqual(get(url)[0], 503)
        for _ in range(2):
            status, content = get(url)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(content), self.preview.recommend("30", AUGUST_START + 1))
        self.assertEqual(factory.call_count, 2)
