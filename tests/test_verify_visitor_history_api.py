import sqlite3
import unittest

from scripts.personalization_ranker import PersonalizationRanker
from scripts.retailrocket_popularity import Catalog
from scripts.verify_visitor_history_api import END, START, WARMUP_START, events_for, profile_for


class VisitorHistoryOracleTests(unittest.TestCase):
    def test_oracle_includes_every_tied_view_and_strictly_earlier_weighted_actions(self):
        ids = [str(i) for i in range(1, 14)]
        model = PersonalizationRanker(dict.fromkeys(ids, 10), {item: int(item) for item in ids},
                                      {'1': [('10', 2)], '2': [('11', 3)], '3': [('12', 9)]},
                                      Catalog((item, 0) for item in ids))
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE qualified(v,t,e,i,role)')
            db.executemany('INSERT INTO qualified VALUES (?,?,?,?,?)', [
                ('7', WARMUP_START, 'view', '1', 'warmup'), ('7', WARMUP_START - 1, 'view', '9', 'warmup'),
                ('7', START, 'view', '1', 'validation'), ('7', START, 'view', '2', 'validation'),
                ('7', START, 'addtocart', '3', 'validation'), ('7', START + 1, 'view', '4', 'validation'),
                ('8', START, 'view', '5', 'validation'), ('7', START, 'view', '7', 'train')])
            events = events_for(db, '7', START + 1)
            exact, before, weighted = profile_for(model, events, START)
            later, _, later_weighted = profile_for(model, events, START + 1)
            self.assertEqual((exact['distinct_viewed_items'], exact['history_items_with_pairs']), (2, 2))
            self.assertEqual((before[:2], before == weighted), (('11', '10'), True))
            self.assertEqual((later['distinct_viewed_items'], later_weighted[0]), (3, '12'))
            self.assertEqual([row['source'] for row in exact['recommendations']], ['cooccurrence'] * 2 + ['popularity'] * 8)
            self.assertEqual(events_for(db, '99', START), [])
            for invalid in (START - 1, END):
                with self.assertRaises(ValueError):
                    events_for(db, '7', invalid)
