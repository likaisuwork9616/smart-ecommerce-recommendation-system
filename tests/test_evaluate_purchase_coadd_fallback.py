from contextlib import closing
from hashlib import sha256
import sqlite3
import unittest

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_cart_recommendations import digest_row
from scripts.evaluate_product_view_next_cart import MONTHS, TRAIN_START
from scripts.evaluate_purchase_coadd_fallback import evaluate, fill_with_coadd
from scripts.verify_purchase_coadd_fallback import raw_cart_pairs, raw_reconstruction


def original(direct=0):
    return [(str(i), 'cobuy' if i <= direct else 'popular') for i in range(1, 11)]


class PurchaseCoaddFallbackTests(unittest.TestCase):
    def test_preserves_purchase_positions_excludes_anchor_and_duplicates(self):
        slots, kept, added = fill_with_coadd('0', original(2), ['0', '2', '14', '14', '4', '11'])
        self.assertEqual((kept, added), (2, 3))
        self.assertEqual(slots, original(2)[:2] + [('14', 'coadd'), ('4', 'coadd'), ('11', 'coadd')]
                         + [(i, 'popular') for i in ('3', '5', '6', '7', '8')])

    def test_full_purchase_and_no_cart_support_leave_old_ranks_intact(self):
        self.assertEqual(fill_with_coadd('0', original(10), ['20']), (original(10), 10, 0))
        self.assertEqual(fill_with_coadd('0', original(3), ['1', '3']), (original(3), 3, 0))

    def test_rejects_broken_source_order_self_and_duplicate_original(self):
        for invalid in (original(3)[::-1], original()[:-1], [('0', 'popular'), *original()[1:]],
                        [original()[0], *original()[:-1]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                fill_with_coadd('0', invalid, [])

    def test_no_label_is_coverage_only_and_source_only_is_not_a_rank_change(self):
        rows = [((5, 3, 0), {'1', '7'}, original(), []), ((5, 4, 0), None, original(), []),
                ((5, 6, 12), {'20'}, original(1), [])]
        result = evaluate(rows, {'0': ['1'], '12': ['20']})
        groups = result['by_original_direct_purchase_list']
        self.assertEqual((groups['all']['all_opportunity_visitors'], result['all_opportunities'],
                          groups['all']['paired']['distinct_visitors'], result['scorable_queries']), (1, 3, 1, 2))
        self.assertEqual(groups['empty']['changes']['all_opportunities']['queries_with_coadd_seats'], 2)
        self.assertEqual(groups['empty']['paired']['changed_rankings'], 0)
        self.assertEqual(groups['short']['paired']['candidate_only_gained'], 1)
        self.assertEqual(result['arms']['purchase_then_coadd_then_popular']['first_hits_by_source'], {'coadd': 2})
        self.assertIsNone(groups['full']['paired']['visitor_bootstrap'])

    def test_raw_session_bridges_equal_gap_dedupes_visitors_and_respects_month_end(self):
        cutoff = MONTHS['2015-07'][1]
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE raw(v TEXT,t INTEGER,e TEXT,i TEXT,x TEXT,role TEXT,bad TEXT)')
            events = [('1', TRAIN_START, 'addtocart', '2'), ('1', TRAIN_START, 'addtocart', '8'),
                      ('1', TRAIN_START, 'addtocart', '11'), ('1', TRAIN_START + 3*GAP_MS, 'addtocart', '2'),
                      ('1', TRAIN_START + 3*GAP_MS, 'addtocart', '11'),
                      ('2', TRAIN_START, 'addtocart', '2'), ('2', TRAIN_START + GAP_MS, 'view', '9'),
                      ('2', TRAIN_START + 2*GAP_MS, 'addtocart', '8'), ('3', cutoff, 'addtocart', '11'),
                      ('3', cutoff, 'addtocart', '2')]
            db.executemany("INSERT INTO raw VALUES (?,?,?,?,'','train','')", events)
            neighbors, _ = raw_cart_pairs(db, cutoff)
            self.assertEqual(neighbors, {'2': ['8'], '8': ['2']})
            db.executemany("INSERT INTO raw VALUES (?,?,'transaction',?,?,'train','')",
                           [('6', cutoff, '2', '3'), ('6', cutoff+5, '8', '3'), ('6', cutoff+9, '8', '3'),
                            ('7', cutoff, '11', '3')])
            reduced = raw_reconstruction(db, '2015-07')
            self.assertEqual((reduced['coverage_queries'], reduced['scorable_queries']), (3, 2))
            expected = sha256()
            for key, truth, filled in [([6,3,2], ['8'], [('8','coadd')]), ([6,3,8], ['2'], [('2','coadd')]),
                                       ([7,3,11], [], [])]:
                digest_row(expected, [key, truth, [], filled])
            self.assertEqual(reduced['paired_query_targets_slots_sources_sha256'], expected.hexdigest())
            with self.assertRaises(KeyError):
                raw_reconstruction(db, '2015-09')


if __name__ == '__main__':
    unittest.main()
