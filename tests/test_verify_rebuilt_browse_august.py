import json
import unittest
from unittest.mock import Mock

from scripts.rebuild_browse_acceptance_inputs import AUGUST, HORIZON
from scripts.verify_rebuilt_browse_august import BrowseRankers, ranked_development


class TestRebuiltBrowseVerification(unittest.TestCase):
    def setUp(self):
        self.first = {item: AUGUST[0] - 1 for item in range(1, 13)}
        self.knn = Mock()
        self.c1 = Mock()
        self.knn.predict.return_value = {"ids": [str(item) for item in range(2, 12)], "scores": [[1, 2]] * 10}
        self.c1.rank.return_value = {"ids": [str(item) for item in range(1, 11)], "scores": [[1, 3]] * 9 + [[0, 1]]}
        self.rankers = BrowseRankers(self.knn, self.c1, self.first)

    def query(self, when=None, through=None, recent=11, history=(1, 11)):
        when = AUGUST[0] if when is None else when
        through = when + 1 if through is None else through
        return (1, when, when, through, json.dumps(history), "[12]", recent)

    def test_c1_only_replaces_tenth_seat_and_knn_keeps_slot_sources(self):
        [(_, targets, new, old)] = list(ranked_development([self.query()], self.rankers))
        self.assertEqual(targets, {12})
        self.knn.predict.assert_called_once_with(AUGUST[0], ["1", "11"], ("1", AUGUST[0]))
        self.c1.rank.assert_called_once_with(AUGUST[0], ["1", "11"])
        self.assertEqual(new, [[item, "knn"] for item in range(2, 12)])
        self.assertEqual(old, [[item, "cooccurrence"] for item in range(1, 10)] + [[11, "recency"]])

    def test_recent_item_already_present_preserves_baseline_source(self):
        [(_, _, _, old)] = list(ranked_development([self.query(recent=1)], self.rankers))
        self.assertEqual(old[-1], [10, "popular"])

    def test_protected_or_immature_rows_are_rejected_before_ranking(self):
        for when in (AUGUST[0] - 1, AUGUST[1] - HORIZON + 1, AUGUST[1]):
            with self.subTest(when=when), self.assertRaisesRegex(ValueError, "frozen mature August"):
                list(ranked_development([self.query(when=when)], self.rankers))
        self.knn.predict.assert_not_called()
        self.c1.rank.assert_not_called()

    def test_recent_item_must_have_a_prior_view_at_query_time(self):
        self.first[11] = AUGUST[0]
        with self.assertRaisesRegex(ValueError, "recency slot is not eligible"):
            list(ranked_development([self.query()], self.rankers))
        self.knn.predict.assert_not_called()


if __name__ == "__main__":
    unittest.main()
