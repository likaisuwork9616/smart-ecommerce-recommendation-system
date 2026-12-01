import csv
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from scripts import verify_olist_business_sql as study


class OlistBusinessQueryTests(unittest.TestCase):
    def test_original_queries_keep_status_freight_record_and_clock_denominators_distinct(self):
        day1, day2 = '2018-01-01 00:00:00', '2018-01-02 00:00:00'
        day3, day4 = '2018-01-03 00:00:00', '2018-01-04 00:00:00'
        private = 'PRIVATE_FIXTURE_KEY'
        tables = {
            'orders': [(private, 'c1', 'delivered', day1, '2018-01-03 10:00:00', day3),
                       ('o2', 'c2', 'delivered', day2, day4, day3), ('o3', 'c1', 'canceled', day1, '', ''),
                       ('o4', 'c1', 'delivered', '2018-02-01 00:00:00', '', '')],
            'customers': [('c1', 'SP'), ('c2', 'RJ')], 'sellers': [('SP',), ('SP',), ('RJ',)],
            'products': [('p1', 'one'), ('p2', 'two')], 'product_category_name_translation': [('one', 'translated')],
            'order_items': [(private, 'p1', '10.10', '0.20'), (private, 'p1', '0.10', '0.20'),
                            ('o2', 'p2', '20.12', '1.23'), ('o3', 'p1', '99.00', '100.00')],
            'order_payments': [(private, 'card'), (private, 'voucher'), ('o2', 'card')],
            'order_reviews': [(private, 5), (private, 5), ('o2', 2)]}
        with TemporaryDirectory() as temp, sqlite3.connect(':memory:') as db:
            root = Path(temp)
            inventory = {}
            for table, records in tables.items():
                path = root / study.RAW[table]
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('w', encoding='utf-8', newline='') as stream:
                    writer = csv.writer(stream)
                    writer.writerow(study.COLUMNS[table].split())
                    writer.writerows(records)
                inventory[study.RAW[table]] = {'rows': len(records)}
            study.load_sqlite(db, root, inventory)
            queries = study.select_statements((study.ROOT / study.SQL).read_text(encoding='utf-8'))
            result = study.summarize(db, queries, study.controls(root))
            self.assertEqual(result['q01_delivered_orders_by_purchase_month']['total'], 3)
            aov = result['q10_average_delivered_order_value']
            self.assertEqual((aov['orders_with_joined_items'], aov['gross_price_plus_freight_brl'], aov['average_brl']),
                             (2, '31.95', '15.98'))
            top = result['q03_top_categories_by_merchandise_all_statuses']['ranked'][0]
            self.assertEqual((top['category'], top['price_brl']), ('translated', '109.20'))
            for name in ('q04_payment_records', 'q05_review_records'):
                self.assertEqual((result[name]['total_records'], result[name]['distinct_orders']), (3, 2))
            late = result['q07_delivered_after_estimate']
            self.assertEqual((late['late_timestamp'], late['late_calendar_date'], late['same_promised_day_but_after_timestamp']), (2, 1, 1))
            self.assertNotIn(private, json.dumps(result))
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('DELETE FROM orders')
