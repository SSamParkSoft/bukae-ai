import json
import unittest
from unittest.mock import Mock

from src.worker.interview_consumer import handle_interview_message, process_user_answer

TEST_JOB_ID = "550e8400-e29b-41d4-a716-446655440000"


class InterviewConsumerTest(unittest.TestCase):
    def test_handle_interview_message_runs_resume_flow(self):
        process_user_answer_mock = Mock()
        job_id = TEST_JOB_ID

        handle_interview_message(
            json.dumps({
                "message_id": "msg-1",
                "job_id": job_id,
                "answer": "테스트 답변",
                "state_snapshot": {"currentQuestion": "질문"},
                "state_version": 5,
                "command_version": 2,
                "workflow_version": "v2",
                "trigger_type": "user_answer",
            }).encode("utf-8"),
            process_user_answer_fn=process_user_answer_mock,
        )

        process_user_answer_mock.assert_called_once_with(
            job_id,
            "테스트 답변",
            {"currentQuestion": "질문"},
            5,
            2,
            "v2",
            "user_answer",
        )

    def test_handle_interview_message_rejects_invalid_payload(self):
        with self.assertRaises(ValueError):
            handle_interview_message(
                json.dumps({
                    "message_id": "msg-1",
                    "job_id": "job-123",
                    "answer": "테스트 답변",
                    "state_version": 1,
                    "workflow_version": "v1",
                }).encode("utf-8"),
                process_user_answer_fn=Mock(),
            )

    def test_process_user_answer_reraises_when_resume_fails(self):
        status_logger_mock = Mock()
        resume_agent_workflow_mock = Mock(side_effect=RuntimeError("resume failed"))

        with self.assertRaises(RuntimeError):
            process_user_answer(
                TEST_JOB_ID,
                "테스트 답변",
                {"currentQuestion": "질문"},
                None,
                None,
                status_logger_obj=status_logger_mock,
                resume_agent_workflow_fn=resume_agent_workflow_mock,
            )

        pushed_stages = [call.args[1] for call in status_logger_mock.push_log.call_args_list]
        self.assertEqual(pushed_stages, ["ANALYZING", "FAILED"])


if __name__ == "__main__":
    unittest.main()
