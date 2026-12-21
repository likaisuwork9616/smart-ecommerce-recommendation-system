"""Serve the frozen pre-August product rankings locally with FastAPI."""
import argparse
from collections import OrderedDict, defaultdict
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
from threading import Event, Lock
from typing import Annotated

from fastapi import HTTPException, Path as ApiPath

from api.purchase_comparison import mount_purchase_comparison
from api.purchase_cross_category import PurchaseCategoryModel, mount_purchase_category_comparison
from api import rebuilt_categories, rebuilt_visitors
from api.rebuilt_index import load as load_rebuilt_index
from api.routes import CatalogInfo, create_service
from api.serving_cache import load_if_prepared
from api.visitor_explorer import mount_visitor_explorer
from api.visitor_history import mount_visitor_history
from scripts.basket_demo_model import BasketDemoModel
from scripts.c1_demo_model import C1DemoModel
from scripts.evaluate_cart_recommendations import ROOT, WINDOWS
from scripts.export_home_popularity import verified_rankings


AS_OF = datetime.fromtimestamp(WINDOWS['train'][1] / 1000, UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
ItemId = Annotated[str, ApiPath(pattern=r'^[0-9]+$', description='訓練資料中的匿名數字商品 ID')]
DESCRIPTION = '本機訓練模式。使用 2015 年 8 月 1 日 UTC 前的訓練資料。請輸入資料集的匿名數字商品 ID。'
REBUILT_DESCRIPTION = '本機重建模式。使用 2015 年 8 月 1 日 UTC 前的訓練資料，可查瀏覽、加購和購買推薦。'


class Catalog:
    """Load each accepted model once per running service, including simultaneous first requests."""
    def __init__(self, root: Path = ROOT, *, use_prepared=True):
        self.root = root
        self.use_prepared = use_prepared
        self._loaded = {}
        self._load_locks = defaultdict(Lock)
        self._lock = Lock()

    def info(self):
        return {'mode': 'training', 'product_count': None, 'product_ids': None, 'description': DESCRIPTION}

    def _prepared(self):
        return self._get('prepared', load_if_prepared) if self.use_prepared else None

    def browse_model(self):
        return self._get('browse', C1DemoModel.load)

    def purchase_category_model(self):
        return self._get('purchase_cross_category', PurchaseCategoryModel.load)

    def _get(self, key, loader):
        with self._lock:
            if key in self._loaded:
                return self._loaded[key]
            load_lock = self._load_locks[key]
        with load_lock:
            with self._lock:
                if key in self._loaded:
                    return self._loaded[key]
            try:
                model = loader(self.root)
            except (OSError, ValueError, KeyError, TypeError, StopIteration, sqlite3.Error) as exc:
                raise HTTPException(503, '無法載入已核對的訓練資料或模型。') from exc
            with self._lock:
                self._loaded[key] = model
            return model

    def popular(self, scenario, top_k):
        prepared = self._prepared()
        rankings = self._get('popular', verified_rankings) if prepared is None else prepared.popularity
        ranking = rankings[scenario]
        source = 'popularity' if scenario == 'browse' else 'popular'
        return [{'rank': rank, 'item_id': item, 'source': source, 'count': count}
                for rank, (item, count) in enumerate(ranking[:top_k], 1)]

    def _browse_ranking(self, item):
        return self.browse_model().recommend(item)['recommendations']

    def for_product(self, scenario, item, top_k):
        try:
            if scenario == 'browse':
                recommendations = self._browse_ranking(item)
            else:
                prepared = self._prepared()
                model = self._get('basket', BasketDemoModel.load) if prepared is None else prepared.baskets
                if item not in model.item_ids:
                    browsing = self.browse_model()
                    exact = browsing.search(item, limit=1)
                    if not exact or exact[0]['item_id'] != item:
                        raise HTTPException(404, '訓練商品目錄中找不到這個 ID。')
                recommendations = model.recommend(scenario, item)['recommendations']
        except KeyError as exc:
            if scenario == 'browse' and exc.args == (item,):
                raise HTTPException(404, '瀏覽訓練目錄中找不到這個 ID。') from exc
            raise HTTPException(503, '商品索引與已核對的訓練版本不一致。') from exc
        except (OSError, sqlite3.Error) as exc:
            raise HTTPException(503, '無法讀取本機推薦索引。') from exc
        # Each response owns its rows, including when a frozen ranking was served from memory.
        return [{key: row[key] for key in ('rank', 'item_id', 'source')} for row in recommendations[:top_k]]


def create_app(catalog=None):
    data = catalog if catalog is not None else Catalog()
    service = create_service(data, title='本機商品推薦 API', description=DESCRIPTION, as_of=AS_OF, item_id_type=ItemId)
    mount_purchase_comparison(service, data, as_of=AS_OF, item_id_type=ItemId)
    mount_purchase_category_comparison(service, data, as_of=AS_OF, item_id_type=ItemId)
    mount_visitor_history(service, data)
    mount_visitor_explorer(service, data)
    return service


class RebuiltCatalogInfo(CatalogInfo):
    historical_lookup: bool
    cart_preview: bool = True
    cross_category_lookup: bool


class RebuiltCatalog(Catalog):
    def _build_browse_lookup(self, _root):
        recommend = self.browse_model().recommend
        cached = OrderedDict()
        pending = {}
        guard = Lock()

        def lookup(item):
            while True:
                with guard:
                    if item in cached:
                        cached.move_to_end(item)
                        return cached[item]
                    if item not in pending:
                        # The first reader needs no signal unless another caller actually waits.
                        pending[item] = None
                        break
                    ready = pending[item]
                    if ready is None:
                        ready = pending[item] = Event()
                ready.wait()

            # Read the index outside the lock. Only a successful ranking occupies
            # a cache slot. After a failure one waiting caller can retry.
            rows = None
            try:
                rows = recommend(item)['recommendations']
                return rows
            finally:
                with guard:
                    ready = pending.pop(item)
                    if rows is not None:
                        cached[item] = rows
                        if len(cached) > 512:
                            cached.popitem(last=False)
                    if ready is not None:
                        ready.set()

        return lookup

    def _browse_ranking(self, item):
        return self._get('browse_rankings', self._build_browse_lookup)(item)

    def info(self):
        return {**super().info(), 'product_count': len(self.browse_model()),
                'historical_lookup': (self.root / rebuilt_visitors.DIRECTORY / rebuilt_visitors.RECEIPT).is_file(),
                'cross_category_lookup': (self.root / rebuilt_categories.DIRECTORY / rebuilt_categories.RECEIPT).is_file(),
                'description': REBUILT_DESCRIPTION}

    def _prepared(self):
        return self._get('rebuilt', lambda root: load_rebuilt_index(root, packed_browse=True))

    def browse_model(self):
        return self._prepared().browse

    def purchase_category_model(self):
        return self._get('rebuilt_categories', rebuilt_categories.load)

    def visitor_history_database(self):
        return self._get('rebuilt_visitors', rebuilt_visitors.load)


def create_rebuilt_app(catalog=None):
    from api.cart_preview import mount_cart_preview

    data = catalog if catalog is not None else RebuiltCatalog()
    service = create_service(data, as_of=AS_OF, title='本機商品推薦 API', description=REBUILT_DESCRIPTION,
                             item_id_type=ItemId, catalog_info_model=RebuiltCatalogInfo)
    mount_purchase_comparison(service, data, as_of=AS_OF, item_id_type=ItemId)
    mount_purchase_category_comparison(service, data, as_of=AS_OF, item_id_type=ItemId)
    mount_cart_preview(service, data, as_of=AS_OF, item_id_type=ItemId)
    mount_visitor_history(service, data, history_database=data.visitor_history_database)
    mount_visitor_explorer(service, data, history_database=data.visitor_history_database)
    return service


app = create_app()


if __name__ == '__main__':
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--no-prepared-index', action='store_true', help='Use the original loaders even if the private artifact is installed.')
    mode.add_argument('--rebuilt-index', action='store_true', help='Serve the index built directly from the Retailrocket training archive.')
    args = parser.parse_args()
    if args.rebuilt_index:
        service = create_rebuilt_app()
    else:
        service = create_app(Catalog(use_prepared=False)) if args.no_prepared_index else app
    uvicorn.run(service, host='127.0.0.1', port=args.port)
