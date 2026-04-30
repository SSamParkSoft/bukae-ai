import unittest

from src.platform.workflows.failure_classification import classify_project_failure


class FailureClassificationTest(unittest.TestCase):
    def test_classifies_validation_errors_as_non_retryable(self):
        result = classify_project_failure(ValueError("benchmark source url is required"))

        self.assertEqual(result["failureCategory"], "validation")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["exceptionType"], "ValueError")

    def test_classifies_timeout_errors_as_retryable(self):
        result = classify_project_failure(RuntimeError("activity timed out while waiting for worker"))

        self.assertEqual(result["failureCategory"], "timeout")
        self.assertTrue(result["retryable"])

    def test_classifies_connectivity_errors_as_retryable(self):
        result = classify_project_failure(ConnectionError("connection refused by Temporal server"))

        self.assertEqual(result["failureCategory"], "connectivity")
        self.assertTrue(result["retryable"])

    def test_classifies_benchmark_quality_errors_as_non_retryable(self):
        class BenchmarkAnalysisQualityError(RuntimeError):
            pass

        result = classify_project_failure(
            BenchmarkAnalysisQualityError("benchmark analysis quality gate failed: scene_summary fallback")
        )

        self.assertEqual(result["failureCategory"], "benchmark_quality_failed")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["summary"], "분석 생성에 실패했습니다. 다시 시도해 주세요.")


if __name__ == "__main__":
    unittest.main()
