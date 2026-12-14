import json
from unittest import TestCase
from unittest.mock import patch

from scripts import benchmark_local_recommendation_api as benchmark


class BenchmarkTests(TestCase):
    def test_empty_run_is_not_a_successful_check(self):
        with self.assertRaises(ValueError):
            benchmark.verify({'rounds_per_mode': 3, 'warm_cycles_per_round': 10, 'modes': {}})

    def test_nearest_rank_performance_summary(self):
        self.assertEqual(benchmark.distribution([30, 10, 20]),
                         {'n': 3, 'min_ms': 10, 'p50_ms': 20, 'p95_ms': 30, 'max_ms': 30})
        self.assertEqual(benchmark.distribution(range(1, 21))['p95_ms'], 19)
        self.assertIsNone(benchmark.distribution([])['p50_ms'])

    def test_joint_cold_latency_pairs_the_first_requests_within_each_process(self):
        report = json.loads((benchmark.ROOT / 'reports/mainline/local_recommendation_api_latency_20261201.json').read_bytes())
        result = benchmark.compare(report, report)['modes']['training']
        times = [sum((row['cold_ms']['cart_paired'], row['cold_ms']['popular_browse']))
                 for row in report['modes']['training']['cold_rounds']]
        self.assertEqual(result['before'], benchmark.distribution(times))
        self.assertEqual(result['p50_reduction_percent'], 0)

    def test_correctness_is_checked_before_counting_a_latency_sample(self):
        samples = []
        plan = benchmark.requests_for('public_demo')
        self.assertEqual(len(plan), 10)
        correct = plan['cart_paired']
        self.assertEqual((len(correct.expected['recommendations']), correct.expected['item_id']), (10, 'pub-A'))
        missing = plan['lookup_missing_expected_404']
        replies = [(0.7, 200, {}), (0.8, 503, missing.expected), (0.85, 404, {'detail': 'Not Found'}),
                   (0.87, 404, []), (0.9, 404, missing.expected), (1.1, 404, correct.expected),
                   (1.2, 200, correct.expected), TimeoutError('test')]
        with patch.object(benchmark, 'fetch', side_effect=replies):
            cases = [(correct, 1), (missing, 1), (missing, 1), (missing, 1),
                     (missing, 0), (correct, 1), (correct, 0), (correct, 1)]
            for request, failed in cases:
                self.assertEqual(benchmark.measure(0, request, samples), failed)
        self.assertEqual(samples, [0.9, 1.2])
