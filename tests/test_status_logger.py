import unittest
from unittest.mock import Mock
import json

from src.utils.status_logger import AgentStatusLogger, clear_runtime_status_context, set_runtime_status_context


class StatusLoggerTest(unittest.TestCase):
    def test_non_terminal_stage_skips_when_channel_missing(self):
        logger = AgentStatusLogger()
        logger._get_channel = Mock(return_value=None)

        logger.push_log("550e8400-e29b-41d4-a716-446655440000", "ANALYZING", "progress")

    def test_terminal_stage_raises_when_channel_missing(self):
        logger = AgentStatusLogger()
        logger._get_channel = Mock(return_value=None)

        with self.assertRaises(RuntimeError):
            logger.push_log("550e8400-e29b-41d4-a716-446655440000", "FAILED", "boom")

    def test_terminal_stage_retries_once_then_succeeds(self):
        logger = AgentStatusLogger()
        first_channel = Mock()
        second_channel = Mock()
        logger._get_channel = Mock(side_effect=[first_channel, second_channel])
        logger._publish_payload = Mock(side_effect=[RuntimeError("first"), None])

        logger.push_log("550e8400-e29b-41d4-a716-446655440000", "COMPLETED", "done", {
            "guideUrl": "https://cdn.example.com/guide.json",
            "scriptUrl": "https://cdn.example.com/script.md",
        })

        self.assertEqual(logger._publish_payload.call_count, 2)

    def test_push_log_includes_message_id_and_question_for_interview_pending(self):
        logger = AgentStatusLogger()
        channel = Mock()
        logger._get_channel = Mock(return_value=channel)
        captured_payloads = []

        def capture_payload(_channel, payload):
            captured_payloads.append(payload)

        logger._publish_payload = capture_payload

        logger.push_log(
            "550e8400-e29b-41d4-a716-446655440000",
            "INTERVIEW_PENDING",
            "질문",
            {"question": "질문"},
        )

        self.assertEqual(len(captured_payloads), 1)
        self.assertIn("message_id", captured_payloads[0])
        self.assertEqual(captured_payloads[0]["question"], "질문")

    def test_push_log_merges_runtime_context(self):
        logger = AgentStatusLogger()
        channel = Mock()
        logger._get_channel = Mock(return_value=channel)
        captured_payloads = []

        def capture_payload(_channel, payload):
            captured_payloads.append(payload)

        logger._publish_payload = capture_payload
        set_runtime_status_context(state_version=7, workflow_version="v3")
        try:
            logger.push_log("550e8400-e29b-41d4-a716-446655440000", "ANALYZING", "progress")
        finally:
            clear_runtime_status_context()

        self.assertEqual(captured_payloads[0]["state_version"], 7)
        self.assertEqual(captured_payloads[0]["workflow_version"], "v3")

    def test_push_log_enriches_state_snapshot_with_runtime_versions(self):
        logger = AgentStatusLogger()
        channel = Mock()
        logger._get_channel = Mock(return_value=channel)
        captured_payloads = []

        def capture_payload(_channel, payload):
            captured_payloads.append(payload)

        logger._publish_payload = capture_payload
        set_runtime_status_context(state_version=9, workflow_version="v5")
        try:
            logger.push_log(
                "550e8400-e29b-41d4-a716-446655440000",
                "INTERVIEW_PENDING",
                "질문",
                {
                    "question": "질문",
                    "state_snapshot": {"currentQuestion": "질문"},
                },
            )
        finally:
            clear_runtime_status_context()

        snapshot = captured_payloads[0]["state_snapshot"]
        self.assertEqual(snapshot["stateVersion"], 9)
        self.assertEqual(snapshot["workflowVersion"], "v5")


if __name__ == "__main__":
    unittest.main()
