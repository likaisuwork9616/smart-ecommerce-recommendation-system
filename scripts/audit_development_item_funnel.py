"""Count ordered view, cart and purchase events for the same visitor and item."""
import argparse
from collections import Counter
from contextlib import closing
from itertools import groupby
import json
from operator import itemgetter
import sqlite3

from scripts.audit_retailrocket_cart_support import CONTRACT, DB, GAP_MS, ROOT
from scripts.evaluate_august_returning_home_product_journey import JOURNEY_MONTHS


OUTPUT = ROOT / "reports/mainline/retailrocket_development_item_funnel_20261201.json"
SQL = ROOT / "sql/retailrocket_item_funnel.sql"
DAY = 24 * 60 * 60 * 1000
HORIZONS = {"30_minutes": GAP_MS, "24_hours": DAY}
STAGES = ("view", "cart_after_view", "purchase_after_view", "purchase_after_cart",
          "purchase_without_ordered_cart")


def elapsed_actions(events):
    """Return first-view time and first qualifying actions, measured from that view."""
    first_view = first_cart = purchase = purchase_after_cart = None
    for timestamp, event in events:
        if first_view is None:
            if event == "view":
                first_view = timestamp
            continue
        if timestamp <= first_view:
            continue
        elapsed = timestamp - first_view
        if elapsed > DAY:
            break
        if event == "addtocart" and first_cart is None:
            first_cart = elapsed
        if event == "transaction":
            if purchase is None:
                purchase = elapsed
            if first_cart is not None and first_cart < elapsed and purchase_after_cart is None:
                purchase_after_cart = elapsed
    return first_view, first_cart, purchase, purchase_after_cart


def summarize(rows, end):
    counts = {label: Counter() for label in HORIZONS}
    visitors = {label: Counter() for label in HORIZONS}
    viewed_pairs = excluded = 0
    for _, history in groupby(rows, key=itemgetter(0)):
        reached = {label: set() for label in HORIZONS}
        for _, events in groupby(history, key=itemgetter(1)):
            first, cart, purchase, ordered = elapsed_actions((t, e) for _, _, t, e in events)
            if first is None:
                continue
            viewed_pairs += 1
            if first + DAY >= end:
                excluded += 1
                continue
            for label, limit in HORIZONS.items():
                bought = purchase is not None and purchase <= limit
                completed = ordered is not None and ordered <= limit
                flags = {"view": True, "cart_after_view": cart is not None and cart <= limit,
                         "purchase_after_view": bought, "purchase_after_cart": completed,
                         "purchase_without_ordered_cart": bought and not completed}
                for stage, observed in flags.items():
                    if observed:
                        counts[label][stage] += 1
                        reached[label].add(stage)
        for label in HORIZONS:
            visitors[label].update(reached[label])
    return {
        "viewed_visitor_item_pairs": viewed_pairs,
        "excluded_incomplete_24_hour_followup": excluded,
        "eligible_visitor_item_pairs": viewed_pairs - excluded,
        "horizons": {label: {
            "visitor_item_pairs": {s: counts[label][s] for s in STAGES},
            "distinct_visitors": {s: visitors[label][s] for s in STAGES},
        } for label in HORIZONS},
    }


def check_sql(db, month, report):
    rows = db.execute(SQL.read_text(encoding="utf-8"), {"month": month}).fetchall()
    expected = {
        (label, report["viewed_visitor_item_pairs"], *[counts["visitor_item_pairs"][s] for s in STAGES],
         *[counts["distinct_visitors"][s] for s in STAGES])
        for label, counts in report["horizons"].items()
    }
    if set(rows) != expected:
        raise ValueError(f"{month} SQL and event-stream funnel counts differ")


def study(*, verify_sql=False):
    uri = (ROOT / DB).resolve().as_uri() + "?mode=ro&immutable=1"
    months = {}
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for month in ("july", "august"):
            role, start, end = JOURNEY_MONTHS[month]
            rows = db.execute("""
                SELECT v, i, t, e FROM qualified
                WHERE role=? AND t>=? AND t<? AND e IN ('view','addtocart','transaction')
                ORDER BY v, i, t
            """, (role, start, end))
            months[month] = {"ledger_role": role, "utc_ms_start_inclusive_end_exclusive": [start, end],
                             **summarize(rows, end)}
            if verify_sql:
                check_sql(db, {"july": "2015-07", "august": "2015-08"}[month], months[month])
    return {
        "scope": "Descriptive July and August 2015 development event cohorts",
        "source_contract": CONTRACT,
        "unit": "One visitor-item pair per month anchored at its earliest qualified view in that month.",
        "eligibility": "Both horizons use anchors with a full 24 hours observable inside the month. The month end is exclusive.",
        "ordering": "Cart and purchases must follow the anchor strictly. The ordered purchase must also be strictly later than the cart. Horizon endpoints are inclusive and measured from the view.",
        "interpretation": "Observed actions on the same item. No recommendation exposure, attribution, order value or cross-device identity. Separate visitor counts can overlap across pathways.",
        "months": months,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = study(verify_sql=args.check)
    if args.check:
        if report != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("Development funnel differs from the published report")
    else:
        OUTPUT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    for month, data in report["months"].items():
        print(month, data["horizons"]["24_hours"]["visitor_item_pairs"])


if __name__ == "__main__":
    main()
