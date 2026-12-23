"""Candidate depth changes eligibility for a hindsight ceiling only, never the daily budget."""

from datetime import date, datetime, timedelta
from itertools import combinations
import unittest

import pandas as pd

from scripts.audit_daily_close_timing import CARRIER, PROMISE
from scripts.compare_olist_candidate_depth import audit, compare_depth, depth_curve, markdown, search_depths
from scripts.compare_olist_review_queues import RANK_LABELS, daily_rankings, freeze_lists


class CandidateDepthTests(unittest.TestCase):
    def setUp(self):
        self.day = date(2018, 4, 6)
        self.start = datetime(2018, 4, 9, 9)
        self.keys = tuple('abcdefghij')
        self.orders = {'one': {self.day: self.keys}, 'two': {self.day: self.keys[::-1]}}
        self.plan = {self.day: (self.start, 1)}

    def test_each_point_matches_explicit_union_of_prefixes(self):
        depths = search_depths(self.orders)
        for k in range(4):
            for group in combinations(self.keys, k):
                result = depth_curve(depths, self.plan, set(group), 1)
                first = None
                for i, row in enumerate(result['curve']):
                    members = set(self.keys[:1 + i]) | set(self.keys[-1 - i:])
                    reachable = len(members.intersection(group))
                    self.assertEqual(row, dict(extra_per_list=i, distinct_candidates=len(members),
                                               reachable_in_pool=reachable, ceiling=min(1, reachable),
                                               shortfall=int(not reachable)))
                    if first is None and reachable:
                        first = i
                self.assertEqual(result['minimum_extra_per_list'], first)
                self.assertEqual(result['status'], 'insufficient' if not group else 'reachable')

    def test_common_orders_deduplicated_and_small_days_cannot_lend_slots(self):
        day2 = self.day + timedelta(days=1)
        day3 = day2 + timedelta(days=1)
        rows = {self.day: self.keys, day2: tuple('klmnopqrst'), day3: ('x',)}
        depths = search_depths({'one': rows, 'two': rows})
        self.assertNotIn(day3, depths)
        plan = {**self.plan, day2: (self.start, 0)}
        result = depth_curve(depths, plan, set('bxkl'), 1)
        self.assertEqual(result['minimum_extra_per_list'], 1)
        self.assertEqual(result['curve'][0]['distinct_candidates'], 2)
        self.assertEqual(result['curve'][-1]['reachable_in_pool'], 3)
        self.assertEqual(result['curve'][-1]['ceiling'], 1)
        self.assertEqual(depth_curve(depths, plan, set('xkl'), 1)['status'], 'insufficient')

    def test_invalid_dates_duplicates_and_changed_budgets_rejected(self):
        for other in ({}, {self.day: self.keys[:-1]}, {self.day: self.keys + ('a',)}):
            with self.assertRaises(ValueError):
                search_depths({**self.orders, 'changed': other})
        for seats in (-1, 2, True, 1.0):
            with self.assertRaises(ValueError):
                depth_curve(search_depths(self.orders), {self.day: (self.start, seats)}, set(), 1)
        with self.assertRaises(ValueError):
            depth_curve(search_depths(self.orders), {}, set(), 1)
        for args in [dict(minute=1440), dict(minute=-1), dict(slots=[0] * 4), dict(slots=[True] * 5)]:
            with self.assertRaises(ValueError):
                audit(**args)

    def test_full_rankings_depend_only_on_id_and_two_order_clocks(self):
        times = pd.date_range('2018-04-06', periods=20, freq='min')
        data = pd.DataFrame({'order_id': [f'private-{i:02}' for i in range(20)],
                             'prediction_time': times, 'order_purchase_timestamp': times})
        changed = data.sample(frac=1, random_state=17).assign(delayed=1, order_status='delivered')
        for name in RANK_LABELS:
            ranks = daily_rankings(data, name)
            self.assertEqual(daily_rankings(changed, name), ranks)
            self.assertEqual(len(ranks[self.day]), 20)
            self.assertEqual(freeze_lists(changed, name)[self.day], ranks[self.day][:2])

    def test_strict_handoff_boundary_unknown_outcomes_and_markdown(self):
        times = pd.date_range('2018-04-06', periods=10, freq='min')
        data = pd.DataFrame({'order_id': [f'private-{i}' for i in range(10)],
                             'prediction_time': times, 'order_purchase_timestamp': times})
        outcomes = data.loc[[0, 1, 2, 9]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-09 09:00', None, '2018-04-09 09:00:01', '2018-04-12']
        outcomes[PROMISE] = '2018-04-08'
        scope = compare_depth(data, outcomes, 540, [1] * 5)
        self.assertEqual((scope['daily_slots'], scope['confirmed_reachable'], scope['required']), (1, 1, 2))
        single = compare_depth(data, outcomes.loc[[2]], 540, [1] * 5)
        empty = compare_depth(data, outcomes.iloc[:0], 540, [1] * 5)
        self.assertEqual(single['by_policy']['oldest_first']['minimum_extra_per_list'], 2)
        self.assertEqual(empty['by_policy']['oldest_first']['status'], 'no_known_late')
        table = markdown(dict(minute=540, weekday_slots=[1] * 5, months={'one': single, 'none': empty}, totals=scope))
        self.assertIn('| one | 先舊單 | 1 | 1 | 1 | 0 | 2 | 0 | 1 | 6 | 1 |', table)
        self.assertIn('無已知晚到', table)
        self.assertIn('仍不足', table)
        self.assertNotIn('private-', table)
