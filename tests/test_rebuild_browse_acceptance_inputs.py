from contextlib import closing
import json
import sqlite3
import unittest

from scripts.rebuild_browse_acceptance_inputs import (
    AUGUST, HORIZON, TRAIN, august_queries, history_sessions, millis_items, training_evidence, write_inputs,
)
from scripts.retailrocket_session_knn import identity


class TestRebuiltBrowseInputs(unittest.TestCase):
    def test_session_start_survives_role_boundary_and_greater_gap_splits(self):
        start = TRAIN[0]
        events = [
            ("10", start - 1, "[9,2]", "warmup"), ("10", start, "[4]", "train"),
            ("10", start + HORIZON, "[7]", "train"), ("10", start + 2 * HORIZON + 1, "[8]", "train"),
        ]
        self.assertEqual(list(history_sessions(events)), [
            ("10", [(start - 1, (2, 9), "warmup"), (start, (4,), "train"), (start + HORIZON, (7,), "train")]),
            ("10", [(start + 2 * HORIZON + 1, (8,), "train")]),
        ])

    def test_august_query_keeps_observed_prefix_and_uses_prior_catalog_for_recency(self):
        start = AUGUST[0]
        past = (start - 1, (1, 3), "train")
        viewed = (start, (2, 5), "validation")
        target = (start + 1, (4, 8), "validation")
        first = {1: start - 10, 3: start - 10, 2: start, 5: start, 4: start + 1, 8: start + 1}
        self.assertEqual(list(august_queries("1", [past, viewed, target], first)), [
            ("1", start - 1, start, start + 1, [1, 2, 3, 5], (4, 8), 1, 2),
        ])
        first[5] -= 1
        self.assertEqual(list(august_queries("1", [past, viewed, target], first))[0][-2], 5)

    def test_censoring_at_august_end_uses_the_frozen_half_open_window(self):
        when = AUGUST[1] - HORIZON
        first = {2: when - 10}
        good = [(when, (2,), "validation"), (when + 1, (2,), "validation")]
        self.assertEqual(len(list(august_queries("1", good, first))), 1)
        late = [(when + 1, (2,), "validation"), (when + 2, (2,), "validation")]
        self.assertEqual(list(august_queries("1", late, first)), [])
        cross_role = [(when, (2,), "validation"), (AUGUST[1], (2,), "reserved_test")]
        self.assertEqual(list(august_queries("1", cross_role, first)), [])

    def test_sqlite_artifact_recomputes_fit_identity_and_excludes_locked_catalog(self):
        warm = TRAIN[0] - 1
        start = AUGUST[0]
        events = [
            ("10", warm, "[9]", "warmup"), ("10", warm + 1, "[2]", "train"),
            ("2", start - 1, "[3,2]", "train"), ("2", start, "[2]", "validation"),
            ("2", start + 1, "[3]", "validation"), ("2", AUGUST[1], "[77]", "reserved_test"),
        ]
        with closing(sqlite3.connect(":memory:")) as source, closing(sqlite3.connect(":memory:")) as target:
            source.execute("CREATE TABLE history(v TEXT,t INTEGER,items TEXT,role TEXT)")
            source.executemany("INSERT INTO history VALUES (?,?,?,?)", events)
            first = millis_items(source)
            self.assertNotIn(77, first)
            roster = write_inputs(source, target, first)
            training = training_evidence(target)
            expected_fit = identity({("10", warm): {"2"}, ("2", start - 1): {"2", "3"}}, *TRAIN)
            self.assertEqual(training["fit_id"], expected_fit)
            self.assertEqual(training["train_sessions"], 2)
            self.assertEqual((roster["queries"], roster["reachable_targets"]), (1, 1))
            clock, history, recent = target.execute("SELECT query_ms, history, recent_item FROM august_queries").fetchone()
            self.assertEqual((clock, json.loads(history), recent), (start, [2, 3], 2))


if __name__ == "__main__":
    unittest.main()
