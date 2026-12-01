import unittest

import pandas as pd

from scripts.audit_promised_day_review_opportunity import checkpoints


class PromisedDayTests(unittest.TestCase):
    def test_first_midnight_equality_and_missing_events(self):
        approval = pd.Timestamp('2018-02-01 11:30')
        promise = pd.Timestamp('2018-02-05 08:00')
        next_day = pd.Timestamp('2018-02-06 00:00')
        second = pd.Timedelta(seconds=1)
        frame = pd.DataFrame({
            'prediction_time': [approval]*6, 'window_deadline': [approval+pd.Timedelta(days=60)]*4+[next_day]*2,
            'promised': [promise]*6, 'delivered': [next_day, next_day+second, pd.NaT, next_day+second, pd.NaT, pd.NaT],
            'unpositionable': [False]*6, 'first_recorded_answer': [pd.NaT, pd.NaT, pd.NaT, next_day, pd.NaT, pd.NaT],
            'reason': ['eligible_at_delivery']*2+['no_delivery_timestamp']*4,
            'late_days': pd.array([1, 1, None, 1, None, None],dtype='Int64'),
        })
        frame.loc[5,'promised'] = approval-pd.Timedelta(days=2)
        result = checkpoints(frame)
        self.assertEqual(result.state.tolist(), ['delivered_by_checkpoint','no_delivery_by_checkpoint','no_delivery_by_checkpoint',
                                                 'answered_by_checkpoint','at_or_after_h60','before_approval'])
        self.assertTrue(result.checkpoint.iloc[0] == next_day)
        self.assertEqual(result.early.tolist(), [False, True, True, False, False, False])
