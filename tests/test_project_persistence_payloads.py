import unittest

from src.platform.workflows.persistence_payloads import (
    build_benchmark_analysis_persistence_payload,
    build_generation_result_persistence_payload,
    build_planning_result_persistence_payload,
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


if __name__ == "__main__":
    unittest.main()
