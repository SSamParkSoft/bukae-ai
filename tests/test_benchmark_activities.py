import asyncio
import unittest
from unittest.mock import patch

try:
    import numpy as np
except ModuleNotFoundError:  # pragma: no cover - numpy may be unavailable in some local environments
    np = None

try:
    from src.platform.activities.benchmark_activities import (
        _persist_benchmark_progress,
        handle_benchmark_submission,
    )
except ModuleNotFoundError:
    _persist_benchmark_progress = None
    handle_benchmark_submission = None


@unittest.skipIf(handle_benchmark_submission is None, "temporalio dependency is not installed in the local test environment")
class BenchmarkActivitiesTest(unittest.TestCase):
    @unittest.skipIf(np is None, "numpy is not installed")
    def test_handle_benchmark_submission_returns_json_safe_payload(self):
        context = {
            "projectId": "project-1",
            "benchmarkSubmissionId": "submission-1",
            "platformType": "YOUTUBE",
        }

        with patch(
            "src.platform.activities.benchmark_activities.build_benchmark_analysis_async",
            return_value={
                "score": np.float32(0.75),
                "nested": {"count": np.int64(3)},
            },
        ) as build_mock:
            result = asyncio.run(handle_benchmark_submission(context))

        self.assertEqual(result["benchmarkSubmissionId"], "submission-1")
        self.assertIsInstance(result["score"], float)
        self.assertIsInstance(result["nested"]["count"], int)
        build_mock.assert_awaited_once()
        self.assertIs(build_mock.await_args.args[0], context)
        self.assertIn("progress_callback", build_mock.await_args.kwargs)
        self.assertTrue(callable(build_mock.await_args.kwargs["progress_callback"]))

    def test_persist_benchmark_progress_posts_to_internal_api_when_enabled(self):
        progress = {
            "projectId": "project-1",
            "benchmarkSubmissionId": "submission-1",
            "stage": "scene_summary",
            "percent": 62,
        }

        with patch("src.platform.activities.benchmark_activities.settings.benchmark_progress_db_sink_enabled", True), \
             patch("src.platform.activities.benchmark_activities.settings.bukae_api_internal_base_url", "https://api.example.com/"), \
             patch("src.platform.activities.benchmark_activities.settings.bukae_api_internal_token", "secret-token"), \
             patch("src.platform.activities.benchmark_activities.requests.post") as post_mock:
            post_mock.return_value.raise_for_status.return_value = None

            asyncio.run(_persist_benchmark_progress(progress))

        post_mock.assert_called_once()
        self.assertEqual(
            post_mock.call_args.args[0],
            "https://api.example.com/api/internal/project-runtime/projects/project-1/benchmark-submissions/submission-1/progress",
        )
        self.assertEqual(post_mock.call_args.kwargs["json"]["stage"], "scene_summary")
        self.assertEqual(post_mock.call_args.kwargs["headers"]["X-Bukae-Internal-Token"], "secret-token")

    def test_persist_benchmark_progress_skips_when_sink_disabled(self):
        with patch("src.platform.activities.benchmark_activities.settings.benchmark_progress_db_sink_enabled", False), \
             patch("src.platform.activities.benchmark_activities.requests.post") as post_mock:
            asyncio.run(_persist_benchmark_progress({"projectId": "project-1", "benchmarkSubmissionId": "submission-1"}))

        post_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
