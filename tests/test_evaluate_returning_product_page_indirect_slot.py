import unittest

from scripts.evaluate_returning_product_page_indirect_slot import replace_tenth


class IndirectProductSlotTests(unittest.TestCase):
    def setUp(self):
        self.original = tuple(str(i) for i in range(101, 111))
        # 3 is a direct neighbor and also has a two-hop path. 101 (rank 1)
        # and 110 (rank 10) are popularity-filled and have valid two-hop paths.
        self.graph = {
            "1": {"2", "3", "4"}, "2": {"1", "3", "101", "110", "9", "12", "20"},
            "3": {"1", "2", "101", "110", "9", "12"}, "4": {"1", "101", "110"},
        }

    def test_preserves_prefix_and_excludes_all_old_seats_seed_and_direct_neighbors(self):
        # Excluded products can be common to more bridges than the eligible winner.
        views = {"9": 7, "12": 6, "20": 99}
        actual = replace_tenth("1", self.original, self.graph.__getitem__, views)
        self.assertEqual(actual, (*self.original[:9], "9"))

    def test_ties_use_view_count_then_numeric_id(self):
        views = {"9": 7, "12": 8, "20": 99}
        self.assertEqual(replace_tenth("1", self.original, self.graph.__getitem__, views)[-1], "12")
        views["9"] = 8
        self.assertEqual(replace_tenth("1", self.original, self.graph.__getitem__, views)[-1], "9")

    def test_no_replacement_and_no_list(self):
        self.assertEqual(replace_tenth("1", self.original, {"1": set()}.__getitem__, {}), self.original)
        graph = {"1": {"2"}, "2": {"1", "101", "110"}}
        self.assertEqual(replace_tenth("1", self.original, graph.__getitem__, {}), self.original)
        self.assertEqual(replace_tenth("unknown", (), graph.__getitem__, {}), ())

    def test_partial_or_repeated_baseline_seats_are_rejected(self):
        for bad in (self.original[:-1], ("101",) * 10):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace_tenth("1", bad, self.graph.__getitem__, {})


if __name__ == "__main__":
    unittest.main()
