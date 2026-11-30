import json
import unittest
from unittest.mock import Mock

from scripts.export_returning_home_cases import OUTPUT, PRODUCT_CARDS, PRODUCT_OUTPUT, public_case
from scripts.export_returning_home_promotion_cases import OUTPUT as PROMOTION_CASES, PROMOTION_PRODUCTS


class ReturningHomeReplayTests(unittest.TestCase):
    def setUp(self):
        self.popular = [str(100 + rank) for rank in range(1, 11)]
        self.aliases = {item: f"{rank:02d}" for rank, item in enumerate(self.popular, 1)}
        self.aliases["700"] = "14"  # An existing product-card alias outside the popular ten.
        self.model = Mock()
        self.model.recommend.return_value = {"recommendations": [
            {"source": "cooccurrence", "item_id": item} for item in ("700", "600", "101")
        ]}

    def export(self, targets, ranks):
        return public_case("109", targets, self.popular, self.model, self.aliases, ranks, 1)

    def test_both_examples_share_aliases_and_keep_all_first_view_targets(self):
        gained = self.export({"600", "700"}, (None, 1))
        self.assertEqual(gained["actual"], ["15", "14"])
        self.assertEqual(gained["previous"], "09")
        self.assertEqual(gained["baseline"], [f"{rank:02d}" for rank in range(1, 11)])
        self.assertEqual(gained["candidate"], ["14", "15", "01", "02", "03", "04", "05", "06", "07", "09"])
        lost = self.export({"108"}, (8, None))
        self.assertEqual(lost["actual"], ["08"])
        self.assertEqual(lost["candidate"], gained["candidate"])

    def test_rejects_a_displayed_hit_rank_that_differs_from_the_visitor_audit(self):
        with self.assertRaisesRegex(ValueError, "first-hit ranks"):
            self.export({"600", "700"}, (None, 2))

    def test_published_product_cards_cover_every_replay_seat_in_all_three_modes(self):
        cases = json.loads(OUTPUT.read_bytes())
        existing = json.loads(PRODUCT_CARDS.read_bytes())
        added = json.loads(PRODUCT_OUTPUT.read_bytes())
        seats = {item for case in cases.values() for arm in ("baseline", "candidate") for item in case[arm]}
        self.check_cards(seats, existing, added)

    def test_promotion_cards_cover_both_stages_and_reuse_existing_cards(self):
        cases = json.loads(PROMOTION_CASES.read_bytes())
        seats = {item for case in cases.values() for arm in ("baseline", "candidate")
                 for stage in ("before", "after") for item in case[arm][stage]}
        existing = json.loads(PRODUCT_CARDS.read_bytes()) | json.loads(PRODUCT_OUTPUT.read_bytes())
        self.check_cards(seats, existing, json.loads(PROMOTION_PRODUCTS.read_bytes()))

    def check_cards(self, seats, existing, added):
        self.assertEqual(set(added), seats - existing.keys())
        cards = existing | added
        sources = {"browse": "cooccurrence", "cart": "coadd", "purchase": "cobuy"}
        for item in seats:
            card = cards[item]
            self.assertEqual(card["item"], item)
            self.assertEqual(set(card["rankings"]), set(sources))
            for mode, shared in sources.items():
                with self.subTest(item=item, mode=mode):
                    targets, labels = zip(*card["rankings"][mode], strict=True)
                    self.assertEqual(len(targets), 10)
                    self.assertEqual(len(set(targets)), 10)
                    self.assertNotIn(item, targets)
                    paired_count = labels.count(shared)
                    self.assertEqual(labels, (shared,) * paired_count + ("popular",) * (10 - paired_count))


if __name__ == "__main__":
    unittest.main()
