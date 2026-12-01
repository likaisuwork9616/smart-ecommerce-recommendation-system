from collections import Counter
from contextlib import closing
import sqlite3
import unittest

from scripts.audit_purchase_fallback_misses import LEVELS, MissAudit, pre_month_training
from scripts.evaluate_june_purchase_fallbacks import JUNE, MAY


class PurchaseMissAuditTests(unittest.TestCase):
    def test_multitarget_queries_partition_once_by_highest_evidence_and_sources_can_overlap(self):
        audit = MissAudit(({'2', '10'}, {'5', '2'}, {'7', '2', '5'}),
                          Counter({('1','2'): 1}), Counter({('1','2'): 1, ('1','5'): 3}), {},
                          {'1': ['5']})
        audit.add((9,10,1), {'2', '5', '7', '99'})
        audit.add((9,11,1), {'5','7'})
        audit.add((9,12,1), {'7','99'})
        audit.add((12,13,1), {'99'})
        result = audit.report(10)
        self.assertEqual((result['triple_miss_queries'],result['triple_miss_visitors']), (4,2))
        groups = result['by_highest_pre_month_evidence']
        self.assertEqual([groups[k]['queries'] for k in LEVELS], [1,1,1,1])
        self.assertEqual(groups['purchased']['share_of_all_scorable_queries'], 0.1)
        self.assertEqual(groups['purchased']['share_of_all_triple_misses'], 0.25)
        self.assertEqual(list(groups['purchased']['target_occurrences_by_own_evidence'].values()), [1,1,1,1])
        self.assertEqual(groups['purchased']['queries_with_any_target_pair_signal'], {
            'any_cobuy_pair': 1, 'cobuy_at_least_two_visitors': 0, 'coadd_at_least_two_visitors': 1,
            'frozen_cobuy_top_ten': 0, 'frozen_coadd_top_ten': 1})
        self.assertEqual(groups['purchased']['queries_with_purchased_target_pair_signal']['coadd_at_least_two_visitors'], 0)

    def test_pair_with_two_supporting_visitors_can_be_outside_direct_top_ten(self):
        audit = MissAudit(({'12'},set(),set()), Counter({('1','12'): 2}), Counter({('1','12'): 3}),
                          {'1': [str(i) for i in range(2,12)]}, {})
        audit.add((3,2,1), {'12'})
        s = audit.report(1)['by_highest_pre_month_evidence']['purchased']['queries_with_purchased_target_pair_signal']
        self.assertEqual((s['cobuy_at_least_two_visitors'],s['frozen_cobuy_top_ten'],s['coadd_at_least_two_visitors'],
                          s['frozen_coadd_top_ten']), (1,0,1,0))

    def test_no_misses_and_reject_seed_or_empty_targets(self):
        audit = MissAudit((set(),set(),set()),Counter(),Counter(),{}, {})
        for targets in ([], {'6'}, {'7','6'}):
            with self.assertRaises(ValueError):
                audit.add((4,5,6), targets)
        results = audit.report(0)
        self.assertIsNone(results['share_of_scorable_queries_with_triple_miss'])
        self.assertIsNone(results['by_highest_pre_month_evidence']['unseen']['share_of_all_triple_misses'])

    def test_training_uses_distinct_supporting_people_and_excludes_month_start(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE raw (v TEXT, t INTEGER, rt TEXT, e TEXT, i TEXT, x TEXT, role TEXT, bad TEXT)')
            db.execute('CREATE VIEW qualified AS SELECT v,t,e,i,x,role FROM raw WHERE bad=\'\'')
            events = [('1', MAY[0], 'transaction', '2', '1'), ('1', MAY[0], 'transaction', '8', '1'),
                      ('1', MAY[0]+1, 'transaction', '2', '2'), ('1', MAY[0]+1, 'transaction', '8', '2'),
                      ('1', MAY[0], 'addtocart', '2', ''), ('1', MAY[0]+5, 'addtocart', '8', ''),
                      ('2', MAY[0], 'addtocart', '2', ''), ('2', MAY[0], 'addtocart', '8', ''),
                      ('2', MAY[0], 'view', '14',''), ('5', JUNE[0], 'transaction', '8','6'),
                      ('5', JUNE[0], 'transaction', '2','6'), ('5', JUNE[0], 'view', '99','')]
            db.executemany("INSERT INTO raw VALUES (?,?,?,?,?,?,'train','')",
                           [(v,t,str(t),e,i,x) for v,t,e,i,x in events])
            audit, _, _, _ = pre_month_training(db, JUNE[0])
            self.assertEqual(audit.buy_votes['2','8'], 1)
            self.assertEqual(audit.cart_votes['2','8'], 2)
            self.assertEqual(audit.cart_neighbors, {'2':['8'], '8':['2']})
            self.assertEqual(audit.catalogs, ({'2','8'},{'2','8'},{'14'}))


if __name__ == '__main__':
    unittest.main()
