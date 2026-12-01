"""Replay the ten original Olist SELECTs in a transient SQLite database and reconcile them against the source CSVs."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import math
import re
import sqlite3

from scripts.audit_rfm_feasibility import EVENT, EVENT_SHA, ROOT, cents, descriptor


SQL = 'sql/03_business_analysis.sql'
OUTPUT = ROOT / 'reports/mainline/olist_business_sql_20261201.json'
COLUMNS = {
    'orders': 'order_id customer_id order_status order_purchase_timestamp order_delivered_customer_date order_estimated_delivery_date',
    'order_items': 'order_id product_id price freight_value',
    'products': 'product_id product_category_name',
    'product_category_name_translation': 'product_category_name product_category_name_english',
    'order_payments': 'order_id payment_type',
    'order_reviews': 'order_id review_score',
    'customers': 'customer_id customer_state',
    'sellers': 'seller_state',
}
RAW = {name: 'data/raw/olist/' + ('product_category_name_translation.csv' if name == 'product_category_name_translation'
                                 else f'olist_{name}_dataset.csv') for name in COLUMNS}


def check(value, message):
    if not value:
        raise ValueError(message)


def money(value):
    amount = cents(value)
    check(amount is not None, 'Expected a source amount with at most two decimal places')
    return amount


def brl(centavos):
    return format(Decimal(centavos) / 100, '.2f')


def sql_centavos(value):
    return int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def rounded(value, digits=6):
    return str(Decimal(value).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def rows(root, table):
    columns = COLUMNS[table].split()
    with (root / RAW[table]).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        check(set(columns) <= set(reader.fieldnames or ()), 'Missing required columns: ' + table)
        for row in reader:
            yield tuple(row[col] or None for col in columns)


def date_format(value, pattern):
    if pattern != '%Y-%m':
        raise ValueError('The original SQL only uses DATE_FORMAT(timestamp, %Y-%m)')
    return datetime.fromisoformat(value).strftime(pattern) if value is not None else None


def load_sqlite(db, root, inventories):
    db.create_function('DATE_FORMAT', 2, date_format, deterministic=True)
    db.execute('PRAGMA temp_store=MEMORY')
    for table, fields in COLUMNS.items():
        columns = fields.split()
        types = {'price': 'REAL', 'freight_value': 'REAL', 'review_score': 'INTEGER'}
        schema = ','.join(f'{column} {types.get(column, "TEXT")}' for column in columns)
        db.execute(f'CREATE TABLE {table} ({schema})')
        db.executemany(f'INSERT INTO {table} VALUES ({",".join("?" for _ in columns)})', rows(root, table))
        count = db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        check(count == inventories[RAW[table]]['rows'], 'SQLite imported row count differs: ' + table)
    db.commit()
    db.execute('PRAGMA query_only=ON')


def select_statements(source):
    stripped = re.sub(r'^\s*--[^\n]*', '', source, flags=re.M)
    statements = [s.strip() for s in stripped.split(';') if s.strip()]
    check(len(statements) == 10 and all(re.match(r'^SELECT\b', s, re.I) for s in statements),
          'Expected the ten original read-only SELECT statements')
    return statements


def controls(root):
    orders = {}
    monthly, durations, late = Counter(), Counter(), Counter()
    customers = dict(rows(root, 'customers'))
    state = Counter()
    for oid, customer, status, purchased, delivered, estimated in rows(root, 'orders'):
        check(oid not in orders, 'Duplicate order master key')
        orders[oid] = (status, purchased, delivered, estimated)
        if status != 'delivered':
            continue
        monthly[purchased[:7]] += 1
        if customer in customers:
            state[customers[customer]] += 1
        if delivered is None:
            continue
        durations[(datetime.fromisoformat(delivered) - datetime.fromisoformat(purchased)).days] += 1
        if estimated is not None:
            actual, promise = datetime.fromisoformat(delivered), datetime.fromisoformat(estimated)
            late['total'] += 1
            late['timestamp'] += actual > promise
            late['calendar'] += actual.date() > promise.date()
            late['same_day_after_time'] += actual.date() == promise.date() and actual > promise
            late['midnight_estimates'] += promise.time() == datetime.min.time()
    products, translation = dict(rows(root, 'products')), dict(rows(root, 'product_category_name_translation'))
    categories, order_amounts = Counter(), Counter()
    monthly_money = defaultdict(lambda: [0, 0, 0])
    all_price = all_freight = item_rows = joined_product_rows = 0
    for oid, product, price, freight in rows(root, 'order_items'):
        price, freight = money(price), money(freight)
        all_price += price
        all_freight += freight
        item_rows += 1
        if product in products:
            category = products[product]
            categories[translation.get(category) or category] += price
            joined_product_rows += 1
        if oid in orders and orders[oid][0] == 'delivered':
            bucket = monthly_money[orders[oid][1][:7]]
            bucket[0] += price
            bucket[1] += freight
            bucket[2] += 1
            order_amounts[oid] += price + freight
    payments, reviews = Counter(), Counter()
    payment_orders, review_orders = Counter(), Counter()
    for oid, kind in rows(root, 'order_payments'):
        payments[kind] += 1
        payment_orders[oid] += 1
    for oid, score in rows(root, 'order_reviews'):
        reviews[int(score)] += 1
        review_orders[oid] += 1
    return {'monthly': monthly, 'monthly_money': monthly_money, 'duration': durations, 'late': late,
            'categories': categories, 'orders_with_items': len(order_amounts), 'amount': sum(order_amounts.values()),
            'delivered_dates': {oid: data[1:] for oid, data in orders.items() if data[0] == 'delivered' and data[2]},
            'all_price': all_price, 'all_freight': all_freight, 'item_rows': item_rows, 'joined_product_rows': joined_product_rows,
            'payments': payments, 'payment_orders': len(payment_orders), 'multiple_payments': sum(n > 1 for n in payment_orders.values()),
            'reviews': reviews, 'review_orders': len(review_orders), 'multiple_reviews': sum(n > 1 for n in review_orders.values()),
            'states': state, 'seller_states': Counter(state for state, in rows(root, 'sellers'))}


def summarize(db, statements, ref):
    def run(n):
        return db.execute(statements[n - 1])

    def groups(n, expected, key, count_key, *, label_sort=False):
        counts = dict(run(n))
        check(counts == expected, f'Query {n} group totals differ from CSV')
        ordered = sorted(counts.items(), key=(lambda row: row[0]) if label_sort else (lambda row: (-row[1], row[0])))
        return [{key: item, count_key: value} for item, value in ordered]

    monthly = groups(1, ref['monthly'], 'purchase_month', 'orders', label_sort=True)
    sql_monthly = {month: sql_centavos(amount) for month, amount in run(2)}
    check(sql_monthly == {m: p + f for m, (p, f, _) in ref['monthly_money'].items()}, 'Query 2 monthly cents differ')
    monthly_value = [{'purchase_month': m, 'item_rows': n, 'price_brl': brl(p), 'freight_brl': brl(f),
                      'including_freight_brl': brl(sql_monthly[m])} for m, (p, f, n) in sorted(ref['monthly_money'].items())]
    top = [(cat, sql_centavos(amount)) for cat, amount in run(3)]
    expected = sorted(ref['categories'].items(), key=lambda row: -row[1])[:10]
    check(top == expected, 'Query 3 category sales ranks differ from CSV')
    category_total = sum(ref['categories'].values())
    top_total = sum(value for _, value in top)
    payments = groups(4, ref['payments'], 'payment_type', 'records')
    reviews = groups(5, ref['reviews'], 'review_score', 'records', label_sort=True)

    durations, seen = Counter(), set()
    for oid, purchase, delivered, estimated in run(6):
        purchase, delivered, estimated = (str(v) if isinstance(v, datetime) else v for v in (purchase, delivered, estimated))
        check(oid not in seen and ref['delivered_dates'].get(oid) == (purchase, delivered, estimated), 'Query 6 row mismatch')
        seen.add(oid)
        durations[(datetime.fromisoformat(delivered) - datetime.fromisoformat(purchase)).days] += 1
    check(seen == ref['delivered_dates'].keys() and durations == ref['duration'], 'Query 6 delivery population differs')
    lateness, timed = Counter(), set()
    for oid, purchase, delivered, estimated, flag in run(7):
        purchase, delivered, estimated = (str(v) if isinstance(v, datetime) else v for v in (purchase, delivered, estimated))
        check(oid not in timed and ref['delivered_dates'].get(oid) == (purchase, delivered, estimated), 'Query 7 row mismatch')
        timed.add(oid)
        lateness['total'] += 1
        lateness['timestamp'] += flag
        lateness['calendar'] += delivered[:10] > estimated[:10]
        lateness['same_day_after_time'] += bool(flag) and delivered[:10] == estimated[:10]
        lateness['midnight_estimates'] += estimated[11:] == '00:00:00'
    check(lateness == ref['late'] and lateness['timestamp'] - lateness['calendar'] == lateness['same_day_after_time'],
          'Query 7 time/date controls differ')
    states = groups(8, ref['states'], 'customer_state', 'delivered_orders')
    sellers = groups(9, ref['seller_states'], 'seller_state', 'sellers')
    average = Decimal(str(run(10).fetchone()[0]))
    exact = Decimal(ref['amount']) / (100 * ref['orders_with_items'])
    check(rounded(average) == rounded(exact) and ref['amount'] == sum(sql_monthly.values()), 'Query 10 AOV or total differs')
    delivered_orders = sum(ref['monthly'].values())
    price = sum(values[0] for values in ref['monthly_money'].values())
    freight = sum(values[1] for values in ref['monthly_money'].values())
    all_days = sorted(d for d, n in durations.items() for _ in range(n))
    def percentile(q):
        return all_days[math.ceil(q * len(all_days)) - 1]
    return {
        'q01_delivered_orders_by_purchase_month': {'total': delivered_orders, 'months': monthly},
        'q02_delivered_price_plus_freight': {'price_brl': brl(price), 'freight_brl': brl(freight),
             'including_freight_brl': brl(ref['amount']), 'item_rows': sum(v[2] for v in ref['monthly_money'].values()), 'months': monthly_value},
        'q03_top_categories_by_merchandise_all_statuses': {
            'all_item_rows': ref['item_rows'], 'item_rows_joined_to_products': ref['joined_product_rows'],
            'all_item_price_brl': brl(ref['all_price']), 'all_item_freight_excluded_brl': brl(ref['all_freight']),
            'all_joined_categories_price_brl': brl(category_total), 'top_ten_price_brl': brl(top_total),
            'top_ten_pct_of_joined_merchandise': rounded(Decimal(top_total) * 100 / category_total),
            'ranked': [{'rank': n, 'category': cat, 'price_brl': brl(v)} for n, (cat, v) in enumerate(top, 1)]},
        'q04_payment_records': {'total_records': sum(ref['payments'].values()), 'distinct_orders': ref['payment_orders'],
                                'orders_with_multiple_records': ref['multiple_payments'], 'by_type': payments},
        'q05_review_records': {'total_records': sum(ref['reviews'].values()), 'distinct_orders': ref['review_orders'],
                               'orders_with_multiple_records': ref['multiple_reviews'], 'by_score': reviews},
        'q06_delivery_elapsed_whole_days': {'orders': len(all_days), 'delivered_without_customer_delivery_time': delivered_orders - len(all_days),
             'method': 'floor of elapsed 24-hour days since purchase, matching the original notebook; nearest-rank percentiles',
             'min': all_days[0], 'median': percentile(.5), 'p90': percentile(.9), 'p95': percentile(.95), 'max': all_days[-1],
             'mean': rounded(Decimal(sum(all_days)) / len(all_days)), 'histogram': dict(sorted(durations.items()))},
        'q07_delivered_after_estimate': {'orders_with_both_timestamps': lateness['total'], 'estimates_at_midnight': lateness['midnight_estimates'],
            'late_timestamp': lateness['timestamp'], 'on_time_timestamp': lateness['total'] - lateness['timestamp'],
            'late_timestamp_pct': rounded(Decimal(lateness['timestamp']) * 100 / lateness['total']),
            'late_calendar_date': lateness['calendar'], 'on_time_calendar_date': lateness['total'] - lateness['calendar'],
            'late_calendar_date_pct': rounded(Decimal(lateness['calendar']) * 100 / lateness['total']),
            'same_promised_day_but_after_timestamp': lateness['same_day_after_time']},
        'q08_delivered_orders_by_customer_state': {'total': sum(ref['states'].values()), 'states': states},
        'q09_sellers_by_state': {'total': sum(ref['seller_states'].values()), 'states': sellers},
        'q10_average_delivered_order_value': {'orders_with_joined_items': ref['orders_with_items'],
             'delivered_orders_without_joined_items': delivered_orders - ref['orders_with_items'],
             'gross_price_plus_freight_brl': brl(ref['amount']), 'average_brl': rounded(exact, 2), 'average_brl_six_decimals': rounded(exact)},
    }


def study(root):
    source = (root / SQL).read_text(encoding='utf-8')
    statements = select_statements(source)
    check(descriptor(root / EVENT, root)['sha256'] == EVENT_SHA, 'Archived original source inventory differs')
    inventories = {e['path']: e for e in json.loads((root / EVENT).read_bytes())['raw_sources']}
    for path in RAW.values():
        actual = descriptor(root / path, root)
        check(all(actual[k] == inventories[path][k] for k in ('path', 'bytes', 'sha256')), 'Original source differs: ' + path)
    reference = controls(root)
    with closing(sqlite3.connect(':memory:')) as db:
        load_sqlite(db, root, inventories)
        results = summarize(db, statements, reference)
    return {'study': 'Olist original ten business SQL queries', 'sql': SQL,
            'sql_sha256_utf8_lf': sha256(source.encode('utf-8')).hexdigest(), 'input_inventory': EVENT,
            'sources': [{k: inventories[path][k] for k in ('path', 'rows', 'bytes', 'sha256')} for path in RAW.values()],
            'execution': 'Original ten SELECT statements on an isolated in-memory SQLite projection of eight Olist CSVs. '
                         'DATE_FORMAT supports the original %Y-%m pattern; empty CSV fields become NULL. Read-only after import.',
            'reconciliation': 'Separate CSV pass rebuilds joins, order/record counts, date labels and monetary totals in integer centavos. '
                              'SQL monetary sums matched to centavos; the item-weight-independent order average matched to six BRL decimals.',
            'currency': 'Nominal Brazilian reais (BRL); 100 centavos per real. Item price and freight are separately stated. '
                        'Gross snapshot amounts; no FX conversion, refunds or net settlement adjustments.',
            'scope': 'Full historical snapshot. Month is purchase month. Q1/2/6/7/8/10 use final delivered status; Q3/4/5/9 do not.',
            **results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = study(ROOT)
    # JSON object keys are strings, including the integer day buckets.
    serial = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    if args.check:
        check(json.loads(serial) == json.loads(OUTPUT.read_bytes()), 'Published Olist SQL results differ')
    else:
        OUTPUT.write_text(serial, encoding='utf-8', newline='\n')
    print('All ten original Olist queries match the independent CSV controls.')


if __name__ == '__main__':
    main()
