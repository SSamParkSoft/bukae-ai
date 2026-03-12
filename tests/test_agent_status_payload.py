import unittest
from uuid import uuid4

from pydantic import ValidationError

from src.utils.agent_status_payload import AgentEventType, AgentStatusStage, DEFAULT_WORKFLOW_VERSION, build_status_payload


class AgentStatusPayloadTest(unittest.TestCase):
    def test_allows_plain_progress_stages_without_artifacts(self):
        payload = build_status_payload(
            job_id=str(uuid4()),
            stage=AgentStatusStage.SOURCING.value,
            message="download started",
        )

        self.assertIn("message_id", payload)
        self.assertEqual(payload["workflow_version"], DEFAULT_WORKFLOW_VERSION)
        self.assertEqual(payload["stage"], AgentStatusStage.SOURCING.value)
        self.assertEqual(payload["message"], "download started")
        self.assertNotIn("skeletonUrl", payload)
        self.assertNotIn("event_type", payload)

    def test_allows_analyzing_with_skeleton_url(self):
        payload = build_status_payload(
            job_id=str(uuid4()),
            stage=AgentStatusStage.ANALYZING.value,
            message="analysis completed",
            extra_data={
                "skeletonUrl": "https://cdn.example.com/skeleton.json",
                "state_snapshot": {"skeletonUrl": "https://cdn.example.com/skeleton.json"},
            },
        )

        self.assertEqual(payload["skeletonUrl"], "https://cdn.example.com/skeleton.json")
        self.assertEqual(payload["event_type"], AgentEventType.STATE_UPDATED.value)

    def test_requires_question_for_interview_pending(self):
        payload = build_status_payload(
            job_id=str(uuid4()),
            stage=AgentStatusStage.INTERVIEW_PENDING.value,
            message="어떤 타겟 고객을 원하시나요?",
            extra_data={
                "question": "어떤 타겟 고객을 원하시나요?",
                "state_snapshot": {"currentQuestion": "어떤 타겟 고객을 원하시나요?"},
            },
        )

        self.assertEqual(payload["question"], "어떤 타겟 고객을 원하시나요?")
        self.assertEqual(payload["state_snapshot"]["currentQuestion"], "어떤 타겟 고객을 원하시나요?")
        self.assertEqual(payload["event_type"], AgentEventType.INTERVIEW_REQUESTED.value)

    def test_requires_guide_and_script_for_completed(self):
        payload = build_status_payload(
            job_id=str(uuid4()),
            stage=AgentStatusStage.COMPLETED.value,
            message="done",
            extra_data={
                "guideUrl": "https://cdn.example.com/guide.json",
                "scriptUrl": "https://cdn.example.com/script.md",
            },
        )

        self.assertEqual(payload["guideUrl"], "https://cdn.example.com/guide.json")
        self.assertEqual(payload["scriptUrl"], "https://cdn.example.com/script.md")

    def test_rejects_completed_without_script_url(self):
        with self.assertRaises(ValidationError):
            build_status_payload(
                job_id=str(uuid4()),
                stage=AgentStatusStage.COMPLETED.value,
                message="done",
                extra_data={"guideUrl": "https://cdn.example.com/guide.json"},
            )

    def test_rejects_non_completed_stage_with_final_artifacts(self):
        with self.assertRaises(ValidationError):
            build_status_payload(
                job_id=str(uuid4()),
                stage=AgentStatusStage.SOURCING.value,
                message="uploading",
                extra_data={"guideUrl": "https://cdn.example.com/guide.json"},
            )

    def test_rejects_analyzing_with_final_artifacts(self):
        with self.assertRaises(ValidationError):
            build_status_payload(
                job_id=str(uuid4()),
                stage=AgentStatusStage.ANALYZING.value,
                message="mid-run",
                extra_data={"scriptUrl": "https://cdn.example.com/script.md"},
            )

    def test_rejects_invalid_job_id(self):
        with self.assertRaises(ValidationError):
            build_status_payload(
                job_id="not-a-uuid",
                stage=AgentStatusStage.INIT.value,
                message="hello",
            )

    def test_rejects_unknown_extra_fields(self):
        with self.assertRaises(ValidationError):
            build_status_payload(
                job_id=str(uuid4()),
                stage=AgentStatusStage.FAILED.value,
                message="failed",
                extra_data={"unknownField": "value"},
            )

    def test_rejects_interview_pending_without_question(self):
        with self.assertRaises(ValidationError):
            build_status_payload(
                job_id=str(uuid4()),
                stage=AgentStatusStage.INTERVIEW_PENDING.value,
                message="질문입니다",
            )

    def test_rejects_interview_pending_without_state_snapshot(self):
        with self.assertRaises(ValidationError):
            build_status_payload(
                job_id=str(uuid4()),
                stage=AgentStatusStage.INTERVIEW_PENDING.value,
                message="질문입니다",
                extra_data={"question": "질문입니다"},
            )

    def test_rejects_event_type_without_state_snapshot(self):
        with self.assertRaises(ValidationError):
            build_status_payload(
                job_id=str(uuid4()),
                stage=AgentStatusStage.ANALYZING.value,
                message="분석중",
                extra_data={"event_type": AgentEventType.STATE_UPDATED.value},
            )

    def test_allows_structured_runtime_fields(self):
        payload = build_status_payload(
            job_id=str(uuid4()),
            stage=AgentStatusStage.ANALYZING.value,
            message="분석중",
            extra_data={
                "run_id": "run-123",
                "node_name": "analyzer",
                "attempt": 1,
                "node_status": "completed",
                "payload_ref": "s3://bucket/ref.json",
                "summary": "analysis completed",
                "prompt_bundle_version": "2026.03.enterprise.v1",
                "model_route_version": "2026.03.enterprise.v1",
                "state_snapshot": {"currentStage": "ANALYZING"},
            },
        )

        self.assertEqual(payload["run_id"], "run-123")
        self.assertEqual(payload["node_name"], "analyzer")
        self.assertEqual(payload["summary"], "analysis completed")
        self.assertEqual(payload["prompt_bundle_version"], "2026.03.enterprise.v1")


if __name__ == "__main__":
    unittest.main()
