import unittest
from unittest.mock import Mock

from scripts.evaluate_returning_home_promotion_by_recency import DAY_MS
from scripts.export_returning_home_promotion_cases import capture_outcomes, encode_cases


class PromotionReplayTests(unittest.TestCase):
    def setUp(self):
        self.popular = [str(item) for item in range(101, 111)]
        self.model = Mock()
        self.model.recommend.return_value = {"recommendations": [{"source": "cooccurrence", "item_id": "103"}]}

    def test_shared_gain_and_candidate_only_loss_are_classified_by_first_rank(self):
        visitors = [(label, "returning", "999", 1, targets) for label, targets in (
            ("g", {"999"}), ("l", {"103"}), ("pure", {"101"}), ("same", {"103", "999"}),
        )]
        _, found = capture_outcomes(visitors, self.popular, self.model)
        self.assertEqual(set(found), {"g", "l"})
        self.assertEqual(found["g"], ("gained", {"baseline": 10, "candidate": 10}, {"baseline": 1, "candidate": 1}))
        self.assertEqual(found["l"], ("lost", {"baseline": 3, "candidate": 1}, {"baseline": 4, "candidate": 2}))

    def test_encoding_preserves_existing_aliases_all_targets_and_exact_gap_boundary(self):
        aliases = {item: f"{i:02d}" for i, item in enumerate(self.popular, 1)}
        before = {"baseline": self.popular[:9] + ["999"], "candidate": ["103", "101", "102", *self.popular[3:9], "999"]}
        raw = ("private-visitor", "999", ["104", "999"], DAY_MS * 30 + 1, before,
               {"baseline": 4, "candidate": 4}, {"baseline": 1, "candidate": 1})
        display = encode_cases({"example": raw}, aliases)["example"]
        self.assertEqual(set(display), {"previous", "actual", "gap_days", "over_30_days", "baseline", "candidate"})
        self.assertEqual((display["previous"], display["actual"]), ("11", ["04", "11"]))
        self.assertEqual((display["gap_days"], display["over_30_days"]), (30.0, True))
        for arm in ("baseline", "candidate"):
            ranks = display[arm]
            self.assertEqual(ranks["after"], [ranks["before"][-1], *ranks["before"][:-1]])
        with self.assertRaisesRegex(ValueError, "rankings differ"):
            encode_cases({"example": (*raw[:-1], {"baseline": 1, "candidate": 2})}, aliases)


if __name__ == "__main__":
    unittest.main()
