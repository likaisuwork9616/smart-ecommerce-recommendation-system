"""Shared HTTP contract for the local training catalog and the public portfolio catalog."""
from typing import Annotated, Literal

from fastapi import FastAPI, Query
from pydantic import BaseModel

from api.explorer import mount_explorer


Scenario = Literal['browse', 'cart', 'purchase']
TopK = Annotated[int, Query(ge=1, le=10, description='傳回的席數')]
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


class CatalogInfo(BaseModel):
    mode: Literal['training', 'public_demo']
    product_count: int | None
    product_ids: list[str] | None
    description: str


def create_service(data, *, as_of, title, description, item_id_type, catalog_info_model=CatalogInfo):
    service = FastAPI(title=title, version='1.0.0', description=description)
    unavailable = {503: {'model': ErrorDetail, 'description': '推薦資料無法載入'}}
    product_errors = {404: {'model': ErrorDetail, 'description': '目前目錄中找不到該商品'}, **unavailable}

    @service.get('/api/catalog-info', response_model=catalog_info_model, summary='商品代號種類與查詢範圍')
    def catalog_info():
        return data.info()

    @service.get('/api/popular-products', response_model=Recommendations, response_model_exclude_unset=True,
                 responses=unavailable, summary='依瀏覽、加購或購買取得熱門商品')
    def popular_products(scenario: Scenario = 'browse', top_k: TopK = 10):
        return {'as_of': as_of, 'strategy': 'popular', 'scenario': scenario, 'item_id': None,
                'recommendations': data.popular(scenario, top_k)}

    def recommend(scenario, item, top_k):
        return {'as_of': as_of, 'strategy': STRATEGIES[scenario], 'scenario': scenario, 'item_id': item,
                'recommendations': data.for_product(scenario, item, top_k)}

    @service.get('/api/recommendations/also-viewed/{item_id}', response_model=Recommendations,
                 response_model_exclude_unset=True, responses=product_errors, summary='其他人也看了')
    def also_viewed(item_id: item_id_type, top_k: TopK = 10):
        return recommend('browse', item_id, top_k)

    @service.get('/api/recommendations/also-added/{item_id}', response_model=Recommendations,
                 response_model_exclude_unset=True, responses=product_errors, summary='其他人也加入購物車')
    def also_added(item_id: item_id_type, top_k: TopK = 10):
        return recommend('cart', item_id, top_k)

    @service.get('/api/recommendations/also-bought/{item_id}', response_model=Recommendations,
                 response_model_exclude_unset=True, responses=product_errors, summary='其他人也買了')
    def also_bought(item_id: item_id_type, top_k: TopK = 10):
        return recommend('purchase', item_id, top_k)

    mount_explorer(service)
    return service
