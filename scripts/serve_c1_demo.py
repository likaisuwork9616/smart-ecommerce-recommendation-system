"""Serve the local product recommendation lookup and historical validation replay."""
import argparse
import json
import sqlite3
import sys
from bisect import bisect_left
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from scripts.basket_demo_model import BasketDemoModel
from scripts.c1_demo_model import C1DemoModel
from scripts.c1_demo_replay import ReplayLibrary
from scripts.k1_recency_replay import load_k1_recency_replay


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "recommendations"
AS_OF = "2015-08-01T00:00:00Z"
SCENARIOS = ("browse", "cart", "purchase")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/category-preview": ("category.html", "text/html"),
    "/category-preview/": ("category.html", "text/html"),
    "/category-preview.js": ("category.js", "text/javascript"),
    "/replay": ("replay.html", "text/html"),
    "/replay/": ("replay.html", "text/html"),
    "/replay.css": ("replay.css", "text/css"),
    "/replay.js": ("replay.js", "text/javascript"),
}


def handler_for(model: C1DemoModel, replay: ReplayLibrary | None = None, baskets: BasketDemoModel | None = None,
                *, k1_recency=None, basket_replays=None, browse_replays=None, category_factory=None):
    preview = None
    preview_lock = Lock()
    basket_replays = basket_replays or {}
    browse_replays = replay.payload() if replay is not None else (browse_replays or {})
    starter_cases = {"cart": "cart_hit", "cart_fill": "cart_fill_empty", "purchase_fill": "purchase_fill_short_gain"}

    def seen_in_browse(item_id):
        return any(item["item_id"] == item_id for item in model.search(item_id, limit=1))

    basket_only = sorted(item for item in baskets.item_ids if not seen_in_browse(item)) if baskets else []

    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # The browser can cancel a request when a different item is selected.

        def json_response(self, status, payload):
            self.send_bytes(status, "application/json", json.dumps(payload, ensure_ascii=False).encode("utf-8"))

        def do_GET(self):
            url = urlsplit(self.path)
            if (url.path in ("/replay", "/replay/") and not parse_qs(url.query).get("case")
                    and not browse_replays and basket_replays):
                first = "k1_recency_gained" if k1_recency is not None else starter_cases[next(iter(basket_replays))]
                self.send_response(HTTPStatus.FOUND)
                self.send_header("Location", "/replay?case=" + first)
                self.end_headers()
                return
            if url.path in ASSETS:
                filename, content_type = ASSETS[url.path]
                self.send_bytes(HTTPStatus.OK, content_type, (WEB / filename).read_bytes())
                return

            if url.path == "/api/replay":
                if not browse_replays and k1_recency is None and not basket_replays:
                    self.json_response(HTTPStatus.SERVICE_UNAVAILABLE, {
                        "error": "本機缺少可核對的 Stage 10 回放資料。還原保存包後請重新啟動服務。"
                    })
                else:
                    payload = dict(browse_replays)
                    payload.update(basket_replays)
                    if k1_recency is not None:
                        payload["k1_recency"] = k1_recency
                    self.json_response(HTTPStatus.OK, payload)
                return

            query = parse_qs(url.query, keep_blank_values=True)
            if url.path == "/api/category-preview":
                self.category_preview(query)
                return
            if url.path == "/api/catalog":
                prefix = query.get("prefix", [""])[0]
                items = model.search(prefix)
                total = len(model)
                if query.get("scope") == ["product"]:
                    total += len(basket_only)
                    if prefix.isascii() and prefix.isdigit():
                        start = bisect_left(basket_only, prefix)
                        stop = bisect_left(basket_only, prefix + ":", lo=start)
                        items.extend({"item_id": item} for item in basket_only[start:min(stop, start + 8)])
                        items = sorted(items, key=lambda entry: entry["item_id"])[:8]
                self.json_response(HTTPStatus.OK, {"as_of": AS_OF, "total": total, "items": items})
                return
            if url.path != "/api/recommendations":
                self.json_response(HTTPStatus.NOT_FOUND, {"error": "找不到這個頁面。"})
                return

            ids = query.get("item_id", [])
            if len(ids) != 1 or not ids[0].isascii() or not ids[0].isdigit():
                self.json_response(HTTPStatus.BAD_REQUEST, {"error": "請輸入一個數字商品 ID。"})
                return
            scenarios = query.get("scenario", ["browse"])
            if len(scenarios) != 1 or scenarios[0] not in SCENARIOS:
                self.json_response(HTTPStatus.BAD_REQUEST, {"error": "請選擇瀏覽、加購或購買推薦。"})
                return
            item_id, scenario = ids[0], scenarios[0]
            try:
                if scenario == "browse":
                    result = model.recommend(item_id)
                elif baskets is None:
                    self.json_response(HTTPStatus.SERVICE_UNAVAILABLE, {
                        "error": "加購與購買推薦尚未載入，請確認本機的 Stage 8 事件資料庫。"
                    })
                    return
                elif item_id in baskets.item_ids or seen_in_browse(item_id):
                    result = baskets.recommend(scenario, item_id)
                else:
                    raise KeyError(item_id)
            except KeyError:
                message = "訓練商品目錄中找不到這個 ID。"
                if scenario == "browse" and baskets is not None and item_id in baskets.item_ids:
                    message = "此商品有加購或購買訓練紀錄，請切換到對應的推薦。"
                self.json_response(HTTPStatus.NOT_FOUND, {"error": message})
                return
            except sqlite3.Error:
                self.json_response(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "暫時無法讀取本機推薦索引。"})
                return
            self.json_response(HTTPStatus.OK, {"as_of": AS_OF, **result})

        def category_preview(self, query):
            from scripts.category_preview_model import parse_preview_timestamp

            nonlocal preview
            ids, times = query.get("item_id", []), query.get("at", [])
            if len(ids) != 1 or not ids[0].isascii() or not ids[0].isdigit() or len(ids[0]) > 20:
                self.json_response(HTTPStatus.BAD_REQUEST, {"error": "請輸入一個 1 至 20 碼的數字商品 ID。"})
                return
            try:
                if len(times) != 1:
                    raise ValueError("請指定一個八月開發查詢時點。")
                timestamp = parse_preview_timestamp(times[0])
            except ValueError as exc:
                self.json_response(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            try:
                with preview_lock:
                    if preview is None:
                        if category_factory is None:
                            raise ValueError("研究索引未載入。")
                        preview = category_factory()
                result = preview.recommend(ids[0], timestamp)
            except (OSError, ValueError, KeyError, sqlite3.Error):
                self.json_response(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "無法讀取已核對的商品類別索引，請確認本機 Stage 8 資料庫與八月開發報告。"})
                return
            self.json_response(HTTPStatus.OK, result)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--rebuilt-index", action="store_true", help="Use the local indexes rebuilt from the Retailrocket archive.")
    args = parser.parse_args()
    try:
        basket_replays = None
        browse_replays = None
        if args.rebuilt_index:
            from api.rebuilt_index import load
            from scripts.rebuild_basket_replays import load_available
            from scripts.rebuild_browse_replays import DIRECTORY, RECEIPT, load_replays

            rebuilt = load(ROOT)
            model, baskets = rebuilt.browse, rebuilt.baskets
            basket_replays = load_available(ROOT)
            if (ROOT / DIRECTORY / RECEIPT).is_file():
                try:
                    browse_replays = load_replays(ROOT)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    print(f"無法載入重建的瀏覽回放。{exc}", file=sys.stderr)
        else:
            model = C1DemoModel.load(ROOT)
            try:
                print("正在從固定訓練窗準備加購與購買索引…", flush=True)
                baskets = BasketDemoModel.load(ROOT)
            except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
                baskets = None
                print(f"加購與購買索引無法載入：{exc}", file=sys.stderr)
        replay = None
        if browse_replays is None:
            try:
                replay = ReplayLibrary.load(ROOT)
            except (OSError, ValueError, KeyError) as exc:
                print(f"回放資料無法載入。商品查詢仍可使用。\n{exc}", file=sys.stderr)
        try:
            k1_recency = load_k1_recency_replay(ROOT)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            k1_recency = None
            print(f"K1 留一席回放無法載入：{exc}", file=sys.stderr)
        def load_category_preview():
            from scripts.category_preview_model import CategoryPreview
            return CategoryPreview.load(ROOT, model, rebuilt=args.rebuilt_index)

        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(
            model, replay, baskets, k1_recency=k1_recency, basket_replays=basket_replays,
            browse_replays=browse_replays, category_factory=load_category_preview))
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        sys.exit(f"無法啟動推薦展示。請確認訓練索引與連接埠。\n{exc}")
    with server:
        print(f"C1 · {len(model):,} items · http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
