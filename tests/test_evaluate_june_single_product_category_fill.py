from contextlib import closing
import hashlib
import sqlite3
import unittest

from scripts.audit_retailrocket_cart_support import GAP_MS
from scripts.evaluate_cart_recommendations import digest_row
from scripts.evaluate_june_single_product_category_fill import raw_evidence, returning_subset
from scripts.evaluate_single_product_next_view import FrozenProductPage


class JuneReplicationTests(unittest.TestCase):
    def test_independent_raw_cohort_keeps_complete_targets_and_censored_returner(self):
        start, end = GAP_MS, 3 * GAP_MS
        windows = {'warmup': (0, 1), 'train': (1, start), 'validation': (start, end)}
        rows = [
            ('a', 1, 'transaction', '50', 'train', ''), ('b', 0, 'view', '10', 'warmup', ''),
            ('a', start, 'view', '1', 'train', ''), ('a', start, 'view', '1', 'train', ''),
            ('a', start, 'view', '9', 'train', 'invalid'), ('a', 2 * start, 'view', '8', 'train', ''),
            ('a', 2 * start, 'view', '2', 'train', ''), ('a', 2 * start + 1, 'view', '1', 'train', ''),
            ('b', end - 2, 'view', '3', 'train', ''), ('b', end - 1, 'view', '4', 'train', ''),
            ('new', start, 'view', '1', 'train', ''), ('new', start + 1, 'view', '2', 'train', ''),
        ]
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE raw(v TEXT,t INTEGER,e TEXT,i TEXT,role TEXT,bad TEXT)')
            db.executemany('INSERT INTO raw VALUES (?,?,?,?,?,?)', rows)
            evidence, old = raw_evidence(db, windows)
        self.assertEqual(old, [('a', start, '1', 2 * start, ['2', '8']), ('b', end - 2, '3', end - 1, ['4'])])
        self.assertEqual(evidence['returning_visitors_with_a_june_view'], 2)
        self.assertEqual(evidence['partitions']['multiple']['labelled'], 1)
        self.assertEqual(evidence['partitions']['single']['labelled'], 2)
        self.assertEqual(evidence['partitions']['single']['right_censored'], 3)

        digest = hashlib.sha256()
        for record in old:
            digest_row(digest, record)
        ranking = ('8', *map(str, range(11, 20)))
        page = FrozenProductPage({'1'}, ranking, lambda seed: ranking)
        historical = {'eligible_visitors': 2, 'eligible_two_view_roster_sha256': digest.hexdigest(),
                      'with_top_ten_on_both_arms': 1, 'baseline': {'first_hit_counts_rank_1_to_10': [1, *([0] * 9)]}}
        checked = returning_subset(old, end, page, historical)
        self.assertEqual(checked['also_in_mature_all_page_roster'], {'queries': 1, 'with_ten': 1, 'c1_hits': 1})
        self.assertEqual(checked['right_censored_by_all_page_rule'], 1)
        with self.assertRaisesRegex(ValueError, 'roster or original C1 ranks differ'):
            returning_subset(old, end, page, {**historical, 'eligible_visitors': 1})


if __name__ == '__main__':
    unittest.main()
