"""Serve the verified browse comparison at a user-selected August development timestamp."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

from scripts.audit_retailrocket_cart_support import DB
from scripts.evaluate_cold_product_categories import category_as_of, training_catalog
from scripts.evaluate_product_view_next_cart import AUGUST_START, MONTHS, TRAIN_START
from scripts.evaluate_single_product_category_fill import category_policies


REPORT = "reports/mainline/recommendation_single_product_category_fill_20261201.json"
END = MONTHS["2015-08"][2]


def parse_preview_timestamp(value):
    """Return exact UTC milliseconds within the verified August development window."""
    try:
        when = datetime.fromisoformat(value)
        if when.tzinfo is None or when.utcoffset() is None or when.microsecond % 1000:
            raise ValueError
        delta = when.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
        milliseconds = (delta.days * 86400 + delta.seconds) * 1000 + delta.microseconds // 1000
    except (TypeError, OverflowError, ValueError):
        raise ValueError("請使用含時區的日期時間，精度最細為毫秒。") from None
    if not AUGUST_START <= milliseconds < END:
        raise ValueError("查詢時間須在 2015 年 8 月的 UTC 範圍內。")
    return milliseconds


class CategoryPreview:
    def __init__(self, model, database, popular, by_category):
        self.model = model
        self.uri = database.resolve().as_uri() + "?mode=ro&immutable=1"
        self.popular = popular
        self.by_category = by_category

    @classmethod
    def load(cls, root, model, *, rebuilt=False):
        events = categories = root / DB
        if rebuilt:
            from api import rebuilt_categories, rebuilt_index

            index = root / rebuilt_index.DIRECTORY
            category_index = root / rebuilt_categories.DIRECTORY
            rebuilt_index.manifest(root, index)
            rebuilt_categories.check(root, category_index)
            events, categories = index / rebuilt_index.FILES[0], category_index / rebuilt_categories.DATABASE
        event_uri = events.resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(event_uri, uri=True)) as db:
            if categories != events:
                category_uri = categories.resolve().as_uri() + "?mode=ro&immutable=1"
                db.execute("ATTACH DATABASE ? AS category_history", (category_uri,))
            _, popular, by_category, training = training_catalog(db, (TRAIN_START, AUGUST_START))
        if training != json.loads((root / REPORT).read_bytes())["months"]["2015-08"]["training"]:
            raise ValueError("本機的商品類別或熱門度與八月驗證報告不符。")
        return cls(model, categories, popular, by_category)

    def recommend(self, seed, timestamp):
        if not AUGUST_START <= timestamp < END:
            raise ValueError("查詢時間超出八月開發範圍。")
        try:
            existing = self.model.recommend(seed)
        except KeyError as error:
            if error.args != (seed,):
                raise
            existing = None
        original = tuple(row["item_id"] for row in existing["recommendations"]) if existing else ()
        direct = min(10, existing["positive_candidates"]) if existing else 0
        category, state = None, "direct_list_full"
        if direct < 10:
            with closing(sqlite3.connect(self.uri, uri=True)) as db:
                category, state, _ = category_as_of(db, seed, timestamp)
        lists, count = category_policies(seed, original, direct, category, self.popular, self.by_category)

        def slots(items, matched):
            sources = ["direct_co_view"] * direct + ["category_popularity"] * matched
            sources += ["global_popularity"] * (len(items) - len(sources))
            return [{"rank": rank, "item_id": item, "source": source}
                    for rank, (item, source) in enumerate(zip(items, sources, strict=True), 1)]

        return {"item_id": seed, "query_at_ms": timestamp, "training_cutoff_ms": AUGUST_START,
                "in_training": existing is not None, "category_state": state,
                "direct_seats": direct, "category_seats": count,
                "baseline": slots(lists[1], 0), "candidate": slots(lists[3], count)}
