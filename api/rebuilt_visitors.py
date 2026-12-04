"""Rebuild the view history used by the August visitor replay."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from api import rebuilt_index as training
from api.visitor_history import END_MS, FIRST_MS
from scripts.personalization_history import WARMUP_START
from scripts.retailrocket_builder import decode_event, stream_member


DIRECTORY = Path('.runtime/retailrocket-visitor-history-v1')
DATABASE = 'history.sqlite'
RECEIPT = 'manifest.json'
REPORT = Path('reports/stage8/retailrocket_build_v1.json')
ROLES = ('warmup', 'train', 'validation')


def view_rows(archive):
    with ZipFile(archive) as package:
        for number, raw in stream_member(package, 'events.csv', training.EVENT_HEADER):
            timestamp, visitor, event, item, _ = raw
            if event != 'view':
                continue
            clock = int(timestamp)
            if WARMUP_START <= clock < END_MS:
                if decode_event(raw):
                    raise ValueError(f'Invalid view history event at row {number}')
                role = 'warmup' if clock < training.START else 'train' if clock < FIRST_MS else 'validation'
                yield visitor, clock, item, role


def build_database(path, archive):
    with closing(sqlite3.connect(path)) as db:
        db.executescript('''
            PRAGMA temp_store=MEMORY;
            CREATE TEMP TABLE views(v TEXT,t INTEGER,i TEXT,role TEXT,PRIMARY KEY(v,t,i)) WITHOUT ROWID;
            CREATE TABLE history(v TEXT,t INTEGER,items TEXT,role TEXT,PRIMARY KEY(v,t)) WITHOUT ROWID;
        ''')
        db.executemany('INSERT OR IGNORE INTO views VALUES (?,?,?,?)', view_rows(archive))
        db.execute('INSERT INTO history SELECT v,t,json_group_array(i),role FROM views GROUP BY v,t,role')
        groups = dict(db.execute('SELECT role,COUNT(*) FROM history GROUP BY role'))
        db.commit()
        return groups


def expected_windows(root):
    roles = training.read_json(root / REPORT)['summary']['roles']
    return {role: roles[role]['baskets'] for role in ROLES}


def manifest(root, folder):
    receipt = training.read_json(folder / RECEIPT)
    if (receipt['version'] != 1 or receipt['source'] != training.training_source(root)
            or receipt['view_groups'] != expected_windows(root)
            or receipt['database'] != training.descriptor(folder / DATABASE)):
        raise ValueError('Visitor history differs from the verified source or manifest')
    return receipt


def load(root=training.ROOT):
    folder = root / DIRECTORY
    manifest(root, folder)
    return folder / DATABASE


def build(root=training.ROOT):
    destination = root / DIRECTORY
    if destination.exists():
        return manifest(root, destination)
    source = training.training_source(root)
    archive = root / training.ARCHIVE
    expected_source = {key: source[key] for key in ('bytes', 'sha256')}
    if training.descriptor(archive) != expected_source:
        raise ValueError('Retailrocket ZIP differs from the published source')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.history-', dir=destination.parent) as temporary:
        staged = Path(temporary) / destination.name
        staged.mkdir()
        database = staged / DATABASE
        groups = build_database(database, archive)
        if groups != expected_windows(root):
            raise ValueError('Rebuilt visitor view groups differ from the published windows')
        if training.descriptor(archive) != expected_source:
            raise ValueError('Retailrocket ZIP changed during history reconstruction')
        receipt = {'version': 1, 'source': source, 'view_groups': groups, 'database': training.descriptor(database)}
        (staged / RECEIPT).write_bytes(training.canonical(receipt))
        manifest(root, staged)
        staged.rename(destination)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--build', action='store_true')
    action.add_argument('--check', action='store_true')
    args = parser.parse_args()
    receipt = build() if args.build else manifest(training.ROOT, training.ROOT / DIRECTORY)
    print(json.dumps(receipt['view_groups']))


if __name__ == '__main__':
    main()
