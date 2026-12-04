from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from api.rebuilt_categories import END_MS, PARTS, build_database
from scripts.evaluate_cold_product_categories import category_as_of


class RebuiltCategoryTests(unittest.TestCase):
    def test_merges_versions_and_excludes_end_of_august(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'data.zip'
            with ZipFile(source, 'w') as package:
                package.writestr('category_tree.csv', 'categoryid,parentid\n1,\n2,\n')
                header = 'timestamp,itemid,property,value\n'
                package.writestr(PARTS[0], header + ''.join(
                    f'{clock},{item},{prop},{value}\n' for clock, item, prop, value in [
                        (END_MS - 4, 5, 'categoryid', 1), (END_MS - 2, 5, 'categoryid', 1),
                        (END_MS - 1, 6, 'categoryid', 99), (END_MS, 5, 'categoryid', 2),
                        (END_MS - 1, 5, 'available', 1),
                    ]))
                package.writestr(PARTS[1], header + f'{END_MS - 4},5,categoryid,1\n{END_MS - 2},5,categoryid,2\n')
            database = root / 'categories.sqlite'
            self.assertEqual(build_database(database, source), 3)
            with closing(sqlite3.connect(database)) as db:
                self.assertEqual(category_as_of(db, '5', END_MS - 2), ('1', 'known', END_MS - 4))
                self.assertEqual(category_as_of(db, '5', END_MS + 1), (None, 'conflict', END_MS - 2))
                self.assertEqual(category_as_of(db, '6', END_MS), (None, 'orphan', END_MS - 1))
