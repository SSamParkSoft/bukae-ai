import unittest

from pydantic import ValidationError

from src.utils.agent_command_payload import AgentInterviewCommandPayload, AgentSourceCommandPayload


class AgentCommandPayloadTest(unittest.TestCase):
    def test_source_command_requires_core_fields(self):
        payload = AgentSourceCommandPayload.model_validate(
            {
                "message_id": "msg-1",
                "job_id": "550e8400-e29b-41d4-a716-446655440000",
                "user_id": "550e8400-e29b-41d4-a716-446655440001",
                "state_version": 0,
                "workflow_version": "v1",
                "video_url": "https://example.com/video",
                "state_snapshot": {},
            }
        )

        self.assertEqual(payload.video_url, "https://example.com/video")

    def test_source_command_rejects_invalid_uuid(self):
        with self.assertRaises(ValidationError):
            AgentSourceCommandPayload.model_validate(
                {
                    "message_id": "msg-1",
                    "job_id": "not-uuid",
                    "user_id": "550e8400-e29b-41d4-a716-446655440001",
                    "state_version": 0,
                    "workflow_version": "v1",
                    "video_url": "https://example.com/video",
                    "state_snapshot": {},
                }
            )

    def test_interview_command_requires_state_snapshot(self):
        with self.assertRaises(ValidationError):
            AgentInterviewCommandPayload.model_validate(
                {
                    "message_id": "msg-1",
                    "job_id": "550e8400-e29b-41d4-a716-446655440000",
                    "state_version": 3,
                    "workflow_version": "v1",
                    "answer": "답변",
                }
            )

    def test_interview_command_allows_valid_payload(self):
        payload = AgentInterviewCommandPayload.model_validate(
            {
                "message_id": "msg-1",
                "job_id": "550e8400-e29b-41d4-a716-446655440000",
                "state_version": 3,
                "workflow_version": "v1",
                "answer": "답변",
                "state_snapshot": {"currentQuestion": "질문"},
            }
        )

        self.assertEqual(payload.answer, "답변")


if __name__ == "__main__":
    unittest.main()
