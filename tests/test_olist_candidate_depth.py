"""Candidate depth changes eligibility for a hindsight ceiling only, never the daily budget."""

from datetime import date, datetime, timedelta
from itertools import combinations, permutations, product
import unittest

import pandas as pd

from scripts.audit_daily_close_timing import CARRIER, PROMISE
from scripts.compare_olist_candidate_depth import (
    audit, compare_depth, completion_times, depth_curve, markdown, search_depths, timed_curve,
)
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

    def test_shared_monday_finish_positions_use_original_quotas(self):
        saturday = self.day + timedelta(days=1)
        batches = {self.day: ('a', 'b', 'c', 'd'), saturday: ('e', 'f')}
        plan = {self.day: (self.start, 3), saturday: (self.start, 1)}
        times = [self.start + timedelta(minutes=m) for m in (1, 2, 3)]
        self.assertEqual(completion_times(batches, plan, 'oldest_first', (180, 60, 1)),
                         {self.day: times, saturday: []})
        self.assertEqual(completion_times(batches, plan, 'weighted_oldest_first', (180, 60, 1)),
                         {self.day: times[:2], saturday: times[2:]})
        self.assertEqual(completion_times(batches, plan, 'weighted_oldest_first', (119, 60, 2)),
                         {self.day: times[:1] * 2, saturday: []})
        self.assertEqual(completion_times(batches, plan, 'weighted_oldest_first', (120, 60, 2)),
                         {self.day: [times[0], times[0], times[1]], saturday: [times[1]]})

    def test_each_timed_ceiling_matches_all_assignments(self):
        keys = tuple(range(30))
        depths = search_depths({'one': {self.day: keys}})
        plan = {self.day: (self.start, 3)}
        for pattern in ((), (1, 2), (1, 1, 2), (1, 2, 3)):
            slots = [self.start + timedelta(seconds=t) for t in pattern]
            for deadlines in product(range(1, 5), repeat=4):
                hits = {k: self.start + timedelta(seconds=t) for k, t in zip((0, 1, 3, 4), deadlines)}
                result = depth_curve(depths, plan, hits, 2)
                timed_curve(depths, {self.day: slots}, hits, 2, result)
                first = None
                for extra, row in enumerate(result['curve'][:3]):
                    available = [hits.get(k, self.start) for k in keys[:3 + extra]]
                    best = max(sum(t < h for t, h in zip(slots, order))
                               for order in permutations(available, len(slots)))
                    if best >= 2 and first is None:
                        first = extra
                    self.assertEqual(row['timed_ceiling'], best)
                    self.assertEqual(row['timed_shortfall'], max(0, 2 - best))
                    capacity = min(2 + extra, len(slots))
                    self.assertEqual(row['lost_to_shift'], row['ceiling'] - capacity)
                    self.assertEqual(row['lost_to_handoff'], capacity - best)
                self.assertEqual(result['minimum_timed_extra_per_list'], first)
                self.assertEqual(result['completed'], len(slots))

    def test_config_rejected_before_opening_snapshot(self):
        for args in (dict(reviewers=1), dict(end=1000), dict(seconds=0), dict(seconds=True),
                     dict(seconds=60, reviewers=-1), dict(seconds=60, end=540), dict(seconds=60, end=1441)):
            with self.assertRaises(ValueError):
                audit(**args)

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

        exact = compare_depth(data, outcomes, 540, [1] * 5, shift=(1, 1, 1))
        empty = compare_depth(data, outcomes.iloc[:0], 540, [1] * 5, shift=(1, 1, 1))
        self.assertEqual(exact['by_policy']['oldest_first']['curve'][2]['lost_to_handoff'], 1)
        self.assertEqual(exact['by_policy']['oldest_first']['timed_status'], 'insufficient')
        self.assertEqual(empty['by_policy']['oldest_first']['timed_status'], 'no_known_late')
        self.assertIsNone(empty['by_policy']['oldest_first']['curve'][0]['timed_shortfall'])
        table = markdown(dict(minute=540, weekday_slots=[1] * 5, months={'none': empty}, totals=exact,
                              processing=dict(end_minute=541, reviewers=1, seconds_per_order=1)))
        self.assertIn('| 合計 | 先舊單 | 1 | 2 | 0 | 1 | 0 | 1 | 0 | 仍不足 | — | 0 |', table)
        self.assertNotIn('private-', table)
