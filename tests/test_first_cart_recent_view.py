import sqlite3
import unittest

from scripts.evaluate_first_cart_recent_view import WINDOW, prior_views, replace_tenth


class RecentViewTests(unittest.TestCase):
    def setUp(self):
        self.slots = [(str(n),'category') for n in range(1,11)]
        self.registry = {str(n) for n in range(1,21)}
        self.seed = '20'

    def replace(self, views):
        return replace_tenth(self.slots,self.seed,self.registry,views)

    def test_only_tenth_changes_after_seed_and_catalog_exclusions(self):
        slots, why, time = self.replace([(105,'20'),(104,'unseen'),(103,'12'),(103,'12'),(102,'11')])
        self.assertEqual((slots,why,time),(self.slots[:9]+[('12','recent_view')],'replaced',103))

    def test_simultaneous_and_already_ranked_do_not_search_for_another(self):
        self.assertEqual(self.replace([(2,'12'),(2,'11'),(1,'13')]),(self.slots,'simultaneous_last_views',2))
        self.assertEqual(self.replace([(2,'1'),(1,'13')]),(self.slots,'already_ranked',2))
        self.assertEqual(self.replace([(2,'20'),(1,'unknown')]),(self.slots,'no_qualifying_view',None))

    def test_protected_source_and_empty_catalog_leave_list_intact(self):
        for source in ('cobuy','cross_category'):
            slots = self.slots[:9]+[('10',source)]
            self.assertEqual(replace_tenth(slots,self.seed,self.registry,[(2,'11')]),(slots,'protected_tenth',None))
        self.assertEqual(replace_tenth([],self.seed,self.registry,[(2,'11')]),([],'outside_catalog',None))

    def test_lookback_includes_left_endpoint_and_excludes_cart_time_other_actions_and_visitors(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE qualified(v TEXT,t INTEGER,e TEXT,i TEXT,role TEXT)')
        at = WINDOW+100
        db.executemany('INSERT INTO qualified VALUES (?,?,?,?,?)', [
            ('v',99,'view','older','train'), ('v',100,'view','left','train'), ('v',at-1,'view','last','validation'),
            ('v',at,'view','simultaneous','validation'), ('v',at+1,'view','future','validation'),
            ('other',at-1,'view','other','validation'), ('v',at-1,'transaction','buy','validation'),
            ('v',at-1,'view','wrong','other')])
        self.assertEqual(list(prior_views(db,'v',at)),[(at-1,'last'),(100,'left')])
