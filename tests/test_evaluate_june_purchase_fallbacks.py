from contextlib import closing
import sqlite3
import unittest

from scripts.evaluate_june_purchase_fallbacks import JUNE, MAY, independent_june, raw_category, raw_orders_with_clock


def database():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE raw(v TEXT,t INTEGER,e TEXT,i TEXT,x TEXT,role TEXT,bad TEXT)')
    db.execute('CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER)')
    return db


class JunePurchaseFallbackTests(unittest.TestCase):
    def test_as_of_excludes_same_time_and_never_revives_invalid_prior_value(self):
        with closing(database()) as db:
            db.executemany("INSERT INTO versions VALUES ('4','categoryid',?,?,?,?)",
                           [(20,'known','2',0), (30,'unknown',None,0), (40,'known','9',1), (50,'known','7',0)])
            self.assertIsNone(raw_category(db, '4', 20))
            self.assertEqual(raw_category(db, '4', 30), '2')
            self.assertIsNone(raw_category(db, '4', 40))
            self.assertIsNone(raw_category(db, '4', 50))
            self.assertEqual(raw_category(db, '4', 51), '7')

    def test_june_raw_orders_and_all_rankings_ignore_later_month_and_dedupe_items(self):
        with closing(database()) as db:
            rows = [('1', MAY[0], 'transaction', str(i), str(i)) for i in range(1,13)]
            rows += [('2', JUNE[0], 'transaction','3','9'), ('2', JUNE[0]+10,'transaction','12','9'),
                     ('2', JUNE[0]+20,'transaction','12','9'), ('3', JUNE[1]-1,'transaction','12','8')]
            db.executemany("INSERT INTO raw VALUES (?,?,?,?,?,'train','')", rows)
            expected = independent_june(db)
            self.assertEqual((expected['all_opportunities'],expected['scorable_queries'],expected['transaction_groups'],
                              expected['all_opportunity_visitors'],expected['scorable_visitors']), (3,2,2,2,1))
            self.assertEqual(list(raw_orders_with_clock(db, JUNE)), [('2','9',JUNE[0],['3','12']),
                                                                     ('3','8',JUNE[1]-1,['12'])])
            db.execute("INSERT INTO raw VALUES ('2',?,'transaction','1','9','train','')", (JUNE[1],))
            db.execute("INSERT INTO versions VALUES ('3','categoryid',?,'known','42',0)", (JUNE[1],))
            self.assertEqual(independent_june(db), expected)

    def test_straddling_training_development_transaction_is_rejected(self):
        with closing(database()) as db:
            db.executemany("INSERT INTO raw VALUES ('8',?,'transaction','3','9','train','')", [(MAY[1]-1,), (JUNE[0],)])
            with self.assertRaisesRegex(ValueError, 'share a visitor-transaction key'):
                independent_june(db)


if __name__ == '__main__':
    unittest.main()
