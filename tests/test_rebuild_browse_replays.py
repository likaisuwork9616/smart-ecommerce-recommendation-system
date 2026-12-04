from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from api import rebuilt_index
from scripts import rebuild_browse_replays as replays
from scripts.c1_demo_replay import utc_time
from scripts.rebuild_browse_acceptance_inputs import AUGUST


class TestOriginalRecencyClock(unittest.TestCase):
    def test_uses_newest_legal_basket_with_numeric_item_tie_break(self):
        start, when = AUGUST[0], AUGUST[0] + 100
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE history(v TEXT,t INTEGER,items TEXT)")
            db.executemany("INSERT INTO history VALUES (?,?,?)", [
                ("1", start, "[8]"), ("1", when - 2, "[10,2]"), ("1", when, "[77]"),
                ("1", when + 1, "[4]"), ("2", when, "[8]"),
            ])
            first_seen = {2: start - 1, 4: start - 1, 8: start - 1, 10: start - 1, 77: when}
            self.assertEqual(replays.recency_time(db, first_seen, 1, start, when, 2), utc_time(when - 2))
            with self.assertRaisesRegex(ValueError, "observed history"):
                replays.recency_time(db, first_seen, 1, start, when, 10)


class TestPortableReplayReceipt(unittest.TestCase):
    def test_original_windows_receipt_validates_in_unix_checkout_and_detects_changed_content(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / replays.DIRECTORY
            output.mkdir(parents=True)
            cases = output / replays.REPLAY
            cases.write_bytes(b'{"cases": []}\n')
            inputs = {"database": {"bytes": 11, "sha256": "test"}}
            native = b'{\r\n  "queries": 2\r\n}\r\n'
            paths = [root / name for name in replays.REPORTS]
            for path in paths:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(native)
            canonical = replays.provenance(root, inputs)
            legacy = {**canonical, "reports": {name: rebuilt_index.descriptor(root / name) for name in replays.REPORTS}}
            for path in paths:
                path.write_bytes(native.replace(b"\r\n", b"\n"))
            self.assertEqual(canonical, replays.provenance(root, inputs))
            with patch.object(replays, "load", return_value=(None, inputs)):
                for source in (canonical, legacy):
                    receipt = {"version": 1, "provenance": source, "output": rebuilt_index.descriptor(cases)}
                    (output / replays.RECEIPT).write_bytes(rebuilt_index.canonical(receipt))
                    self.assertEqual(replays.load_replays(root), {"cases": []})
                paths[0].write_bytes(b'{\n  "queries": 3\n}\n')
                with self.assertRaisesRegex(ValueError, "source report differs"):
                    replays.load_replays(root)


if __name__ == "__main__":
    unittest.main()
