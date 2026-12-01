from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.frozen_purchase_cross_model import FrozenPurchaseGraph
from scripts.purchase_cross_acceptance import POLICY_COMMIT, load_policy
from scripts.score_purchase_cross_acceptance import SCHEMA, evaluate_packet, read_category_versions, synthetic_packet


class PurchasePacketTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / 'manifest.json'
        self.closed = load_policy()['reserved_utc_ms']
        self.start = self.closed[1] + 100
        self.window = [self.start, self.start + 1000]
        self.header = {'schema': SCHEMA, 'role': 'synthetic', 'policy_commit': POLICY_COMMIT,
                       'window_utc_ms': self.window, 'source_version': 'invented fixtures only',
                       'transactions': 3, 'opportunities': 6, 'scorable_queries': 6}
        self.categories = [
            {'item': 2, 'initial': [None, None], 'changes': [[self.start + 9, 4], [self.start + 10, 5]]},
            {'item': 25, 'initial': [None, None], 'changes': []}]
        self.transactions = [{'visitor': visitor, 'transaction': 60 + visitor,
                              'events': [[self.start + offset + 7, 25], [self.start + offset, 2],
                                         [self.start + offset + 1, 2]]}
                             for visitor, offset in enumerate((9, 10, 11))]
        self.model = FrozenPurchaseGraph({'2'}, {(99, 99)}, {}, [str(i) for i in range(4, 15)],
                                         {}, {'4': ['25']}, {}, {}, {})
        mocked = patch('scripts.score_purchase_cross_acceptance.frozen_august_graph', return_value=self.model)
        self.loader = mocked.start()
        self.addCleanup(mocked.stop)

    def save(self):
        for key, rows in [('transactions', self.transactions), ('categories', self.categories)]:
            data = ''.join(json.dumps(row) + '\n' for row in rows).encode()
            file = self.folder / (key + '.jsonl')
            file.write_bytes(data)
            self.header[key + '_file'] = {'file': file.name, 'sha256': sha256(data).hexdigest()}
        self.path.write_text(json.dumps(self.header), encoding='utf8')

    def evaluate(self, reference=None):
        self.save()
        return evaluate_packet(self.path, approval_ref=reference)

    def test_strict_history_first_event_deduplication_and_two_populations(self):
        r = self.evaluate()
        self.assertEqual(r['inside_catalog']['paired']['scored_queries'], 3)
        self.assertEqual(r['inside_catalog']['paired']['candidate_only_gained'], 1)
        self.assertEqual(r['outside_catalog_offline']['paired']['scored_queries'], 3)
        self.assertEqual(r['transactions'], 3)
        self.assertIsNone(r['independent_gates_met'])

    def test_authorization_and_time_before_private_model_or_files(self):
        self.header.update(role='independent', approval_ref='test-record')
        for ref in (None, 'wrong'):
            with self.assertRaisesRegex(ValueError, 'approval'):
                self.evaluate(ref)
        self.header['window_utc_ms'] = self.closed
        with self.assertRaisesRegex(ValueError, 'sealed'):
            self.evaluate('test-record')
        self.loader.assert_not_called()

    def test_reject_bad_or_missing_category_records_and_time(self):
        for key, value in [('initial', [self.closed[0], 3]), ('initial', [None, 8]),
                           ('changes', [[self.start, 4], [self.start, 3]]),
                           ('changes', [[self.window[1], 7]])]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                read_category_versions([{**self.categories[0], key: value}], self.window, self.closed)
        self.categories.pop()
        with self.assertRaisesRegex(ValueError, 'Every seed'):
            self.evaluate()

    def test_corruption_and_count_checks(self):
        self.save()
        file = self.folder / 'transactions.jsonl'
        file.write_bytes(file.read_bytes().replace(b'\n', b' \n', 1))
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            evaluate_packet(self.path)
        self.header['opportunities'] += 1
        with self.assertRaisesRegex(ValueError, 'Reconstructed'):
            self.evaluate()

    def test_duplicate_training_or_out_of_window_order_rejected(self):
        self.transactions.append(self.transactions[0])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.evaluate()
        self.transactions.pop()
        self.transactions[0].update(visitor=99, transaction=99)
        with self.assertRaisesRegex(ValueError, 'training overlap'):
            self.evaluate()
        self.transactions[0].update(visitor=77, transaction=77)
        self.transactions[0]['events'].append([self.window[1], 2])
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.evaluate()

    def test_empty_packet_is_pending(self):
        self.transactions.clear()
        self.categories.clear()
        self.header.update(transactions=0, opportunities=0, scorable_queries=0)
        result = self.evaluate()
        self.assertIsNone(result['inside_catalog_checks']['all_gates_pass'])

    def test_example_writer_preserves_an_existing_packet(self):
        destination = self.folder / 'invented'
        manifest = synthetic_packet(destination)
        before = manifest.read_bytes()
        with self.assertRaises(FileExistsError):
            synthetic_packet(destination)
        self.assertEqual(manifest.read_bytes(), before)
        self.assertEqual(evaluate_packet(manifest)['all_scorable_queries'], 4)


if __name__ == '__main__':
    unittest.main()
