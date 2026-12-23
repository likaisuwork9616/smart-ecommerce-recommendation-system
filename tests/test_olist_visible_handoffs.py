"""Handoff eligibility is an as-of event check, independent of labels and end-of-order status."""

from datetime import date, datetime, timedelta
from itertools import product
import unittest
from unittest.mock import patch

import pandas as pd

from scripts.audit_daily_close_timing import CARRIER, PROMISE
from scripts.compare_olist_visible_handoffs import (
    approval_breakdown, audit, compare, markdown, select_once, timed_selection, visible_handoffs,
)
from scripts.olist_visibility_limits import gain_limits, visible_delay_limits


class VisibleHandoffTests(unittest.TestCase):
    def setUp(self):
        self.keys = [f'private-{i:02d}' for i in range(20)]
        self.start = datetime(2018, 4, 9, 9)
        times = pd.date_range('2018-04-06 12:00', periods=20, freq='min')
        self.data = pd.DataFrame({'order_id': self.keys, 'prediction_time': times,
                                  'order_purchase_timestamp': times})
        self.events = pd.Series(pd.NaT, index=self.keys, dtype='datetime64[ns]')
        self.outcomes = self.data.iloc[:5].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-12'))
        self.outcomes[CARRIER] = ['2018-04-08 10:00', '2018-04-09 09:00', '2018-04-09 09:01',
                                  '2018-04-10 00:00', None]
        self.outcomes[PROMISE] = '2018-04-08'
        self.events.iloc[:5] = pd.to_datetime(self.outcomes[CARRIER], format='ISO8601').to_numpy()

    def test_before_approval_missing_exact_cutoff_and_microsecond(self):
        approved = self.data['prediction_time'].iloc[0]
        limit = self.start - timedelta(minutes=60)
        self.events.iloc[:6] = [approved, approved, limit, limit - timedelta(microseconds=1), self.start, pd.NaT]
        self.assertEqual(visible_handoffs(self.data, self.events, 540, 60), {self.keys[0], self.keys[3]})
        self.assertEqual(visible_handoffs(self.data, self.events, 540, 0), set(self.keys[i] for i in (0, 2, 3)))
        self.assertEqual(visible_handoffs(self.data, self.events, 540, 10**10), set())

    def test_last_visible_whole_minute_is_strict_including_subsecond_ties(self):
        self.events[:] = pd.NaT
        self.events.iloc[:5] = [self.start - timedelta(microseconds=us) for us in
                                (0, 1, 60000000, 60000001, 120000000)]
        self.assertEqual(visible_delay_limits(self.data, self.events, 540), dict(zip(self.keys[1:5], (0, 0, 1, 1))))

    def test_gain_limits_match_all_short_list_replays_and_ties(self):
        day = date(2018, 4, 6)
        group = self.keys[:5]
        for pattern in product(('early', 'late', 'first', 'both', 'neither'), repeat=5):
            cutoffs, deadlines = {}, {}
            for key, kind in zip(group, pattern):
                if kind in ('early', 'late'):
                    cutoffs[key] = 3 if kind == 'early' else 0
                elif kind in ('first', 'both'):
                    deadlines[key] = 2 if kind == 'first' else 3
            slots = [1, 2]
            result = gain_limits({day: group}, {day: slots}, cutoffs, deadlines)
            counts = []
            for lag in range(5):
                available = [key for key in group if cutoffs.get(key, -1) < lag]
                counts.append(sum(t < deadlines.get(key, 0) for t, key in zip(slots, available)))
            self.assertEqual(result['baseline_hits'], counts[-1])
            self.assertEqual(result['immediate_gain'], counts[0] - counts[-1])
            for row in result['thresholds']:
                if counts[0] == counts[-1]:
                    self.assertIsNone(row['required_gain'])
                    self.assertIsNone(row['boundary'])
                    continue
                good = [i for i, n in enumerate(counts)
                        if (n - counts[-1]) * 100 >= row['percent_of_gain'] * (counts[0] - counts[-1])]
                last = max(good)
                self.assertEqual(row['boundary'], dict(last_lag_minutes=last, net=counts[last] - counts[-1],
                                                        next_minute_net=counts[last + 1] - counts[-1]))

    def test_lag_limits_are_optional_and_zero_gain_has_no_fake_deadline(self):
        kwargs = dict(minute=540, slots=[2] * 5, lags=[0, 60, 1379, 1380, 1440])
        inputs = self.data, self.outcomes, self.events
        actual = compare(*inputs, **kwargs, lag_limits=True)
        self.assertEqual(actual['lag_limits']['thresholds'][1]['boundary']['last_lag_minutes'], 1379)
        self.assertEqual(actual['lag_limits']['thresholds'][1]['required_gain'], 1)
        del actual['lag_limits']
        self.assertEqual(actual, compare(*inputs, **kwargs))
        timed = compare(*inputs, **kwargs, shift=(60, 60, 2), show_days=True, lag_limits=True)
        self.assertEqual(timed['lag_limits']['curve'], [])
        text = markdown(dict(minute=540, weekday_slots=[2] * 5, months={}, totals=timed, lag_comparison={},
                             daily_comparison={}, processing=dict(reviewers=2, seconds_per_order=60, end_minute=541)))
        self.assertIn('| 合計 | 0 | 0 | 90% | — | — | — | — |', text)
        self.assertNotIn('private-', text)

    def test_missing_outcome_still_screened_and_missing_scan_still_eligible(self):
        outcomes = self.outcomes.iloc[1:]
        result = compare(self.data, outcomes, self.events, minute=540, slots=[2] * 5, lags=[0, 1440])
        for ranks in result['by_policy'].values():
            baseline = ranks['earliest_approval']['baseline']
            now, delayed = ranks['earliest_approval']['scenarios']
            self.assertEqual(baseline['outcome_unknown'], 1)
            self.assertEqual(now['removed_outcome_unknown'], 1)
            self.assertEqual((now['reviewed'], now['before_handoff'], now['at_or_after_handoff']), (2, 1, 1))
            self.assertEqual((delayed['excluded'], delayed['net_before_handoff']), (0, 0))
            self.assertEqual(ranks['latest_approval']['scenarios'][0]['outcome_unknown'], 2)

    def test_future_scan_and_final_status_are_unavailable_at_list_time(self):
        changed = self.events.copy()
        changed.iloc[1:] = self.start + timedelta(days=1)
        other = self.data.assign(order_status='delivered', delayed=1, order_delivered_carrier_date=self.start)
        for lag in (0, 60, 1440):
            self.assertEqual(visible_handoffs(other, changed, 540, lag),
                             visible_handoffs(self.data, self.events, 540, lag))
        a = compare(self.data, self.outcomes, self.events, minute=540, slots=[40] * 5, lags=[0])
        b = compare(other.sample(frac=1, random_state=2), self.outcomes.iloc[:0], changed,
                    minute=540, slots=[40] * 5, lags=[0])
        for policy, rankings in a['by_policy'].items():
            for name, row in rankings.items():
                for field in ('excluded', 'visible_scans', 'reviewed', 'added', 'unused'):
                    self.assertEqual(row['scenarios'][0][field], b['by_policy'][policy][name]['scenarios'][0][field])
        text = markdown({'minute': 540, 'weekday_slots': [40] * 5, 'months': {'one': a}, 'totals': b})
        self.assertNotIn('private-', text)
        self.assertIn('| one | 早單 | 0 | 2 | 1 | 1 | 0 | 0 | 0 | 1 | 1 | 1 |', text)
        self.assertIn('| 合計 | 早單 | 0 | 2 | 1 | 1 | 0 | 1 | 0 | 0 | 0 | — |', text)

    def test_empty_seats_cannot_move_between_approval_days(self):
        day = date(2018, 4, 6)
        next_day = day + timedelta(days=1)
        result = select_once({day: self.keys, next_day: tuple('abcdefghi')}, set(self.keys[:-1]))
        self.assertEqual(result, {day: (self.keys[-1],)})
        second = self.data.copy()
        second['prediction_time'] += pd.Timedelta(days=1)
        second['order_id'] += '-sat'
        self.events[:] = self.start - timedelta(hours=1)
        result = compare(pd.concat([self.data, second]), self.outcomes.iloc[:0], self.events,
                         minute=540, slots=[2] * 5, lags=[0])
        self.assertEqual(result['daily_slots'], 4)
        for name, ranks in result['by_policy'].items():
            idle = 1 if name.startswith('weighted') else 2
            for row in ranks.values():
                data = row['scenarios'][0]
                self.assertEqual((data['reviewed'], data['excluded'], data['unused']), (2 - idle, idle, idle))
                self.assertEqual((data['added'], data['net_before_handoff']), (0, 0))
                self.assertIsNone(data['shortfall'])

    def test_invalid_inputs_rejected_before_loading(self):
        with self.assertRaises(ValueError):
            visible_handoffs(self.data, pd.concat([self.events, self.events]), 540, 0)
        with patch('scripts.compare_olist_visible_handoffs.verified_snapshot') as snapshot:
            for args in [dict(lags=[]), dict(lags=[True]), dict(lags=[-1]), dict(lags=[0.5]),
                         dict(slots=[0]), dict(slots=[-1] * 5), dict(minute=-1), dict(minute=1440),
                         dict(end=900), dict(reviewers=1), dict(seconds=60, end=500), dict(seconds=0)]:
                with self.assertRaises(ValueError):
                    audit(**args)
            snapshot.assert_not_called()

    def test_keep_idle_positions_in_shared_review_queue(self):
        friday = date(2018, 4, 6)
        saturday = friday + timedelta(days=1)
        original = {friday: ('a', 'b'), saturday: ('c', 'd')}
        selected = {friday: (), saturday: ('c', 'd')}
        plan = {day: (self.start, 2) for day in original}
        handoffs = dict.fromkeys('cd', self.start + timedelta(minutes=3))
        detail, hits = timed_selection(selected, original, plan, 'weighted_oldest_first', handoffs, (180, 60, 1))
        self.assertEqual((detail['scheduled'], detail['completed'], detail['lost_unfinished']), (2, 1, 1))
        self.assertEqual(hits, {'c'})
        detail, hits = timed_selection(selected, original, plan, 'oldest_first', handoffs, (180, 60, 1))
        self.assertEqual(detail['lost_processing'], 1)
        self.assertEqual(hits, set())

    def test_retained_order_can_advance_and_added_order_can_also_hit(self):
        outcomes = self.outcomes.copy()
        outcomes.loc[1, CARRIER] = '2018-04-09 09:02'
        outcomes.loc[2, CARRIER] = '2018-04-09 09:03'
        self.events.iloc[1:3] = [self.start + timedelta(minutes=m) for m in (2, 3)]
        report = compare(self.data, outcomes, self.events, minute=540, slots=[2] * 5, lags=[0, 1440],
                         shift=(120, 60, 1))
        for policy in report['by_policy'].values():
            row = policy['earliest_approval']
            initial = row['baseline']['shift']
            self.assertEqual(initial['before_handoff'], 0)
            self.assertEqual(initial['lost_processing'], 1)
            now, later = (r['shift'] for r in row['scenarios'])
            self.assertEqual((now['added_hits'], now['retained_gains'], now['net']), (1, 1, 2))
            self.assertEqual((now['completed'], now['shortfall']), (2, 0))
            self.assertEqual((later['retained_gains'], later['net']), (0, 0))
        table = markdown(dict(minute=540, weekday_slots=[2] * 5, months={}, totals=report,
                              processing=dict(end_minute=542, reviewers=1, seconds_per_order=60)))
        self.assertIn('| 合計 | 加權先舊 | 早單 | 0 | 2 | 0 | 0 | 2 | 1 | 1 | 2 | 0 |', table)
        self.assertNotIn('private-', table)

    def test_new_hit_at_opening_can_expire_at_completion(self):
        result = compare(self.data, self.outcomes, self.events, minute=540, slots=[2] * 5, lags=[0],
                         shift=(60, 60, 2))
        for policy in result['by_policy'].values():
            data = policy['earliest_approval']['scenarios'][0]
            self.assertEqual(data['net_before_handoff'], 1)
            self.assertEqual(data['shift']['lost_processing'], 1)
            self.assertEqual(data['shift']['net'], 0)

    def test_daily_attribution_keeps_tied_best_days_and_flags_unselected_scans(self):
        days = [date(2018, 4, day) for day in (6, 7, 8)]
        groups = {days[0]: tuple(range(20)), days[1]: tuple(range(20, 40)), days[2]: (40,)}
        initial, changed = dict.fromkeys([0, 1, 20, 21]), dict.fromkeys([1, 2, 21, 22])
        detail = approval_breakdown(groups, {18, 19, 40}, initial, changed, {1}, {1, 2, 21})
        self.assertEqual(detail['approval_dates'], 3)
        self.assertEqual(detail['dates_with_gains'], 2)
        self.assertEqual(detail['largest_daily_gain'], 1)
        self.assertEqual(detail['net_without_one_largest_day'], 1)
        self.assertEqual(detail['dates_with_preapproval_scans'], 2)
        self.assertEqual(detail['net_without_affected_dates'], 1)
        daily = detail['by_approval_date']
        self.assertEqual(daily['2018-04-06']['added_hits'], 1)
        self.assertEqual(daily['2018-04-07']['retained_gains'], 1)
        self.assertEqual(daily['2018-04-08']['daily_slots'], 0)
        self.assertEqual(daily['2018-04-08']['preapproval_scans'], 1)
        empty = approval_breakdown({}, set(), {}, {}, set(), set())
        self.assertEqual(empty['net_without_one_largest_day'], 0)

    def test_day_report_is_optional_and_changes_from_opening_to_completion(self):
        inputs = self.data, self.outcomes, self.events
        kwargs = dict(minute=540, slots=[2] * 5, lags=[0])
        self.events.iloc[-1] = self.data['prediction_time'].iloc[-1] - timedelta(microseconds=1)
        report = dict(minute=540, weekday_slots=[2] * 5, months={}, daily_comparison={})
        for shift, value in [(None, 1), ((60, 60, 2), 0)]:
            original = compare(*inputs, **kwargs, shift=shift)
            result = compare(*inputs, **kwargs, shift=shift, show_days=True)
            if shift:
                report['processing'] = dict(reviewers=2, seconds_per_order=60, end_minute=541)
            table = markdown(dict(report, totals=result))
            self.assertIn(f'| 2018-04-06 | 20 | 2 | 1 | 2 | 1 | 1 | 0 | {value} | {value} | 0 | {value} |', table)
            self.assertNotIn('private-', table)
            daily = result['by_policy']['weighted_oldest_first']['longest_approval_wait']['scenarios'][0].pop('daily')
            self.assertEqual(daily['net_without_affected_dates'], 0)
            self.assertEqual(daily['largest_daily_gain'], value)
            self.assertEqual(result, original)
