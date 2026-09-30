import asyncio
import logging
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

        with patch.object(temporal_worker.settings, "temporal_enabled", True), \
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
            ["fetch_reference_metadata", "analyze_individual_reference", "analyze_reference_ideation"],
        )
        self.assertEqual(worker_instance.run.await_count, 1)
        self.assertEqual(lifecycle, ["started", "cancelled"])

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
