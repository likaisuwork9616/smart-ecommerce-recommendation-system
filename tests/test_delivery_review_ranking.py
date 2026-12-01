import unittest

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from scripts.evaluate_delivery_review_ranking import TiedRanking, paired_measures


class DeliveryRankTests(unittest.TestCase):
    def test_tied_days_and_zero_weight_groups_agree_with_expanded_orders(self):
        score = np.array([-4, 0, 2, 2, 5, 7])
        low = np.array([False, True, True, False, False, True])
        count = np.array([1, 2, 3, 3, 1, 0])
        repeated = np.repeat(np.arange(len(low)), count)
        expected = [average_precision_score(low[repeated], score[repeated]), roc_auc_score(low[repeated], score[repeated])]
        np.testing.assert_allclose(TiedRanking(score, low).measure(count), expected, rtol=0, atol=1e-14)

    def test_both_arms_resample_the_same_repeated_customers(self):
        low = np.array([True, False] * 6)
        keys = np.repeat(['a','b','c','d','e','f'], 2)
        score = np.arange(len(low)) % 3
        result = paired_measures(low, keys, score, score, resamples=15)
        self.assertEqual(result['distinct_customers'], 6)
        for interval in result['paired_difference'].values():
            self.assertEqual(interval, {'estimate': 0.0, 'customer_percentile_95': [0.0, 0.0]})
