from datetime import date, datetime, timedelta
import unittest

from scripts.compare_olist_review_queues import review_plan, reviewed_orders
from scripts.compare_olist_weighted_capacity import RANK_LABELS, across_months, compare_grid, markdown, prefixes, summarize


class TestWeightedCapacity(unittest.TestCase):
    def setUp(self):
        fri = date(2018, 4, 6)
        self.batches = {fri: ('a', 'b', 'c', 'd'), fri + timedelta(days=1): ('e', 'f'),
                        fri + timedelta(days=2): ('g',), fri + timedelta(days=3): ('h',)}
        self.monday = datetime(2018, 4, 9)
        self.handoffs = {'a': self.monday, 'b': self.monday + timedelta(hours=9),
                         'c': self.monday + timedelta(hours=11), 'e': self.monday + timedelta(hours=10),
                         'h': self.monday + timedelta(days=1, hours=11)}

    def test_weekend_queues_and_tied_weighted_priorities(self):
        first, second = prefixes(dict(reversed(self.batches.items())))
        self.assertEqual(first, (self.monday, list('abcdefg'), list('abecdfg')))
        self.assertEqual(second, (self.monday + timedelta(days=1), ['h'], ['h']))

    def test_paired_sweep_matches_individual_daily_plans_at_every_prefix_and_boundary(self):
        grid = compare_grid(self.batches, self.handoffs, hours=(9, 10, 11), limit=9)
        self.assertEqual(len(grid), 27)
        for case in grid:
            cap, minute = case['capacity'], 60 * case['hour']
            hits = []
            for key, order in [('baseline', 'oldest_first'), ('weighted', 'weighted_oldest_first')]:
                plan = review_plan(self.batches, minute, (cap,) * 5, order)
                selected = reviewed_orders(self.batches, plan)
                timely = {item for item, review in selected.items() if self.handoffs.get(item, review) > review}
                self.assertEqual(case['reviewed'], len(selected))
                self.assertEqual(case[key], len(timely))
                hits.append(timely)
            self.assertEqual(case['gained'], len(hits[1] - hits[0]))
            self.assertEqual(case['lost'], len(hits[0] - hits[1]))
        self.assertEqual(grid[2]['delta'], 0)
        self.assertEqual(grid[11]['delta'], -1)
        self.assertEqual(grid[20]['delta'], 0)
        totals = summarize(grid)
        self.assertEqual(totals['declined'] + totals['improved'] + totals['tied'], 27)
        self.assertLess(totals['unchanged_lists'], totals['tied'])

    def test_absent_handoffs_and_no_seats_do_not_manufacture_hits(self):
        empty = summarize(compare_grid({}, {}))
        self.assertEqual((empty['cases'], empty['unchanged_lists'], empty['tied']), (900, 900, 900))
        self.assertEqual((empty['minimum_delta'], empty['maximum_delta']), (0, 0))
        unknown = summarize(compare_grid(self.batches, {}, hours=(9,), limit=3))
        self.assertEqual((unknown['tied'], unknown['unchanged_lists']), (3, 2))

    def test_monthly_comparison_distinguishes_flat_cases_from_offsetting_changes(self):
        months = {}
        for m, deltas in enumerate([[1, 0, 0, 1], [1, 1, 0, -1], [2, 0, 0, 0]]):
            rows = [dict(hour=9, capacity=i, delta=v) for i, v in enumerate(deltas, 1)]
            months[m] = {'rank': {'by_time_and_capacity': rows}}
        self.assertEqual(across_months(months, 'rank'), {
            'improved_every_month': 1, 'improved_or_tied': 1, 'tied_every_month': 1, 'declined_at_least_once': 1})
        rows[0]['hour'] = 10
        with self.assertRaisesRegex(ValueError, 'differ across months'):
            across_months(months, 'rank')

    def test_hourly_table_uses_the_same_capacity_for_all_hours(self):
        rows = compare_grid({}, {})
        for row in rows:
            row['delta'] = row['hour'] - 12 if row['capacity'] == 40 else 0
        data = {key: {'summary': summarize(rows), 'by_time_and_capacity': rows} for key in RANK_LABELS}
        months = {'one': data, 'two': data}
        text = markdown({'months': months, 'totals': data,
                         'across_months': {key: across_months(months, key) for key in RANK_LABELS}})
        self.assertIn('| 等最久 | -3 | -2 | -1 | +0 | +1 | +2 | +3 | +4 | +5 |', text)
