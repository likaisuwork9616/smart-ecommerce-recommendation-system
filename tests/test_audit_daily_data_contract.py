from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from scripts import audit_daily_data_contract as audit
from scripts.audit_daily_close_timing import (
    CARRIER, PROMISE, minimum_review_limit, ordered_targets, review_allocations, summarize_handoff_budget,
)
from scripts.compare_olist_review_queues import (
    audit as compare_queue_audit, candidate_ceiling, compare_queues, evaluate_review, freeze_lists, markdown, review_plan,
    review_order_change, review_window, reviewed_orders, time_change, weighted_allocations,
)
from scripts.verify_olist_equal_capacity import batch_work, compare_allocations, compare_orders, review_work
from scripts.olist_queue_reference import central_range, draw_weights, random_reference, reference_values
from scripts.olist_queue_uncertainty import compare_unknowns, opportunity_bounds
from scripts.olist_candidate_gap import candidate_gap, capacity_split, concentration, expansion_limits, gap_concentration
from scripts.olist_approval_gaps import trace_purchases
from scripts.olist_outside_slots import outside_slots, tail_requirements
from scripts.olist_queue_ties import prefix_bounds, tied_groups
from scripts.olist_handoff_clocks import DELIVERY, audit_handoff_clocks
from scripts.verify_olist_queue_inputs import (
    calendar_coverage, check_sources, compare_inputs, gap_table, inspect_source, read_decision_rows, review_after_gaps,
    source_table,
)
from scripts.compare_olist_review_shifts import (
    audit as shift_audit, compare_shifts, markdown as shift_markdown, minimum_staff, queued_reviews, simulate_shift,
)


class DailyDataContractTests(unittest.TestCase):
    def setUp(self):
        runtime = Path(__file__).resolve().parents[1] / '.runtime'
        runtime.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=runtime)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_strict_json_rejects_duplicate_keys_and_nan(self):
        for value in ('{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}'):
            with self.subTest(value=value):
                path = self.root / 'bad.json'
                path.write_text(value, encoding='utf8')
                with self.assertRaises(ValueError):
                    audit.read_json(path)

    def test_immutable_report_is_byte_stable_and_rejects_replacement(self):
        path = self.root / 'out.json'
        audit.immutable_write(path, {'status': 'pending_data'})
        original = path.read_bytes()
        audit.immutable_write(path, {'status': 'pending_data'})
        self.assertEqual(path.read_bytes(), original)
        with self.assertRaises(ValueError):
            audit.immutable_write(path, {'status': 'passed'})
        self.assertEqual(path.read_bytes(), original)
        with self.assertRaises(ValueError):
            audit.immutable_write(self.root / 'nan.json', {'bad': float('nan')})

    def test_guard_detects_changed_source_and_duplicate_path(self):
        path = self.root / 'source.txt'
        path.write_text('frozen', encoding='utf8')
        item = audit.descriptor(path, self.root)
        self.assertEqual(audit.verify_sources([item], self.root), 1)
        with self.assertRaises(ValueError):
            audit.verify_sources([item, item], self.root)
        path.write_text('changed', encoding='utf8')
        with self.assertRaises(ValueError):
            audit.verify_sources([item], self.root)

    def raw(self):
        return pd.DataFrame({'order_id': ['a', 'b', 'c', 'd'],
                             'order_purchase_timestamp': ['2018-02-01 01:00:00'] * 4,
                             'order_approved_at': ['2018-02-01 01:00:00', '2018-02-02 00:00:00',
                                                   None, 'invalid']})

    def test_day_boundaries_missing_invalid_and_reversed_are_separate(self):
        raw = self.raw()
        raw.loc[0, 'order_purchase_timestamp'] = '2018-02-01 02:00:00'
        selected, quality = audit.day_roster(raw, '2018-02-01')
        self.assertEqual(selected['order_id'].tolist(), ['a'])
        self.assertEqual(quality['order_approved_at'], {'missing': 1, 'invalid_nonmissing': 1})
        self.assertEqual(quality['approval_before_purchase'], 1)

    def test_raw_duplicate_and_missing_order_ids_rejected(self):
        for value in ('a', None):
            raw = self.raw()
            raw.loc[1, 'order_id'] = value
            with self.assertRaises(ValueError):
                audit.day_roster(raw, '2018-02-01')

    def fixtures(self):
        roster = pd.DataFrame({'order_id': ['a', 'b', 'c'],
                               'prediction_time': pd.to_datetime(['2018-02-01 01:00:00'] * 3)})
        ledger = pd.DataFrame({'order_id': ['a', 'b'], 'prediction_time': ['2018-02-01 01:00:00'] * 2,
                               'fold': ['2018-02'] * 2, 'model_version': ['2018-02'] * 2,
                               'role': ['evaluation'] * 2, 'candidate': ['base'] * 2,
                               'seed': [11] * 2, 'colsample_bytree': [0.8] * 2})
        schema = {'versions': ['base08'], 'seeds': [11],
                  'version_source': {'base08': {'candidate': 'base', 'colsample_bytree': 0.8}}}
        selected = {'day': '2018-02-01', 'full_day_rows': 2}
        return roster, ledger, schema, selected

    def test_roster_verification_tracks_raw_gap_without_reading_scores(self):
        runs, missing = audit.verify_roster_runs(*self.fixtures())
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]['raw_export_rows_without_frozen_score'], 1)
        self.assertEqual(missing['order_id'].tolist(), ['c'])

    def test_bad_run_identity_time_metadata_or_denominator_rejected(self):
        for column, value in [('order_id', 'a'), ('order_id', 'unknown'),
                              ('prediction_time', '2018-02-01 02:00:00'),
                              ('candidate', 'other'), ('seed', 29), ('colsample_bytree', 1.0)]:
            with self.subTest(column=column, value=value):
                roster, ledger, schema, selected = self.fixtures()
                ledger.loc[1, column] = value
                with self.assertRaises(ValueError):
                    audit.verify_roster_runs(roster, ledger, schema, selected)

    def test_same_length_different_research_roster_between_runs_rejected(self):
        roster, ledger, schema, selected = self.fixtures()
        other = ledger.copy()
        other['seed'] = 29
        other.loc[1, 'order_id'] = 'c'
        schema['seeds'] = [11, 29]
        with self.assertRaises(ValueError):
            audit.verify_roster_runs(roster, pd.concat([ledger, other]), schema, selected)

    def test_weekend_deferral_preserves_each_days_slots_and_excludes_monday_ties(self):
        fri, sat, sun = pd.to_datetime(['2018-03-30', '2018-03-31', '2018-04-01'])
        approvals = pd.DataFrame({'prediction_time': [fri] * 20 + [sat] * 10 + [sun] * 10})
        outcomes = pd.DataFrame({
            'prediction_time': [fri, fri, fri, sat, sat, sat, sun],
            'delayed': [1] * 7,
            'label_available_time': pd.to_datetime(['2018-04-03'] * 7),
            CARRIER: ['2018-03-31 18:00:00', '2018-04-02 09:00:00', None,
                      '2018-04-01 12:00:00', '2018-04-02 10:00:00', '2018-04-02 11:00:00',
                      '2018-04-02 09:01:00'],
            PROMISE: ['2018-03-30'] * 7,
        })
        report = summarize_handoff_budget(approvals, outcomes, minutes=(540, 1980))
        first, second = report['cutoffs']
        self.assertEqual(first['maximum_late_orders_with_daily_slots'], 4)
        self.assertEqual(first['weekday_deferral'], {
            'approval_days_deferred': 2, 'daily_slots_deferred': 3,
            'target_review_limit': {
                'required_hits': 3,
                'consistent_clocks': {'status': 'insufficient_even_without_limit'},
                'missing_clocks_at_delivery': {'status': 'reachable', 'minimum_slots_per_review_date': 3,
                                               'ceiling_at_minimum': 3, 'ceiling_with_one_fewer': 2},
            },
            'review_load': {
                'review_dates_with_slots': 1, 'dates_combining_approval_days': 1,
                'daily_slots_before_deferral_peak': 2, 'daily_slots_after_deferral_peak': 4,
                'peak_review_dates': ['2018-04-02'], 'slots_reviewed_after_approval_month': 3,
            },
            'late_handoffs_during_deferral': 3, 'maximum_late_orders_with_daily_slots': 2,
            'ceiling_loss_vs_every_day': 2, 'days_with_lower_ceiling': 1,
            'maximum_if_missing_handoffs_were_later': 3,
        })
        self.assertEqual(second['weekday_deferral']['approval_days_deferred'], 1)
        self.assertEqual(second['weekday_deferral']['daily_slots_deferred'], 2)
        limited = summarize_handoff_budget(approvals, outcomes, minutes=(540,), review_limits=(4, 1, 0, 1, 2))
        rows = limited['cutoffs'][0]['weekday_deferral']['review_limit_scenarios']
        self.assertEqual([row['slots_per_review_date'] for row in rows], [0, 1, 2, 4])
        self.assertEqual(rows[1], {
            'slots_per_review_date': 1, 'review_dates_over_limit': 1, 'slots_processed': 1,
            'slots_over_limit': 3, 'maximum_late_orders': 1, 'maximum_if_missing_handoffs_were_later': 1,
            'ceiling_loss_vs_unlimited_review': 1, 'shortfall_on_consistent_clocks': 2, 'optimistic_shortfall': 2,
        })
        self.assertEqual(rows[0]['slots_over_limit'], 4)
        self.assertEqual(rows[2]['slots_over_limit'], 2)
        self.assertEqual(rows[2]['ceiling_loss_vs_unlimited_review'], 0)
        self.assertEqual(rows[-1]['shortfall_on_consistent_clocks'], 1)
        self.assertEqual(rows[-1]['optimistic_shortfall'], 0)
        outcomes.loc[2, 'label_available_time'] = pd.Timestamp('2018-04-02 09:00:00')
        point = summarize_handoff_budget(approvals, outcomes, minutes=(540,))['cutoffs'][0]
        self.assertEqual(point['weekday_deferral']['maximum_if_missing_handoffs_were_later'], 2)
        self.assertNotIn('weekday_deferral', summarize_handoff_budget(approvals, outcomes)['cutoffs'][0])

    def test_equal_capacity_counts_every_allocation_and_requires_the_observed_calendar_shape(self):
        monday = date(2018, 4, 2)
        counts = {monday + timedelta(days=i): 1 for i in (0, 1, 2, 3, 4, 7)}
        work = [counts, {}, {}]
        result = compare_allocations(work, 1)
        self.assertEqual(result['active_dates_monday_to_friday'], [2, 1, 1, 1, 1])
        self.assertEqual(result['capacity_per_full_week'], 5)
        self.assertEqual(result['capacity_on_review_dates_with_slots'], 6)
        self.assertEqual(result['allocations_checked'], 35)
        self.assertEqual(result['allocations_reaching_each_maximum']['maximum_late_orders'], 35)
        self.assertEqual(result['allocations_reaching_all_maxima'], 1)
        self.assertEqual(result['joint_example_monday_to_friday'], (1,) * 5)
        del counts[monday]
        with self.assertRaisesRegex(ValueError, 'active weekdays'):
            compare_allocations(work, 1)

    def test_random_reference_matches_exhaustive_draws_and_keeps_individual_seat_budgets(self):
        from itertools import combinations, product

        groups = ((4, 3, 1), (6, 2, 3), (3, 0, 2))
        draws = [[sum(i < hits for i in sample) for sample in combinations(range(n), seats)]
                 for n, hits, seats in groups]
        reference = sorted(sum(t) for t in product(*draws))
        self.assertEqual(reference_values(groups), (
            round(sum(reference) / len(reference), 6), reference[(len(reference) - 1) // 40],
            reference[(39 * len(reference) - 1) // 40],
        ))
        self.assertEqual(reference_values(()), (0, 0, 0))
        self.assertEqual(reference_values(((10, 2, 10), (5, 3, 0))), (2, 2, 2))
        self.assertEqual(reference_values(((40, 1, 1),)), (0.025, 0, 0))
        self.assertEqual(reference_values(((40, 39, 1),)), (0.975, 0, 1))
        for values in ((10, -1, 1), (1, 2, 1), (1, 1, 2)):
            with self.assertRaises(ValueError):
                draw_weights(*values)
        plan = {1: (None, 1), 2: (None, 0)}
        self.assertEqual(random_reference({1: 20, 2: 10}, plan, {1: {'x'}, 2: {'y', 'z'}}),
                         {'expected_hits': 0.05, 'p025': 0, 'p975': 1})

    def test_truncated_reference_keeps_full_denominator_and_falls_back_for_short_prefixes(self):
        # Exactly 39/40 of outcomes have at most one hit. Dropping the tail
        # from the denominator would also change the lower cutoff here.
        weights = [[39, 1521, 40]]
        self.assertEqual(central_range(weights, 1), (1, 1))
        self.assertEqual(central_range(weights, 0), (1, 1))
        self.assertEqual(central_range([[0, 0, 1], [0, 1]], 1), (3, 3))

    def test_reference_matches_full_distribution_including_rare_and_certain_hits(self):
        from collections import Counter

        groups = ((0, 0, 0), (9, 9, 4), (120, 12, 11), (90, 2, 9), (200, 7, 20)) * 4
        counts = {0: 1}
        for day in groups:
            updated = Counter()
            for prior, n in counts.items():
                for hits, choices in enumerate(draw_weights(*day)):
                    updated[prior + hits] += n * choices
            counts = updated
        total = sum(counts.values())
        mean = sum(hits * n for hits, n in counts.items()) / total
        expected, low, high = reference_values(groups)
        self.assertEqual(expected, round(mean, 6))
        for k, bound in [(1, low), (39, high)]:
            prefix = sum(n for h, n in counts.items() if h < bound)
            self.assertLess(prefix * 40, k * total)
            self.assertGreaterEqual((prefix + counts[bound]) * 40, k * total)

    def test_reference_uses_all_approvals_including_unknown_outcomes_and_only_reachable_late_orders(self):
        approvals = pd.DataFrame({'order_id': list('abcdefghij'), 'prediction_time': [pd.Timestamp('2018-04-06')] * 10})
        outcomes = approvals.loc[[0, 1, 2]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-10', '2018-04-09 09:00', None]
        outcomes[PROMISE] = '2018-04-08'
        data = compare_queues(approvals, outcomes, minutes=(540,), schedule=[1] * 5, with_reference=True)
        baseline = data['cutoffs'][0]['random_reference']['oldest_first']
        self.assertEqual(baseline['confirmed']['expected_hits'], 0.1)
        self.assertEqual(baseline['if_missing_clocks_favorable']['expected_hits'], 0.2)
        report = {'reference_method': 'test', 'months': {}, 'totals': data, 'slots_monday_to_friday': [1] * 5}
        text = markdown(report)
        self.assertIn('| 隨機平均 | 隨機範圍 |', text)
        self.assertIn('| 0.10 | 0 至 1 |', text)

    def test_source_check_lists_all_six_inputs_and_distinguishes_missing_from_invalid_files(self):
        path = self.root / audit.EVENT
        path.parent.mkdir(parents=True)
        path.write_bytes((audit.ROOT / audit.EVENT).read_bytes())
        missing = check_sources(self.root)
        self.assertEqual(missing['status'], 'missing_files')
        self.assertEqual(missing['missing'], 6)
        self.assertFalse((self.root / 'data').exists())
        self.assertIn('rehearse_daily_handoff', source_table(missing))
        first, second = [self.root / row['path'] for row in missing['files'][:2]]
        first.parent.mkdir(parents=True)
        first.write_bytes(b'private-source')
        second.mkdir()
        incomplete = check_sources(self.root)
        self.assertEqual(incomplete['status'], 'invalid_files')
        self.assertEqual((incomplete['missing'], incomplete['invalid']), (4, 2))
        self.assertEqual(incomplete['files'][0]['status'], 'size_mismatch')
        self.assertEqual(incomplete['files'][1]['status'], 'unreadable')
        text = source_table(incomplete)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn('private-source', text)
        self.assertEqual(text.count('| `data/raw/olist/'), 6)
        self.assertEqual(first.read_bytes(), b'private-source')
        path.write_bytes(path.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'published'):
            check_sources(self.root)

    def test_source_inspection_rejects_same_size_changes_and_paths_outside_the_project(self):
        path = self.root / 'values.csv'
        path.write_bytes(b'abc')
        source = audit.descriptor(path, self.root)
        self.assertEqual(inspect_source(self.root, source), 'verified')
        path.write_bytes(b'xyz')
        self.assertEqual(inspect_source(self.root, source), 'digest_mismatch')
        self.assertEqual(inspect_source(self.root, {**source, 'path': '../outside.csv'}), 'invalid_path')

    def test_decision_projection_rebuilds_frozen_tie_breaks_without_outcome_or_master_columns(self):
        path = self.root / 'clock.csv'
        path.write_text('order_status,order_approved_at,order_id,order_purchase_timestamp\n' + ''.join(
            f'private,2018-04-04 09:00:00,id-{i:02},2018-04-03 03:00:00\n' for i in reversed(range(20))
        ), encoding='utf8')
        rows = list(read_decision_rows(path))
        self.assertEqual(rows[0], ('id-19', '2018-04-03 03:00:00', '2018-04-04 09:00:00'))
        approvals = pd.DataFrame({
            'order_id': [f'id-{i:02}' for i in range(20)], 'order_status': ['ignored'] * 20,
            'prediction_time': [pd.Timestamp('2018-04-04 09:00:00')] * 20,
            'order_purchase_timestamp': [pd.Timestamp('2018-04-03 03:00:00')] * 20,
        })
        result = compare_inputs(rows, approvals)
        self.assertNotIn('id-19', str(result))
        for counts in result['totals']['rankings'].values():
            self.assertEqual(counts, {'slots_checked': 2, 'days_with_boundary_ties': 1,
                                      'selected_at_boundary_ties': 2, 'unselected_at_boundary_ties': 18,
                                      'maximum_replacements_by_tie_break': 2})
        with self.assertRaisesRegex(ValueError, 'roster or clocks'):
            compare_inputs(rows, approvals.iloc[:-1])
        approvals.loc[19, 'prediction_time'] += timedelta(seconds=1)
        with self.assertRaisesRegex(ValueError, 'roster or clocks'):
            compare_inputs(rows, approvals)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            compare_inputs(rows + [rows[0]], approvals)

    def test_export_calendar_distinguishes_no_rows_bad_clocks_and_under_ten_approvals(self):
        rows = [('a', '2018-04-01', '2018-04-01'), ('b', '', '2018-04-02'),
                ('c', '2018-04-03', '2018-04-04'), ('d', '2018-04-01', '2018-04-04'),
                ('e', '2018-05-01', '2018-05-01'), ('f', '2018-04-03', '')]
        approvals = pd.DataFrame({'order_id': list('acd'),
                                  'prediction_time': pd.to_datetime(['2018-04-01', '2018-04-04', '2018-04-04']),
                                  'order_purchase_timestamp': pd.to_datetime(['2018-04-01', '2018-04-03', '2018-04-01'])})
        result = compare_inputs(rows, approvals)['months']['2018-04']
        self.assertEqual(result['days_without_slots'], 2)
        self.assertEqual(result['excluded_purchase_clock'], 1)
        coverage = result['calendar']
        self.assertEqual(coverage['day_completeness'], 'unverified')
        self.assertEqual(coverage['days_without_exported_approvals'][0], '2018-04-03')
        self.assertEqual(coverage['days_with_only_excluded_rows'], ['2018-04-02'])
        self.assertEqual(coverage['first_observation_after_gap_within_month'], [
            {'approval_day': '2018-04-04', 'preceding_days_without_rows': 1, 'eligible': 2, 'slots': 0,
             'purchased_on_preceding_days_without_rows': 1},
        ])
        self.assertEqual(calendar_coverage(['2024-02'], {}, {})['calendar_days'], 29)

    def test_gap_purchases_follow_same_month_only_and_keep_days_without_purchases(self):
        coverage = {
            'days_without_exported_approvals': ['2018-03-01', '2018-02-28', '2018-03-02'],
            'first_observation_after_gap_within_month': [
                {'approval_day': '2018-03-03', 'preceding_days_without_rows': 2,
                 'purchased_on_preceding_days_without_rows': 1}],
        }
        rows = [('private-a', '2018-02-28', '2018-03-03'), ('private-b', '2018-03-01', ''),
                ('private-c', '2018-03-01', '2018-03-03'), ('private-d', '2018-03-01', '2018-03-05'),
                ('private-e', '2018-03-03', '2018-03-03')]
        result = trace_purchases(iter(rows), coverage)
        self.assertNotIn('private-', str(result))
        feb, mar = result['gaps']
        self.assertIsNone(feb['first_observation_in_month_after_gap'])
        self.assertEqual(feb['approval_days'], {})
        self.assertEqual(feb['no_approval_observed_in_month'], 1)
        self.assertEqual(mar['purchases'], 3)
        self.assertEqual(mar['approval_days'], {'2018-03-03': 1, '2018-03-05': 1})
        self.assertEqual(mar['no_approval_observed_in_month'], 1)
        self.assertEqual(mar['days'][1]['purchases'], 0)
        self.assertEqual(trace_purchases(rows, calendar_coverage([], {}, {}))['gaps'], [])

    def test_gap_purchases_reject_duplicate_rows_and_inconsistent_calendars(self):
        coverage = calendar_coverage(['2018-04'], {date(2018, 4, d): [] for d in range(2, 31)}, {})
        row = ('x', '2018-04-01', '2018-04-02')
        for rows, error in [([row], 'counts'), ([row, row], 'duplicate'),
                            ([('x', '2018-04-01', '2018-04-01')], 'contradict')]:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                trace_purchases(rows, coverage)

    def test_carrier_diagnostics_partition_rows_and_preserve_valid_endpoint_clocks(self):
        approvals = pd.DataFrame({
            'order_id': [f'private-{i}' for i in range(9)],
            'order_purchase_timestamp': pd.Timestamp('2018-04-02'), 'prediction_time': pd.Timestamp('2018-04-03'),
        })
        raw = approvals[['order_id']].copy()
        raw[CARRIER] = [None, 'bad', '2018-04-01', '2018-04-02', '2018-04-06', '2018-04-04',
                        '2018-04-03', '2018-04-05 00:00:00', '2018-04-04']
        raw[DELIVERY] = '2018-04-05'
        raw.loc[5, DELIVERY] = ''
        outcomes = approvals.drop(index=[5, 8]).assign(delayed=1, label_available_time=pd.Timestamp('2018-04-05'))
        outcomes[PROMISE], outcomes[CARRIER] = '2018-04-04', raw[CARRIER]
        check = {'approval_day': '2018-04-03', 'eligible': 9, 'preceding_days_without_rows': 2,
                 'purchased_on_preceding_days_without_rows': 9}
        coverage = {'first_observation_after_gap_within_month': [check]}
        result = audit_handoff_clocks(approvals, outcomes, raw.iloc[::-1], coverage)
        self.assertNotIn('private-', str(result))
        total = result['totals']
        self.assertEqual(total, result['months']['2018-04'])
        self.assertEqual(total, result['first_observation_after_gap']['2018-04-03']['purchased_during_gap'])
        self.assertEqual(total['all_approvals']['carrier_before_approval'], 2)
        self.assertEqual(total['all_approvals']['reasons'], {
            'missing': 1, 'unparseable': 1, 'before_purchase': 1, 'before_approval_after_or_at_purchase': 1,
            'after_delivery': 1, 'no_comparable_delivery': 1, 'within_interval': 3,
        })
        self.assertEqual(total['known_late']['reasons']['within_interval'], 2)
        self.assertEqual(total['unknown_outcome']['orders'], 2)
        self.assertEqual(result['months']['2017-12']['all_approvals']['orders'], 0)
        with self.assertRaisesRegex(ValueError, 'Missing carrier'):
            audit_handoff_clocks(approvals, outcomes, raw.iloc[:-1], coverage)
        with self.assertRaisesRegex(ValueError, 'Duplicate outcome'):
            audit_handoff_clocks(approvals, pd.concat([outcomes, outcomes]), raw, coverage)
        with self.assertRaisesRegex(ValueError, 'summaries disagree'):
            audit_handoff_clocks(approvals, outcomes, raw, {
                'first_observation_after_gap_within_month': [{**check, 'eligible': 8}]})
        raw.loc[7, CARRIER] = '2018-04-04'
        with self.assertRaisesRegex(ValueError, 'differ'):
            audit_handoff_clocks(approvals, outcomes, raw, coverage)

    def test_post_gap_review_uses_original_dates_weekday_capacity_and_strict_clocks(self):
        approvals = pd.DataFrame({
            'order_id': [f'private-{i:03}' for i in range(420)],
            'order_purchase_timestamp': [pd.Timestamp('2018-04-03')] * 419 + [pd.Timestamp('2018-04-06')],
            'prediction_time': [pd.Timestamp('2018-04-06')] * 420,
        })
        observations = [{'approval_day': '2018-04-06', 'preceding_days_without_rows': 3,
                         'eligible': 420, 'purchased_on_preceding_days_without_rows': 419}]
        coverage = {'first_observation_after_gap_within_month': observations}
        outcomes = approvals.loc[[0, 1, 40, 418]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-12'))
        outcomes[CARRIER] = ['2018-04-09 09:00', '2018-04-09 09:01', '2018-04-10', None]
        outcomes[PROMISE] = '2018-04-10'
        result = review_after_gaps(approvals, outcomes, coverage)
        self.assertNotIn('private-', str(result))
        row = result['days'][0]
        self.assertEqual(row['review_time'], '2018-04-09T09:00:00')
        self.assertEqual(row['assigned_seats'], 40)
        self.assertEqual(row['all_approvals']['orders'], 420)
        self.assertEqual(row['all_approvals']['before_handoff'], 2)
        self.assertEqual(row['purchased_during_gap']['orders'], 419)
        self.assertEqual(row['pooled_candidates']['orders'], 42)
        for rank in row['rankings'].values():
            self.assertEqual(rank['selected']['orders'], 42)
            self.assertEqual(rank['reviewed']['before_handoff'], 1)
            self.assertEqual(rank['not_reviewed']['before_handoff'], 1)
            for field in rank['selected']:
                self.assertEqual(rank['selected'][field], rank['reviewed'][field] + rank['not_reviewed'][field])
        observations[0]['eligible'] -= 1
        with self.assertRaisesRegex(ValueError, 'snapshots differ'):
            review_after_gaps(approvals, outcomes, coverage)

    def test_gap_report_keeps_month_end_separate_and_checks_selected_review_counts(self):
        rows = [(f'private-{i:02}', '2018-04-05', '2018-04-06') for i in range(20)]
        approvals = pd.DataFrame({
            'order_id': [row[0] for row in rows], 'order_purchase_timestamp': pd.Timestamp('2018-04-05'),
            'prediction_time': pd.Timestamp('2018-04-06'),
        })
        outcomes = approvals.assign(delayed=1, label_available_time=pd.Timestamp('2018-04-12'))
        outcomes[CARRIER] = '2018-04-09 09:01'
        outcomes[PROMISE] = '2018-04-10'
        raw = outcomes[['order_id', CARRIER]].assign(**{DELIVERY: '2018-04-12'})
        result = compare_inputs(rows, approvals)
        calendar = result['totals']['calendar']
        result['handoff_clocks'] = audit_handoff_clocks(approvals, outcomes, raw, calendar)
        result['purchases_during_gaps'] = trace_purchases(rows + [('outside', '2018-04-30', '2018-05-01')], calendar)
        result['review_after_gaps'] = review_after_gaps(approvals, outcomes, calendar)
        table = gap_table(result)
        self.assertIn('| 2018-04-30 | 1 | — | 1 |', table)
        self.assertNotIn('2018-05-01', table)
        self.assertNotIn('private-', table)
        self.assertIn('2018-04-09 09:00', table)
        self.assertIn('另有 18 張不在任何一份名單', table)
        self.assertIn('| 早單 | 2 | 2 | 2 | 0 | 18 |', table)
        self.assertIn('| 其中缺日下單 | 20 | 0 | 0 | 20 | 0 | 20 |', table)
        result['review_after_gaps']['days'][0]['rankings']['earliest_approval']['reviewed']['before_handoff'] -= 1
        with self.assertRaisesRegex(ValueError, 'do not reconcile'):
            gap_table(result)
        result['review_after_gaps']['days'].clear()
        with self.assertRaisesRegex(ValueError, 'dates differ'):
            gap_table(result)

    def test_post_gap_review_keeps_small_batches_with_no_seat(self):
        approvals = pd.DataFrame({'order_id': ['a'], 'prediction_time': [pd.Timestamp('2018-04-06')],
                                  'order_purchase_timestamp': [pd.Timestamp('2018-04-05')]})
        outcomes = approvals.assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = '2018-04-10'
        outcomes[PROMISE] = '2018-04-09'
        observations = []
        coverage = {'first_observation_after_gap_within_month': observations}
        self.assertEqual(review_after_gaps(approvals, outcomes, coverage)['days'], [])
        observations.append({'approval_day': '2018-04-06', 'preceding_days_without_rows': 1, 'eligible': 1,
                             'purchased_on_preceding_days_without_rows': 1})
        row = review_after_gaps(approvals, outcomes, coverage)['days'][0]
        self.assertEqual(row['assigned_seats'], 0)
        self.assertEqual(row['all_approvals']['before_handoff'], 1)
        self.assertEqual(row['pooled_candidates']['orders'], 0)

    def test_daily_replacement_limits_match_exhaustive_allocations_and_boundary_cases(self):
        from itertools import product

        for caps in product(range(4), repeat=3):
            plans = list(product(*(range(cap + 1) for cap in caps)))
            for target in range(sum(caps) + 2):
                limits = expansion_limits(dict(enumerate(caps)), target)
                feasible = [plan for plan in plans if sum(plan) >= target]
                if not feasible:
                    self.assertEqual(limits, {'status': 'insufficient_even_with_all_approvals'})
                    continue
                minimum = min(map(max, feasible))
                days = min(sum(n != 0 for n in plan) for plan in feasible)
                spread = min(sum(n != 0 for n in plan) for plan in feasible if max(plan) == minimum)
                self.assertEqual(limits['minimum_daily_limit'], minimum)
                self.assertEqual(limits['minimum_days'], days)
                self.assertEqual(limits['days_at_limit'], spread)
                if target:
                    self.assertGreaterEqual(limits['gain_at_limit'], target)
                    self.assertLess(limits['gain_with_one_fewer'], target)
        self.assertEqual(expansion_limits({}, None), {'status': 'no_known_late'})

    def test_candidate_gap_never_transfers_unused_or_missing_seats_between_days(self):
        a, b, c = (date(2018, 4, i) for i in range(1, 4))
        lists = {'early': {a: ('a', 'b'), b: ('e', 'f')}, 'late': {a: ('a', 'd'), b: ('g', 'h')}}
        plans = {'example': {a: (None, 2), b: (None, 2)}}
        hits = {a: set('abc'), b: set('i'), c: set('jk')}
        result = candidate_gap(lists, plans, hits, 4)['example']
        self.assertEqual(result['pool_hits'], 2)
        self.assertEqual(result['outside_reachable'], 4)
        self.assertEqual(result['maximum_gain'], 1)
        self.assertEqual(result['blocked_outside'], 3)
        self.assertEqual(result['by_approval_day'][c.isoformat()]['assigned_seats'], 0)
        self.assertEqual(result['limits']['status'], 'insufficient_even_with_all_approvals')

    def test_outside_draws_use_the_tail_of_actual_review_seats_and_exclude_the_whole_union(self):
        from itertools import combinations, product

        lists = {'early': {1: tuple('abc'), 2: tuple('lm'), 3: ('z',)},
                 'late': {1: tuple('dce'), 2: tuple('mn'), 3: ('y',)}}
        plans = {'oldest': {1: (None, 2), 2: (None, 2), 3: (None, 0)}}
        hits = {1: set('acfg'), 2: set('mno'), 3: set('z')}
        cases = outside_slots(lists, {1: 10, 2: 6, 3: 3}, plans, hits, [0, 1, 2, 4])['oldest']
        for case in cases:
            n = min(2, case['limit_per_approval_day'])
            self.assertEqual(case['reserved_seats'], 2 * n)
            for rank, selection in lists.items():
                result = case['rankings'][rank]
                outcomes = sorted(len((set(selection[1][:2-n]) | set(first)) & hits[1])
                                  + len((set(selection[2][:2-n]) | set(second)) & hits[2])
                                  for first, second in product(combinations('fghij', n), combinations('opq', n)))
                self.assertEqual(result['expected_hits'], round(sum(outcomes) / len(outcomes), 6))
                self.assertEqual(result['maximum_hits'], outcomes[-1])
                self.assertEqual(result['p025'], outcomes[0])
                self.assertEqual(result['p975'], outcomes[-1])
                self.assertEqual(result['original_hits'], 2 if rank == 'early' else 3)

    def test_outside_draws_keep_unknown_outcomes_in_the_draw_and_preserve_default_results(self):
        times = pd.date_range('2018-04-06', periods=20, freq='min')
        approvals = pd.DataFrame({'order_id': [f'private-{i:02}' for i in range(20)],
                                  'prediction_time': times, 'order_purchase_timestamp': times})
        outcomes = approvals.loc[[1, 5]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-09 09:00', '2018-04-10']
        outcomes[PROMISE] = '2018-04-08'
        args = dict(minutes=[540], schedule=[1] * 5)
        data = compare_queues(approvals, outcomes, **args, outside_limits=[1])
        text = markdown({'months': {}, 'totals': data, 'slots_monday_to_friday': [1] * 5, 'outside_method': 'test'})
        self.assertIn('| 合計 | 先舊單 | 早單 | 1 | 1 | 0 | 0 | 0.06 | +0.06 | 0.06 | 0 至 1 | 1 | 1 |', text)
        cases = data['cutoffs'][0].pop('outside_slots')
        needs = data['cutoffs'][0].pop('outside_requirements')
        self.assertEqual(needs['oldest_first']['earliest_approval']['minimum_changes'], 1)
        self.assertNotIn('private-', str(cases))
        self.assertEqual(cases['oldest_first'][0]['expected_added_hits'], 1 / 16)
        self.assertEqual(data, compare_queues(approvals, outcomes, **args))
        with self.assertRaisesRegex(ValueError, 'outside-slots'):
            compare_queue_audit(self.root, outside_limits=[-1])

    def test_minimum_outside_replacements_match_every_feasible_pair_of_tails(self):
        from itertools import product

        batches = {1: tuple('abc'), 2: tuple('def')}
        plan = {1: (None, 3), 2: (None, 2)}
        pool = {1: set('abcx'), 2: set('defy')}
        for pattern in product([0, 1], repeat=5):
            keys = {key for key, flag in zip('abcde', pattern) if flag}
            hits = {1: keys.intersection('abc') | set('ijkx'), 2: keys.intersection('de') | set('fyh')}
            choices = []
            for one, two in product(range(4), range(3)):
                kept = len(keys.intersection('abc'[:3-one] + 'de'[:2-two]))
                choices.append((kept + one + min(1, two), one + two, max(one, two)))
            for target in range(1, 7):
                data = tail_requirements(batches, pool, plan, hits, target)
                self.assertEqual(data['maximum_hits'], max(value for value, _, _ in choices))
                feasible = [(cost, limit) for value, cost, limit in choices if value >= target]
                if not feasible:
                    self.assertEqual(data['status'], 'unreachable')
                    continue
                cap = min(n for cost, n in feasible)
                self.assertEqual(data['minimum_daily_limit'], cap)
                self.assertEqual(data['minimum_changes'], min(cost for cost, _ in feasible))
                self.assertEqual(data['minimum_changes_at_limit'], min(cost for cost, n in feasible if n == cap))
                if cap:
                    below = max(value for value, _, n in choices if n < cap)
                    self.assertEqual(data['shortfall_with_one_fewer'], target - below)
        self.assertEqual(tail_requirements(batches, pool, plan, {}, None)['status'], 'no_known_late')

    def test_tie_bounds_match_every_permutation_at_both_cutoffs(self):
        from itertools import permutations, product

        ties = {k: set(group) for group in ('bcde', 'fgh') for k in group}
        lists = {1: ('a', 'b', 'c'), 2: ('f', 'g')}
        hits = {1: set('acd'), 2: set('h')}
        for first, second in product(range(4), range(3)):
            result = prefix_bounds(lists, ties, hits, {1: (None, first), 2: (None, second)})
            samples = sorted(len(set(('a', *x)[:first]) & hits[1]) + len(set(y[:second]) & hits[2])
                             for x, y in product(permutations('bcde'), permutations('fgh')))
            self.assertEqual([result['minimum_hits'], result['maximum_hits']], [samples[0], samples[-1]])
            self.assertEqual(result['random_tie_break'], {
                'expected_hits': round(sum(samples) / len(samples), 6), 'p025': samples[3], 'p975': samples[-4]})
        self.assertEqual(result, prefix_bounds(lists, ties, hits))
        with self.assertRaisesRegex(ValueError, 'prefix'):
            prefix_bounds(lists, ties, hits, {1: (None, 4)})

    def test_tie_groups_never_mix_equal_waits_across_days(self):
        times = pd.to_datetime(['2018-04-05', '2018-04-05', '2018-04-06'])
        approvals = pd.DataFrame({'order_id': list('abc'), 'prediction_time': times, 'order_purchase_timestamp': times})
        self.assertEqual(tied_groups(approvals, 'longest_approval_wait'), {'a': set('ab'), 'b': set('ab')})
        self.assertEqual(prefix_bounds({1: tuple('ab')}, {'b': set('ab')}, {1: {'a'}})['boundary_tied_days'], 0)

    def test_tie_table_preserves_default_and_keeps_outside_candidates_and_unknowns(self):
        approvals = pd.DataFrame({'order_id': [f'private-{n:02}' for n in reversed(range(20))],
                                  'prediction_time': pd.Timestamp('2018-04-06'),
                                  'order_purchase_timestamp': pd.Timestamp('2018-04-04')})
        outcomes = approvals.loc[[0, 19]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-10', '2018-04-09 09:00']
        outcomes[PROMISE] = '2018-04-08'
        args = dict(minutes=[540], schedule=[1] * 5, compare_wait=True)
        data = compare_queues(approvals, outcomes, **args, with_ties=True)
        text = markdown({'months': {}, 'totals': data, 'slots_monday_to_friday': [1] * 5,
                         'tie_method': 'test', 'wait_comparison': 'test'})
        self.assertNotIn('private-', str(data))
        self.assertIn('| 合計 | 等最久 | 先舊單 | 1 | 1 | 1 | 0 | 0 | 1 | 0.05 | 0 至 1 |', text)
        self.assertIn('| 合計 | 早單 | 完整入選 | 2 | 1 | 2 | 0 | 0 | 1 | 0.10 | 0 至 1 |', text)
        data['cutoffs'][0].pop('tie_sensitivity')
        self.assertEqual(data, compare_queues(approvals, outcomes, **args))

    def test_gap_capacity_keeps_pool_priority_and_separates_staffing_from_daily_limits(self):
        first, second, third = [date(2018, 4, i) for i in range(1, 4)]
        lists = {'early': {first: ('a', 'b', 'c'), second: ('f',)},
                 'late': {first: ('b', 'c', 'g'), second: ('h',)}}
        confirmed = {first: set('abde'), second: set('fhi'), third: {'j'}}
        plan = {'one': {first: (None, 1), second: (None, 0)}}
        gaps = candidate_gap(lists, plan, confirmed, 2)
        result = capacity_split(gaps, {first: 3, second: 1}, confirmed)['one']
        self.assertEqual(result['by_approval_day'][first.isoformat()], {
            'outside_now': 0, 'outside_staffing_loss': 1, 'outside_daily_limit_loss': 1,
            'pool_staffing_loss': 1, 'pool_daily_limit_loss': 0,
        })
        self.assertEqual(result['by_approval_day'][third.isoformat()]['outside_daily_limit_loss'], 1)
        self.assertEqual(result['pool_daily_limit_loss'], 1)
        self.assertEqual(result['pool_staffing_loss'], 2)
        self.assertEqual(result['outside_daily_limit_loss'], 3)
        self.assertEqual(result['outside_staffing_loss'], 1)
        with self.assertRaisesRegex(ValueError, 'Assigned seats'):
            capacity_split(gaps, {}, confirmed)
        empty = capacity_split(candidate_gap(lists, plan, {}, None), {}, {})['one']
        self.assertEqual(empty['by_approval_day'], {})
        self.assertEqual(empty['outside_daily_limit_loss'], 0)

    def test_review_order_changes_keep_changed_days_separate_and_count_only_timely_hits(self):
        d1, d2, d3 = pd.date_range('2018-04-02 09:00', periods=3)
        base = dict(a=d1, b=d1, c=d2, d=d3, e=d3)
        other = dict(f=d1, g=d1, h=d2, i=d3, e=d3)
        timing = {key: 'before_handoff' for key in 'cdefgi'}
        timing['h'] = 'at_or_after_handoff'
        row = review_order_change(base, other, set('bcdefghi'), timing)
        self.assertEqual(row['replaced'], 4)
        self.assertEqual(row['removed_outcome_unknown'], 1)
        self.assertEqual(row['kept'], 1)
        self.assertEqual(row['net_before_handoff'], 1)
        self.assertEqual(row['net_without_largest_gain'], -1)
        self.assertEqual([row[k] for k in ('improved_days', 'declined_days', 'unchanged_hit_days')], [1, 1, 1])
        self.assertEqual(row['by_review_day']['2018-04-04'], {'replaced': 1, 'gained': 1, 'lost': 1, 'net': 0})
        self.assertEqual(review_order_change(base, base, set(), timing)['by_review_day'], {})
        with self.assertRaisesRegex(ValueError, 'each review day'):
            review_order_change(base, dict(other, g=d3), set(), timing)
        with self.assertRaisesRegex(ValueError, 'keep their review time'):
            review_order_change(base, dict(other, e=d2), set(), timing)

    def test_paired_net_bounds_match_all_completions_and_cancel_shared_uncertainty(self):
        from itertools import product

        review = pd.Timestamp('2018-04-09 09:00')
        base = dict.fromkeys('abcdef', review)
        other = dict.fromkeys('abcghi', review)
        timing = {key: 'missing_handoff' for key in 'adgh'}
        timing['i'] = 'before_handoff'
        labelled = set(timing)
        for candidate in (base, other):
            row = review_order_change(base, candidate, labelled, timing, uncertain_clocks=set('adgh'))
            bounds = row.pop('net_bounds')
            self.assertEqual(row, review_order_change(base, candidate, labelled, timing))
            diffs = []
            for states in product((False, True), repeat=8):
                hits = {'i'} | {k for k, possible in zip('abcdefgh', states) if possible}
                diffs.append(len(hits & candidate.keys()) - len(hits & base.keys()))
            self.assertEqual((bounds['minimum'], bounds['maximum']), (min(diffs), max(diffs)))

    def test_review_bounds_exclude_deliveries_at_cutoff_and_count_inconsistent_clocks_once(self):
        times = pd.date_range('2018-04-06', periods=30, freq='min')
        times = times.append(times + timedelta(days=1))
        approvals = pd.DataFrame({'order_id': [f'hidden-{n:02}' for n in range(60)],
                                  'prediction_time': times, 'order_purchase_timestamp': times})
        outcomes = approvals.loc[[0, 1, 30, 31]].assign(delayed=1)
        outcomes['label_available_time'] = pd.to_datetime(
            ['2018-04-09 09:00', '2018-04-09 09:01', '2018-04-11 12:00', '2018-04-11 12:00'])
        outcomes[CARRIER] = [None, None, '2018-04-05', '2018-04-10']
        outcomes[PROMISE] = '2018-04-08'
        args = dict(minutes=[540], schedule=[3] * 5, compare_orders=True)
        data = compare_queues(approvals, outcomes, **args, with_unknowns=True)
        row = data['cutoffs'][0]['review_order_changes']['earliest_approval']['newest_first']
        self.assertEqual(row['net_bounds'], dict(added_possible_missing_handoff=1,
                                                 removed_possible_missing_handoff=1, minimum=-1, maximum=3))
        table = markdown({'months': {}, 'totals': data, 'slots_monday_to_friday': [3] * 5,
                          'review_order_baseline': 'oldest_first', 'review_order_bounds_method': 'test',
                          'outcome_bounds_method': 'test'})
        self.assertIn('| 合計 | 早單 | 先新單 | +1 | 1 | 1 | 1 | 1 | -1 | +3 |', table)
        self.assertNotIn('hidden-', table)
        data['cutoffs'][0].pop('outcome_bounds')
        for orders in data['cutoffs'][0]['review_order_changes'].values():
            for result in orders.values():
                result.pop('net_bounds')
        self.assertEqual(data, compare_queues(approvals, outcomes, **args))

    def test_weighted_review_matches_sorted_fractional_seats_without_retracting_work(self):
        from fractions import Fraction
        from itertools import product

        for due in product(range(5), repeat=3):
            queue = sorted((-Fraction(n, k), day) for day, n in enumerate(due) for k in range(1, n + 1))
            previous = [0] * len(due)
            for limit in range(sum(due) + 2):
                allocation = weighted_allocations(due, limit)
                self.assertEqual(allocation, [sum(i == day for _, i in queue[:limit]) for day in range(3)])
                self.assertTrue(all(before <= after for before, after in zip(previous, allocation)))
                previous = allocation

    def test_weighted_review_uses_only_same_day_batches_and_breaks_ties_in_calendar_order(self):
        fri, sat, sun, mon = [date(2018, 4, d) for d in (6, 7, 8, 9)]
        batches = {fri: ('a', 'b', 'c', 'd'), sat: ('e', 'f'), sun: ('g',), mon: ('h', 'i', 'j')}
        for order, expected in [('weighted_oldest_first', [2, 0, 0, 3]), ('weighted_newest_first', [1, 1, 0, 3])]:
            plan = review_plan(batches, 540, [2, 4, 0, 0, 0], order)
            self.assertEqual([plan[d][1] for d in batches], expected)
            self.assertEqual(plan[fri][0].date(), mon)
            self.assertEqual(plan[mon][0].date(), mon + timedelta(days=1))

    def test_concentration_retains_all_peak_dates_and_rounds_thresholds_up(self):
        counts = concentration({'d': 2, 'c': 3, 'b': 3, 'a': 2, 'e': 1, 'f': 0})
        self.assertEqual(counts, {'orders': 11, 'active_days': 5, 'peak': 3, 'peak_days': ['b', 'c'],
                                   'top_three': 8, 'days_to_half': 2, 'days_to_four_fifths': 4})
        self.assertEqual(concentration({'a': 4, 'b': 1})['days_to_four_fifths'], 1)
        self.assertEqual(concentration({'a': 1})['top_three'], 1)
        self.assertIsNone(concentration({})['days_to_half'])
        self.assertEqual(concentration({'a': 0})['peak_days'], [])

    def test_concentration_tracks_the_same_outside_orders_even_on_days_without_slots(self):
        day = date(2018, 4, 2)
        later = day + timedelta(days=1)
        lists = {'rule': {day: ('a', 'b')}}
        plans = {'first': {day: (None, 2)}, 'second': {day: (None, 0)}}
        gaps = candidate_gap(lists, plans, {day: set('acd'), later: {'z'}}, 3)
        result = gap_concentration(gaps)
        self.assertEqual(result['outside_reachable']['orders'], 3)
        self.assertEqual(result['by_order']['first']['blocked_outside']['peak_days'], ['2018-04-02', '2018-04-03'])
        self.assertEqual(result['by_order']['first']['additional_hits']['orders'], 1)
        self.assertEqual(result['by_order']['second']['blocked_outside']['orders'], 3)
        self.assertIsNone(result['by_order']['second']['additional_hits']['days_to_half'])
        gaps['first']['by_approval_day']['2018-04-02']['blocked_outside'] += 1
        with self.assertRaisesRegex(ValueError, 'Daily candidate gaps'):
            gap_concentration(gaps)

    def test_candidate_gap_table_is_opt_in_and_uses_all_requested_lists(self):
        times = pd.date_range('2018-04-06', periods=20, freq='min')
        approvals = pd.DataFrame({'order_id': [f'private-{n:02}' for n in range(20)],
                                  'prediction_time': times, 'order_purchase_timestamp': times})
        approvals.loc[5, 'order_purchase_timestamp'] -= timedelta(days=1)
        outcomes = approvals.loc[[5, 6, 8, 9]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = '2018-04-10'
        outcomes[PROMISE] = '2018-04-08'
        for wait in (False, True):
            args = dict(minutes=[540], schedule=[2] * 5, compare_wait=wait)
            data = compare_queues(approvals, outcomes, **args, with_gap=True)
            text = markdown({'months': {}, 'totals': data, 'slots_monday_to_friday': [2] * 5,
                             'candidate_gap_method': 'test', **({'wait_comparison': 'test'} if wait else {})})
            self.assertNotIn('private-', text)
            n = int(wait)
            self.assertIn(f'| 合計 | 先舊單 | {n} | {2-n} | {4-n} | 2 | {2-n} | 需換入 | 1 | {2-n} | 1 |', text)
            extended = compare_queues(approvals, outcomes, **args, with_concentration=True, with_capacity=True)
            table = markdown({'months': {}, 'totals': extended, 'slots_monday_to_friday': [2] * 5,
                              'candidate_gap_method': 'test', 'gap_concentration_method': 'test',
                              'gap_capacity_method': 'test',
                              **({'wait_comparison': 'test'} if wait else {})})
            self.assertIn(f'| 合計 | 名單外全部 | {4-n} | 1 | 2018-04-06 | {4-n} | {4-n} | 1 | 1 |', table)
            self.assertNotIn('private-', table)
            self.assertIn(f'| 合計 | 先舊單 | {4-n} | {2-n} | 0 | 2 | 0 | 0 |', table)
            extended['cutoffs'][0].pop('gap_capacity')
            extended['cutoffs'][0].pop('gap_concentration')
            self.assertEqual(data, extended)
            weighted = compare_queues(approvals, outcomes, **args, with_weighted=True, with_gap=True,
                                      compare_orders=True)
            table = markdown({'months': {}, 'totals': weighted, 'slots_monday_to_friday': [2] * 5,
                              'candidate_gap_method': 'test', 'weighted_method': 'test',
                              'review_order_baseline': 'oldest_first',
                              **({'wait_comparison': 'test'} if wait else {})})
            self.assertIn('| 合計 | 加權先新 | 2 | 4 |', table)
            self.assertIn('| 合計 | 早單 | 加權先舊 | 0 | 0 | 0 | +0 | 0 | 0／0／0 | +0 |', table)
            self.assertNotIn('weighted_oldest_first', str(data))
            for order, row in data['cutoffs'][0]['candidate_gap'].items():
                self.assertEqual(row, weighted['cutoffs'][0]['candidate_gap'][order])
            data['cutoffs'][0].pop('candidate_gap')
            self.assertEqual(data, compare_queues(approvals, outcomes, **args))

    def test_unknown_outcome_endpoints_match_all_possible_completions_of_small_pools(self):
        from itertools import product

        lists = {'early': {1: ('a', 'c'), 2: ('e', 'f')}, 'late': {1: ('b', 'd'), 2: ('f', 'g')}}
        unknown = set('cdefx')
        confirmed = {1: {'a'}}
        possible = {1: {'a', 'b'}}
        for seats in product(range(3), repeat=2):
            plans = {'order': {day: (None, seats[day - 1]) for day in (1, 2)}}
            bounds = compare_unknowns(lists, plans, confirmed, possible, unknown, 4)
            for rank in bounds:
                pools = [set('abcd'), set('efg')] if rank == 'pooled_hindsight' else [
                    set(lists[rank][day][:seats[day - 1]]) for day in (1, 2)
                ]
                rates = []
                gaps = []
                for states in product(range(3), repeat=len(unknown)):
                    # Each unknown may be on time, late and missed, or late and reachable.
                    total = 4 + sum(state > 0 for state in states)
                    reachable = {k for k, state in zip(sorted(unknown), states) if state == 2}
                    for known in ({'a'}, {'a', 'b'}):
                        hits = sum(min(limit, len(pool & (reachable | known))) for limit, pool in zip(seats, pools))
                        rates.append(hits / total)
                        gaps.append(max(0, (total * 3 + 9) // 10 - hits))
                result = bounds[rank]['order']
                self.assertEqual(result['adverse_recall'], min(rates))
                self.assertEqual(result['favorable_recall'], max(rates))
                self.assertEqual(result['favorable_shortfall'], min(gaps))

    def test_unknown_outcome_bounds_recalculate_the_target_and_preserve_empty_denominators(self):
        result = opportunity_bounds(10, 4, 1, 2, 4, 1)
        self.assertEqual(result['adverse_recall'], 1 / 14)
        self.assertEqual(result['favorable_recall'], 3 / 11)
        self.assertEqual(result['favorable_required_for_30_percent'], 4)
        self.assertEqual(result['favorable_shortfall'], 1)
        empty = opportunity_bounds(0, 0, 0, 0, 0, 0)
        for key in ('adverse_recall', 'favorable_recall', 'favorable_shortfall', 'favorable_required_for_30_percent'):
            self.assertIsNone(empty[key])
        self.assertEqual(opportunity_bounds(0, 2, 0, 0, 0, 0)['favorable_recall'], 0)
        self.assertEqual(opportunity_bounds(0, 2, 0, 0, 1, 1)['favorable_recall'], 1)

    def test_unknown_outcome_table_preserves_seats_and_does_not_relabel_unknowns(self):
        times = pd.date_range('2018-04-06', periods=20, freq='min')
        approvals = pd.DataFrame({'order_id': [f'private-{n:02}' for n in range(20)],
                                  'prediction_time': times, 'order_purchase_timestamp': times})
        outcomes = approvals.loc[[0, 1]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-10', None]
        outcomes[PROMISE] = '2018-04-08'
        for wait in (False, True):
            args = dict(minutes=[540], schedule=[2] * 5, compare_wait=wait)
            extra = compare_queues(approvals, outcomes, **args, with_unknowns=True)
            text = markdown({'months': {}, 'totals': extra, 'slots_monday_to_friday': [2] * 5,
                             'outcome_bounds_method': 'test', **({'wait_comparison': 'test'} if wait else {})})
            self.assertIn('| 合計 | 先舊單 | 晚單 | 2 | 2 | 0.00% | 2 | 4 | 50.00% | 2 | 0 |', text)
            self.assertIn('| 合計 | 先舊單 | 合併事後上限 | 2 | 0 | 5.00% | 2 | 2 | 100.00% | 1 | 0 |', text)
            self.assertNotIn('private-', text)
            bounds = extra['cutoffs'][0].pop('outcome_bounds')
            self.assertEqual('longest_approval_wait' in bounds, wait)
            self.assertEqual(extra, compare_queues(approvals, outcomes, **args))

    def test_shift_positions_restart_each_day_and_preserve_rotating_order(self):
        fri = date(2018, 4, 6)
        batches = {fri + timedelta(days=i): tuple(keys) for i, keys in enumerate(('abc', 'd', 'ef', 'ghi'))}
        expected = {'oldest_first': 'abcde', 'newest_first': 'efdab',
                    'round_robin_oldest_first': 'adebf', 'round_robin_newest_first': 'edafb'}
        for order, monday in expected.items():
            plan = review_plan(batches, 540, [5, 3, 0, 0, 0], order)
            queue = sorted(queued_reviews(batches, plan, order), key=lambda row: (row[1], row[2]))
            self.assertEqual(''.join(k for k, _, _ in queue), monday + 'ghi')
            self.assertEqual([i for _, _, i in queue], [0, 1, 2, 3, 4, 0, 1, 2])
            self.assertEqual({k: t for k, t, _ in queue}, reviewed_orders(batches, plan))

    def test_weighted_shift_positions_follow_each_single_seat_allocation_with_tied_priorities(self):
        fri = date(2018, 4, 6)
        batches = {fri + timedelta(days=i): tuple(keys) for i, keys in enumerate(('abcde', 'fg', 'hi', '', 'jk'))}
        for order in ('weighted_oldest_first', 'weighted_newest_first'):
            previous = set()
            for capacity in range(11):
                plan = review_plan(batches, 540, [capacity] * 5, order)
                expected = reviewed_orders(batches, plan)
                queue = list(queued_reviews(batches, plan, order))
                self.assertEqual({k: start for k, start, _ in queue}, expected)
                self.assertEqual({k for k, _, i in queue if i < capacity - 1}, previous)
                previous = set(expected)
            self.assertEqual([n for k, _, n in queue if k in 'jk'], [0, 1])
            keys = ''.join(k for k, _, _ in queue if k not in 'jk')
            # The last three priorities are equal. Resolve them by approval day, too.
            self.assertEqual(keys, 'abfhcdegi' if order == 'weighted_oldest_first' else 'abhfcdige')

    def test_weighted_shift_keeps_unknown_work_ahead_of_a_confirmed_hit_and_preserves_default(self):
        fri = pd.date_range('2018-04-06', periods=30, freq='min')
        times = fri.append(fri[:20] + timedelta(days=1))
        approvals = pd.DataFrame({'order_id': [f'hidden-{n:02}' for n in range(50)],
                                  'prediction_time': times, 'order_purchase_timestamp': times})
        outcomes = approvals.loc[[30]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = '2018-04-09 09:02'
        outcomes[PROMISE] = '2018-04-08'
        args = dict(start=540, end=542, slots=[2] * 5, durations=[60], reviewers=[1, 2], with_staffing=True)
        data = compare_shifts(approvals, outcomes, **args, with_weighted=True)
        report = dict(months={}, totals=data, start_minute=540, end_minute=542, slots_monday_to_friday=args['slots'])
        body = shift_markdown(report, 'weighted_newest_first')
        self.assertIn('加權先新', body)
        self.assertNotIn('hidden-', body)
        self.assertIn('| 合計 | 早單 | 2 | 2 | 0 | 1 | 0 | 0 | 1 | 0 | 1 |', body)
        self.assertIn('| 合計 | 早單 | 2 | 2 | 0 | 1 | 0 | 0 | 0 | 1 | 0 |', body)
        self.assertIn('| 60 | 合計 | 早單 | 2 | 1 | 1 | 2 | 0 | 1 | 2 |', body)
        for row in data['scenarios'] + data['staffing']:
            for orders in row['rankings'].values():
                orders.pop('weighted_oldest_first')
                orders.pop('weighted_newest_first')
        self.assertEqual(data, compare_shifts(approvals, outcomes, **args))

    def test_shift_includes_unknown_work_and_partitions_ties_and_unfinished_tasks(self):
        start = pd.Timestamp('2018-04-09 09:00')
        queue = [(i, start, i) for i in range(7)]
        handoffs = {1: start + timedelta(minutes=1), 2: start + timedelta(minutes=3),
                    3: start + timedelta(minutes=4, seconds=1), 4: start, 5: start + timedelta(days=1)}
        self.assertEqual(simulate_shift(queue, handoffs, 240, 60, 1), {
            'scheduled': 7, 'completed': 4, 'unfinished': 3, 'initial_hits': 4,
            'lost_unfinished': 1, 'lost_waiting': 1, 'lost_processing': 1, 'before_handoff': 1,
        })
        parallel = simulate_shift(queue, handoffs, 240, 60, 2)
        self.assertEqual(parallel['completed'], 7)
        self.assertEqual(parallel['lost_waiting'], 0)
        self.assertEqual(parallel['lost_processing'], 1)
        self.assertEqual(parallel['before_handoff'], 3)
        short = simulate_shift(queue, handoffs, 59, 60, 10)
        self.assertEqual(short['completed'], 0)
        self.assertEqual(short['lost_unfinished'], 4)

    def test_shift_uses_the_same_fixed_approval_lists_and_preserves_all_known_late_orders(self):
        times = pd.date_range('2018-04-06', periods=20, freq='min')
        approvals = pd.DataFrame({'order_id': [f'private-{n:02}' for n in range(20)],
                                  'prediction_time': times, 'order_purchase_timestamp': times})
        outcomes = approvals.loc[[0, 1, 3, 10]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-09 09:01', '2018-04-09 09:04', None, '2018-04-09 09:05']
        outcomes[PROMISE] = '2018-04-08'
        args = dict(start=540, end=542, slots=[2] * 5, durations=[60], reviewers=[1])
        data = compare_shifts(approvals, outcomes, **args)
        self.assertEqual(data['known_late'], 4)
        self.assertEqual(data['required_for_30_percent'], 2)
        self.assertNotIn('private-', str(data))
        groups = data['scenarios'][0]['rankings']
        self.assertEqual(groups['earliest_approval']['oldest_first']['before_handoff'], 1)
        self.assertEqual(groups['longest_approval_wait']['newest_first']['shortfall'], 1)
        self.assertEqual(groups['latest_approval']['oldest_first']['shortfall'], 2)
        empty = compare_shifts(approvals, outcomes.iloc[:0], **args)
        self.assertIsNone(empty['scenarios'][0]['rankings']['latest_approval']['oldest_first']['shortfall'])

    def test_minimum_staff_agrees_with_enumeration_at_handoff_and_shift_boundaries(self):
        start = pd.Timestamp('2018-04-09 09:00')
        queue = [(i, start + timedelta(days=i // 7), i % 7) for i in range(12)]
        handoffs = {i: date + timedelta(seconds=60 * position + (i % 3))
                    for i, date, position in queue if i not in (3, 8)}
        for duration in (1, 59, 60, 61, 120, 121, 300, 600, 601):
            for shift in (30, 120, 600):
                staff = minimum_staff(queue, handoffs, shift, duration)
                trials = [simulate_shift(queue, handoffs, shift, duration, n) for n in range(1, 8)]
                best = max(row['before_handoff'] for row in trials)
                original = trials[0]['initial_hits']
                needed = next((n for n, row in enumerate(trials, 1) if row['unfinished'] == 0), None)
                hits = next((n for n, row in enumerate(trials, 1) if row['before_handoff'] == best), 0) if best else 0
                self.assertEqual(staff, {
                    'peak_scheduled': 7, 'minimum_to_finish_all': needed, 'initial_hits': original,
                    'unavoidable_losses': original - best, 'maximum_hits': best,
                    'minimum_to_keep_all_hits': hits if best == original else None, 'minimum_for_maximum_hits': hits,
                })
        self.assertEqual(minimum_staff([], {}, 60, 120)['minimum_to_finish_all'], 0)
        self.assertEqual(minimum_staff(queue, {}, 60, 120)['minimum_to_keep_all_hits'], 0)

    def test_shift_table_distinguishes_impossible_from_no_target_and_prints_one_order(self):
        approvals = pd.DataFrame({'order_id': [f'private-{i:02}' for i in range(20)],
                                  'prediction_time': [pd.Timestamp('2018-04-06')] * 20,
                                  'order_purchase_timestamp': [pd.Timestamp('2018-04-06')] * 20})
        outcomes = approvals.loc[[0, 1]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-09 09:01', '2018-04-09 09:01:01']
        outcomes[PROMISE] = '2018-04-08'
        args = dict(start=540, end=541, slots=[2] * 5, durations=[60], reviewers=[1], with_staffing=True)
        data = compare_shifts(approvals, outcomes, **args)
        empty = compare_shifts(approvals, outcomes.iloc[:0], **args)
        report = {'months': {'2018-04': empty}, 'totals': data,
                  'start_minute': 540, 'end_minute': 541, 'slots_monday_to_friday': [2] * 5}
        text = shift_markdown(report, 'round_robin_newest_first')
        self.assertIn('輪流先新', text)
        self.assertNotIn('private-', text)
        self.assertIn('| 2018-04 | 早單 | 2 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | — |', text)
        self.assertIn('| 60 | 合計 | 早單 | 2 | 2 | 2 | 無法達成 | 1 | 1 | 2 |', text)
        self.assertIn('| 60 | 2018-04 | 早單 | 2 | 2 | 0 | 0 | 0 | 0 | 0 |', text)
        data.pop('staffing')
        self.assertNotIn('固定人數的下限', shift_markdown(report, 'oldest_first'))

    def test_shift_rejects_ill_defined_schedules_before_loading_sources(self):
        for invalid in ({'start': -1}, {'end': 1441}, {'start': 540, 'end': 540}, {'slots': [1] * 4},
                        {'slots': [-1] * 5}, {'reviewers': []}, {'reviewers': [True]},
                        {'durations': [0]}, {'durations': [1.5]}, {'durations': []}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                shift_audit(self.root, **invalid)

    def test_review_window_uses_strict_clocks_and_ties_at_the_ninety_percent_boundary(self):
        start = pd.Timestamp('2018-04-09 09:00').to_pydatetime()
        reviewed = {i: start + timedelta(days=i) for i in range(14)}
        late = {i: (reviewed[i] + timedelta(days=1), None) for i in range(10)}
        late[0] = (start + timedelta(minutes=10, seconds=1), None)
        late[1] = (reviewed[1] + timedelta(hours=1), None)
        late[2] = (reviewed[2] + timedelta(minutes=59, seconds=59), None)
        late[10] = (reviewed[10], None)
        late[11] = (None, None)
        late[12] = (reviewed[12] - timedelta(seconds=1), None)
        self.assertEqual(review_window(reviewed, late), {
            'initial_hits': 10, 'last_minute_retaining_all': 550, 'first_loss_minute': 551,
            'lost_at_first_minute': 1, 'last_minute_retaining_90_percent': 599, 'hits_at_2359': 7,
        })
        del late[0]
        tied = review_window(reviewed, late)
        self.assertEqual(tied['first_loss_minute'], 600)
        self.assertEqual(tied['lost_at_first_minute'], 2)
        self.assertEqual(tied['last_minute_retaining_90_percent'], 599)

    def test_review_window_ends_at_2359_and_omits_deadlines_without_hits(self):
        start = pd.Timestamp('2018-04-09 23:59')
        for seconds in (1, 60, 86400):
            result = review_window({'a': start}, {'a': (start + timedelta(seconds=seconds), None)})
            self.assertEqual(result['last_minute_retaining_all'], 1439)
            self.assertIsNone(result['first_loss_minute'])
            self.assertEqual(result['hits_at_2359'], 1)
        self.assertEqual(review_window({}, {}), {
            'initial_hits': 0, 'last_minute_retaining_all': None, 'first_loss_minute': None,
            'lost_at_first_minute': 0, 'last_minute_retaining_90_percent': None, 'hits_at_2359': 0,
        })

    def test_review_window_includes_only_reviewed_orders_and_reports_local_minutes_after_rollover(self):
        approvals = pd.DataFrame({'order_id': list('abcdefghij'),
                                  'prediction_time': [pd.Timestamp('2018-04-08')] * 10})
        outcomes = approvals.loc[[0, 1]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-13'))
        outcomes[CARRIER] = ['2018-04-10 10:00', '2018-04-10 09:01']
        outcomes[PROMISE] = '2018-04-11'
        data = compare_queues(approvals, outcomes, minutes=[1980], schedule=[0, 1, 0, 0, 0], with_window=True)
        report = {'months': {}, 'totals': data, 'slots_monday_to_friday': [0, 1, 0, 0, 0],
                  'review_window_method': 'test'}
        text = markdown(report)
        self.assertIn('| 合計 | 先舊單 | 早單 | 1 | 09:59 | 10:00 | 1 | 09:59 | 0 |', text)
        self.assertIn('| 合計 | 先新單 | 晚單 | 1 | 09:59 | 10:00 | 1 | 09:59 | 0 |', text)
        self.assertNotIn('等最久', text)

    def test_compare_times_splits_clock_changes_from_changes_in_seats(self):
        early = pd.Timestamp('2018-04-09 09:00')
        later = early + timedelta(minutes=1)
        before = dict.fromkeys('abcdex', early)
        before['e'] = later
        after = dict.fromkeys('abcefx', later)
        after['e'] = early
        late = {key: (later, None) for key in 'bdef'}
        late.update(a=(later + timedelta(hours=1), None), c=(None, None))
        after['f'] = early
        self.assertEqual(time_change(before, after, late), {
            'original_hits': 3, 'current_hits': 3, 'retained_hits': 1,
            'lost_review_seat': 1, 'gained_review_seat': 1,
            'lost_at_later_review': 1, 'gained_at_earlier_review': 1, 'net_before_handoff': 0,
        })
        with self.assertRaisesRegex(ValueError, 'distinct'):
            compare_queue_audit(self.root, minutes=[540, 540], compare_times=True)

    def test_weekend_review_can_move_earlier_and_free_a_seat_when_offset_increases(self):
        times = [pd.Timestamp('2018-04-06')] * 10 + [pd.Timestamp('2018-04-08')] * 10
        approvals = pd.DataFrame({'order_id': [f'private-{i:02}' for i in range(20)],
                                  'prediction_time': times, 'order_purchase_timestamp': times})
        outcomes = approvals.loc[[0, 10]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-12'))
        outcomes[CARRIER] = ['2018-04-09 12:00', '2018-04-10 12:00']
        outcomes[PROMISE] = '2018-04-09'
        options = dict(minutes=[1380, 1440, 1980], schedule=[1] * 5, compare_wait=True)
        result = compare_queues(approvals, outcomes, **options, compare_times=True)
        report = {'months': {}, 'totals': result, 'slots_monday_to_friday': [1] * 5, 'wait_comparison': 'test',
                  'time_comparison': {'baseline_minutes': 1380}}
        text = markdown(report)
        self.assertEqual(text.count('### 與日結後 1380 分鐘比較'), 2)
        self.assertIn('| 合計 | 先舊單 | 等最久 | 0 | 0 | 0 | 1 | 0 | 1 | 2 | +2 |', text)
        self.assertNotIn('private-', text)
        for point in result['cutoffs'][1:]:
            comparison = point.pop('change_from_first')
            for rank in ('earliest_approval', 'latest_approval', 'longest_approval_wait'):
                self.assertEqual(comparison[rank]['oldest_first']['gained_at_earlier_review'], 1)
                self.assertEqual(comparison[rank]['oldest_first']['gained_review_seat'], 1)
                self.assertEqual(comparison[rank]['newest_first']['retained_hits'], 1)
        self.assertEqual(result, compare_queues(approvals, outcomes, **options))

    def test_approval_queue_resolves_ties_by_id_and_never_uses_labels_for_admission(self):
        day = pd.Timestamp('2018-04-06')
        approvals = pd.DataFrame({
            'order_id': [f'id-{i:02}' for i in range(29)],
            'prediction_time': [day] * 3 + [day + timedelta(hours=1)] * 17 + [day + timedelta(days=1)] * 9,
            'delayed': [1] * 15 + [0] * 14,
        })
        for ranking, expected in (('earliest_approval', ('id-00', 'id-01')), ('latest_approval', ('id-03', 'id-04'))):
            self.assertEqual(freeze_lists(approvals, ranking), {day.date(): expected})
            changed = approvals.iloc[::-1].assign(delayed=0)
            self.assertEqual(freeze_lists(changed, ranking), {day.date(): expected})
        with self.assertRaises(ValueError):
            freeze_lists(pd.concat([approvals, approvals]), 'earliest_approval')

    def test_approval_wait_ranking_pairs_changes_at_identical_capacity_without_reading_future_labels(self):
        times = pd.date_range('2018-04-06', periods=20, freq='min')
        approvals = pd.DataFrame({'order_id': [f'order-{i:02}' for i in range(20)], 'prediction_time': times,
                                  'order_purchase_timestamp': times})
        approvals.loc[[0, 9, 10], 'order_purchase_timestamp'] -= pd.Timedelta(hours=3)
        self.assertEqual(freeze_lists(approvals.iloc[::-1], 'longest_approval_wait'),
                         {date(2018, 4, 6): ('order-00', 'order-09')})
        outcomes = approvals.loc[[1, 9, 18]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-10', '2018-04-10', '2018-04-09 09:00']
        outcomes[PROMISE] = '2018-04-08'
        args = dict(minutes=(540,), schedule=(40,) * 5)
        plain = compare_queues(approvals, outcomes, **args)
        extra = compare_queues(approvals, outcomes, **args, compare_wait=True)
        compared = extra['cutoffs'][0].pop('longest_approval_wait')['oldest_first']
        expanded = extra['cutoffs'][0].pop('expanded_pool')
        self.assertEqual(expanded['additional_candidates'], 1)
        self.assertEqual(expanded['confirmed']['newly_reachable'], 1)
        self.assertEqual(expanded['confirmed']['by_order']['oldest_first']['additional_hits'], 1)
        self.assertEqual(expanded['confirmed']['by_order']['oldest_first']['pooled_candidates'], 2)
        self.assertEqual(expanded['confirmed']['by_order']['oldest_first']['blocked_by_daily_limits'], 0)
        self.assertEqual(extra, plain)
        self.assertEqual(compared['before_handoff'], 1)
        self.assertEqual(compared['change_from']['earliest_approval'], {
            'kept': 1, 'replaced': 1, 'gained_before_handoff': 1, 'lost_before_handoff': 1,
            'net_before_handoff': 0, 'added_outcome_unknown': 0, 'removed_outcome_unknown': 0,
        })
        self.assertEqual(compared['change_from']['latest_approval']['net_before_handoff'], 1)
        approvals.loc[0, 'order_purchase_timestamp'] = times[-1]
        with self.assertRaisesRegex(ValueError, 'precedes purchase'):
            freeze_lists(approvals, 'longest_approval_wait')

    def test_expanding_pool_keeps_unreviewed_opportunities_out_of_the_daily_ceiling(self):
        times = pd.date_range('2018-04-06', periods=10, freq='min')
        approvals = pd.DataFrame({'order_id': list('abcdefghij'), 'prediction_time': times,
                                  'order_purchase_timestamp': times})
        approvals.loc[4, 'order_purchase_timestamp'] -= pd.Timedelta(days=2)
        outcomes = approvals.loc[[0, 4]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-10', None]
        outcomes[PROMISE] = '2018-04-08'
        for capacity in (0, 1):
            report = compare_queues(approvals, outcomes, minutes=[540], schedule=[capacity] * 5, compare_wait=True)
            point = report['cutoffs'][0]
            self.assertEqual(point['expanded_pool']['confirmed']['newly_reachable'], 0)
            optimistic = point['expanded_pool']['if_missing_clocks_favorable']
            self.assertEqual(optimistic['newly_reachable'], 1)
            for result in optimistic['by_order'].values():
                self.assertEqual(result['pooled_candidates'], capacity)
                self.assertEqual(result['additional_hits'], 0)
                self.assertEqual(result['blocked_by_daily_limits'], 1)

    def test_queue_markdown_separates_ranking_changes_from_hindsight_and_omits_private_data(self):
        approvals = pd.DataFrame({'order_id': [f'private-{i:02}' for i in range(10)],
                                  'prediction_time': pd.date_range('2018-04-06', periods=10, freq='min'),
                                  'order_purchase_timestamp': [pd.Timestamp('2018-04-06')] * 10})
        outcomes = approvals.loc[[9]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = '2018-04-09 09:01'
        outcomes[PROMISE] = '2018-04-08'
        for wait in (False, True):
            data = compare_queues(approvals, outcomes, minutes=[540, 541], schedule=[40] * 5, compare_wait=wait)
            empty = compare_queues(approvals, outcomes.iloc[:0], minutes=[540, 541], schedule=[40] * 5,
                                   compare_wait=wait)
            report = {'months': {'2018-04': data, '2018-05': empty}, 'totals': data, 'slots_monday_to_friday': [40] * 5}
            if wait:
                report['wait_comparison'] = 'test'
            text = markdown(report)
            self.assertNotIn('private-', text)
            self.assertEqual('換入命中' in text, wait)
            self.assertEqual('三份合併上限' in text, wait)
            if wait:
                self.assertIn('| 2018-04 | 先舊單 | 0 | 0 | 0 | 0 | 1 | 1 | 0 |', text)
                self.assertIn('| 2018-05 | 先舊單 | 0 | 0 | 0 | 0 | 0 | 0 | — |', text)
            self.assertEqual(text.count('### 早單與晚單的事後上限'), 2)
            self.assertIn('| 2018-04 | 先舊單 | 1 | 1 | 1 | 0 | 1 |', text)
            self.assertIn('| 2018-05 | 先舊單 | 1 | 0 | — | 0 | 0 |', text)
            self.assertIn('| 合計 | 輪流先新 | 0 | 0 | 0 | 1 |', text)
            empty['cutoffs'][0]['minutes_after_approval_day_end'] = 0
            with self.assertRaisesRegex(ValueError, 'Inconsistent cutoff'):
                markdown(report)

    def test_approval_queue_review_respects_monday_order_and_strict_clocks(self):
        batches = {date(2018, 4, 8): ('c', 'd'), date(2018, 4, 6): ('a', 'b')}
        schedule = (2, 0, 0, 0, 0)
        newest = reviewed_orders(batches, review_plan(batches, 540, schedule, 'newest_first'))
        self.assertEqual(set(newest), {'c', 'd'})
        reviewed = reviewed_orders(batches, review_plan(batches, 540, schedule, 'round_robin_oldest_first'))
        self.assertEqual(set(reviewed), {'a', 'c'})
        ready = pd.Timestamp('2018-04-09 09:00')
        self.assertEqual(set(reviewed.values()), {ready})
        tomorrow = ready + timedelta(days=1)
        late = {'a': (ready, tomorrow), 'c': (None, tomorrow), 'b': (None, ready)}
        counts = evaluate_review(reviewed, set(late), late)
        self.assertEqual(counts, {'reviewed': 2, 'known_late': 2, 'before_handoff': 0,
                                  'at_or_after_handoff': 1, 'missing_handoff': 1, 'outcome_unknown': 0,
                                  'possible_if_missing_clocks_favorable': 1, 'shortfall': 1, 'optimistic_shortfall': 0})
        self.assertEqual(evaluate_review(newest, set(late), late)['outcome_unknown'], 1)
        self.assertEqual(evaluate_review({'b': ready}, set(late), late)['possible_if_missing_clocks_favorable'], 0)
        self.assertIsNone(evaluate_review(reviewed, set(), {})['shortfall'])

    def test_queue_comparison_spends_slots_on_unlabelled_approvals_without_backfill(self):
        times = pd.date_range('2018-04-06', periods=20, freq='min')
        approvals = pd.DataFrame({'order_id': [f'order-{i}' for i in range(20)], 'prediction_time': times})
        outcomes = approvals.loc[[2, 18, 19]].assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = ['2018-04-10', '2018-04-09 09:01', None]
        outcomes[PROMISE] = '2018-04-08'
        result = compare_queues(approvals, outcomes, minutes=[540, 541], schedule=[2] * 5)
        self.assertEqual(result['daily_slots'], 2)
        early, later = [row['rankings'] for row in result['cutoffs']]
        coverage = result['cutoffs'][0]['coverage_by_group']
        self.assertEqual(coverage['neither'], {
            'approvals': 16, 'outcome_unknown': 15, 'known_on_time': 0, 'known_late': 1,
            'before_handoff': 1, 'at_or_after_handoff': 0, 'missing_handoff': 0,
        })
        self.assertEqual(coverage['earliest_only']['outcome_unknown'], 2)
        self.assertEqual(coverage['latest_only']['missing_handoff'], 1)
        self.assertEqual(early['earliest_approval']['oldest_first']['outcome_unknown'], 2)
        missed = early['earliest_approval']['oldest_first']['known_late_flow']
        self.assertEqual(missed['not_selected'], {'before_handoff': 2, 'at_or_after_handoff': 0, 'missing_handoff': 1})
        self.assertEqual(sum(missed['reviewed'].values()), 0)
        self.assertEqual(early['latest_approval']['oldest_first']['before_handoff'], 1)
        self.assertEqual(later['latest_approval']['oldest_first']['before_handoff'], 0)
        self.assertEqual(later['latest_approval']['oldest_first']['possible_if_missing_clocks_favorable'], 1)
        skipped = compare_queues(approvals, outcomes, minutes=[541], schedule=[0] * 5)
        flow = skipped['cutoffs'][0]['rankings']['latest_approval']['oldest_first']['known_late_flow']
        self.assertEqual(flow['not_selected']['before_handoff'], 1)
        self.assertEqual(flow['selected_not_reviewed'],
                         {'before_handoff': 0, 'at_or_after_handoff': 1, 'missing_handoff': 1})
        self.assertEqual(sum(flow['reviewed'].values()), 0)
        for options in ({'schedule': [0] * 4}, {'schedule': [-1] * 5}, {'minutes': []}, {'minutes': [-1]}):
            with self.assertRaises(ValueError):
                compare_queue_audit(**options)

    def test_pooled_ceiling_deduplicates_and_does_not_borrow_from_other_approval_days(self):
        lists = {'early': {1: ('a', 'x', 'b'), 2: ('e', 'h'), 3: ('k',)},
                 'late': {1: ('b', 'y', 'c'), 2: ('e', 'h'), 3: ('j',)}}
        plan = {1: (None, 2), 2: (None, 2), 3: (None, 0)}
        available = {1: {'a', 'b', 'c'}, 2: {'e', 'f'}, 3: {'j', 'k'}}
        result = candidate_ceiling(lists, plan, available, 4)
        self.assertEqual(result, {
            'best_prefix_per_approval_day': 2, 'pooled_candidates': 3, 'any_eligible': 4,
            'pooled_shortfall': 1, 'gap_outside_pool_with_same_seats': 1,
        })
        self.assertIsNone(candidate_ceiling(lists, plan, {}, None)['pooled_shortfall'])

    def test_full_boundary_tie_counts_shared_orders_only_once_even_across_a_zero_slot_day(self):
        day = pd.Timestamp('2018-04-06')
        approvals = pd.DataFrame({'order_id': [f'order-{i:02}' for i in range(21)],
                                  'prediction_time': [day] * 20 + [day + timedelta(days=1)]})
        outcomes = approvals.loc[[0, 1, 4, 20]].assign(delayed=[0, 1, 0, 1],
                                                       label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = '2018-04-09 09:00'
        outcomes[PROMISE] = '2018-04-08'
        result = compare_queues(approvals, outcomes, minutes=[540], schedule=[0] * 5)
        point = result['cutoffs'][0]
        coverage = point['coverage_by_group']
        self.assertEqual(coverage['both']['approvals'], 2)
        self.assertEqual(coverage['both']['known_on_time'], 1)
        self.assertEqual(coverage['neither']['approvals'], 19)
        self.assertEqual(coverage['neither']['at_or_after_handoff'], 1)
        self.assertEqual(sum(r['approvals'] for r in coverage.values()), 21)
        self.assertEqual(sum(r['outcome_unknown'] for r in coverage.values()), 17)
        self.assertEqual(point['rankings']['earliest_approval']['oldest_first']['reviewed'], 0)

    def test_queue_flow_keeps_late_orders_from_approval_days_with_no_slots(self):
        approvals = pd.DataFrame({'order_id': ['a'], 'prediction_time': [pd.Timestamp('2018-04-06')]})
        outcomes = approvals.assign(delayed=1, label_available_time=pd.Timestamp('2018-04-11'))
        outcomes[CARRIER] = '2018-04-09 09:00'
        outcomes[PROMISE] = '2018-04-08'
        for frame in (outcomes, outcomes.iloc[:0]):
            result = compare_queues(approvals, frame, minutes=(539, 540), schedule=[40] * 5)
            self.assertEqual(result['daily_slots'], 0)
            for point, status in zip(result['cutoffs'], ['before_handoff', 'at_or_after_handoff'], strict=True):
                for policies in point['rankings'].values():
                    for summary in policies.values():
                        flow = summary['known_late_flow']
                        self.assertEqual(flow['not_selected'][status], len(frame))
                        self.assertEqual(sum(sum(values.values()) for values in flow.values()), len(frame))
                        self.assertEqual(summary['reviewed'], 0)

    def test_equal_capacity_checks_each_order_without_changing_the_set_of_schedules(self):
        monday = date(2018, 4, 9)
        batches = {monday + timedelta(days=i): [(2, 1, 1)] for i in (1, 2, 3, 4, 7)}
        batches[monday] = [(3, 0, 0), (2, 1, 2), (1, 1, 1)]
        reference = compare_allocations(batch_work(batches), 2)
        result = compare_orders(batches, 2, reference)
        self.assertEqual(reference['allocations_checked'], 165)
        self.assertEqual(result['oldest_first']['loss_vs_flexible_review']['maximum_late_orders'], 2)
        self.assertEqual(result['newest_first']['loss_vs_flexible_review']['maximum_late_orders'], 0)
        self.assertEqual(result['round_robin_oldest_first']['loss_vs_flexible_review']['maximum_late_orders'], 1)
        self.assertEqual(result['round_robin_newest_first']['loss_vs_flexible_review']['maximum_late_orders'], 0)
        for row in result.values():
            self.assertEqual(row['uniform']['slots_processed'], reference['uniform']['slots_processed'])
            self.assertEqual(row['maxima']['slots_processed'], reference['maxima']['slots_processed'])
        batches[monday + timedelta(days=1)].append((1, 1, 1))
        with self.assertRaisesRegex(ValueError, 'fixed Monday'):
            compare_orders(batches, 2, reference)

    def test_independent_weekday_check_caps_before_grouping_and_excludes_handoff_ties(self):
        base = dict(order_purchase_timestamp='2018-04-05', order_status='delivered',
                    order_delivered_customer_date='2018-04-12', order_estimated_delivery_date='2018-04-08')
        friday = dict(base, order_approved_at='2018-04-06', order_delivered_carrier_date='2018-04-10')
        saturday = dict(base, order_approved_at='2018-04-07', order_delivered_carrier_date='2018-04-09 09:00:00')
        missing = dict(saturday, order_delivered_carrier_date='')
        unrelated = dict(friday, order_approved_at='2018-05-01')
        slots, confirmed, optimistic = review_work([friday] * 19 + [saturday] * 10 + [missing, unrelated])
        monday = date(2018, 4, 9)
        self.assertEqual(slots, {monday: 2})
        self.assertEqual(confirmed, {monday: 1})
        self.assertEqual(optimistic, {monday: 2})

    def test_weekday_slots_use_the_deferred_date_not_the_approval_date(self):
        fri, sat, mon = pd.to_datetime(['2018-03-30', '2018-03-31', '2018-04-02'])
        approvals = pd.DataFrame({'prediction_time': [fri] * 20 + [sat] * 10 + [mon] * 20})
        outcomes = pd.DataFrame({
            'prediction_time': [fri, fri, sat, mon, mon], 'delayed': [1] * 5,
            'label_available_time': pd.to_datetime(['2018-04-06'] * 5),
            CARRIER: ['2018-04-04 00:00:00', None, '2018-04-03 00:00:00',
                      '2018-04-05 00:00:00', '2018-04-03 09:00:00'],
            PROMISE: ['2018-04-02'] * 5,
        })
        plans = [[1, 0, 9, 9, 9], [3, 2, 0, 0, 0], [1, 0, 9, 9, 9], [1] * 5]
        report = summarize_handoff_budget(approvals, outcomes, minutes=(540,), weekday_slots=plans,
                                          review_limits=(1,))
        deferred = report['cutoffs'][0]['weekday_deferral']
        first, full, same = deferred['weekday_scenarios']
        self.assertEqual(first['slots_monday_to_friday'], plans[0])
        self.assertEqual(first['capacity_per_full_week'], 28)
        self.assertEqual(first['capacity_on_review_dates_with_slots'], 1)
        self.assertEqual(first['slots_over_limit'], 4)
        self.assertEqual(first['by_weekday']['mon'], {
            'limit': 1, 'review_dates_with_slots': 1, 'slots_due': 3, 'slots_over_limit': 2,
            'ceiling_loss_vs_unlimited_review': 1,
        })
        self.assertEqual(first['by_weekday']['tue']['slots_due'], 2)
        self.assertEqual(first['by_weekday']['wed']['review_dates_with_slots'], 0)
        self.assertEqual(full['maximum_late_orders'], 3)
        self.assertEqual(full['maximum_if_missing_handoffs_were_later'], 4)
        for key, value in deferred['review_limit_scenarios'][0].items():
            if key != 'slots_per_review_date':
                self.assertEqual(same[key], value)

    def test_round_robin_spends_one_slot_per_unfinished_batch_and_never_reuses_a_completed_batch(self):
        from itertools import product

        for slots in product(range(5), repeat=3):
            queue = [j for i in range(max(slots)) for j, n in enumerate(slots) if i < n]
            for limit in range(sum(slots) + 2):
                expected = [queue[:limit].count(i) for i in range(3)]
                self.assertEqual(review_allocations(slots, limit, rotate=True), expected)
        self.assertEqual(review_allocations([10**9, 1, 10**9], 10**9, rotate=True), [500000000, 1, 499999999])
        self.assertEqual(review_allocations([], 5, rotate=True), [])
        self.assertEqual(review_allocations([3, 5, 3], 6, rotate=False), [3, 3, 0])

    def test_review_order_spends_slots_before_looking_for_late_orders_inside_each_batch(self):
        fri, sat, sun, mon = pd.date_range('2018-03-30', periods=4)
        # Intentionally unsorted. Friday has the most slots but its only handoff ties the Monday review.
        approvals = pd.DataFrame({'prediction_time': [sat] * 20 + [mon] * 20 + [fri] * 30 + [sun] * 10})
        outcomes = pd.DataFrame({
            'prediction_time': [fri, sat, sat, sun, mon, mon], 'delayed': [1] * 6,
            'label_available_time': pd.to_datetime(['2018-04-06'] * 6),
            CARRIER: ['2018-04-02 09:00:00', None, '2018-04-03 00:00:00',
                      '2018-04-03 00:00:00', '2018-04-05 00:00:00', '2018-04-03 09:00:00'],
            PROMISE: ['2018-04-02'] * 6,
        })
        plans = [[2, 1, 0, 0, 0], [3, 0, 0, 0, 0], [6, 2, 0, 0, 0], [0] * 5]
        result = summarize_handoff_budget(approvals, outcomes, minutes=(540,), weekday_slots=plans)
        cases = result['cutoffs'][0]['weekday_deferral']['weekday_scenarios']
        first, second, full, none = [case['approval_day_order'] for case in cases]
        self.assertEqual(first['oldest_first'], {
            'slots_processed': 3, 'approval_days_skipped': 2, 'approval_days_partially_reviewed': 2,
            'maximum_late_orders': 1, 'maximum_if_missing_handoffs_were_later': 1,
            'shortfall_on_consistent_clocks': 1, 'optimistic_shortfall': 1,
        })
        self.assertEqual(first['newest_first']['maximum_late_orders'], 3)
        self.assertEqual(first['round_robin_oldest_first']['maximum_late_orders'], 2)
        self.assertEqual(first['round_robin_newest_first']['maximum_late_orders'], 3)
        self.assertEqual(first['round_robin_oldest_first']['approval_days_skipped'], 1)
        self.assertEqual(second['round_robin_oldest_first']['approval_days_skipped'], 1)
        self.assertEqual(second['round_robin_oldest_first']['maximum_late_orders'], 2)
        self.assertEqual(second['round_robin_oldest_first'], second['round_robin_newest_first'])
        self.assertEqual(first['newest_first']['shortfall_on_consistent_clocks'], 0)
        self.assertEqual(second['newest_first']['maximum_late_orders'], 2)
        self.assertEqual(second['newest_first']['maximum_if_missing_handoffs_were_later'], 3)
        self.assertEqual(full['oldest_first'], full['newest_first'])
        self.assertEqual(none['oldest_first']['approval_days_skipped'], 4)
        for case in cases:
            for order in case['approval_day_order'].values():
                self.assertEqual(order['slots_processed'], case['slots_processed'])
                self.assertLessEqual(order['maximum_late_orders'], case['maximum_late_orders'])

    def test_weekday_slots_require_offsets_and_five_nonnegative_integer_caps(self):
        for minutes, plan in ((None, [1] * 5), ((0,), [1] * 4), ((0,), [1] * 6),
                              ((0,), [0, 0, 0, 0, -1]), ((0,), [True] * 5), ((0,), [1.5] * 5)):
            with self.subTest(plan=plan), self.assertRaisesRegex(ValueError, 'five nonnegative'):
                summarize_handoff_budget(None, None, minutes=minutes, weekday_slots=[plan])

    def test_review_order_threshold_can_require_passing_slots_without_late_orders(self):
        monday = date(2018, 4, 9)
        slots = {monday: 6}
        batches = [(monday, 3, 0, 0), (monday, 2, 1, 2), (monday, 1, 1, 1)]
        for sequence, rotate, known, possible in (
                (batches, False, 6, 5), (batches[::-1], False, 2, 2),
                (batches, True, 3, 3), (batches[::-1], True, 2, 2)):
            targets = ordered_targets(slots, sequence, 2, rotate=rotate)
            for key, expected in (('consistent_clocks', known), ('missing_clocks_at_delivery', possible)):
                self.assertEqual(targets[key], {
                    'status': 'reachable', 'minimum_slots_per_review_date': expected,
                    'ceiling_at_minimum': 2, 'ceiling_with_one_fewer': 1,
                })
        mixed = ordered_targets(slots, batches, 3)
        self.assertEqual(mixed['consistent_clocks'], {'status': 'insufficient_even_without_limit'})
        self.assertEqual(mixed['missing_clocks_at_delivery']['minimum_slots_per_review_date'], 6)
        self.assertEqual(ordered_targets({}, [], 0)['consistent_clocks'], {'status': 'no_known_late'})
        self.assertEqual(ordered_targets({}, [], 1)['consistent_clocks'], {'status': 'insufficient_even_without_limit'})

    def test_review_limit_requires_enough_slots_on_the_dates_with_opportunities(self):
        self.assertEqual(minimum_review_limit({}, 0), {'status': 'no_known_late'})
        self.assertEqual(minimum_review_limit({}, 1), {'status': 'insufficient_even_without_limit'})
        dates = {'mon': 12, 'tue': 1, 'wed': 4}
        self.assertEqual(minimum_review_limit(dates, 1), {
            'status': 'reachable', 'minimum_slots_per_review_date': 1,
            'ceiling_at_minimum': 3, 'ceiling_with_one_fewer': 0,
        })
        self.assertEqual(minimum_review_limit(dates, 8), {
            'status': 'reachable', 'minimum_slots_per_review_date': 4,
            'ceiling_at_minimum': 9, 'ceiling_with_one_fewer': 7,
        })
        self.assertEqual(minimum_review_limit(dates, 17)['minimum_slots_per_review_date'], 12)

    def test_review_limit_does_not_transfer_spare_capacity_or_infer_a_target_without_late_orders(self):
        mon, tue = pd.to_datetime(['2018-04-02', '2018-04-03'])
        approvals = pd.DataFrame({'prediction_time': [mon] * 40 + [tue] * 10})
        outcomes = pd.DataFrame({
            'prediction_time': [mon, tue], 'delayed': [0, 0], 'label_available_time': [mon, tue],
            CARRIER: [mon, tue], PROMISE: [mon, tue],
        })
        result = summarize_handoff_budget(approvals, outcomes, minutes=(0,), review_limits=(3,))
        row = result['cutoffs'][0]['weekday_deferral']['review_limit_scenarios'][0]
        self.assertEqual((row['slots_processed'], row['slots_over_limit']), (4, 1))
        self.assertIsNone(row['shortfall_on_consistent_clocks'])
        self.assertIsNone(row['optimistic_shortfall'])
        for minutes, limit in ((None, 1), ((0,), -1), ((0,), 0.5), ((0,), True)):
            with self.assertRaisesRegex(ValueError, 'nonnegative integer'):
                summarize_handoff_budget(approvals, outcomes, minutes=minutes, review_limits=(limit,))

    def test_review_load_keeps_tied_peak_dates_and_excludes_zero_slot_days(self):
        days = pd.to_datetime(['2017-12-29', '2017-12-30', '2018-01-02', '2018-01-03'])
        approvals = pd.DataFrame({'prediction_time': days.repeat([19, 9, 10, 9])})
        outcomes = pd.DataFrame({
            'prediction_time': days, 'delayed': [0] * 4, 'label_available_time': days,
            CARRIER: days, PROMISE: days,
        })
        def load(rows):
            point = summarize_handoff_budget(rows, outcomes, minutes=(0,))['cutoffs'][0]
            return point['weekday_deferral']['review_load']

        self.assertEqual(load(approvals), {
            'review_dates_with_slots': 2, 'dates_combining_approval_days': 0,
            'daily_slots_before_deferral_peak': 1, 'daily_slots_after_deferral_peak': 1,
            'peak_review_dates': ['2018-01-01', '2018-01-03'], 'slots_reviewed_after_approval_month': 1,
        })
        empty = load(approvals.iloc[:9])
        self.assertEqual(empty['peak_review_dates'], [])
        self.assertEqual(empty['daily_slots_after_deferral_peak'], 0)

    def test_fixed_midnight_lists_cannot_replace_orders_on_another_day(self):
        first, second, third = pd.to_datetime(['2018-02-01', '2018-02-02', '2018-02-03'])
        approvals = pd.DataFrame({'prediction_time': [first] * 10 + [second] * 20 + [third] * 9})
        outcomes = pd.DataFrame({
            'prediction_time': [first] * 3 + [second] * 2 + [third],
            'delayed': [1] * 6,
            'label_available_time': [pd.Timestamp('2018-02-05')] * 6,
            CARRIER: ['2018-02-02 01:00:00', '2018-02-02 02:00:00', '2018-02-02 03:00:00',
                      '2018-02-03 00:05:00', None, '2018-02-04 03:00:00'],
            PROMISE: ['2018-02-04'] * 6,
        })
        # No zero-minute sample requested. Day two's single confirmed selection has expired.
        result = summarize_handoff_budget(approvals, outcomes, minutes=(60,))
        point = result['cutoffs'][0]
        self.assertEqual(point['fixed_midnight_selection'], {
            'selected_at_midnight': 2, 'minimum_still_before_handoff': 0, 'maximum_still_before_handoff': 1,
            'minimum_lost': 1, 'maximum_lost': 2, 'days_where_selection_matters': 1,
        })
        self.assertEqual(point['carrier_clock_sensitivity']['additional_slots_with_missing_clocks'], 1)
        windows = result['target_30_percent_window']
        self.assertEqual(windows['earliest_fixed_selection']['first_below_after_seconds'], 300)
        self.assertEqual(windows['consistent_clocks']['first_below_after_seconds'], 300)
        no_late = summarize_handoff_budget(approvals, outcomes.assign(delayed=0), minutes=(60,))
        self.assertEqual(set(no_late['cutoffs'][0]['fixed_midnight_selection'].values()), {0})

    def test_minute_handoff_offsets_exclude_the_cutoff_and_keep_the_daily_cap(self):
        approval = pd.Timestamp('2018-02-01 01:00:00')
        approvals = pd.DataFrame({'prediction_time': [approval] * 20})
        outcomes = pd.DataFrame({
            'prediction_time': [approval] * 3, 'delayed': [1] * 3,
            'label_available_time': [pd.Timestamp('2018-02-03')] * 3,
            CARRIER: ['2018-02-02 00:15:00', '2018-02-02 00:15:01', '2018-02-02 00:30:01'],
            PROMISE: ['2018-02-02'] * 3,
        })
        report = summarize_handoff_budget(approvals, outcomes, minutes=(0, 15, 30))
        self.assertEqual(report['daily_slots'], 2)
        fields = ('minutes_after_approval_day_end', 'late_orders_before_observed_carrier_handoff',
                  'maximum_late_orders_with_daily_slots')
        points = [tuple(row[key] for key in fields) for row in report['cutoffs']]
        self.assertEqual(points, [(0, 3, 2), (15, 2, 2), (30, 1, 1)])
        fixed = [row['fixed_midnight_selection'] for row in report['cutoffs']]
        self.assertEqual([row['minimum_still_before_handoff'] for row in fixed], [2, 1, 0])
        self.assertEqual([row['maximum_still_before_handoff'] for row in fixed], [2, 2, 1])
        self.assertEqual([row['days_where_selection_matters'] for row in fixed], [0, 1, 1])
        windows = report['target_30_percent_window']
        self.assertEqual(windows['earliest_fixed_selection']['first_below_after_seconds'], 901)
        self.assertEqual(windows['consistent_clocks']['first_below_after_seconds'], 1801)
        timing = report['ceiling_loss_times']
        self.assertEqual(timing['midnight_ceiling'], 2)
        self.assertEqual(timing['thresholds'][0], {
            'percent_of_midnight_ceiling': 100, 'first_below_after_seconds': 901,
            'immediately_before': 2, 'at_handoff': 1,
        })
        self.assertEqual(timing['thresholds'][-1]['first_below_after_seconds'], 1801)

    def test_simultaneous_ceiling_losses_and_zero_initial_capacity(self):
        first, second = pd.date_range('2018-02-01 01:00', periods=2)
        approvals = pd.DataFrame({'prediction_time': [first] * 10 + [second] * 20})
        outcomes = pd.DataFrame({
            'prediction_time': [first, first, second, second, second], 'delayed': [1] * 5,
            'label_available_time': [pd.Timestamp('2018-02-04')] * 5,
            CARRIER: ['2018-02-02 00:00:00', '2018-02-02 00:01:00', None,
                      '2018-02-03 00:01:00', '2018-02-03 00:02:00'],
            PROMISE: ['2018-02-02'] * 5,
        })
        timing = summarize_handoff_budget(approvals, outcomes, minutes=(15,))['ceiling_loss_times']
        self.assertEqual(timing['midnight_ceiling'], 3)
        for threshold in timing['thresholds']:
            self.assertEqual(threshold['first_below_after_seconds'], 60)
            self.assertEqual((threshold['immediately_before'], threshold['at_handoff']), (3, 1))
        target = summarize_handoff_budget(approvals, outcomes, minutes=(15,))['target_30_percent_window']
        self.assertEqual(target['required_hits'], 2)
        self.assertEqual(target['consistent_clocks'], {
            'status': 'possible_at_midnight', 'midnight_ceiling': 3,
            'first_below_after_seconds': 60, 'immediately_before': 3, 'at_handoff': 1,
        })
        self.assertEqual(target['missing_clocks_at_delivery']['first_below_after_seconds'], 120)
        self.assertEqual(target['earliest_fixed_selection'], target['consistent_clocks'])
        tiny = approvals.iloc[[0, -1]]
        empty = summarize_handoff_budget(tiny, outcomes, minutes=(0,))['ceiling_loss_times']
        self.assertEqual(empty, {'midnight_ceiling': 0, 'thresholds': []})
        for case in ('consistent_clocks', 'earliest_fixed_selection', 'missing_clocks_at_delivery'):
            short = summarize_handoff_budget(tiny, outcomes, minutes=(0,))['target_30_percent_window'][case]
            self.assertEqual(short, {'status': 'below_at_midnight', 'midnight_ceiling': 0, 'shortfall': 2})
            none = summarize_handoff_budget(approvals, outcomes.assign(delayed=0), minutes=(0,))
            self.assertEqual(none['target_30_percent_window'][case], {'status': 'no_late_orders', 'midnight_ceiling': 0})

    def test_missing_carrier_clocks_use_only_remaining_daily_slots_before_delivery(self):
        first, second, third = pd.date_range('2018-02-01 01:00', periods=3)
        approvals = pd.DataFrame({'prediction_time': [first] * 10 + [second] * 20 + [third] * 9})
        outcomes = pd.DataFrame({
            'prediction_time': [first, first, second, second, third],
            'delayed': [1] * 5,
            'label_available_time': pd.to_datetime(['2018-02-02 00:30:00', '2018-02-02 00:45:00',
                                                    '2018-02-03 00:15:00', '2018-02-03 00:30:00',
                                                    '2018-02-04 00:45:00']),
            CARRIER: ['2018-02-02 00:14:00', None, '2018-02-01 09:00:00', '2018-02-03 01:30:00', None],
            PROMISE: ['2018-02-01'] * 2 + ['2018-02-02'] * 2 + ['2018-02-03'],
        })
        points = summarize_handoff_budget(approvals, outcomes, minutes=(0, 15, 30))['cutoffs']
        sensitivity = [point['carrier_clock_sensitivity'] for point in points]
        self.assertEqual([row['undelivered_late_orders_without_consistent_clock'] for row in sensitivity], [4, 3, 2])
        self.assertEqual([row['maximum_if_missing_handoffs_were_later'] for row in sensitivity], [3, 2, 1])
        self.assertEqual([row['additional_slots_with_missing_clocks'] for row in sensitivity], [2, 2, 1])
        self.assertEqual([row['days_with_higher_ceiling'] for row in sensitivity], [1, 2, 1])
        published = summarize_handoff_budget(approvals, outcomes)
        self.assertNotIn('target_30_percent_window', published)
        target = summarize_handoff_budget(approvals, outcomes, minutes=(0,))['target_30_percent_window']
        self.assertEqual(target['consistent_clocks'], {
            'status': 'below_at_midnight', 'midnight_ceiling': 1, 'shortfall': 1,
        })
        self.assertEqual(target['missing_clocks_at_delivery'], {
            'status': 'possible_at_midnight', 'midnight_ceiling': 3,
            'first_below_after_seconds': 1800, 'immediately_before': 2, 'at_handoff': 1,
        })
        self.assertNotIn('ceiling_loss_times', published)
        self.assertNotIn('carrier_clock_sensitivity', published['cutoffs'][0])
        self.assertNotIn('fixed_midnight_selection', published['cutoffs'][0])

if __name__ == '__main__':
    unittest.main()
