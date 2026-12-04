"""Restore the August purchase-category comparison from the official Retailrocket ZIP."""
import argparse
from contextlib import closing
from itertools import groupby
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from api import rebuilt_index as training
from api.purchase_cross_category import PurchaseCategoryModel
from api.visitor_history import END_MS
from scripts.evaluate_purchase_baskets import build_baskets
from scripts.retailrocket_builder import IDENTIFIER, property_state, stream_member


DIRECTORY = Path('.runtime/retailrocket-categories-v1')
DATABASE = 'categories.sqlite'
RECEIPT = 'manifest.json'
PROPERTY_HEADER = ['timestamp', 'itemid', 'property', 'value']
PARTS = ('item_properties_part1.csv', 'item_properties_part2.csv')


def source_rows(package):
    for part in PARTS:
        for _, (clock, item, prop, value) in stream_member(package, part, PROPERTY_HEADER):
            if prop == 'categoryid' and value and IDENTIFIER.fullmatch(clock) and IDENTIFIER.fullmatch(item):
                when = int(clock)
                if when < END_MS:
                    yield item, when, value


def category_versions(db, categories):
    rows = db.execute('SELECT item, time, value FROM properties ORDER BY item, time, value')
    for (item, when), group in groupby(rows, key=lambda row: row[:2]):
        state, value = property_state('categoryid', (row[2] for row in group))
        yield item, 'categoryid', when, state, value, int(value is not None and value not in categories)


def build_database(path, source):
    with closing(sqlite3.connect(path)) as db, ZipFile(source) as package:
        db.executescript('''
            CREATE TEMP TABLE properties(item TEXT, time INTEGER, value TEXT,
                                         PRIMARY KEY(item,time,value)) WITHOUT ROWID;
            CREATE TABLE versions(i TEXT,p TEXT,t INTEGER,state TEXT,value TEXT,orphan INTEGER,
                                  PRIMARY KEY(i,p,t)) WITHOUT ROWID;
        ''')
        categories = {child for _, (child, _) in stream_member(package, 'category_tree.csv',
                                                              ['categoryid', 'parentid'])}
        db.executemany('INSERT OR IGNORE INTO properties VALUES (?,?,?)', source_rows(package))
        db.executemany('INSERT INTO versions VALUES (?,?,?,?,?,?)', category_versions(db, categories))
        count = db.execute('SELECT COUNT(*) FROM versions').fetchone()[0]
        db.commit()
    return count


def fit(root, path):
    folder = root / training.DIRECTORY
    training.manifest(root, folder)
    with training.connect_readonly(folder / training.FILES[0]) as db:
        baskets, _ = build_baskets(training.training_purchases(db))
    uri = path.resolve().as_uri() + '?mode=ro&immutable=1'
    return PurchaseCategoryModel.fit(root, uri, baskets)


def check(root, folder):
    receipt = training.read_json(folder / RECEIPT)
    if (receipt['version'] != 1 or receipt['source'] != training.training_source(root)
            or receipt['category_end_exclusive_ms'] != END_MS
            or receipt['database'] != training.descriptor(folder / DATABASE)):
        raise ValueError('Category index differs from its verified source or manifest')
    return receipt


def load(root=training.ROOT):
    folder = root / DIRECTORY
    check(root, folder)
    return fit(root, folder / DATABASE)


def build(root=training.ROOT):
    destination = root / DIRECTORY
    if destination.exists():
        return check(root, destination)
    source = training.training_source(root)
    archive = root / training.ARCHIVE
    expected = {key: source[key] for key in ('bytes', 'sha256')}
    if training.descriptor(archive) != expected:
        raise ValueError('Retailrocket ZIP differs from the published source')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.categories-', dir=destination.parent) as temporary:
        staged = Path(temporary) / destination.name
        staged.mkdir()
        database = staged / DATABASE
        count = build_database(database, archive)
        print(f'Built {count:,} effective category versions', flush=True)
        model = fit(root, database)
        if training.descriptor(archive) != expected:
            raise ValueError('Retailrocket ZIP changed during category reconstruction')
        receipt = {'version': 1, 'source': source, 'category_end_exclusive_ms': END_MS,
                   'database': training.descriptor(database), 'category_versions': count,
                   'purchase_items': len(model.categories), 'cross_category_links': len(model.support)}
        (staged / RECEIPT).write_bytes(training.canonical(receipt))
        check(root, staged)
        staged.rename(destination)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--build', action='store_true')
    action.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.build:
        receipt = build()
    else:
        receipt = check(training.ROOT, training.ROOT / DIRECTORY)
        load()
    print(json.dumps({name: receipt[name] for name in ('category_versions', 'purchase_items', 'cross_category_links')}))


if __name__ == '__main__':
    main()
