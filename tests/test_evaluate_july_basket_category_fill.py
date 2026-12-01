from contextlib import closing
import sqlite3
import unittest

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_july_basket_category_fill import raw_baskets


class JulyBasketRosterTests(unittest.TestCase):
    def test_raw_cart_session_uses_view_clock_and_first_cart_basket_only(self):
        rows = [
            ('9', 1, 'addtocart', '2', '', 'train', ''), ('9', 1, 'addtocart', '2', '', 'train', ''),
            ('9', GAP_MS + 1, 'view', '3', '', 'train', ''),
            ('9', 2 * GAP_MS + 1, 'addtocart', '2', '', 'train', ''),
            ('9', 2 * GAP_MS + 1, 'addtocart', '12', '', 'train', ''),
            ('9', 3 * GAP_MS + 2, 'addtocart', '4', '', 'train', ''),
            ('9', 3 * GAP_MS + 2, 'addtocart', '8', '', 'validation', ''),
            ('9', 3 * GAP_MS + 2, 'addtocart', '9', '', 'train', 'invalid'),
        ]
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE raw(v TEXT,t INTEGER,e TEXT,i TEXT,x TEXT,role TEXT,bad TEXT)')
            db.executemany('INSERT INTO raw VALUES (?,?,?,?,?,?,?)', rows)
            self.assertEqual(list(raw_baskets(db, 'cart', (0, 4 * GAP_MS))), [
                ('9', 1, ['2'], ['2', '12']), ('9', 2 * GAP_MS + 1, ['2', '12'], []),
                ('9', 3 * GAP_MS + 2, ['4'], []),
            ])

    def test_raw_purchase_targets_are_distinct_per_visitor_and_transaction(self):
        rows = [
            ('3', 45, 'transaction', '2', '9', 'train', ''), ('3', 42, 'transaction', '2', '9', 'train', ''),
            ('3', 40, 'transaction', '12', '9', 'train', ''), ('4', 47, 'transaction', '20', '9', 'train', ''),
        ]
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE raw(v TEXT,t INTEGER,e TEXT,i TEXT,x TEXT,role TEXT,bad TEXT)')
            db.executemany('INSERT INTO raw VALUES (?,?,?,?,?,?,?)', rows)
            self.assertEqual(list(raw_baskets(db, 'purchase', (1, 50))), [
                ('3', '9', ['2', '12'], ['2', '12']), ('4', '9', ['20'], ['20']),
            ])


if __name__ == '__main__':
    unittest.main()
