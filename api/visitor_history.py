"""Read-only historical visitor recommendations for the local training service."""
from contextlib import closing
from datetime import UTC, datetime
import json
import re
import sqlite3
from typing import Annotated, Literal

from fastapi import HTTPException, Path, Query
from pydantic import BaseModel

from api.routes import ErrorDetail, RankedItem, TopK
from scripts.c1_demo_model import EDGES
from scripts.evaluate_cart_recommendations import WINDOWS
from scripts.personalization_history import WARMUP_START


FIRST_MS, END_MS = WINDOWS['validation']
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
VisitorId = Annotated[str, Path(pattern=r'^(0|[1-9][0-9]*)$', max_length=32, description='本機資料集中的匿名訪客編號')]
TimeQuery = Annotated[str, Query(description='附時區的 2015 年八月 ISO 時間，精確至毫秒，例如 2015-08-15T12:00:00Z')]


class VisitorRecommendations(BaseModel):
    as_of: str
    strategy: Literal['browse_history']
    distinct_viewed_items: int
    history_items_with_pairs: int
    recommendations: list[RankedItem]


def query_clock(value):
    try:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,3})?)?(?:Z|[+-]\d{2}:\d{2})', value, re.ASCII):
            raise ValueError
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.microsecond % 1000:
            raise ValueError
        utc = parsed.astimezone(UTC)
        delta = utc - EPOCH
        ms = (delta.days * 86400 + delta.seconds) * 1000 + delta.microseconds // 1000
        if not FIRST_MS <= ms < END_MS:
            raise ValueError
    except (OverflowError, ValueError) as exc:
        raise HTTPException(422, '請提供含時區的八月開發時間，精確至毫秒。') from exc
    return ms, utc.isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def viewed_items(root, visitor, when, *, database=None):
    if not FIRST_MS <= when < END_MS:
        raise ValueError('Expected an August development timestamp')
    items = set()
    path = root / EDGES if database is None else database
    uri = path.resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for (basket,) in db.execute("""
            SELECT items FROM history
            WHERE v=? AND t BETWEEN ? AND ? AND role IN ('warmup','train','validation')
        """, (visitor, WARMUP_START, when)):
            items.update(json.loads(basket))
    return items


def mount_visitor_history(service, catalog, *, history_database=None):
    @service.get('/api/recommendations/user/{visitor_id}', response_model=VisitorRecommendations,
                 response_model_exclude_unset=True, summary='依指定時間的訪客瀏覽紀錄推薦（八月開發回放）',
                 responses={503: {'model': ErrorDetail, 'description': '本機資料或模型無法使用'}})
    def visitor_recommendations(visitor_id: VisitorId, as_of: TimeQuery, top_k: TopK = 10):
        when, clock = query_clock(as_of)
        model = catalog.browse_model()
        try:
            database = history_database() if history_database is not None else None
            history = viewed_items(catalog.root, visitor_id, when, database=database)
            paired, rows = model.recommend_for_history(history, top_k)
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(503, '無法讀取本機已核對的訪客瀏覽歷史。') from exc
        return {'as_of': clock, 'strategy': 'browse_history', 'distinct_viewed_items': len(history),
                'history_items_with_pairs': paired, 'recommendations': rows}
