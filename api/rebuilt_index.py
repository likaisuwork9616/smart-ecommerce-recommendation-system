"""Rebuild the local recommendation indexes from the published training source."""
import argparse
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from hashlib import file_digest
from itertools import groupby
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from api.serving_cache import MANIFEST as FROZEN_SERVING_MANIFEST, canonical, verify_rankings
from scripts import retailrocket_popularity
from scripts.basket_demo_model import BasketDemoModel, CART_REPORT, PURCHASE_REPORT
from scripts.c1_demo_model import C1DemoModel, order_single_item_pairs
from scripts.evaluate_cart_recommendations import ROOT, WINDOWS, activity_rows, build_model, sha
from scripts.evaluate_purchase_baskets import build_baskets, build_lists
from scripts.export_home_popularity import CASES, OUTPUT, public_snapshot, ranked_counts
from scripts.retailrocket_builder import HORIZON, decode_event, stream_member


DIRECTORY = Path('.runtime/retailrocket-serving-v1')
ARCHIVE = Path('data/raw/retailrocket/ecommerce-dataset-v2.zip')
SOURCE_REPORT = Path('reports/stage8/retailrocket_source_audit_v1.json')
POPULARITY_REPORT = Path('reports/stage9/retailrocket_popularity_v1_development.json')
BROWSE_REPORT = Path('reports/stage10/retailrocket_cooccurrence_v1_validation.json')
FILES = ('index.sqlite', 'rankings.json')
RECEIPT = 'manifest.json'
EVENT_HEADER = ['timestamp', 'visitorid', 'event', 'itemid', 'transactionid']
START, END = WINDOWS['train']


@dataclass(frozen=True)
class TrainingIndex:
    browse: C1DemoModel
    baskets: BasketDemoModel
    popularity: dict
    database: Path


def read_json(path):
    return json.loads(path.read_bytes())


def descriptor(path):
    return {'bytes': path.stat().st_size, 'sha256': sha(path)}


def training_source(root):
    audit = read_json(root / SOURCE_REPORT)
    return next(record for record in audit['source_descriptors'] if record['path'] == ARCHIVE.as_posix())


def connect_readonly(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True))


def check_receipt(root, receipt):
    if (receipt['version'] != 1 or receipt['training_window_ms'] != [START, END]
            or receipt['source'] != training_source(root) or set(receipt['files']) != set(FILES)):
        raise ValueError('Unrecognized training index manifest')


def manifest(root, folder):
    receipt = read_json(folder / RECEIPT)
    check_receipt(root, receipt)
    for name in FILES:
        if descriptor(folder / name) != receipt['files'][name]:
            raise ValueError(f'Training index file differs from its manifest: {name}')
    return receipt


class PackedBrowseModel(C1DemoModel):
    """Read one product's neighbors in one SQLite result, retaining the original C1 ranking."""

    def __init__(self, database, sessions, views, *, unpaired=frozenset()):
        super().__init__(database, sessions, views)
        self._unpaired = unpaired

    @classmethod
    def from_index(cls, database):
        # Both endpoints are indexed. Reuse the very same item strings for all
        # three lookups, and keep the negative results local to this immutable index.
        sql = """
            SELECT item, sessions, views,
                   NOT EXISTS (SELECT 1 FROM edges WHERE a = browsing.item)
               AND NOT EXISTS (SELECT 1 FROM edges WHERE b = browsing.item)
              FROM browsing
        """
        sessions, views, unpaired = {}, {}, set()
        with connect_readonly(database) as db:
            for item, count, hits, empty in db.execute(sql):
                sessions[item] = count
                views[item] = hits
                if empty:
                    unpaired.add(item)
        return cls(database, sessions, views, unpaired=frozenset(unpaired))

    def ranked_pairs(self, item_id: str):
        if item_id in self._unpaired:
            return []
        # Each edge has exactly one direction in the verified training index. Avoid
        # crossing between SQLite and Python for every edge on concurrent cold reads.
        sql = """
            SELECT json_group_object(other, n), COUNT(*) FROM (
                SELECT b AS other, n FROM edges WHERE a = ?
                UNION ALL
                SELECT a AS other, n FROM edges WHERE b = ?
            )
        """
        try:
            with closing(sqlite3.connect(self._database_uri, uri=True)) as db:
                packed, count = db.execute(sql, (item_id, item_id)).fetchone()
        except sqlite3.OperationalError as exc:
            if 'no such function: json_group_object' not in str(exc):
                raise
            return super().ranked_pairs(item_id)
        pairs = json.loads(packed)
        if len(pairs) != count:
            # A noncanonical index may contain both directions. Preserve both rows.
            return super().ranked_pairs(item_id)
        return order_single_item_pairs(pairs.items(), self._views)


def load(root=ROOT, *, packed_browse=False):
    folder = root / DIRECTORY
    manifest(root, folder)
    database = folder / FILES[0]
    state = read_json(folder / FILES[1])
    if packed_browse:
        browse = PackedBrowseModel.from_index(database)
    else:
        with connect_readonly(database) as db:
            counts = db.execute('SELECT item, sessions, views FROM browsing').fetchall()
        browse = C1DemoModel(database, {item: sessions for item, sessions, _ in counts},
                             {item: views for item, _, views in counts})
    return TrainingIndex(browse, BasketDemoModel.from_serving_state(state['baskets']),
                         state['popularity'], database)


def source_rows(archive):
    with ZipFile(archive) as package:
        for number, raw in stream_member(package, 'events.csv', EVENT_HEADER):
            timestamp, visitor, event, item, transaction = raw
            clock = int(timestamp)
            if START <= clock < END:
                error = decode_event(raw)
                if error:
                    raise ValueError(f'Invalid training event at row {number}: {error}')
                yield visitor, clock, event, item, transaction, 'train'


def browse_baskets(db):
    from scripts.retailrocket_cooccurrence import Basket

    rows = db.execute("SELECT v,t,i FROM qualified WHERE e='view' ORDER BY v,t")
    for visitor, stream in groupby(rows, key=lambda row: row[0]):
        previous = None
        for clock, group in groupby(stream, key=lambda row: row[1]):
            if previous is None or clock - previous > HORIZON:
                start, index = clock, 0
            index += 1
            items = tuple(sorted({item for _, _, item in group}, key=int))
            yield Basket(visitor, start, clock, 'train', index, items)
            previous = clock


def training_purchases(db):
    return db.execute("SELECT v,x,i,t FROM qualified WHERE e='transaction' ORDER BY v,x,i,t").fetchall()


def build_database(db, archive, root):
    from scripts import retailrocket_cooccurrence

    db.executescript('''
        PRAGMA journal_mode=OFF;
        CREATE TABLE qualified (
            v TEXT NOT NULL, t INTEGER NOT NULL, e TEXT NOT NULL, i TEXT NOT NULL,
            x TEXT NOT NULL, role TEXT NOT NULL CHECK (role='train'),
            PRIMARY KEY(v,t,e,i,x)
        ) WITHOUT ROWID;
        CREATE TABLE browsing (item TEXT PRIMARY KEY, sessions INTEGER, views INTEGER) WITHOUT ROWID;
        CREATE TABLE edges (a TEXT, b TEXT, n INTEGER, PRIMARY KEY(a,b)) WITHOUT ROWID;
    ''')
    db.executemany('INSERT INTO qualified VALUES (?,?,?,?,?,?) ON CONFLICT(v,t,e,i,x) DO NOTHING',
                   source_rows(archive))
    event_count = db.execute('SELECT COUNT(*) FROM qualified').fetchone()[0]
    print(f'Loaded {event_count:,} canonical training events', flush=True)

    events = ({'role': 'train', 'timestamp': clock, 'event': event, 'itemid': item}
              for clock, event, item in db.execute('SELECT t,e,i FROM qualified'))
    views = retailrocket_popularity.fit_counts(events, START, END)
    browse = retailrocket_cooccurrence.fit(browse_baskets(db), START, END, views.counts)
    if views.fit_id != read_json(root / POPULARITY_REPORT)['fit_audit']['fit_id']:
        raise ValueError('Rebuilt browse popularity differs from the published training fit')
    if dict(browse.audit, fit_id=browse.fit_id) != read_json(root / BROWSE_REPORT)['fit_audit']:
        raise ValueError('Rebuilt co-view pairs differ from the published training fit')
    db.executemany('INSERT INTO browsing VALUES (?,?,?)',
                   ((item, count, views.counts[item]) for item, count in browse.support.items()))
    db.executemany('INSERT INTO edges VALUES (?,?,?)',
                   ((a, b, count) for (a, b), count in browse.pairs.items()))
    db.execute('CREATE INDEX edges_reverse ON edges(b,a,n)')
    print(f'Verified {len(views.counts):,} browse items and {len(browse.pairs):,} co-view pairs', flush=True)

    cart = build_model(activity_rows(db, 'train', START, END))
    purchase_baskets, purchase_counts = build_baskets(training_purchases(db))
    neighbors, purchase_order, support = build_lists(purchase_baskets)
    if (cart.training != read_json(root / CART_REPORT)['training']
            or {**purchase_counts, **support} != read_json(root / PURCHASE_REPORT)['training']):
        raise ValueError('Rebuilt basket models differ from the published training fits')
    baskets = BasketDemoModel(cart, neighbors, purchase_order)
    state = baskets.serving_state()
    ranking_check = verify_rankings(baskets, BasketDemoModel.from_serving_state(json.loads(canonical(state))))
    popularity = {
        'browse': ranked_counts(views.counts),
        'cart': ranked_counts(dict(db.execute("SELECT i,COUNT(*) FROM qualified WHERE e='addtocart' GROUP BY i"))),
        'purchase': ranked_counts(Counter(item for _, _, items in purchase_baskets for item in items)),
    }
    ranking_check['popular_slots_compared'] = sum(map(len, popularity.values()))
    if ranking_check != read_json(root / FROZEN_SERVING_MANIFEST)['equivalence']:
        raise ValueError('Rebuilt basket rankings differ from the published ranking signature')
    if public_snapshot(popularity, cases=root / CASES.relative_to(ROOT)) != read_json(root / OUTPUT.relative_to(ROOT)):
        raise ValueError('Rebuilt popularity differs from the published lists')
    db.commit()
    return {'popularity': popularity, 'baskets': state}, {
        'training_events': event_count, 'browse_items': len(views.counts), 'browse_pairs': len(browse.pairs),
        'browse_fit_id': browse.fit_id, 'popularity_fit_id': views.fit_id, **ranking_check,
    }


def build(root=ROOT):
    destination = root / DIRECTORY
    if destination.exists():
        return manifest(root, destination)
    archive = root / ARCHIVE
    source = training_source(root)
    if descriptor(archive) != {'bytes': source['bytes'], 'sha256': source['sha256']}:
        raise ValueError('Retailrocket ZIP differs from the published source')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.building-', dir=destination.parent) as temporary:
        staging = Path(temporary) / destination.name
        staging.mkdir()
        with closing(sqlite3.connect(staging / FILES[0])) as db:
            state, results = build_database(db, archive, root)
        (staging / FILES[1]).write_bytes(canonical(state))
        if descriptor(archive) != {'bytes': source['bytes'], 'sha256': source['sha256']}:
            raise ValueError('Retailrocket ZIP changed during the build')
        receipt = {'version': 1, 'training_window_ms': [START, END], 'source': source,
                   'files': {name: descriptor(staging / name) for name in FILES}, 'verification': results}
        (staging / RECEIPT).write_bytes(canonical(receipt))
        manifest(root, staging)
        staging.rename(destination)
    return receipt


def archive_manifest(package, root):
    if sorted(package.namelist()) != sorted([RECEIPT, *FILES]):
        raise ValueError('Backup must contain exactly the index and manifest files')
    if package.getinfo(RECEIPT).file_size > 65_536:
        raise ValueError('Backup manifest is too large')
    receipt = json.loads(package.read(RECEIPT))
    check_receipt(root, receipt)
    for name in FILES:
        record = receipt['files'][name]
        with package.open(name) as stream:
            if (package.getinfo(name).file_size != record['bytes']
                    or file_digest(stream, 'sha256').hexdigest() != record['sha256']):
                raise ValueError(f'Backup member differs from the manifest: {name}')
    return receipt


def write_backup_file(package, name, source):
    # Opening by member name streams the bytes with the ZIP epoch instead of the file's mtime.
    with source.open('rb') as data, package.open(name, 'w', force_zip64=source.stat().st_size >= 2**31) as entry:
        shutil.copyfileobj(data, entry, length=1024 * 1024)


def backup(archive, root=ROOT):
    folder = root / DIRECTORY
    receipt = manifest(root, folder)
    archive = archive.absolute()
    archive.parent.mkdir(parents=True, exist_ok=True)
    if archive.exists():
        raise FileExistsError(archive)
    with TemporaryDirectory(prefix='.backup-', dir=archive.parent) as temporary:
        staged = Path(temporary) / archive.name
        with ZipFile(staged, 'x', compression=ZIP_DEFLATED, compresslevel=1) as package:
            for name in (RECEIPT, *FILES):
                write_backup_file(package, name, folder / name)
        with ZipFile(staged) as package:
            if archive_manifest(package, root) != receipt:
                raise ValueError('Backup manifest changed while packaging')
        archive.hardlink_to(staged)
    return receipt


def restore(archive, root=ROOT, *, reuse_verified=False):
    destination = root / DIRECTORY
    if destination.exists() and not reuse_verified:
        raise FileExistsError(destination)
    with ZipFile(archive) as package:
        receipt = archive_manifest(package, root)
        if destination.exists():
            if not reuse_verified:
                raise FileExistsError(destination)
            if manifest(root, destination) != receipt:
                raise ValueError('Existing index differs from the backup')
            return receipt
        destination.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix='.restoring-', dir=destination.parent) as temporary:
            staged = Path(temporary) / destination.name
            staged.mkdir()
            for name in (RECEIPT, *FILES):
                with package.open(name) as source, (staged / name).open('xb') as output:
                    shutil.copyfileobj(source, output)
            if manifest(root, staged) != receipt:
                raise ValueError('Backup manifest changed while restoring')
            try:
                staged.rename(destination)
            except OSError:
                if not reuse_verified or not destination.is_dir() or manifest(root, destination) != receipt:
                    raise
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--build', action='store_true', help='Build and verify the local training index')
    action.add_argument('--check', action='store_true', help='Verify the files against their manifest')
    action.add_argument('--backup', type=Path, metavar='ZIP', help='Create a verified local backup')
    action.add_argument('--restore', type=Path, metavar='ZIP', help='Restore a verified backup into an empty index location')
    parser.add_argument('--reuse-verified', action='store_true', help='During restore, accept an index identical to the backup')
    args = parser.parse_args()
    if args.reuse_verified and args.restore is None:
        parser.error('--reuse-verified requires --restore')
    if args.backup is not None:
        result = backup(args.backup)
    elif args.restore is not None:
        result = restore(args.restore, reuse_verified=args.reuse_verified)
    else:
        result = build() if args.build else manifest(ROOT, ROOT / DIRECTORY)
    print(json.dumps(result['verification'], indent=2))


if __name__ == '__main__':
    main()
