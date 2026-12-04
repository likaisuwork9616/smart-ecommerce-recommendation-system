"""Explicit August development comparison for the local training service."""
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
import sqlite3
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

from api.routes import ErrorDetail, TopK
from api.visitor_history import END_MS, FIRST_MS, TimeQuery, query_clock
from scripts.evaluate_cart_recommendations import DB, TOP_K, WINDOWS, digest_row


BaselineBasis = Literal['same', 'current']


class PurchaseSeat(BaseModel):
    rank: int
    item_id: str
    source: Literal['cobuy', 'cross_category', 'category', 'popular']
    supporting_training_visitors: int | None = None
    target_training_category: str | None = None


class CategoryComparison(BaseModel):
    as_of: str
    training_end_exclusive: str
    item_id: str
    seed_query_category: str | None
    baseline: list[PurchaseSeat]
    candidate: list[PurchaseSeat]


@dataclass
class PurchaseCategoryModel:
    uri: str
    popular: list[str]
    by_category: dict[str, list[str]]
    categories: dict[str, str | None]
    directions: dict[str, list[str]]
    support: dict[tuple[str, str], int]

    @classmethod
    def load(cls, root):
        from scripts import evaluate_purchase_baskets as purchase

        uri = (root / DB).resolve().as_uri() + '?mode=ro&immutable=1'
        with closing(sqlite3.connect(uri, uri=True)) as db:
            baskets, _ = purchase.build_baskets(purchase.purchase_rows(db, 'train', window=WINDOWS['train']))
        return cls.fit(root, uri, baskets)

    @classmethod
    def fit(cls, root, uri, baskets):
        # Verify both the fitted category links and the complete published training snapshot.
        from scripts.evaluate_cold_product_categories import category_as_of
        from scripts.evaluate_purchase_category_to_item import OUTPUT, ROOT, fit_directions
        frozen = json.loads((root / OUTPUT.relative_to(ROOT)).read_bytes())['months']['2015-08']
        if frozen['training_utc_ms_start_inclusive_end_exclusive'] != list(WINDOWS['train']):
            raise ValueError('Expected the frozen pre-August training window')
        grouped = defaultdict(list)
        support = {}
        snapshot = sha256()
        counts = Counter(item for _, _, items in baskets for item in items)
        popular = sorted(counts, key=lambda item: (-counts[item], int(item)))
        with closing(sqlite3.connect(uri, uri=True)) as db:
            categories = {item: category_as_of(db, item, FIRST_MS)[0] for item in popular}
        for item in popular:
            category = categories[item]
            digest_row(snapshot, [item, counts[item], category])
            if category is not None and len(grouped[category]) < TOP_K + 1:
                grouped[category].append(item)
        directions, fit = fit_directions(baskets, categories, counts, qualified_support=support)
        if fit != frozen['training'] or snapshot.hexdigest() != frozen['frozen_purchase_counts_and_categories_sha256']:
            raise ValueError('The purchase category model differs from the published August fit')
        return cls(uri, popular[:TOP_K + 1], grouped, categories, directions, support)

    def rank(self, seed, when, original, top_k=TOP_K, *, basis: BaselineBasis = 'same'):
        from scripts.evaluate_basket_category_fill import category_ranking
        from scripts.evaluate_cold_product_categories import category_as_of
        from scripts.evaluate_purchase_category_to_item import CROSS, insert_cross_category
        if not FIRST_MS <= when < END_MS:
            raise ValueError('Only August development timestamps are supported')
        with closing(sqlite3.connect(self.uri, uri=True)) as db:
            category = category_as_of(db, seed, when)[0]
        baseline, direct = category_ranking(seed, original, 'cobuy', self.popular, self.by_category.get(category, ()))
        candidate = insert_cross_category(seed, baseline, direct, self.directions.get(category, ()))

        def public_rows(slots):
            rows = []
            for rank, (item, source) in enumerate(slots[:top_k], 1):
                row = {'rank': rank, 'item_id': item, 'source': source}
                if source == CROSS:
                    row.update(target_training_category=self.categories[item],
                               supporting_training_visitors=self.support[category, item])
                rows.append(row)
            return rows

        left = {'same': baseline, 'current': original}[basis]
        return category, public_rows(left), public_rows(candidate)


def mount_purchase_category_comparison(service, catalog, *, as_of, item_id_type):
    training_end = as_of

    @service.get('/api/recommendations/also-bought/{item_id}/compare-cross-category', response_model=CategoryComparison,
                 response_model_exclude_unset=True, summary='依八月歷史時點比較現行或同類熱門榜與跨類購買補位',
                 responses={404: {'model': ErrorDetail}, 503: {'model': ErrorDetail}})
    def compare(item_id: item_id_type, as_of: TimeQuery = training_end, top_k: TopK = TOP_K,
                basis: BaselineBasis = 'same'):
        when, clock = query_clock(as_of)
        original = [(row['item_id'], row['source']) for row in catalog.for_product('purchase', item_id, TOP_K)]
        try:
            category, baseline, candidate = catalog.purchase_category_model().rank(item_id, when, original, top_k, basis=basis)
        except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
            raise HTTPException(503, '無法讀取已核對的購買訓練圖或商品類別。') from exc
        return {'as_of': clock, 'training_end_exclusive': training_end, 'item_id': item_id,
                'seed_query_category': category, 'baseline': baseline, 'candidate': candidate}
