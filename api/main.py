"""Serve the frozen pre-August product rankings locally with FastAPI."""
import argparse
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
from threading import Lock
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path as ApiPath, Query
from pydantic import BaseModel

from api.explorer import mount_explorer
from scripts.basket_demo_model import BasketDemoModel
from scripts.c1_demo_model import C1DemoModel
from scripts.evaluate_cart_recommendations import ROOT, TOP_K, WINDOWS
from scripts.export_home_popularity import verified_rankings


AS_OF = datetime.fromtimestamp(WINDOWS['train'][1] / 1000, UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
Scenario = Literal['browse', 'cart', 'purchase']
TopK = Annotated[int, Query(ge=1, le=TOP_K, description='傳回的席數')]
ItemId = Annotated[str, ApiPath(pattern=r'^[0-9]+$', description='訓練資料中的匿名數字商品 ID')]
STRATEGIES = {'browse': 'also_viewed', 'cart': 'also_added', 'purchase': 'also_bought'}


class RankedItem(BaseModel):
    rank: int
    item_id: str
    source: Literal['cooccurrence', 'popularity', 'coadd', 'cobuy', 'popular']
    count: int | None = None


class Recommendations(BaseModel):
    as_of: str
    strategy: Literal['popular', 'also_viewed', 'also_added', 'also_bought']
    scenario: Scenario
    item_id: str | None
    recommendations: list[RankedItem]


class ErrorDetail(BaseModel):
    detail: str


class Catalog:
    """Load each accepted model once per running service, including simultaneous first requests."""
    def __init__(self, root: Path = ROOT):
        self.root = root
        self._loaded = {}
        self._lock = Lock()

    def _get(self, key, loader):
        with self._lock:
            if key not in self._loaded:
                try:
                    self._loaded[key] = loader(self.root)
                except (OSError, ValueError, KeyError, TypeError, StopIteration, sqlite3.Error) as exc:
                    raise HTTPException(503, '無法載入已核對的訓練資料或模型。') from exc
            return self._loaded[key]

    def popular(self, scenario, top_k):
        ranking = self._get('popular', verified_rankings)[scenario]
        source = 'popularity' if scenario == 'browse' else 'popular'
        return [{'rank': rank, 'item_id': item, 'source': source, 'count': count}
                for rank, (item, count) in enumerate(ranking[:top_k], 1)]

    def for_product(self, scenario, item, top_k):
        try:
            if scenario == 'browse':
                model = self._get('browse', C1DemoModel.load)
            else:
                model = self._get('basket', BasketDemoModel.load)
                if item not in model.item_ids:
                    browsing = self._get('browse', C1DemoModel.load)
                    exact = browsing.search(item, limit=1)
                    if not exact or exact[0]['item_id'] != item:
                        raise HTTPException(404, '訓練商品目錄中找不到這個 ID。')
            payload = model.recommend(item) if scenario == 'browse' else model.recommend(scenario, item)
        except KeyError as exc:
            if scenario == 'browse' and exc.args == (item,):
                raise HTTPException(404, '瀏覽訓練目錄中找不到這個 ID。') from exc
            raise HTTPException(503, '商品索引與已核對的訓練版本不一致。') from exc
        except (OSError, sqlite3.Error) as exc:
            raise HTTPException(503, '無法讀取本機推薦索引。') from exc
        return [{key: row[key] for key in ('rank', 'item_id', 'source')} for row in payload['recommendations'][:top_k]]


def create_app(catalog=None):
    data = catalog if catalog is not None else Catalog()
    service = FastAPI(title='本機商品推薦 API', version='1.0.0',
                      description='使用 2015 年 8 月 1 日 UTC 前的訓練資料。商品 ID 為原資料中的匿名數字字串。')
    unavailable = {503: {'model': ErrorDetail, 'description': '本機資料或推薦索引無法載入'}}
    product_errors = {404: {'model': ErrorDetail, 'description': '訓練目錄中找不到該商品'}, **unavailable}

    @service.get('/api/popular-products', response_model=Recommendations, response_model_exclude_unset=True,
                 responses=unavailable, summary='依瀏覽、加購或購買取得熱門商品')
    def popular_products(scenario: Scenario = 'browse', top_k: TopK = TOP_K):
        return {'as_of': AS_OF, 'strategy': 'popular', 'scenario': scenario, 'item_id': None,
                'recommendations': data.popular(scenario, top_k)}

    def recommend(scenario, item, top_k):
        return {'as_of': AS_OF, 'strategy': STRATEGIES[scenario], 'scenario': scenario, 'item_id': item,
                'recommendations': data.for_product(scenario, item, top_k)}

    @service.get('/api/recommendations/also-viewed/{item_id}', response_model=Recommendations,
                 response_model_exclude_unset=True, responses=product_errors, summary='其他人也看了')
    def also_viewed(item_id: ItemId, top_k: TopK = TOP_K):
        return recommend('browse', item_id, top_k)

    @service.get('/api/recommendations/also-added/{item_id}', response_model=Recommendations,
                 response_model_exclude_unset=True, responses=product_errors, summary='其他人也加入購物車')
    def also_added(item_id: ItemId, top_k: TopK = TOP_K):
        return recommend('cart', item_id, top_k)

    @service.get('/api/recommendations/also-bought/{item_id}', response_model=Recommendations,
                 response_model_exclude_unset=True, responses=product_errors, summary='其他人也買了')
    def also_bought(item_id: ItemId, top_k: TopK = TOP_K):
        return recommend('purchase', item_id, top_k)

    mount_explorer(service)
    return service


app = create_app()


if __name__ == '__main__':
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    uvicorn.run(app, host='127.0.0.1', port=parser.parse_args().port)
