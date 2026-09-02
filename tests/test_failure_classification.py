import unittest
from json import JSONDecodeError

from src.platform.benchmark.engines.gemini_direct_engine import (
    GeminiDirectAnalysisResponseError,
)
from src.platform.benchmark.normalizers.gemini_frontend_analysis import GeminiFrontendAnalysisNormalizationError
from src.platform.benchmark.source_materializer import (
    BenchmarkSourceAuthenticationError,
    BenchmarkSourceDownloadTimeoutError,
    BenchmarkSourceDurationExceededError,
    BenchmarkSourceProbeTimeoutError,
    BenchmarkSourceRateLimitedError,
    BenchmarkSourceUnsupportedUrlError,
)
from src.platform.benchmark.apify_instagram_source import (
    BenchmarkSourceProviderAuthenticationError,
    BenchmarkSourceProviderBillingError,
    BenchmarkSourceProviderResponseError,
)
from src.platform.benchmark.source_video_assets import BenchmarkSourceVideoAssetTooLargeError
from src.platform.planning.pt1_question_engine import FastPt1QuestionGenerationError
from src.platform.generation.generation_llm_guide import GenerationGuideLLMError
from src.platform.workflows.failure_classification import (
    GenerationDeadlineTimeoutError,
    GenerationProcessingTimeoutError,
    GenerationQueueTimeoutError,
    classify_project_failure,
)
from src.platform.workflows.workflow_steps import PlanningPersistenceResultError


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

    def test_classifies_generation_temporal_timeout_categories_as_non_retryable(self):
        cases = (
            (GenerationQueueTimeoutError("SCHEDULE_TO_START"), "generation_queue_timeout"),
            (GenerationProcessingTimeoutError("START_TO_CLOSE"), "generation_processing_timeout"),
            (GenerationDeadlineTimeoutError("SCHEDULE_TO_CLOSE"), "generation_deadline_timeout"),
        )

        for error, category in cases:
            with self.subTest(category=category):
                result = classify_project_failure(error)
                self.assertEqual(result["failureCategory"], category)
                self.assertFalse(result["retryable"])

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
            BenchmarkSourceDurationExceededError(duration_sec=181.0, max_duration_sec=180.0)
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_too_long")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["summary"], "영상이 3분을 초과했습니다. 3분 이하 영상만 분석할 수 있습니다.")

    def test_classifies_benchmark_source_auth_as_non_retryable_user_message(self):
        result = classify_project_failure(
            BenchmarkSourceAuthenticationError(
                "gallery-dl could not access the benchmark source because the platform session is not valid"
            )
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_auth_required")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["summary"], "Instagram/TikTok 영상 접근 세션이 유효하지 않아 원본 영상을 가져오지 못했습니다.")

    def test_classifies_unsupported_benchmark_url_as_non_retryable_user_message(self):
        result = classify_project_failure(
            BenchmarkSourceUnsupportedUrlError("benchmark_source_invalid_url_type: expected a single YouTube video URL")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_invalid_url_type")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["summary"], "채널이나 프로필 URL이 아니라 분석할 개별 영상 URL을 입력해 주세요.")

    def test_classifies_benchmark_source_rate_limit_as_retryable(self):
        result = classify_project_failure(
            BenchmarkSourceRateLimitedError("gallery-dl was rate limited while downloading benchmark source")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_rate_limited")
        self.assertTrue(result["retryable"])

    def test_classifies_benchmark_source_download_timeout_as_retryable(self):
        result = classify_project_failure(
            BenchmarkSourceDownloadTimeoutError("gallery-dl timed out while downloading benchmark source")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_download_timeout")
        self.assertTrue(result["retryable"])

    def test_classifies_benchmark_source_probe_timeout_as_retryable(self):
        result = classify_project_failure(
            BenchmarkSourceProbeTimeoutError("yt-dlp timed out while verifying benchmark video duration")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_probe_timeout")
        self.assertTrue(result["retryable"])

    def test_classifies_benchmark_source_video_asset_too_large_as_non_retryable(self):
        result = classify_project_failure(
            BenchmarkSourceVideoAssetTooLargeError("benchmark_source_video_asset_too_large: proxy_bytes=60000000")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_video_asset_too_large")
        self.assertFalse(result["retryable"])
        self.assertEqual(result["summary"], "레퍼런스 영상 저장용 파일이 너무 큽니다. 더 짧은 영상으로 다시 시도해 주세요.")

    def test_classifies_benchmark_source_provider_billing_as_non_retryable(self):
        result = classify_project_failure(
            BenchmarkSourceProviderBillingError("Apify billing or payment authorization is required")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_provider_billing_required")
        self.assertFalse(result["retryable"])

    def test_classifies_benchmark_source_provider_auth_as_non_retryable(self):
        result = classify_project_failure(
            BenchmarkSourceProviderAuthenticationError("Apify token is not configured")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_provider_auth_failed")
        self.assertFalse(result["retryable"])

    def test_classifies_benchmark_source_provider_response_as_retryable(self):
        result = classify_project_failure(
            BenchmarkSourceProviderResponseError("Apify returned no Instagram benchmark source items")
        )

        self.assertEqual(result["failureCategory"], "benchmark_source_provider_response_invalid")
        self.assertTrue(result["retryable"])

    def test_classifies_fast_pt1_question_generation_error_as_retryable_pt1_failure(self):
        result = classify_project_failure(
            FastPt1QuestionGenerationError("PT1 question generation omitted target slots after retry: cta_goal")
        )

        self.assertEqual(result["failureCategory"], "planning_pt1_failed")
        self.assertTrue(result["retryable"])
        self.assertEqual(result["summary"], "PT1 질문 생성 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.")

    def test_classifies_planning_persistence_contract_error_as_retryable(self):
        result = classify_project_failure(
            PlanningPersistenceResultError("planning persistence response must include applied=true or ignored=true")
        )

        self.assertEqual(result["failureCategory"], "planning_persistence_contract_failed")
        self.assertTrue(result["retryable"])

    def test_classifies_generation_guide_contract_error_as_retryable_generation_failure(self):
        result = classify_project_failure(
            GenerationGuideLLMError("LLM duration_check scene_duration_sum_sec mismatch: value=30 actual=21")
        )

        self.assertEqual(result["failureCategory"], "generation_guide_contract_failed")
        self.assertTrue(result["retryable"])
        self.assertEqual(result["summary"], "촬영가이드 생성 중 시간 배분이 맞지 않았습니다. 다시 시도해 주세요.")

    def test_classifies_missing_prompt_registration_as_non_retryable_contract_failure(self):
        result = classify_project_failure(
            KeyError("No prompt registered for category_variant=information purpose=pt1_missing_slot_repair")
        )

        self.assertEqual(result["failureCategory"], "llm_contract_failed")
        self.assertFalse(result["retryable"])

    def test_classifies_gemini_timeout_as_retryable_llm_timeout(self):
        result = classify_project_failure(RuntimeError("Gemini generateContent timed out while waiting for model"))

        self.assertEqual(result["failureCategory"], "llm_timeout")
        self.assertTrue(result["retryable"])

    def test_classifies_gemini_rate_limit_as_retryable_llm_rate_limit(self):
        result = classify_project_failure(RuntimeError("Gemini model quota exceeded: too many requests"))

        self.assertEqual(result["failureCategory"], "llm_rate_limited")
        self.assertTrue(result["retryable"])

    def test_classifies_gemini_server_error_as_retryable_connectivity(self):
        result = classify_project_failure(
            RuntimeError("google.genai.errors.ServerError: 502 Bad Gateway while calling generateContent")
        )

        self.assertEqual(result["failureCategory"], "connectivity")
        self.assertTrue(result["retryable"])

    def test_classifies_gemini_url_fetch_error_as_retryable_video_input_failure(self):
        result = classify_project_failure(
            RuntimeError(
                "google.genai.errors.ClientError: 400 INVALID_ARGUMENT. "
                "Cannot fetch content from the provided URL while calling countTokens"
            )
        )

        self.assertEqual(result["failureCategory"], "gemini_video_input_fetch_failed")
        self.assertTrue(result["retryable"])

    def test_classifies_temporal_application_error_type_from_benchmark_activity(self):
        class FakeTemporalApplicationError(RuntimeError):
            type = "gemini_video_input_fetch_failed"

        activity_error = RuntimeError("Activity task failed")
        activity_error.__cause__ = FakeTemporalApplicationError(
            "AI 분석용 영상 URL을 가져오지 못했습니다. 다른 입력 방식으로 다시 시도해 주세요."
        )

        result = classify_project_failure(activity_error)

        self.assertEqual(result["failureCategory"], "gemini_video_input_fetch_failed")
        self.assertTrue(result["retryable"])

    def test_classifies_structured_output_failure_as_retryable_llm_failure(self):
        result = classify_project_failure(RuntimeError("structured output schema validation failed after repair_prompt"))

        self.assertEqual(result["failureCategory"], "llm_structured_output_failed")
        self.assertTrue(result["retryable"])

    def test_classifies_real_json_decode_error_as_retryable_llm_structured_failure(self):
        result = classify_project_failure(JSONDecodeError("Expecting value", "", 0))

        self.assertEqual(result["failureCategory"], "llm_structured_output_failed")
        self.assertTrue(result["retryable"])

    def test_classifies_gemini_direct_response_error_as_retryable_llm_structured_failure(self):
        result = classify_project_failure(GeminiDirectAnalysisResponseError("Gemini direct benchmark analysis returned invalid JSON"))

        self.assertEqual(result["failureCategory"], "llm_structured_output_failed")
        self.assertTrue(result["retryable"])

    def test_classifies_gemini_frontend_normalization_error_as_retryable_llm_structured_failure(self):
        result = classify_project_failure(GeminiFrontendAnalysisNormalizationError("structure.ctaStrategy is required"))

        self.assertEqual(result["failureCategory"], "llm_structured_output_failed")
        self.assertTrue(result["retryable"])

    def test_classifies_chained_activity_error_by_root_duration_error(self):
        root = BenchmarkSourceDurationExceededError(duration_sec=181.0, max_duration_sec=180.0)
        activity_error = RuntimeError("Activity task failed")
        activity_error.__cause__ = root

        result = classify_project_failure(activity_error)

        self.assertEqual(result["failureCategory"], "benchmark_source_too_long")
        self.assertEqual(result["summary"], "영상이 3분을 초과했습니다. 3분 이하 영상만 분석할 수 있습니다.")


if __name__ == "__main__":
    unittest.main()
