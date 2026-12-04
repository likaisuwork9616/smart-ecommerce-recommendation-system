"""Local visitor page and the two observation times of one historical first view."""
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import cache
import json
import sqlite3

from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles

from api.explorer import ROOT
from api.visitor_history import END_MS, FIRST_MS
from scripts.c1_demo_model import EDGES
from scripts.personalization_history import WARMUP_START


def example_times(root, model, *, database=None):
    path = root / EDGES if database is None else database
    uri = path.resolve().as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        # A new visitor's first observed view can have several simultaneous items.
        first_views = db.execute("""
            SELECT v,MIN(t) FROM history
            WHERE t>=? AND t<? AND role IN ('warmup','train','validation')
            GROUP BY v HAVING MIN(t)>? ORDER BY v
        """, (WARMUP_START, END_MS, FIRST_MS))
        popular = [row['item_id'] for row in model.search(limit=10)]
        for visitor, first_ms in first_views:
            items = set()
            for (basket,) in db.execute("SELECT items FROM history WHERE v=? AND t=? AND role='validation'",
                                       (visitor, first_ms)):
                items.update(json.loads(basket))
            if len(items) != 1:
                continue
            paired, ranks = model.recommend_for_history(items, 10)
            if paired and [row['item_id'] for row in ranks] != popular:
                epoch = datetime(1970, 1, 1, tzinfo=UTC)
                def clock(ms):
                    return (epoch + timedelta(milliseconds=ms)).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
                return {'visitor_id': visitor, 'before': clock(first_ms-1), 'after': clock(first_ms)}
    raise ValueError('No August first-view example changed the popularity fallback')


def mount_visitor_explorer(service, catalog, *, history_database=None):
    @cache
    def example():
        database = history_database() if history_database is not None else None
        return example_times(catalog.root, catalog.browse_model(), database=database)

    @service.get('/visitor/examples.json', include_in_schema=False)
    def examples():
        try:
            return example()
        except (OSError, ValueError, sqlite3.Error) as exc:
            raise HTTPException(503, '無法從本機訓練資料取得首看案例。仍可手動查詢。') from exc

    service.mount('/visitor', StaticFiles(directory=ROOT / 'web/visitor-history', html=True), name='visitor-explorer')
