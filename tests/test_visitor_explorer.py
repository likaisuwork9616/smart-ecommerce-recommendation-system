from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from api.visitor_explorer import example_times
from api.visitor_history import FIRST_MS, query_clock
from scripts.c1_demo_model import EDGES


class VisitorExampleTests(unittest.TestCase):
    def test_demo_requires_first_ever_observed_view_single_item_an_actual_change_and_two_valid_august_times(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / EDGES
            path.parent.mkdir(parents=True)
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE history(v TEXT,t INTEGER,items TEXT,role TEXT)')
                db.executemany('INSERT INTO history VALUES(?,?,?,?)', [
                    ('1', FIRST_MS-1, '["1"]', 'train'), ('1', FIRST_MS+1, '["2"]', 'validation'),
                    ('2', FIRST_MS, '["2"]', 'validation'), ('3', FIRST_MS+10, '["1","2"]', 'validation'),
                    ('4', FIRST_MS+11, '["2"]', 'validation'), ('5', FIRST_MS+12, '["3"]', 'validation')])
            db.close()
            model = Mock()
            model.search.return_value = [{'item_id':'1'}]
            model.recommend_for_history.side_effect = [(0,[{'item_id':'1'}]), (1,[{'item_id':'4'}])]
            result = example_times(root, model)
            self.assertEqual(result['visitor_id'], '5')
            self.assertEqual(query_clock(result['after'])[0] - query_clock(result['before'])[0], 1)
            self.assertEqual(model.recommend_for_history.call_count, 2)
