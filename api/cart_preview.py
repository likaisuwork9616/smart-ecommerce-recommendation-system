"""Compare purchase recommendations using the current browser tab's recent views."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from api.routes import ErrorDetail, RankedItem
from scripts.evaluate_first_cart_recent_position import reposition
from scripts.evaluate_first_cart_recent_view import WINDOW, replace_tenth


ProductId = Annotated[str, Field(pattern=r'^(0|[1-9][0-9]*)$', max_length=20)]
Milliseconds = Annotated[int, Field(strict=True, ge=0)]


class RecentView(BaseModel):
    item_id: ProductId
    viewed_at_ms: Milliseconds


class CartPreviewQuery(BaseModel):
    added_at_ms: Milliseconds
    views: Annotated[list[RecentView], Field(max_length=100)]


class PreviewSeat(BaseModel):
    rank: int
    item_id: str
    source: Literal['cobuy', 'popular', 'recent_view']


class CartPreview(BaseModel):
    as_of: str
    item_id: str
    baseline: list[RankedItem]
    candidate: list[PreviewSeat]
    reason: str
    recent_viewed_at_ms: int | None
    inserted_rank: int | None
    replaced_item_id: str | None


def compare_recent_views(catalog, item, query):
    rows = catalog.for_product('purchase', item, 10)
    baseline = [(row['item_id'], row['source']) for row in rows]
    history = sorted(((view.viewed_at_ms, view.item_id) for view in query.views
                      if query.added_at_ms - WINDOW <= view.viewed_at_ms < query.added_at_ms), reverse=True)
    registry = set()
    browse = catalog.browse_model()
    for product in {product for _, product in history}:
        matches = browse.search(product, limit=1)
        if matches and matches[0]['item_id'] == product:
            registry.add(product)
    candidate, reason, clock = replace_tenth(baseline, item, registry, history)
    candidate, rank = reposition(candidate, reason == 'replaced')
    return {
        'baseline': rows,
        'candidate': [{'rank': i, 'item_id': product, 'source': source}
                      for i, (product, source) in enumerate(candidate, 1)],
        'reason': reason, 'recent_viewed_at_ms': clock, 'inserted_rank': rank,
        'replaced_item_id': baseline[-1][0] if rank is not None else None,
    }


def mount_cart_preview(service, catalog, *, as_of, item_id_type):
    @service.post('/api/recommendations/also-bought/{item_id}/compare-recent-views', response_model=CartPreview,
                  response_model_exclude_unset=True, summary='比較現行購買榜與最近瀏覽補位',
                  responses={404: {'model': ErrorDetail, 'description': '訓練目錄中找不到商品'},
                             503: {'model': ErrorDetail, 'description': '訓練模型無法使用'}})
    def cart_preview(item_id: item_id_type, query: CartPreviewQuery):
        return {'as_of': as_of, 'item_id': item_id, **compare_recent_views(catalog, item_id, query)}
