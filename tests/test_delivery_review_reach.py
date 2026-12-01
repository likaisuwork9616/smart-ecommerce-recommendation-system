import unittest

import pandas as pd

from scripts.audit_delivery_review_reach import response_window


class DeliveryResponseWindowTests(unittest.TestCase):
    def test_elapsed_time_bins_include_each_upper_endpoint_once(self):
        report = response_window(pd.Series([.001, 1., 1.01, 24., 24.01, 72., 72.01]))
        self.assertEqual(list(report['answer_time_bands'].values()), [2, 2, 2, 1])
        self.assertEqual(report['hours_median'], 24.)
        for invalid in ([0.0, 1.0], [float('nan')], []):
            with self.subTest(rows=invalid), self.assertRaises(ValueError):
                response_window(pd.Series(invalid, dtype='float64'))
