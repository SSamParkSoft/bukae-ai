import unittest

from src.platform.workflows.failure_persistence_ack import (
    FailurePersistenceAckError,
    validate_failure_persistence_ack,
)
from src.platform.workflows.persistence_payloads import (
    build_generation_result_persistence_payload,
    build_planning_result_persistence_payload,
    build_project_failure_persistence_payload,
    build_reference_template_preparation_persistence_payload,
)


class ProjectPersistencePayloadsTest(unittest.TestCase):
    def test_validate_failure_persistence_ack_accepts_committed_terminal_ack(self):
        ack = validate_failure_persistence_ack(
            response={
                "status": "APPLIED",
                "projectId": "project-1",
                "benchmarkSubmissionId": "submission-1",
                "projectStatus": "FAILED",
                "submissionStatus": "FAILED",
                "creditStatus": "RELEASED",
                "releasedAmount": 400,
            },
            project_id="project-1",
        )

        self.assertEqual(ack["status"], "APPLIED")

    def test_validate_failure_persistence_ack_rejects_missing_or_mismatched_commit(self):
        cases = [
            {},
            {"status": "APPLIED", "projectId": "other"},
            {"status": "APPLIED", "projectId": "project-1", "projectStatus": "ANALYZING"},
            {
                "status": "UNKNOWN",
                "projectId": "project-1",
                "benchmarkSubmissionId": "submission-1",
            },
        ]

        for response in cases:
            with self.subTest(response=response), self.assertRaises(FailurePersistenceAckError):
                validate_failure_persistence_ack(
                    response=response,
                    project_id="project-1",
                )

    def test_validate_failure_persistence_ack_accepts_idempotent_terminal_statuses(self):
        for status in ("NOOP_DUPLICATE", "NOOP_TERMINAL", "APPLIED_PREPARATION"):
            with self.subTest(status=status):
                ack = validate_failure_persistence_ack(
                    response={
                        "status": status,
                        "projectId": "project-1",
                    },
                    project_id="project-1",
                )
                self.assertEqual(ack["status"], status)

    def test_validate_failure_persistence_ack_allows_non_benchmark_applied_without_submission_or_credit(self):
        ack = validate_failure_persistence_ack(
            response={
                "status": "APPLIED",
                "projectId": "project-1",
                "projectStatus": "FAILED",
            },
            project_id="project-1",
        )

        self.assertEqual(ack["status"], "APPLIED")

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
