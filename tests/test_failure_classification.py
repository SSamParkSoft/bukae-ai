import unittest

from src.platform.benchmark.source_materializer import (
    BenchmarkSourceAuthenticationError,
    BenchmarkSourceDurationExceededError,
    BenchmarkSourceRateLimitedError,
)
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

    def test_classifies_benchmark_source_duration_as_non_retryable_user_message(self):
        result = classify_project_failure(
            BenchmarkSourceDurationExceededError(duration_sec=91.0, max_duration_sec=90.0)
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_too_long")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["summary"], "영상이 너무 깁니다. 1분 30초 이하 영상만 분석할 수 있습니다.")

    def test_classifies_benchmark_source_auth_as_non_retryable_user_message(self):
        result = classify_project_failure(
            BenchmarkSourceAuthenticationError(
                "gallery-dl could not access the benchmark source because the platform session is not valid"
            )
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_auth_required")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["summary"], "Instagram/TikTok 영상 접근 세션이 유효하지 않아 원본 영상을 가져오지 못했습니다.")

    def test_classifies_benchmark_source_rate_limit_as_retryable(self):
        result = classify_project_failure(
            BenchmarkSourceRateLimitedError("gallery-dl was rate limited while downloading benchmark source")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_rate_limited")
        self.assertTrue(result["retryable"])

    def test_classifies_chained_activity_error_by_root_duration_error(self):
        root = BenchmarkSourceDurationExceededError(duration_sec=91.0, max_duration_sec=90.0)
        activity_error = RuntimeError("Activity task failed")
        activity_error.__cause__ = root

        result = classify_project_failure(activity_error)

        self.assertEqual(result["failureCategory"], "benchmark_source_too_long")
        self.assertEqual(result["summary"], "영상이 너무 깁니다. 1분 30초 이하 영상만 분석할 수 있습니다.")


if __name__ == "__main__":
    unittest.main()
