import unittest

import pandas as pd

from scripts import freeze_review_dataset as frozen
from scripts.audit_review_three_star_denominators import rates, star_counts


class ThreeStarDenominatorTests(unittest.TestCase):
    def setUp(self):
        approved = pd.Timestamp('2018-02-01')
        orders = ['low', 'mid', 'high', 'tied', 'missing', 'late', 'early']
        self.cohort = pd.DataFrame({'order_id': orders, 'prediction_time': approved,
                                    'window_deadline': approved + pd.Timedelta(days=60)})
        rows = [('a', 'low', '2', 2), ('b', 'mid', '3', 1), ('c', 'mid', '5', 5),
                ('d', 'high', '4', 60), ('e', 'tied', '3', 2), ('f', 'tied', '3', 2),
                ('g', 'late', '3', 61), ('h', 'early', '5', 0)]
        raw = [[key, order, score, str(approved), str(approved + pd.Timedelta(days=day))]
               for key, order, score, day in rows]
        self.reviews, _ = frozen.prepare_reviews(pd.DataFrame(raw, columns=frozen.REVIEW_COLUMNS, dtype='string'))
        self.labels, _ = frozen.label_asof(self.cohort, self.reviews, frozen.OBSERVATION_CUTOFF)

    def test_only_original_eligible_first_answers_are_partitioned(self):
        counts, support = star_counts(self.labels, self.reviews)
        self.assertEqual(counts, {'full_orders': 7, 'low_1_2': 1, 'neutral_3': 1, 'high_4_5': 1,
                                  'original_unknown_or_ineligible': 4})
        self.assertEqual(support['exclusive_label_states']['ambiguous_first_answer_tie'], 1)
        result = rates(counts)
        self.assertEqual((result['known_orders_1_2_vs_3_5'], result['known_orders_1_2_vs_4_5']), (3, 2))
        self.assertEqual((result['low_fraction_1_2_vs_3_5'], result['low_fraction_1_2_vs_4_5']), (1/3, 1/2))

    def test_missing_duplicate_or_inconsistent_known_star_fails_closed(self):
        mid = self.reviews.loc[self.reviews.review_id.eq('b')]
        corrupted = self.reviews.copy()
        corrupted.loc[mid.index, 'score'] = 2
        for source in (self.reviews.drop(mid.index), pd.concat([self.reviews, mid], ignore_index=True), corrupted):
            with self.subTest(), self.assertRaises(ValueError):
                star_counts(self.labels, source)


if __name__ == '__main__':
    unittest.main()
