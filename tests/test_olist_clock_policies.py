"""Clock-only selections must preserve daily budgets without using the final outcome."""

from datetime import timedelta
import unittest

import pandas as pd

from scripts.audit_daily_close_timing import CARRIER, PROMISE
from scripts.compare_olist_clock_policies import (
    BASELINE, RULES, alternate, audit, compare, freeze_policies, markdown, select_day,
)
from scripts.compare_olist_review_queues import freeze_lists


class ClockPolicyTests(unittest.TestCase):
    @staticmethod
    def orders(n, first='2018-04-06'):
        times = pd.date_range(first, periods=n, freq='min')
        return pd.DataFrame({'order_id': [f'hidden-{i:04}' for i in range(n)], 'prediction_time': times,
                             'order_purchase_timestamp': times})

    def test_duplicate_candidates_skip_ahead_without_using_seats(self):
        self.assertEqual(list(alternate(['abcd', 'acdb', 'cdba'])), list('acdb'))
        self.assertEqual(list(alternate([[], ['x'], ['x', 'y']])), ['x', 'y'])
        self.assertEqual(list(alternate([])), [])

    def test_remainders_are_distributed_and_points_break_ties_by_wait(self):
        ids = tuple(range(23))
        reverse = ids[::-1]
        wait = (22, 21, 10) + tuple(i for i in ids if i not in (22, 21, 10))
        rows = select_day(ids, reverse, wait, 0)
        self.assertEqual(rows[BASELINE], (22, 21))
        self.assertEqual(rows['interleaved'], (22, 0))
        self.assertEqual(rows['points'], (22, 21))
        self.assertEqual(rows['stratified_wait'], (22, 10))
        self.assertEqual(select_day(ids[:9], ids[:9], ids[:9], 6), dict.fromkeys(RULES, ()))

    def test_every_rule_freezes_the_same_daily_count_independent_of_input_order_and_labels(self):
        for n in (0, 1, 9, 10, 11, 19, 20, 21, 100, 103):
            a = self.orders(n)
            changed = a.sample(frac=1, random_state=3).assign(delayed=1, order_status='canceled')
            for extra in (0, 7, 1000):
                frozen, pool = freeze_policies(a, extra)
                self.assertEqual((frozen, pool), freeze_policies(changed, extra))
                self.assertEqual(frozen[BASELINE], freeze_lists(a, BASELINE))
                for name, by_day in frozen.items():
                    keys = [key for batch in by_day.values() for key in batch]
                    self.assertEqual(len(set(keys)), n // 10)
                    self.assertEqual(len(keys), n // 10)
                    if name == 'interleaved':
                        self.assertTrue(set(keys) <= pool)

    def test_same_weekend_slots_and_swaps_count_unknowns_and_strict_handoffs(self):
        orders = self.orders(30)
        # The two longest waits are late in the day. The second alternating seat is the first approval.
        orders.loc[[27, 28], 'order_purchase_timestamp'] -= timedelta(days=1)
        late = orders.loc[[0, 27]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        late[PROMISE] = '2018-04-08'
        late[CARRIER] = ['2018-04-09 09:00:01', '2018-04-09 09:00:00']
        args = dict(minute=540, slots=[2, 0, 0, 0, 0], extra=7)
        data = compare(orders, late, **args)
        for rows in data['by_policy'].values():
            self.assertEqual(rows[BASELINE]['before_handoff'], 0)
            self.assertEqual(rows[BASELINE]['outcome_unknown'], 1)
            swap = rows['interleaved']
            self.assertEqual(swap['before_handoff'], 1)
            self.assertEqual(swap['change']['removed_outcome_unknown'], 1)
            bounds = swap['change']['net_bounds']
            self.assertEqual((bounds['minimum'], bounds['maximum']), (0, 1))
        empty = compare(orders, late.iloc[:0], **args)
        report = dict(minute=540, weekday_slots=args['slots'], extra_per_list=7, months={'none': empty}, totals=data)
        text = markdown(report)
        self.assertNotIn('hidden-', str(report) + text)
        self.assertIn('| 合計 | 輪流挑選 | 2 | 1 | 0 | 1 | 1 | 0 | +1 | +0 至 +1 |', text)
        self.assertIn('| none | 等最久 | 2 | 0 | — |', text)

    def test_invalid_extension_and_schedule_fail_before_loading(self):
        for args in [dict(extra=-1), dict(extra=2.5), dict(extra=False), dict(minute=1440), dict(slots=[1] * 4)]:
            with self.assertRaises(ValueError):
                audit(**args)
