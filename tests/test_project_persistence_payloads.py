import unittest

from src.platform.workflows.persistence_payloads import (
    build_benchmark_analysis_persistence_payload,
    build_generation_result_persistence_payload,
    build_planning_result_persistence_payload,
    build_project_failure_persistence_payload,
    build_reference_template_preparation_persistence_payload,
)


class ProjectPersistencePayloadsTest(unittest.TestCase):
    def test_build_benchmark_analysis_persistence_payload_carries_evaluation_trace(self):
        payload = build_benchmark_analysis_persistence_payload(
            "project-1",
            {
                "benchmarkSubmissionId": "benchmark-1",
                "videoTypeGuess": "PRODUCT_PROMOTION",
                "evaluationTrace": {
                    "traceVersion": "2026.04.eval.v1",
                    "stage": "benchmark",
                },
            },
        )

        self.assertEqual(payload["projectId"], "project-1")
        self.assertEqual(payload["benchmarkSubmissionId"], "benchmark-1")
        self.assertEqual(payload["evaluationTrace"]["stage"], "benchmark")
        self.assertEqual(payload["persistenceTrace"]["rootEvaluationTracePath"], "evaluationTrace")

    def test_build_planning_result_persistence_payload_carries_session_and_trace(self):
        payload = build_planning_result_persistence_payload(
            "project-1",
            {
                "planningSessionId": "planning-1",
                "planningStatus": "READY_FOR_APPROVAL",
                "evaluationTrace": {
                    "traceVersion": "2026.04.eval.v1",
                    "stage": "planning",
                    "planningMode": "initial",
                },
            },
        )

        self.assertEqual(payload["planningSessionId"], "planning-1")
        self.assertEqual(payload["evaluationTrace"]["planningMode"], "initial")
        self.assertEqual(payload["persistenceTrace"]["stage"], "planning")

    def test_build_planning_result_persistence_payload_carries_attempt_id(self):
        payload = build_planning_result_persistence_payload(
            "project-1",
            {
                "planningSessionId": "planning-1",
                "planningStatus": "WAITING_FOR_USER",
            },
            attempt_id="attempt-1",
        )

        self.assertEqual(payload["attemptId"], "attempt-1")
        self.assertEqual(payload["payload"]["attemptId"], "attempt-1")

    def test_build_generation_result_persistence_payload_carries_request_id_and_trace(self):
        payload = build_generation_result_persistence_payload(
            "project-1",
            "generation-1",
            {
                "generationScorecard": {"overall": 0.91},
                "evaluationTrace": {
                    "traceVersion": "2026.04.eval.v1",
                    "stage": "generation",
                    "selectedVariantId": "proof_push",
                },
            },
        )

        self.assertEqual(payload["generationRequestId"], "generation-1")
        self.assertEqual(payload["evaluationTrace"]["selectedVariantId"], "proof_push")
        self.assertEqual(payload["persistenceTrace"]["payloadEvaluationTracePath"], "payload.evaluationTrace")

    def test_build_reference_template_preparation_payload_carries_preparation_id(self):
        payload = build_reference_template_preparation_persistence_payload(
            "project-1",
            "preparation-1",
            {
                "displayFramework": {"scenes": []},
                "slots": [],
                "sourceMappings": [],
                "generationContext": {"version": "reference_template.v1"},
            },
        )

        self.assertEqual(payload["projectId"], "project-1")
        self.assertEqual(payload["preparationId"], "preparation-1")
        self.assertEqual(payload["payload"]["generationContext"]["version"], "reference_template.v1")

    def test_build_project_failure_payload_maps_reference_template_preparation_source(self):
        payload = build_project_failure_persistence_payload(
            project_id="project-1",
            signal_name="requestReferenceTemplatePreparation",
            operation_name="handle_reference_template_preparation",
            current_step="PLANNING",
            failure={
                "failureCategory": "llm_structured_output_failed",
                "summary": "AI 응답 구조를 검증하지 못했습니다. 다시 시도해 주세요.",
                "retryable": False,
            },
            reference_template_preparation_id="preparation-1",
        )

        failure_payload = payload["payload"]
        self.assertEqual(payload["referenceTemplatePreparationId"], "preparation-1")
        self.assertEqual(failure_payload["referenceTemplatePreparationId"], "preparation-1")
        self.assertEqual(failure_payload["source"], "reference_template_preparation")

    def test_build_project_failure_payload_guides_long_benchmark_video(self):
        payload = build_project_failure_persistence_payload(
            project_id="project-1",
            signal_name="submitBenchmark",
            operation_name="handle_benchmark_submission",
            current_step="BENCHMARK_ANALYSIS",
            failure={
                "failureCategory": "benchmark_source_too_long",
                "summary": "영상이 너무 깁니다. 1분 30초 이하 영상만 분석할 수 있습니다.",
                "retryable": False,
            },
        )

        failure_payload = payload["payload"]
        self.assertEqual(failure_payload["failureCategory"], "benchmark_source_too_long")
        self.assertEqual(failure_payload["failureSummary"], "영상이 너무 깁니다. 1분 30초 이하 영상만 분석할 수 있습니다.")
        self.assertEqual(failure_payload["source"], "benchmark")
        self.assertEqual(failure_payload["suggestedAction"], "1분 30초 이하의 레퍼런스 영상 URL로 다시 시도해 주세요.")

    def test_build_project_failure_payload_guides_instagram_auth_refresh(self):
        payload = build_project_failure_persistence_payload(
            project_id="project-1",
            signal_name="submitBenchmark",
            operation_name="handle_benchmark_submission",
            current_step="BENCHMARK_ANALYSIS",
            failure={
                "failureCategory": "benchmark_source_auth_required",
                "summary": "Instagram/TikTok 영상 접근 세션이 유효하지 않아 원본 영상을 가져오지 못했습니다.",
                "retryable": False,
            },
        )

        failure_payload = payload["payload"]
        self.assertEqual(failure_payload["failureCategory"], "benchmark_source_auth_required")
        self.assertEqual(
            failure_payload["suggestedAction"],
            "Instagram/TikTok 접근 쿠키 또는 전용 수집 계정 세션을 갱신한 뒤 다시 시도해 주세요.",
        )

    def test_build_project_failure_payload_guides_apify_billing(self):
        payload = build_project_failure_persistence_payload(
            project_id="project-1",
            signal_name="submitBenchmark",
            operation_name="handle_benchmark_submission",
            current_step="BENCHMARK_ANALYSIS",
            failure={
                "failureCategory": "benchmark_source_provider_billing_required",
                "summary": "Instagram 영상 수집 제공자 결제 또는 사용 한도 설정이 필요합니다.",
                "retryable": False,
            },
        )

        failure_payload = payload["payload"]
        self.assertEqual(failure_payload["failureCategory"], "benchmark_source_provider_billing_required")
        self.assertEqual(
            failure_payload["suggestedAction"],
            "Instagram 수집 제공자 결제 또는 사용 한도 설정을 확인한 뒤 다시 시도해 주세요.",
        )

    def test_build_project_failure_payload_maps_pt1_intake_activity_to_planning_source(self):
        payload = build_project_failure_persistence_payload(
            project_id="project-1",
            signal_name="submitIntake",
            operation_name="handle_intake_submission",
            current_step="PLANNING",
            failure={
                "failureCategory": "planning_pt1_failed",
                "summary": "PT1 질문 생성 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
                "retryable": True,
            },
        )

        failure_payload = payload["payload"]
        self.assertEqual(failure_payload["source"], "planning")
        self.assertTrue(failure_payload["retryable"])

    def test_build_project_failure_payload_carries_attempt_id(self):
        payload = build_project_failure_persistence_payload(
            project_id="project-1",
            signal_name="submitIntake",
            operation_name="handle_intake_submission",
            current_step="PLANNING",
            attempt_id="attempt-1",
            failure={
                "failureCategory": "planning_pt1_failed",
                "summary": "PT1 질문 생성 중 오류가 발생했습니다.",
                "retryable": True,
            },
        )

        self.assertEqual(payload["attemptId"], "attempt-1")
        self.assertEqual(payload["payload"]["attemptId"], "attempt-1")


if __name__ == "__main__":
    unittest.main()
