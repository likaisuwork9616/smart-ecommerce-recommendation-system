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
from scripts.olist_scan_rechecks import (
    allocate_spare_checks, charge_checks, combine_days, daily_prefix_hits, prefix_checks,
)
from scripts.olist_visibility_limits import (
    dispatch_comparison, dispatch_limits, gain_limits, missing_scan_bounds, omission_costs,
    scan_error_bounds, visible_delay_limits,
)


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

    def test_dispatch_limits_keep_idle_seats_and_strict_subsecond_boundaries(self):
        first = self.start + timedelta(minutes=1)
        second = first + timedelta(minutes=1)
        third = second + timedelta(minutes=1)
        orders = {1: (), 2: ('a', 'b', 'idle'), 3: ('c', 'd')}
        times = {1: [first], 2: [second, third], 3: [second, third]}
        handoffs = dict(a=second + timedelta(minutes=8), b=third + timedelta(minutes=8, microseconds=1),
                        idle=third + timedelta(days=1), c=second)
        limits = dispatch_limits(orders, times, handoffs)
        self.assertEqual(limits, {'a': 7, 'b': 8})
        row = dispatch_comparison({'a': 6}, limits, [0, 7, 8, 10**10])
        self.assertEqual([r['remaining'] for r in row['delays']], [2, 2, 1, 0])
        self.assertEqual([r['net'] for r in row['delays']], [1, 2, 1, 0])
        self.assertEqual(row['last_minutes_for_90_percent'], 7)
        self.assertEqual((row['at_limit'], row['one_minute_later']), (2, 1))

    def test_dispatch_percent_rounds_up_with_ties_and_no_opportunities(self):
        for n in range(35):
            limits = {k: k // 3 for k in range(n)}
            result = dispatch_comparison({}, limits, range(15))
            good = [r for r in result['delays'] if n and 10 * r['remaining'] >= 9 * n]
            self.assertEqual(result['last_minutes_for_90_percent'], good[-1]['minutes'] if good else None)
            if n:
                self.assertGreaterEqual(10 * result['at_limit'], 9 * n)
                self.assertLess(10 * result['one_minute_later'], 9 * n)
            else:
                self.assertIsNone(result['at_limit'])
                self.assertIsNone(result['one_minute_later'])
        with self.assertRaises(ValueError):
            dispatch_comparison({'a': 1}, {'a': 0}, [0])

    def test_dispatch_accepts_close_including_midnight_but_rejects_handoff_ties(self):
        end = datetime(2018, 4, 10)
        before = end - timedelta(minutes=15)
        keys = {1: ('a', 'b', 'c', 'd')}
        times = {1: [before, before, before + timedelta(microseconds=1), end]}
        handoffs = dict.fromkeys('abcd', end + timedelta(hours=1))
        handoffs['a'] = end
        limits = dispatch_limits(keys, times, handoffs, closes={1: end})
        self.assertEqual(limits, {'a': 14, 'b': 15, 'c': 14, 'd': 0})
        with self.assertRaises(ValueError):
            dispatch_limits(keys, times, handoffs, closes={1: end - timedelta(microseconds=1)})

    def test_closing_losses_count_only_otherwise_timely_opportunities(self):
        outcomes = self.outcomes.copy()
        outcomes.loc[1, CARRIER] = '2018-04-09 09:05'
        outcomes.loc[2, CARRIER] = '2018-04-09 09:04'
        self.events.iloc[1:3] = [self.start + timedelta(minutes=m) for m in (5, 4)]
        data = compare(self.data, outcomes, self.events, minute=540, slots=[2] * 5, lags=[0],
                       shift=(120, 60, 1), dispatch_minutes=[0, 1, 2, 3, 4])
        win = data['by_policy']['weighted_oldest_first']['longest_approval_wait']['scenarios'][0]['dispatch']
        self.assertEqual([r['remaining'] for r in win['delays']], [2, 2, 1, 1, 0])
        limited = win['within_shift']
        self.assertEqual([r['remaining'] for r in limited['delays']], [2, 1, 0, 0, 0])
        self.assertEqual([r['lost_to_close'] for r in limited['delays']], [0, 1, 1, 1, 0])
        self.assertEqual([r['baseline_lost_to_close'] for r in limited['delays']], [0, 1, 1, 0, 0])
        self.assertEqual(limited['last_minutes_for_90_percent'], 0)
        table = markdown(dict(minute=540, weekday_slots=[2] * 5, months={}, totals=data, dispatch_comparison={},
                              processing=dict(reviewers=1, seconds_per_order=60, end_minute=542)))
        self.assertIn('| 合計 | 0 | 1 | 0 | 1 | 1 | 1 | 1 | 0 | 2 | 1 |', table)

    def test_dispatch_requires_processing_and_valid_costs_before_loading(self):
        with patch('scripts.compare_olist_visible_handoffs.verified_snapshot') as snapshot:
            for args in [dict(dispatch_minutes=[0]), dict(dispatch_minutes=[-1], seconds=60),
                         dict(dispatch_minutes=[True], seconds=60), dict(dispatch_minutes=[0.5], seconds=60)]:
                with self.assertRaises(ValueError):
                    audit(**args)
            snapshot.assert_not_called()

    def test_dispatch_report_preserves_other_results_and_contains_no_ids(self):
        kwargs = dict(minute=540, slots=[2] * 5, lags=[0, 1440], shift=(60, 20, 1))
        args = self.data, self.outcomes, self.events
        expected = compare(*args, **kwargs)
        result = compare(*args, **kwargs, dispatch_minutes=[0, 1])
        text = markdown(dict(minute=540, weekday_slots=[2] * 5, months={}, totals=result, dispatch_comparison={},
                             processing=dict(reviewers=1, seconds_per_order=20, end_minute=541)))
        self.assertNotIn('private-', text)
        self.assertIn('| 合計 | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 1 | 0 |', text)
        self.assertIn('| 合計 | 1440 | 1 | 0 | 0 | 0 | 0 | — | — | — |', text)
        for data in result['by_policy']['weighted_oldest_first']['longest_approval_wait']['scenarios']:
            window = data.pop('dispatch')
            self.assertEqual(window['delays'][0]['remaining'], data['shift']['before_handoff'])
            self.assertEqual(window['delays'][0]['net'], data['shift']['net'])
        self.assertEqual(result, expected)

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

    def test_one_omission_can_remove_multiple_gains_and_days_share_one_budget(self):
        # Day one loses two gains at one missing scan. Day two loses one at three missing scans.
        self.assertEqual(omission_costs([{1: 2}, {}, {3: 1}]), [0, 1, 1, 4])
        self.assertEqual(omission_costs([{2: 1, 3: 2}, {1: 1}]), [0, 1, 3, 3, 4])
        self.assertEqual(omission_costs([]), [0])

    def test_every_subset_of_missing_scans_and_individual_delays_matches_worst_case(self):
        groups = {1: ('a', 'b', 'g', 'h', 'c', 'i'), 2: ('d', 'e', 'j', 'f', 'k')}
        slots = {1: (1, 2, 3), 2: (1, 2)}
        limits = dict(a=2, b=0, c=1, d=1, e=2, f=2)
        deadlines = dict(g=2, h=3, i=4, j=3, k=3)
        maximum = gain_limits(groups, slots, limits, deadlines)['immediate_gain']
        self.assertEqual(maximum, 5)
        for lag in range(4):
            bound = missing_scan_bounds(groups, slots, limits, deadlines, lag, maximum)
            worst = [maximum] * (len(limits) + 1)
            for lags in product([None, *range(lag + 1)], repeat=len(limits)):
                exclude = {key for (key, limit), delay in zip(limits.items(), lags)
                           if delay is not None and delay <= limit}
                n = lags.count(None)
                found = 0
                for day, orders in groups.items():
                    remaining = [k for k in orders if k not in exclude]
                    found += sum(t < deadlines.get(k, 0) for t, k in zip(slots[day], remaining))
                worst[n] = min(worst[n], found)
            self.assertEqual((bound['minimum_net'], bound['net_with_one_missing'], bound['net_with_five_missing']),
                             (worst[0], worst[1], worst[5]))
            self.assertEqual(bound['minimum_missing_below_90_percent'], next(i for i, n in enumerate(worst) if n < 5))
            for loss in range(worst[0] + 1):
                self.assertEqual(bound['minimum_omissions_by_lost_hit_count'][loss],
                                 next(i for i, n in enumerate(worst) if worst[0] - n >= loss))

    def test_missing_scans_report_handles_no_gain_and_already_below_target(self):
        args = dict(minute=540, slots=[2] * 5, lags=[0, 1440], missing_scans=True)
        result = compare(self.data, self.outcomes, self.events, **args)
        empty = compare(self.data, self.outcomes.iloc[:0], self.events, **args)
        self.assertEqual(result['missing_scans'][0]['minimum_missing_below_90_percent'], 1)
        self.assertEqual(result['missing_scans'][1]['minimum_missing_below_90_percent'], 0)
        self.assertIsNone(empty['missing_scans'][0]['minimum_missing_below_90_percent'])
        table = markdown(dict(minute=540, weekday_slots=[2] * 5, months={'none': empty}, totals=result,
                              lag_comparison={}))
        self.assertIn('| 合計 | 1440 | 1 | 1 | 0 | 0 | 0 | 0 |', table)
        self.assertIn('| none | 0 | 0 | — | 0 | 0 | 0 | — |', table)
        self.assertNotIn('private-', table)

    def test_wrong_exclusions_can_be_absorbed_or_remove_a_baseline_hit(self):
        grouped = {1: ('a', 'b', 'c', 'd')}
        slots = {1: (1, 1)}
        deadlines = dict(a=2, b=2, c=2, d=2)
        result = scan_error_bounds(grouped, slots, {}, deadlines, 0, 2, 0, allow_missing=False)
        self.assertEqual(result['minimum_errors_by_lost_hit_count'], [0, 3, 4])
        self.assertEqual(result['net_with_one_error'], 0)
        self.assertEqual(result['net_with_five_errors'], -2)
        self.assertIsNone(result['minimum_errors_below_90_percent'])
        self.assertEqual(result['minimum_errors_without_advantage'], 0)

    def test_mixed_scan_errors_match_every_order_flag_combination_across_days(self):
        groups = {1: ('a', 'b', 'c', 'd', 'e'), 2: ('f', 'g', 'h', 'i'), 3: ('j',)}
        slots = {1: (1, 2), 2: (1, 1, 2), 3: ()}
        deadlines = dict(b=2, c=3, d=2, e=4, g=2, h=3, i=2, j=5)
        limits = dict(a=1, f=0)
        keys = tuple('abcdefghij')
        for lag, mixed in product(range(3), (False, True)):
            visible = {key for key, limit in limits.items() if limit >= lag}
            observed = {}
            for flags in product((False, True), repeat=len(keys)):
                skipped = {key for key, skip in zip(keys, flags) if skip}
                if not mixed and visible - skipped:
                    continue
                errors = len(skipped ^ visible)
                hits = sum(t < deadlines.get(key, 0) for day, orders in groups.items()
                           for t, key in zip(slots[day], (k for k in orders if k not in skipped)))
                observed[errors] = min(observed.get(errors, hits), hits)
            reference = gain_limits(groups, slots, limits, deadlines)
            baseline, gain = reference['baseline_hits'], reference['immediate_gain']
            result = scan_error_bounds(groups, slots, limits, deadlines, lag, baseline, gain, allow_missing=mixed)
            self.assertEqual(result['clean_hits'], observed[0])
            costs = [min(n for n, hits in observed.items() if observed[0] - hits >= loss)
                     for loss in range(observed[0] + 1)]
            self.assertEqual(result['minimum_errors_by_lost_hit_count'], costs)
            self.assertEqual(result['minimum_errors_without_advantage'],
                             min(n for n, hits in observed.items() if hits <= baseline))
            self.assertEqual(result['minimum_errors_below_90_percent'],
                             min(n for n, hits in observed.items() if (hits - baseline) * 10 < 9 * gain))
            for field, count in [('net_with_one_error', 1), ('net_with_five_errors', 5)]:
                self.assertEqual(result[field], min(hits for n, hits in observed.items() if n <= count) - baseline)

    def test_error_report_is_opt_in_and_uses_actual_completion_deadlines(self):
        args = dict(minute=540, slots=[2] * 5, lags=[0, 1440], shift=(1800, 900, 1))
        baseline = compare(self.data, self.outcomes, self.events, **args)
        self.assertNotIn('scan_errors', baseline)
        report = compare(self.data, self.outcomes, self.events, **args, scan_errors=True)
        self.assertEqual(report['by_policy'], baseline['by_policy'])
        self.assertEqual([row['clean_hits'] for row in report['scan_errors']], [0] * 4)
        table = markdown(dict(minute=540, weekday_slots=[2] * 5, months={}, totals=report))
        self.assertIn('| 合計 | 0 | 誤排除或漏登 | 0 | 0 | 0 | — | 0 |', table)
        self.assertNotIn('private-', table)

    def test_prefix_rechecks_match_all_unprotected_flag_subsets_including_spare_candidates(self):
        keys = tuple("abcdefgh")
        for visible in (set("ac"), set("cdefgh"), set(), set(keys)):
            deadlines = {k: n for k, n in zip(keys, (3, 2, 1, 2, 3, 4, 2, 5)) if k not in visible}
            for slots in [(), (1,), (1, 1), (1, 2, 3), (1,) * 8]:
                curve = daily_prefix_hits(keys, slots, visible, deadlines)
                stop = next((i for i in range(len(keys) + 1)
                             if len(set(keys[:i]) - visible) == len(slots)), len(keys))
                self.assertEqual(len(curve), stop + 1)
                for cap, row in enumerate(curve):
                    best = [len(slots)] * 6
                    for flags in product((False, True), repeat=len(keys) - cap):
                        errors = sum(flags)
                        if errors > 5:
                            continue
                        changed = {key for key, flip in zip(keys[cap:], flags) if flip}
                        chosen = [key for key in keys if key not in visible ^ changed]
                        hits = sum(finish < deadlines.get(key, 0) for finish, key in zip(slots, chosen))
                        for n in range(errors, 6):
                            best[n] = min(best[n], hits)
                    self.assertEqual(row, best)

    def test_prefix_cost_stops_at_the_last_needed_rank_and_combines_weekends(self):
        fri, sat, sun = (date(2018, 4, n) for n in (6, 7, 8))
        groups = {fri: ('a', 'b', 'c'), sat: ('d', 'e'), sun: ('f',)}
        slots = {fri: (1,), sat: (1,), sun: ()}
        limits = dict(a=0)
        deadlines = dict(b=2, d=2, f=2)
        ref = scan_error_bounds(groups, slots, limits, deadlines, 0, 1, 1, allow_missing=True)
        result = prefix_checks(groups, slots, limits, deadlines, 540, ref, 1)
        self.assertEqual(result['first_sufficient_prefix']['one'], dict(
            daily_rank_limit=2, orders_checked=3, peak_checks_per_shift=3,
            net_with_one_error=1, net_with_five_errors=1))
        self.assertEqual(result['curve'][0]['net_with_one_error'], 0)
        self.assertEqual(result['curve'][0]['net_with_five_errors'], -1)
        self.assertEqual(result['curve'][1]['orders_checked'], 2)
        self.assertEqual(result['single_error_impact_by_approval_date'][str(sun)]['largest_loss'], 0)
        self.assertEqual(combine_days([], 0), [0] * 6)

    def test_prefix_report_explains_lag_failure_and_never_reveals_individual_orders(self):
        args = dict(minute=540, slots=[2] * 5, lags=[0, 1440], check_prefix=True)
        result = compare(self.data, self.outcomes, self.events, **args)
        first, later = result['prefix_checks']
        self.assertIsNotNone(first['first_sufficient_prefix']['five'])
        self.assertIsNone(later['first_sufficient_prefix']['one'])
        empty = compare(self.data, self.outcomes.iloc[:0], self.events, **args)
        table = markdown(dict(minute=540, weekday_slots=[2] * 5, months={'none': empty}, totals=result))
        self.assertIn('延遲已超限', table)
        self.assertIn('無增益', table)
        self.assertNotIn('private-', str(result))

    def test_serial_checks_delay_both_weekend_queues_and_preserve_the_original_cutoff(self):
        fri, sat = date(2018, 4, 6), date(2018, 4, 7)
        orders = {fri: ('a', 'b'), sat: ('c',)}
        slots = {fri: [self.start + timedelta(seconds=10)], sat: [self.start + timedelta(seconds=20)]}
        limits = dict(a=0)
        # The first order is excluded. The second is a hit only before the exact 16-second boundary.
        deadlines = dict(b=self.start + timedelta(seconds=16), c=self.start + timedelta(seconds=60))
        ref = scan_error_bounds(orders, slots, limits, deadlines, 0, 1, 1, allow_missing=True)
        checks = prefix_checks(orders, slots, limits, deadlines, 540, ref, 1)
        result = charge_checks(orders, slots, limits, deadlines, 540, (26, 10, 1), ref, checks,
                               [2], [0, 1, 2, 3, 10, 10**12])
        self.assertEqual([r['planned_checks'] for r in result], [3] * 6)
        self.assertEqual([r['peak_lookup_seconds'] for r in result], [0, 3, 6, 9, 30, 3 * 10**12])
        self.assertEqual([r['usable_finishes'] for r in result], [2, 2, 2, 1, 0, 0])
        self.assertEqual([r['clean_hits'] for r in result], [2, 2, 1, 0, 0, 0])
        self.assertEqual([r['shifts_with_unfinished_checks'] for r in result], [0, 0, 0, 0, 1, 1])
        self.assertEqual([r['net_with_five_errors'] for r in result], [1, 1, 0, -1, -1, -1])

    def test_shared_shift_extra_checks_rotate_by_date_and_never_consume_the_last_finish(self):
        starts = {n: self.start for n in (3, 2, 1)}
        slots = {n: [self.start + timedelta(seconds=300 * n)] for n in starts}
        limits = {1: 1, 2: 4, 3: 3}
        for spare, expected in [(0, {}), (19, {}), (20, {1: 1}), (40, {1: 1, 2: 1}),
                                (80, {1: 1, 2: 2, 3: 1}), (500, limits)]:
            picked, days = allocate_spare_checks(starts, slots, limits, 900 + spare, 20)
            self.assertEqual(dict(picked), expected)
            total = sum(expected.values())
            self.assertEqual(days, {'2018-04-09': dict(spare_seconds=spare, requested=8, assigned=total,
                                                       lookup_seconds=total * 20, remaining_seconds=spare - total * 20)})
        self.assertEqual(allocate_spare_checks(starts, slots, limits, 900, 0)[0], limits)
        with self.assertRaises(ValueError):
            allocate_spare_checks(starts, slots, limits, 899, 1)

    def test_keep_finishes_can_still_lose_a_tight_handoff_and_can_skip_every_lookup(self):
        day = date(2018, 4, 6)
        orders = {day: ('a', 'b')}
        slots = {day: [self.start + timedelta(seconds=10)]}
        deadlines = dict(b=self.start + timedelta(seconds=12))
        ref = scan_error_bounds(orders, slots, dict(a=0), deadlines, 0, 0, 1, allow_missing=True)
        checks = prefix_checks(orders, slots, dict(a=0), deadlines, 540, ref, 1)
        results = charge_checks(orders, slots, dict(a=0), deadlines, 540, (12, 10, 1), ref, checks,
                                [2], [0, 1, 2, 10], keep_finishes=True)
        self.assertEqual([row['planned_checks'] for row in results], [2, 2, 1, 0])
        self.assertEqual([row['skipped_checks'] for row in results], [0, 0, 1, 2])
        self.assertEqual([row['usable_finishes'] for row in results], [1, 1, 1, 1])
        self.assertEqual([row['clean_hits'] for row in results], [1, 0, 0, 1])
        self.assertEqual([row['partially_checked_shifts'] for row in results], [0, 0, 1, 0])
        self.assertEqual([row['shifts_without_checks'] for row in results], [0, 0, 0, 1])
        with self.assertRaisesRegex(ValueError, 'keep-finishes'):
            audit(keep_finishes=True)

    def test_check_costs_require_a_shift_and_both_nonnegative_option_lists(self):
        for args in [dict(seconds=900, check_ranks=[5]), dict(seconds=900, check_seconds=[1]),
                     dict(check_ranks=[2], check_seconds=[1]), dict(seconds=900, check_ranks=[-1], check_seconds=[1]),
                     dict(seconds=900, check_ranks=[2], check_seconds=[True])]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                audit(**args)

    def test_check_cost_report_with_zero_ranks_preserves_original_timing_and_no_error_bounds(self):
        args = dict(minute=540, slots=[2] * 5, lags=[0], shift=(1800, 30, 2))
        base = compare(self.data, self.outcomes, self.events, **args, scan_errors=True)
        report = compare(self.data, self.outcomes, self.events, **args,
                         check_ranks=(0, 24), check_seconds=(0, 30, 1200))
        self.assertEqual(report['by_policy'], base['by_policy'])
        rows = report['prefix_checks'][0]['check_times']
        self.assertTrue(all(r['change_vs_no_checks_with_five_errors'] == 0 for r in rows[:3]))
        self.assertEqual(rows[3]['planned_checks'], 3)
        self.assertEqual(rows[4]['clean_hits'], 0)
        table = markdown(dict(minute=540, weekday_slots=[2] * 5, months={}, totals=report, check_workload={}))
        self.assertIn('查詢占用班內時間', table)
        self.assertNotIn('private-', table)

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
