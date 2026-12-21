import csv
from io import BytesIO, StringIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from api.rebuilt_index import (
    DIRECTORY, END, EVENT_HEADER, FILES, RECEIPT, START, PackedBrowseModel, backup, browse_baskets, canonical, descriptor,
    manifest, restore, source_rows,
)
from scripts.retailrocket_builder import HORIZON
from scripts.c1_demo_model import C1DemoModel


class TrainingIndexTests(unittest.TestCase):
    def test_packed_lookup_keeps_all_pairs_ties_reverse_edges_and_popular_fill(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'index.sqlite'
            views = {str(item): 10 + item % 3 for item in range(20)}
            sessions = dict.fromkeys(views, 12)
            db = sqlite3.connect(path)
            try:
                db.execute('CREATE TABLE edges(a TEXT, b TEXT, n INTEGER, PRIMARY KEY(a,b)) WITHOUT ROWID')
                db.executemany('INSERT INTO edges VALUES (?,?,?)',
                               [(str(min(i, 8)), str(max(i, 8)), i % 2 + 1) for i in range(18) if i != 8])
                db.executemany('INSERT INTO edges VALUES (?,?,?)', [('3', '1', 4), ('1', '3', 2)])
                db.commit()
            finally:
                db.close()
            expected = C1DemoModel(path, sessions, views)
            packed = PackedBrowseModel(path, sessions, views)
            for item in sessions:
                with self.subTest(item=item):
                    self.assertEqual(packed.ranked_pairs(item), expected.ranked_pairs(item))
                    self.assertEqual(packed.recommend(item), expected.recommend(item))
            self.assertEqual(packed.recommend('8')['positive_candidates'], 17)
            self.assertEqual(packed.recommend('19')['positive_candidates'], 0)
            with self.assertRaises(KeyError):
                packed.recommend('unknown')

    def test_packed_read_falls_back_only_if_sqlite_lacks_the_aggregate(self):
        model = PackedBrowseModel(Path('unused'), {'1': 1}, {'1': 2})
        with (patch('api.rebuilt_index.sqlite3.connect') as connect,
              patch.object(C1DemoModel, 'ranked_pairs', return_value=[]) as fallback):
            connect.side_effect = sqlite3.OperationalError('no such function: json_group_object')
            self.assertEqual(model.ranked_pairs('1'), [])
            connect.side_effect = sqlite3.OperationalError('disk I/O error')
            with self.assertRaises(sqlite3.OperationalError):
                model.ranked_pairs('1')
            fallback.assert_called_once_with('1')

    def test_reads_only_training_window_and_checks_selected_events(self):
        rows = [(START - 1, 'bad', 'future', 'bad', ''), (START, '1', 'view', '2', ''),
                (END - 1, '1', 'transaction', '3', '9'), (END, 'bad', 'future', 'bad', '')]
        member = StringIO(newline='')
        csv.writer(member).writerows([EVENT_HEADER, *rows])
        archive = BytesIO()
        with ZipFile(archive, 'w') as package:
            package.writestr('events.csv', member.getvalue())
        self.assertEqual(list(source_rows(archive)), [
            ('1', START, 'view', '2', '', 'train'), ('1', END - 1, 'transaction', '3', '9', 'train'),
        ])

    def test_browse_baskets_respect_visitor_timestamp_and_session_boundaries(self):
        gap = START + HORIZON
        later = gap + HORIZON + 1
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE qualified(v,t,e,i)')
            db.executemany('INSERT INTO qualified VALUES (?,?,?,?)', [
                ('1', START, 'view', '10'), ('1', START, 'view', '2'), ('1', START, 'view', '2'),
                ('1', gap, 'view', '3'), ('1', gap + 1, 'addtocart', '4'), ('1', later, 'view', '5'),
                ('2', START, 'view', '2'),
            ])
            baskets = list(browse_baskets(db))
        self.assertEqual([(b.visitor, b.session, b.time, b.index, b.items) for b in baskets], [
            ('1', START, START, 1, ('2', '10')), ('1', START, gap, 2, ('3',)),
            ('1', later, later, 1, ('5',)), ('2', START, START, 1, ('2',)),
        ])

    def test_manifest_detects_same_size_file_change(self):
        source = {'path': 'source.zip', 'bytes': 100, 'sha256': 'f' * 64}
        with TemporaryDirectory() as temporary, patch('api.rebuilt_index.training_source', return_value=source):
            folder = Path(temporary)
            for name in FILES:
                (folder / name).write_bytes(b'old')
            receipt = {'version': 1, 'training_window_ms': [START, END], 'source': source,
                       'files': {name: descriptor(folder / name) for name in FILES}}
            (folder / RECEIPT).write_bytes(canonical(receipt))
            self.assertEqual(manifest(folder, folder), receipt)
            (folder / FILES[0]).write_bytes(b'new')
            with self.assertRaisesRegex(ValueError, 'differs from its manifest'):
                manifest(folder, folder)

    def test_backup_round_trip_and_no_overwrite(self):
        source = {'path': 'source.zip', 'bytes': 100, 'sha256': 'f' * 64}
        with TemporaryDirectory() as temporary, patch('api.rebuilt_index.training_source', return_value=source):
            root = Path(temporary)
            origin, recovered = root / 'project', root / 'recovered'
            folder = origin / DIRECTORY
            folder.mkdir(parents=True)
            for name in FILES:
                (folder / name).write_bytes(name.encode())
            receipt = {'version': 1, 'training_window_ms': [START, END], 'source': source,
                       'files': {name: descriptor(folder / name) for name in FILES}}
            (folder / RECEIPT).write_bytes(canonical(receipt))
            archive = root / 'backup.zip'
            self.assertEqual(backup(archive, origin), receipt)
            self.assertEqual(restore(archive, recovered), receipt)
            self.assertEqual(manifest(recovered, recovered / DIRECTORY), receipt)
            with self.assertRaises(FileExistsError):
                backup(archive, origin)
            with self.assertRaises(FileExistsError):
                restore(archive, recovered)
            self.assertEqual(restore(archive, recovered, reuse_verified=True), receipt)

            recovered_file = recovered / DIRECTORY / FILES[0]
            recovered_file.write_bytes(b'different verified contents')
            different = {**receipt, 'files': {**receipt['files'], FILES[0]: descriptor(recovered_file)}}
            (recovered / DIRECTORY / RECEIPT).write_bytes(canonical(different))
            with self.assertRaisesRegex(ValueError, 'Existing index differs from the backup'):
                restore(archive, recovered, reuse_verified=True)
            self.assertEqual(manifest(recovered, recovered / DIRECTORY), different)

            with ZipFile(archive, 'a') as package:
                package.writestr('../unexpected', b'invalid')
            with self.assertRaises(ValueError):
                restore(archive, root / 'invalid')
            self.assertFalse((root / 'invalid' / DIRECTORY).exists())
