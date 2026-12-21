from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
import json
from threading import Barrier, get_ident
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import benchmark_local_recommendation_api as benchmark
from scripts import benchmark_rebuilt_browse_cache as browse_cache


class BrowseWorkloadTests(TestCase):
    def test_catalog_check_keeps_only_counts_and_ordered_digest(self):
        def recommend(item):
            if item == "outside":
                raise KeyError(item)
            return {"item_id": item, "positive_candidates": int(item),
                    "recommendations": [{"rank": i, "item_id": "private-id"} for i in range(1, 11)]}

        original, candidate = Mock(), Mock()
        original.recommend.side_effect = candidate.recommend.side_effect = recommend
        report = browse_cache.compare_catalog(original, candidate, iter(["0", "2", "10"]), ["outside"])
        self.assertEqual((report["products"], report["seats"], report["positive_candidates"]), (3, 30, 12))
        self.assertEqual([report[key] for key in ("popular_only", "partial_fill", "all_paired", "outside_browse")],
                         [1, 1, 1, 1])
        self.assertNotIn("private-id", json.dumps(report))
        changed = browse_cache.compare_catalog(original, candidate, ["2", "0", "10"], [])
        self.assertNotEqual(report["rankings_sha256"], changed["rankings_sha256"])

    def test_catalog_verifier_rejects_mismatches_before_publishing(self):
        original, candidate = Mock(), Mock()
        original.recommend.return_value = {"positive_candidates": 1, "recommendations": []}
        candidate.recommend.return_value = {"positive_candidates": 2, "recommendations": []}
        with self.assertRaisesRegex(ValueError, "position 1"):
            browse_cache.compare_catalog(original, candidate, ["8"], [])
        original.recommend.side_effect = KeyError("outside")
        with self.assertRaisesRegex(ValueError, "outside the browse catalog"):
            browse_cache.compare_catalog(original, candidate, [], ["outside"])
        candidate.recommend.side_effect = KeyError("another key")
        with self.assertRaises(KeyError):
            browse_cache.compare_catalog(original, candidate, [], ["outside"])

    def test_reference_digest_keeps_schedule_order_and_ranks_but_ignores_field_order(self):
        items = {"2": {"rank": 1, "item_id": "3"}, "1": {"rank": 2, "item_id": "4"}}
        digest = browse_cache.reference_digest(items)
        items["2"] = {"item_id": "3", "rank": 1}
        self.assertEqual(browse_cache.reference_digest(items), digest)
        self.assertNotEqual(browse_cache.reference_digest(dict(reversed(list(items.items())))), digest)
        items["2"]["rank"] = 2
        self.assertNotEqual(browse_cache.reference_digest(items), digest)

    def test_browse_benchmark_refuses_changes_to_reference_or_index_reader(self):
        for cause in ("rank", "code"):
            with self.subTest(cause=cause):
                expected = {str(i): {"rank": 1} for i in range(40)}
                before = browse_cache.source_hashes()
                after = before.copy()
                if cause == "code":
                    after["api/rebuilt_index.py"] = "changed"

                def measure(sequence, reference, **options):
                    if cause == "rank":
                        reference["2"]["rank"] = 3
                    return [1.0] * len(sequence)

                with (patch("api.rebuilt_index.load") as load,
                      patch.object(browse_cache, "source_hashes", side_effect=[before, after]),
                      patch.object(browse_cache, "reference", return_value=expected) as rankings,
                      patch.object(browse_cache, "run_schedule", side_effect=measure)):
                    with self.assertRaisesRegex(ValueError, "changed during the run"):
                        browse_cache.benchmark(1)
                rankings.assert_called_once_with(load.return_value.browse)

    def test_synchronized_cold_batches_have_equal_size_and_no_cross_batch_repeats(self):
        items = [str(i) for i in range(1022)]
        plan = browse_cache.synchronized_schedules(items, 0)
        self.assertEqual(plan, browse_cache.synchronized_schedules(items, 0))
        self.assertNotEqual(plan, browse_cache.synchronized_schedules(items, 1))
        self.assertEqual(len(plan["distinct"]), 1020)
        self.assertEqual(len(set(plan["distinct"])), 1020)
        self.assertEqual(len(plan["same_item"]), 1020)
        for offset in range(0, 1020, 4):
            self.assertEqual(plan["same_item"][offset:offset + 4], [plan["distinct"][offset]] * 4)
        with self.assertRaisesRegex(ValueError, "Not enough"):
            browse_cache.synchronized_schedules(["0"], 0)
        with self.assertRaisesRegex(ValueError, "complete synchronized"):
            browse_cache.run_schedule(["0"] * 5, {}, synchronized=True)

    def test_synchronized_clients_warm_individually_and_abort_on_a_bad_peer(self):
        items = [str(i) for i in range(12)]
        expected = {item: {"item": item} for item in items}
        calls = []

        def fetch(connection, path):
            if path.startswith("/api/popular-products"):
                return 77, 200, {}
            item = path.split("/")[-1]
            calls.append(item)
            return 1.5, 200, expected[item]

        with (patch.object(browse_cache, "server", side_effect=lambda *_: nullcontext((0, 1))),
              patch.object(browse_cache, "fetch", return_value=(1, 200, {})),
              patch.object(browse_cache, "WarmConnection", side_effect=lambda *_a, **_kw: Mock(opened=1)),
              patch.object(browse_cache, "fetch_on", side_effect=fetch) as request):
            sequence = browse_cache.synchronized_schedules(items, 0)["same_item"]
            self.assertEqual(browse_cache.run_schedule(sequence, expected, synchronized=True), [1.5] * 12)
            self.assertEqual(calls, sequence)
            self.assertEqual(request.call_count, 16)
            request.side_effect = lambda conn, path: (1, 200, {} if path.endswith("/2") else fetch(conn, path)[2])
            with self.assertRaisesRegex(ValueError, "differs from the frozen model"):
                browse_cache.run_schedule(items, expected, synchronized=True)
            request.side_effect = None
            request.return_value = (1, 503, {})
            with self.assertRaisesRegex(ValueError, "warm up"):
                browse_cache.run_schedule(items, expected, synchronized=True)

    def test_pattern_counts_and_order_are_reproducible(self):
        items = [str(i) for i in range(1022)]
        patterns = browse_cache.schedules(items, 0)
        self.assertEqual(patterns, browse_cache.schedules(items, 0))
        self.assertNotEqual(patterns, browse_cache.schedules(items, 1))
        self.assertCountEqual(patterns["distinct"], items)
        self.assertEqual(patterns["twice"], patterns["distinct"] * 2)
        mixed = patterns["concentrated"]
        self.assertEqual(len(mixed), 4950)
        self.assertCountEqual([item for item in mixed if int(item) >= 32], items[32:])

    def test_direct_reference_deduplicates_items_and_drops_extra_model_fields(self):
        model = Mock()
        model.search.return_value = [{"item_id": str(i), "views": i} for i in range(40)]
        model.recommend.return_value = {"recommendations": [
            {"item_id": "7", "rank": 1, "source": "popularity", "views": 999},
        ]}
        expected = browse_cache.reference(model)
        self.assertEqual(len(expected), 40)
        self.assertEqual(next(iter(expected)), "39")
        self.assertEqual(model.recommend.call_count, 40)
        self.assertEqual(expected["1"]["recommendations"], [{"item_id": "7", "rank": 1, "source": "popularity"}])

    def test_workload_rejects_changed_responses_and_reconnects(self):
        with (patch.object(browse_cache, "server", side_effect=lambda *_: nullcontext((0, 1))),
              patch.object(browse_cache, "fetch", return_value=(1.0, 200, {})),
              patch.object(browse_cache, "WarmConnection") as connection,
              patch.object(browse_cache, "fetch_on") as fetch):
            sequence, expected = ["7"] * 12, {"7": {"ok": True}}
            connection.side_effect = lambda *_args, **_kwargs: Mock(opened=1)
            fetch.return_value = (1.25, 200, expected["7"])
            self.assertEqual(browse_cache.run_schedule(sequence, expected), [1.25] * len(sequence))
            connection.side_effect = lambda *_args, **_kwargs: Mock(opened=2)
            with self.assertRaisesRegex(ValueError, "uninterrupted connection"):
                browse_cache.run_schedule(sequence, expected)
            fetch.return_value = (1.25, 200, {"different": True})
            with self.assertRaisesRegex(ValueError, "differs from the frozen model"):
                browse_cache.run_schedule(sequence, expected)


class BenchmarkTests(TestCase):
    def test_empty_run_is_not_a_successful_check(self):
        with self.assertRaises(ValueError):
            benchmark.verify({'rounds_per_mode': 3, 'warm_cycles_per_round': 10, 'modes': {}})

    def test_nearest_rank_performance_summary(self):
        self.assertEqual(benchmark.distribution([30, 10, 20]),
                         {'n': 3, 'min_ms': 10, 'p50_ms': 20, 'p95_ms': 30, 'max_ms': 30})
        self.assertEqual(benchmark.distribution(range(1, 21))['p95_ms'], 19)
        self.assertIsNone(benchmark.distribution([])['p50_ms'])

    def test_each_warm_client_runs_the_whole_plan_with_independent_errors(self):
        plan = benchmark.requests_for("public_demo")
        by_path = {request.path: request for request in plan.values()}
        clients = set()
        first_fetch = Barrier(3, timeout=5)

        def fetch(port, path):
            if get_ident() not in clients:
                clients.add(get_ident())
                if first_fetch.wait() == 0:
                    raise TimeoutError("one failed request")
            expected = by_path[path]
            return 1.5, expected.expected_status, expected.expected

        with patch.object(benchmark, "fetch", side_effect=fetch):
            batches = benchmark.warm_samples(0, plan, cycles=2, index=1, clients=3)
        self.assertEqual(len(clients), 3)
        self.assertEqual(sum((counts for _, missed, _ in batches for counts in missed.values()), Counter()), {"timeout": 1})
        for values, missed, opened in batches:
            self.assertIsNone(opened)
            for name in plan:
                self.assertEqual(len(values[name]) + missed[name].total(), 2)

    def test_warm_counts_scale_but_cold_samples_and_old_reports_are_unchanged(self):
        def measure(port, request, samples, reasons, connection=None):
            samples.append(3.5)
            return 0

        with (patch.object(benchmark, "server", side_effect=lambda *_: nullcontext((0, 15.0))),
              patch.object(benchmark, "measure", side_effect=measure), patch("builtins.print")):
            data = benchmark.collect("public_demo", 3, 2, warm_clients=4)
        report = {"rounds_per_mode": 3, "warm_cycles_per_round": 2, "warm_clients": 4, "modes": {"public_demo": data}}
        benchmark.verify(report)
        self.assertEqual({row["n"] for row in data["warm"].values()}, {24})
        self.assertEqual({row["n"] for row in data["cold"].values()}, {3})
        legacy = deepcopy(report)
        del legacy["warm_clients"]
        with self.assertRaisesRegex(ValueError, "incomplete measurements"):
            benchmark.verify(legacy)
        for row in legacy["modes"]["public_demo"]["warm"].values():
            row["n"] = 6
        benchmark.verify(legacy)
        with self.assertRaisesRegex(ValueError, "client counts"):
            benchmark.compare(legacy, report)
        for invalid in (0, 9, 1.5, True):
            with self.assertRaisesRegex(ValueError, "warm clients"):
                benchmark.verify(dict(report, warm_clients=invalid))
        data["warm"]["popular_browse"]["unexpected_failures"] = 1
        with self.assertRaisesRegex(ValueError, "failed checks"):
            benchmark.verify(report)

    def test_keep_alive_uses_a_separate_connection_per_client_and_closes_it(self):
        clients = []

        def create(*args, **kwargs):
            connection = Mock(opened=1)
            clients.append(connection)
            return connection

        request = benchmark.Request("/example", {"ok": True})
        with (patch.object(benchmark, "WarmConnection", side_effect=create),
              patch.object(benchmark, "fetch_on", return_value=(1.0, 200, request.expected)) as fetch):
            batches = benchmark.warm_samples(0, {"example": request}, 5, 0, 3, keep_alive=True)
        self.assertEqual(len(clients), 3)
        self.assertEqual(Counter(call.args[0] for call in fetch.call_args_list), Counter({c: 5 for c in clients}))
        for connection in clients:
            connection.close.assert_called_once()
        self.assertEqual([opened for _, _, opened in batches], [1, 1, 1])

    def test_keep_alive_records_a_transport_failure_without_retrying_the_request(self):
        connection = Mock()
        connection.getresponse.side_effect = TimeoutError
        reasons = Counter()
        failed = benchmark.measure(0, benchmark.Request("/example", {}), [], reasons, connection)
        self.assertEqual((failed, reasons), (1, {"timeout": 1}))
        connection.request.assert_called_once_with("GET", "/example")
        connection.close.assert_called_once()

    def test_only_compare_like_connection_modes_and_verify_per_client_counts(self):
        old = json.loads((benchmark.ROOT / 'reports/mainline/local_recommendation_api_latency_20261201.json').read_bytes())
        current = deepcopy(old)
        current["keep_alive"] = True
        for mode in current["modes"].values():
            mode["warm_connections_opened"] = [[1] for _ in range(current["rounds_per_mode"])]
        benchmark.verify(current)
        with self.assertRaisesRegex(ValueError, "different connection modes"):
            benchmark.compare(old, current)
        for invalid in ([], [False], [1, 2], [0], [100000]):
            current["modes"]["training"]["warm_connections_opened"][0] = invalid
            with self.assertRaisesRegex(ValueError, "connection counts"):
                benchmark.verify(current)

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

    def test_diagnostic_counts_omit_payloads_and_local_error_messages(self):
        samples, reasons = [], Counter()
        request = benchmark.requests_for("public_demo")["cart_paired"]
        replies = [OSError(10048, "local path"), TimeoutError("local path"),
                   benchmark.HTTPException("local path"), ValueError("sensitive JSON"),
                   (8.0, 503, {}), (9.0, 200, {"private": "unexpected"})]
        with patch.object(benchmark, "fetch", side_effect=replies):
            for _ in replies:
                self.assertEqual(benchmark.measure(0, request, samples, reasons), 1)
        self.assertEqual(samples, [])
        self.assertEqual(reasons, {"connection_error_10048": 1, "timeout": 1, "http_protocol": 1,
                                   "invalid_json": 1, "unexpected_status_503": 1, "unexpected_content": 1})

    def test_saved_failures_distinguish_cold_and_concurrent_warm_errors(self):
        with (patch.object(benchmark, "server", side_effect=lambda *_: nullcontext((0, 15.0))),
              patch.object(benchmark, "fetch", side_effect=TimeoutError), patch("builtins.print")):
            data = benchmark.collect("public_demo", 3, 2, warm_clients=4)
        for phase, expected in (("cold", 3), ("warm", 24)):
            for row in data[phase].values():
                self.assertEqual(row["failure_reasons"], {"timeout": expected})
                self.assertEqual(row["unexpected_failures"], expected)
                self.assertEqual(row["n"], 0)
                self.assertIsNone(row["p95_ms"])
        with self.assertRaisesRegex(ValueError, "failed checks"):
            benchmark.verify({"rounds_per_mode": 3, "warm_cycles_per_round": 2, "warm_clients": 4,
                              "modes": {"public_demo": data}})
