import json
import re
import unittest

from scripts.evaluate_purchase_coadd_fallback import OUTPUT as REPORT
from scripts.export_purchase_fallback_examples import CASES, DEST, Selection


class PurchaseReplayTests(unittest.TestCase):
    def setUp(self):
        self.seed = "900011"
        self.original = [(str(500000 + i), "cobuy" if i == 0 else "popular") for i in range(10)]

    def test_short_gain_prefers_fewer_targets_then_lower_rank_and_anonymizes_both_lists(self):
        selected = Selection("august-gain")
        first = [self.original[0], ("800022", "coadd"), *self.original[1:-1]]
        selected.observe(self.seed, {"800022", "800088"}, self.original, first, 1, 1, None, 2)
        later = [self.original[0], ("800077", "coadd"), ("800066", "coadd"), *self.original[1:-2]]
        selected.observe(self.seed, {"800066"}, self.original, later, 1, 2, None, 3)
        selected.observe(self.seed, {"800022"}, self.original, first, 1, 1, None, 2)
        selected.observe(self.seed, {"800055"}, self.original, first, 0, 1, None, 2)
        self.assertEqual(selected.matched, 3)
        case = selected.selected
        self.assertEqual((case["baseline"]["first_hit_rank"], case["candidate"]["first_hit_rank"]), (None, 2))
        self.assertEqual(case["baseline"]["slots"][0], case["candidate"]["slots"][0])
        self.assertEqual(case["candidate"]["slots"][1]["item"], case["transaction_targets"][0])
        for private in (self.seed, "800022", *(item for item, _ in self.original)):
            self.assertNotIn(private, json.dumps(case))

    def test_loss_requires_original_hit_and_candidate_miss(self):
        selected = Selection("july-loss")
        baseline = [(item, "popular") for item, _ in self.original]
        candidate = [("800066", "coadd"), *baseline[:-1]]
        target = {baseline[-1][0]}
        selected.observe(self.seed, target, baseline, candidate, 0, 1, None, None)
        selected.observe(self.seed, target, baseline, candidate, 0, 1, 10, None)
        self.assertEqual(selected.matched, 1)
        self.assertTrue(selected.selected["baseline"]["slots"][-1]["in_transaction_targets"])
        self.assertFalse(any(slot["in_transaction_targets"] for slot in selected.selected["candidate"]["slots"]))

    def test_published_examples_match_only_anonymous_slots_and_frozen_development_hashes(self):
        frozen = json.loads(REPORT.read_bytes())["months"]
        for month, key in CASES.items():
            case = json.loads((DEST / (key + ".json")).read_bytes())
            self.assertEqual(set(case), {"schema_version", "month", "case", "seed", "transaction_targets",
                                          "preserved_purchase_seats", "inserted_cart_seats", "baseline", "candidate",
                                          "development_month"})
            self.assertEqual(case["month"], month)
            labels = re.compile(r"^[AJ][0-9]{2,}$")
            self.assertRegex(case["seed"], labels)
            self.assertTrue(case["transaction_targets"])
            self.assertNotIn(case["seed"], case["transaction_targets"])
            self.assertTrue(all(labels.fullmatch(item) for item in case["transaction_targets"]))
            for arm in ("baseline", "candidate"):
                slots = case[arm]["slots"]
                self.assertEqual([s["rank"] for s in slots], list(range(1, 11)))
                self.assertEqual(len({s["item"] for s in slots}), 10)
                hits = [s["rank"] for s in slots if s["in_transaction_targets"]]
                self.assertEqual(case[arm]["first_hit_rank"], min(hits, default=None))
                for slot in slots:
                    self.assertEqual(set(slot), {"rank", "item", "source", "in_transaction_targets"})
                    self.assertIn(slot["source"], ("cobuy", "coadd", "popular"))
                    self.assertRegex(slot["item"], labels)
                    self.assertEqual(slot["in_transaction_targets"], slot["item"] in case["transaction_targets"])
            n = case["preserved_purchase_seats"]
            self.assertEqual(case["candidate"]["slots"][:n], case["baseline"]["slots"][:n])
            self.assertEqual(case["development_month"]["paired_roster_rankings_sha256"],
                             frozen[month]["paired_query_targets_slots_sources_sha256"])
            self.assertEqual(case["development_month"]["original_rankings_sha256"],
                             frozen[month]["existing_scorable_ranks_and_sources_sha256"])
            if key == "august-gain":
                self.assertGreater(n, 0)
            else:
                self.assertEqual(case["development_month"]["eligible_examples"], 1)


if __name__ == "__main__":
    unittest.main()
