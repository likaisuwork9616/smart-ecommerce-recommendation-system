"""Optional side-by-side purchase rankings in the trained local catalog."""
from fastapi import HTTPException
from pydantic import BaseModel

from api.routes import ErrorDetail, RankedItem, TopK
from scripts.evaluate_cart_recommendations import TOP_K
from scripts.purchase_coadd_ranking import fill_with_coadd


class PurchaseComparison(BaseModel):
    as_of: str
    item_id: str
    baseline: list[RankedItem]
    candidate: list[RankedItem]


def compare_purchase(catalog, seed, top_k=TOP_K):
    baseline = catalog.for_product('purchase', seed, TOP_K)
    cart = catalog.for_product('cart', seed, TOP_K)
    original = [(row['item_id'], row['source']) for row in baseline]
    neighbors = (row['item_id'] for row in cart if row['source'] == 'coadd')
    try:
        candidate, _, _ = fill_with_coadd(seed, original, neighbors)
    except ValueError as exc:
        raise HTTPException(503, '購買榜與已核對的訓練版本不一致。') from exc
    return baseline[:top_k], [
        {'rank': rank, 'item_id': item, 'source': source}
        for rank, (item, source) in enumerate(candidate[:top_k], 1)
    ]


def mount_purchase_comparison(service, catalog, *, as_of, item_id_type):
    @service.get('/api/recommendations/also-bought/{item_id}/compare-coadd', response_model=PurchaseComparison,
                 response_model_exclude_unset=True, summary='並排原購買榜及優先使用直接共同加購補位的實驗榜',
                 responses={404: {'model': ErrorDetail, 'description': '訓練目錄中找不到商品'},
                            503: {'model': ErrorDetail, 'description': '訓練模型無法使用'}})
    def purchase_comparison(item_id: item_id_type, top_k: TopK = TOP_K):
        baseline, candidate = compare_purchase(catalog, item_id, top_k)
        return {'as_of': as_of, 'item_id': item_id, 'baseline': baseline, 'candidate': candidate}
