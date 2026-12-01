import unittest

import pandas as pd

from scripts.audit_review_creation_timing import compare_dates


class ReviewCreationTimingTests(unittest.TestCase):
    def test_same_date_is_ambiguous_and_absent_records_differ_from_unknown_clocks(self):
        observed = pd.Series(pd.to_datetime(['2018-02-03 13:00'] * 5))
        first = pd.Series(pd.to_datetime(['2018-02-02','2018-02-03','2018-02-04',None,None]))
        has_record = pd.Series([True,True,True,False,True])
        unknown = pd.Series([False,False,False,False,True])
        self.assertEqual(compare_dates(first, observed, has_record, unknown).tolist(),
                         ['before_date','same_date','after_date','no_review_record','unpositionable_creation'])
