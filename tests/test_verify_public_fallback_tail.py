from contextlib import closing
import sqlite3
import unittest
from unittest.mock import Mock

from scripts.verify_public_fallback_tail import browse_target, check_tail, recount


class TestFallbackTail(unittest.TestCase):
    def test_recount_distinguishes_events_from_transaction_groups_and_sorts_numeric_ties(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE qualified(v TEXT, x TEXT, e TEXT, i TEXT)')
            db.executemany('INSERT INTO qualified VALUES(?,?,?,?)', [
                ('v', '', 'addtocart', '10'), ('v', '', 'addtocart', '2'),
                ('v', '', 'addtocart', '11'), ('v', '', 'addtocart', '11'),
                ('u', 'x', 'transaction', '2'), ('u', 'x', 'transaction', '2'),
                ('u', 'x', 'transaction', '10'), ('v', 'x', 'transaction', '2'),
                ('v', 'y', 'transaction', '2'), ('u', '', 'view', '10'),
            ])
            self.assertEqual(recount(db), {
                'cart': [('11', 2), ('2', 1), ('10', 1)], 'purchase': [('2', 3), ('10', 1)]})

    def test_browse_evidence_requires_the_same_direct_position(self):
        browse = Mock()
        rows = [{'rank': i, 'source': 'cooccurrence', 'item_id': str(100 + i)} for i in range(1, 11)]
        browse.recommend.return_value = {'recommendations': rows}
        board = [[str(i), 'cooccurrence'] for i in range(1, 11)]
        cards = {'A': {'rankings': {'browse': board}}}
        self.assertEqual(browse_target(browse, cards, 'seed', 'A', 7, '7'), '107')
        for rank, label in [(6, '7'), (7, '6')]:
            with self.assertRaises(ValueError):
                browse_target(browse, cards, 'seed', 'A', rank, label)
        rows[6]['source'] = 'popularity'
        with self.assertRaises(ValueError):
            browse_target(browse, cards, 'seed', 'A', 7, '7')

    def test_tail_requires_independent_evidence_and_rejects_a_substitute_after_the_top_ten(self):
        counts = [(str(i + 100), 20 - i) for i in range(1, 12)]
        rows = [{'item': str(i)} for i in range(1, 11)]
        board = [[str(i), 'popular'] for i in range(2, 12)]
        cards = {'1': {'rankings': {'cart': board}}}
        args = ('cart', counts, counts[:10], rows, cards)
        self.assertEqual(check_tail(*args, '111', '11')['filled_cards'], ['1'])
        with self.assertRaisesRegex(ValueError, 'Independent'):
            check_tail(*args, '112', '11')
        with self.assertRaisesRegex(ValueError, 'Recount'):
            check_tail('cart', counts, counts[1:], rows, cards, '111', '11')
        board[-1][0] = '12'
        with self.assertRaisesRegex(ValueError, 'out of order'):
            check_tail(*args, '111', '11')
