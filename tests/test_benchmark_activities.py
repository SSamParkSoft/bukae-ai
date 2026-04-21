import asyncio
import unittest
from unittest.mock import patch

try:
    import numpy as np
except ModuleNotFoundError:  # pragma: no cover - numpy may be unavailable in some local environments
    np = None

try:
    from src.platform.activities.benchmark_activities import handle_benchmark_submission
except ModuleNotFoundError:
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
        ):
            result = asyncio.run(handle_benchmark_submission(context))

        self.assertEqual(result["benchmarkSubmissionId"], "submission-1")
        self.assertIsInstance(result["score"], float)
        self.assertIsInstance(result["nested"]["count"], int)


if __name__ == "__main__":
    unittest.main()
