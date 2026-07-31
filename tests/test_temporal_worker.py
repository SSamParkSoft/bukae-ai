import asyncio
import logging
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
        worker_instance.run = AsyncMock()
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
             patch.object(temporal_worker.settings, "temporal_project_task_queue", "project-lifecycle"), \
             patch.object(temporal_worker.settings, "temporal_max_concurrent_activities", 8), \
             patch.object(temporal_worker.settings, "temporal_max_concurrent_workflow_tasks", 32), \
             patch.object(temporal_worker.settings, "temporal_max_concurrent_activity_task_polls", 4), \
             patch.object(temporal_worker.settings, "temporal_max_concurrent_workflow_task_polls", 4), \
             patch.object(temporal_worker.settings, "bukae_worker_thread_pool_max_workers", 2), \
             patch.object(
                 temporal_worker,
                 "reference_source_reaper_loop",
                 new=fake_reference_source_reaper_loop,
             ):
            temporal_worker.configure_temporal_worker_logging()
            temporal_worker.logger.handlers = []
            self.assertIsNone(self._run_async(temporal_worker.run_temporal_worker()))

        connect_mock.assert_awaited_once_with("127.0.0.1:7233", namespace="default")
        self.assertEqual(worker_cls.call_count, 2)
        _, worker_kwargs = worker_cls.call_args_list[0]
        self.assertEqual(worker_kwargs["max_concurrent_activities"], 8)
        self.assertEqual(worker_kwargs["max_concurrent_workflow_tasks"], 32)
        self.assertEqual(worker_kwargs["max_concurrent_activity_task_polls"], 4)
        self.assertEqual(worker_kwargs["max_concurrent_workflow_task_polls"], 4)
        _, reference_worker_kwargs = worker_cls.call_args_list[1]
        self.assertEqual(reference_worker_kwargs["task_queue"], "reference-intelligence-analysis")
        self.assertEqual(
            [activity.__name__ for activity in reference_worker_kwargs["activities"]],
            [
                "fetch_reference_metadata",
                "analyze_individual_reference",
                "analyze_common_reference",
                "generate_reference_prompt",
            ],
        )
        self.assertEqual(worker_instance.run.await_count, 2)
        self.assertEqual(lifecycle, ["started", "cancelled"])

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
