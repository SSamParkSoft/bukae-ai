import asyncio
import logging
import threading
import subprocess
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch

try:
    from src.platform import temporal_worker
except ModuleNotFoundError:
    temporal_worker = None


@unittest.skipIf(temporal_worker is None, "temporalio dependency is not installed in the local test environment")
class TemporalWorkerTest(unittest.TestCase):
    def setUp(self):
        # Production mount validation is tested separately; worker lifecycle tests
        # must not create the production root on a developer machine.
        mount = patch.object(temporal_worker, "validate_video_transfer_storage")
        mount.start()
        self.addCleanup(mount.stop)
        reaper = patch.object(temporal_worker, "video_transfer_reaper_loop", new=AsyncMock())
        reaper.start()
        self.addCleanup(reaper.stop)

    def test_storage_validation_failure_prevents_readiness_and_client_start(self):
        with patch.object(temporal_worker.settings, "temporal_enabled", True), \
             patch.object(temporal_worker, "validate_video_transfer_storage", side_effect=RuntimeError("disk missing")), \
             patch.object(temporal_worker, "initialize_gemini_client") as initialize, \
             patch.object(temporal_worker, "start_metrics_server_once") as metrics, \
             patch.object(temporal_worker, "_run_temporal_worker_supervisor", new_callable=AsyncMock) as supervisor:
            with self.assertRaisesRegex(RuntimeError, "disk missing"):
                asyncio.run(temporal_worker.run_temporal_worker())
        initialize.assert_not_called()
        metrics.assert_not_called()
        supervisor.assert_not_awaited()

    def test_video_transfer_reaper_retries_every_sixty_seconds(self):
        # setUp mocks the background loop; exercise its original function here.
        original = self._video_reaper
        sleep = AsyncMock(side_effect=[None, None, asyncio.CancelledError()])
        with patch.object(temporal_worker.asyncio, "sleep", new=sleep), \
             patch.object(temporal_worker, "reap_video_transfer_slots", side_effect=[OSError("failed"), {"deleted": 1, "skipped": 1, "errors": 0}]) as reap:
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(original())
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [60, 60, 60])
        self.assertEqual(reap.call_count, 2)

    _video_reaper = staticmethod(temporal_worker.video_transfer_reaper_loop) if temporal_worker else None

    def test_configure_temporal_worker_logging_sets_root_level(self):
        root_logger = logging.getLogger()
        original_level = root_logger.level
        original_handlers = list(root_logger.handlers)

        try:
            root_logger.handlers = []
            with patch.object(temporal_worker.settings, "log_level", "DEBUG"):
                temporal_worker.configure_temporal_worker_logging()

            self.assertEqual(root_logger.level, logging.DEBUG)
        finally:
            root_logger.handlers = original_handlers
            root_logger.setLevel(original_level)

    @patch("src.platform.temporal_worker.Worker")
    @patch("src.platform.temporal_worker.Client.connect", new_callable=AsyncMock)
    def test_run_temporal_worker_connects_and_registers_worker(self, connect_mock, worker_cls):
        client = object()
        worker_instance = Mock()
        async def finish_worker():
            # Yield once so the background reaper starts before worker loss.
            loop = asyncio.get_running_loop()
            finished = loop.create_future()
            loop.call_soon(finished.set_result, None)
            await finished

        worker_instance.run = AsyncMock(side_effect=finish_worker)
        connect_mock.return_value = client
        worker_cls.return_value = worker_instance
        lifecycle: list[str] = []

        async def fake_reference_source_reaper_loop(*, logger):
            lifecycle.append("started")
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                lifecycle.append("cancelled")
                raise

        gemini_client = Mock()
        gemini_client.aio.aclose = AsyncMock()
        with patch("src.platform.benchmark.gemini_client.genai.Client", return_value=gemini_client), \
             patch.object(temporal_worker.settings, "temporal_enabled", True), \
             patch.object(temporal_worker.settings, "temporal_target_host", "127.0.0.1:7233"), \
             patch.object(temporal_worker.settings, "temporal_namespace", "default"), \
             patch.object(temporal_worker.settings, "temporal_max_concurrent_activities", 8), \
             patch.object(temporal_worker.settings, "temporal_max_concurrent_activity_task_polls", 4), \
             patch.object(temporal_worker.settings, "bukae_worker_thread_pool_max_workers", 2), \
             patch.object(
                 temporal_worker,
                 "reference_source_reaper_loop",
                 new=fake_reference_source_reaper_loop,
             ), \
             patch.object(temporal_worker.asyncio, "sleep", new=AsyncMock(side_effect=asyncio.CancelledError())):
            temporal_worker.configure_temporal_worker_logging()
            temporal_worker.logger.handlers = []
            with self.assertRaises(asyncio.CancelledError):
                self._run_async(temporal_worker.run_temporal_worker())

        connect_mock.assert_awaited_once_with("127.0.0.1:7233", namespace="default")
        worker_cls.assert_called_once()
        _, reference_worker_kwargs = worker_cls.call_args
        self.assertEqual(reference_worker_kwargs["task_queue"], "reference-intelligence-analysis")
        self.assertEqual(reference_worker_kwargs["workflows"], [])
        self.assertEqual(reference_worker_kwargs["max_concurrent_activities"], 8)
        self.assertEqual(reference_worker_kwargs["max_concurrent_activity_task_polls"], 4)
        self.assertEqual(
            [activity.__name__ for activity in reference_worker_kwargs["activities"]],
            ["fetch_reference_metadata", "cleanup_reference_prepared_source", "analyze_individual_reference", "analyze_reference_ideation"],
        )
        self.assertEqual(worker_instance.run.await_count, 1)
        self.assertEqual(lifecycle, ["started", "cancelled"])

    def test_gemini_initialization_failure_prevents_readiness_and_worker_start(self):
        with patch.object(temporal_worker.settings, "temporal_enabled", True), \
             patch.object(temporal_worker, "initialize_gemini_client", side_effect=RuntimeError("init failed")), \
             patch.object(temporal_worker, "_run_temporal_worker_supervisor", new_callable=AsyncMock) as supervisor, \
             patch.object(temporal_worker, "start_metrics_server_once") as metrics, \
             patch.object(temporal_worker, "set_worker_up") as worker_metric:
            with self.assertRaisesRegex(RuntimeError, "init failed"):
                asyncio.run(temporal_worker.run_temporal_worker())
        supervisor.assert_not_awaited()
        metrics.assert_not_called()
        self.assertNotIn(unittest.mock.call(True), worker_metric.call_args_list)

    def test_worker_keeps_gemini_client_across_temporal_reconnects(self):
        from src.platform.benchmark.gemini_client import get_gemini_client
        client = Mock()
        client.aio.aclose = AsyncMock()
        borrowed = []

        async def run_registered(temporal_client):
            borrowed.append(get_gemini_client())
            client.close.assert_not_called()
            raise RuntimeError("worker disconnected")

        async def background_loop(**kwargs):
            await asyncio.Future()

        with patch.object(temporal_worker.settings, "temporal_enabled", True), \
             patch.object(temporal_worker.settings, "source_auth_health_interval_seconds", 0), \
             patch("src.platform.benchmark.gemini_client.genai.Client", return_value=client) as factory, \
             patch.object(temporal_worker.Client, "connect", new=AsyncMock(return_value=object())), \
             patch.object(temporal_worker, "start_metrics_server_once", return_value=False), \
             patch.object(temporal_worker, "emit_source_auth_health_logs"), \
             patch.object(temporal_worker, "reference_source_reaper_loop", new=background_loop), \
             patch.object(temporal_worker, "_run_registered_workers", side_effect=run_registered), \
             patch.object(temporal_worker.asyncio, "sleep", new=AsyncMock(side_effect=[None, asyncio.CancelledError()])):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(temporal_worker.run_temporal_worker())
        self.assertEqual(borrowed, [client, client])
        factory.assert_called_once()
        client.close.assert_called_once()
        client.aio.aclose.assert_awaited_once()

    def test_worker_closes_initialized_client_when_startup_fails(self):
        client = Mock()
        client.aio.aclose = AsyncMock()
        with patch.object(temporal_worker.settings, "temporal_enabled", True), \
             patch("src.platform.benchmark.gemini_client.genai.Client", return_value=client), \
             patch.object(temporal_worker, "start_metrics_server_once", side_effect=RuntimeError("metrics failed")), \
             patch.object(temporal_worker, "_run_temporal_worker_supervisor", new_callable=AsyncMock) as supervisor:
            with self.assertRaisesRegex(RuntimeError, "metrics failed"):
                asyncio.run(temporal_worker.run_temporal_worker())
        supervisor.assert_not_awaited()
        client.close.assert_called_once()
        client.aio.aclose.assert_awaited_once()

    def test_repeated_cancellation_cannot_skip_worker_shutdown(self):
        from src.platform.benchmark.gemini_client import get_gemini_client
        lifecycle = []
        worker_tasks = []
        client = Mock()
        client.close.side_effect = lambda: lifecycle.append("sync closed")

        async def close_async():
            # Further cancellations must not interrupt async SDK resource closure.
            asyncio.get_running_loop().call_soon(worker_tasks[0].cancel)
            await asyncio.sleep(0)
            asyncio.get_running_loop().call_soon(worker_tasks[0].cancel)
            await asyncio.sleep(0)
            lifecycle.append("async closed")

        client.aio.aclose = AsyncMock(side_effect=close_async)

        async def supervisor():
            # Start actual reaper so shutdown has background work to gather.
            worker_tasks.append(asyncio.current_task())
            await asyncio.sleep(0)
            raise asyncio.CancelledError()

        def worker_metric(up):
            if not up:
                task = asyncio.current_task()
                asyncio.get_running_loop().call_soon(task.cancel)

        with patch.object(temporal_worker.settings, "temporal_enabled", True), \
             patch.object(temporal_worker.settings, "source_auth_health_interval_seconds", 0), \
             patch("src.platform.benchmark.gemini_client.genai.Client", return_value=client), \
             patch.object(temporal_worker, "start_metrics_server_once", return_value=False), \
             patch.object(temporal_worker, "emit_source_auth_health_logs"), \
             patch.object(temporal_worker, "reap_expired_reference_workdirs", return_value={}) as reaper, \
             patch.object(temporal_worker, "set_worker_up", side_effect=worker_metric), \
             patch.object(temporal_worker, "_run_temporal_worker_supervisor", side_effect=supervisor):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(temporal_worker.run_temporal_worker())
        reaper.assert_called_once()
        self.assertEqual(lifecycle, ["sync closed", "async closed"])
        with self.assertRaisesRegex(RuntimeError, "not initialized"):
            get_gemini_client()

    def test_worker_drains_outstanding_executor_call_before_closing_gemini(self):
        started, release = threading.Event(), threading.Event()
        lifecycle = []
        client = Mock()
        client.close.side_effect = lambda: lifecycle.append("sync closed")
        client.aio.aclose = AsyncMock(side_effect=lambda: lifecycle.append("async closed"))

        def outstanding_sdk_call():
            started.set()
            if not release.wait(5):
                raise RuntimeError("test call was not released")
            lifecycle.append("call finished")

        async def supervisor():
            task = asyncio.create_task(asyncio.to_thread(outstanding_sdk_call))
            while not started.is_set():
                await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise asyncio.CancelledError()

        async def scenario():
            worker_task = asyncio.create_task(temporal_worker.run_temporal_worker())
            while not started.is_set():
                await asyncio.sleep(0)
            # Shutdown must yield while draining, with resources still open.
            for _ in range(20):
                await asyncio.sleep(0)
            client.close.assert_not_called()
            client.aio.aclose.assert_not_awaited()
            self.assertFalse(worker_task.done())
            worker_task.cancel()
            await asyncio.sleep(0)
            worker_task.cancel()
            await asyncio.sleep(0)
            self.assertFalse(worker_task.done())
            client.close.assert_not_called()
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await worker_task

        try:
            with patch.object(temporal_worker.settings, "temporal_enabled", True), \
                 patch("src.platform.benchmark.gemini_client.genai.Client", return_value=client), \
                 patch.object(temporal_worker, "start_metrics_server_once", return_value=False), \
                 patch.object(temporal_worker, "emit_source_auth_health_logs"), \
                 patch.object(temporal_worker, "_run_temporal_worker_supervisor", side_effect=supervisor):
                asyncio.run(scenario())
        finally:
            release.set()
        self.assertEqual(lifecycle, ["call finished", "sync closed", "async closed"])

    def test_worker_import_does_not_load_retired_execution_modules(self):
        result = subprocess.run(
            [sys.executable, "-c", "\n".join([
                "import sys",
                "import src.platform.temporal_worker",
                "retired = ('src.platform.workflows.project_workflow', "
                "'src.platform.activities.planning_activities', "
                "'src.platform.activities.generation_activities', "
                "'src.platform.runtime_entrypoints', "
                "'src.platform.planning.planning_llm_engine', "
                "'src.platform.generation.generation_runtime')",
                "assert not [name for name in retired if name in sys.modules], "
                "[name for name in retired if name in sys.modules]",
            ])],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_supervisor_uses_capped_backoff_without_exception_text(self):
        connect_mock = AsyncMock(side_effect=RuntimeError("secret-temporal-target"))
        sleep_mock = AsyncMock(
            side_effect=[None, None, None, None, asyncio.CancelledError()]
        )
        logger_mock = Mock()

        with patch.object(temporal_worker, "logger", logger_mock), \
             patch.object(temporal_worker.asyncio, "sleep", new=sleep_mock):
            with self.assertRaises(asyncio.CancelledError):
                self._run_async(temporal_worker._run_temporal_worker_supervisor(connect_mock))

        self.assertEqual(
            [call.args[0] for call in sleep_mock.await_args_list],
            [5, 10, 20, 40, 60],
        )
        rendered_logs = repr(logger_mock.mock_calls)
        self.assertNotIn("secret-temporal-target", rendered_logs)

    def test_supervisor_resets_backoff_after_thirty_seconds_stable(self):
        connect_mock = AsyncMock(side_effect=[object(), object()])
        run_mock = AsyncMock(side_effect=[RuntimeError("worker-secret"), RuntimeError("worker-secret-2")])
        sleep_mock = AsyncMock(side_effect=[None, asyncio.CancelledError()])
        loop_mock = Mock()
        loop_mock.time.side_effect = [0, 31, 0, 31]

        with patch.object(temporal_worker, "_run_registered_workers", new=run_mock), \
             patch.object(temporal_worker.asyncio, "get_running_loop", return_value=loop_mock), \
             patch.object(temporal_worker.asyncio, "sleep", new=sleep_mock):
            with self.assertRaises(asyncio.CancelledError):
                self._run_async(temporal_worker._run_temporal_worker_supervisor(connect_mock))

        self.assertEqual([call.args[0] for call in sleep_mock.await_args_list], [5, 5])

    def test_supervisor_propagates_cancellation_and_resets_client_metric(self):
        connect_mock = AsyncMock(side_effect=asyncio.CancelledError())
        client_metric = Mock()
        with patch.object(temporal_worker, "set_temporal_client_up", client_metric):
            with self.assertRaises(asyncio.CancelledError):
                self._run_async(temporal_worker._run_temporal_worker_supervisor(connect_mock))

        connect_mock.assert_awaited_once()
        client_metric.assert_called_with(False)

    @patch("src.platform.temporal_worker.reap_expired_reference_workdirs")
    def test_reference_source_reaper_loop_retries_after_failure_and_sleeps_hourly(self, reaper_mock):
        reaper_mock.side_effect = [
            RuntimeError("sweep failed"),
            {"scanned": 1, "eligible": 1, "deleted": 1, "skipped": 0, "errors": 0},
        ]
        sleep_calls: list[float] = []

        async def fake_sleep(seconds):
            sleep_calls.append(seconds)
            if len(sleep_calls) == 2:
                raise asyncio.CancelledError()

        with patch.object(temporal_worker.asyncio, "sleep", new=AsyncMock(side_effect=fake_sleep)):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(temporal_worker.reference_source_reaper_loop())

        self.assertEqual(sleep_calls, [3600, 3600])
        self.assertEqual(reaper_mock.call_count, 2)
        reaper_mock.assert_called_with(now=None, max_age_seconds=86400)

    @staticmethod
    def _run_async(coro):
        import asyncio
        return asyncio.run(coro)


if __name__ == "__main__":
    unittest.main()
