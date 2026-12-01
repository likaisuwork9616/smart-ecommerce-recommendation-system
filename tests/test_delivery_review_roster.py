import unittest

import pandas as pd

from scripts.audit_delivery_review_roster import assign_eligibility


class DeliveryReviewRosterTests(unittest.TestCase):
    def test_eligibility_uses_only_information_positionable_by_delivery(self):
        start = pd.Timestamp('2018-02-01 08:00')
        day = pd.Timedelta(days=1)
        delivery = start + 2 * day
        frame = pd.DataFrame({
            'prediction_time': [start] * 8, 'window_deadline': [start + 60 * day] * 8,
            'delivered': [pd.NaT, start-day, start+60*day, delivery, delivery, delivery, delivery, delivery],
            'promised': [delivery, delivery, delivery, pd.NaT, delivery, delivery, delivery, delivery],
            'unpositionable': [False, False, False, False, True, False, False, False],
            'first_recorded_answer': [pd.NaT] * 4 + [delivery, delivery, delivery+pd.Timedelta(seconds=1), pd.NaT],
        })
        expected = ['no_delivery_timestamp', 'delivery_before_approval', 'delivery_at_or_after_h60',
                    'no_promised_date', 'unpositionable_answer_clock', 'answer_at_or_before_delivery',
                    'eligible_at_delivery', 'eligible_at_delivery']
        self.assertEqual(assign_eligibility(frame).tolist(), expected)
        frame.loc[7, 'first_recorded_answer'] = delivery + 200 * day
        self.assertEqual(assign_eligibility(frame).tolist(), expected)
