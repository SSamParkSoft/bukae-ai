import json
import unittest
from unittest.mock import Mock

from src.agent.runtime_registry import clear_runtime_registry, mark_job_terminal
from src.worker.interview_consumer import (
    _clear_message_cursor_cache,
    _safe_basic_nack,
    handle_interview_message,
    process_user_answer,
)

TEST_JOB_ID = "550e8400-e29b-41d4-a716-446655440000"


class InterviewConsumerTest(unittest.TestCase):
    def setUp(self):
        clear_runtime_registry()
        _clear_message_cursor_cache()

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

    def test_process_user_answer_skips_terminal_snapshot(self):
        status_logger_mock = Mock()
        resume_agent_workflow_mock = Mock()

        process_user_answer(
            TEST_JOB_ID,
            "중복 답변",
            {
                "runMetadata": {"terminal_status": "COMPLETED"},
                "finalFilmingGuide": {"ok": True},
                "finalScript": "done",
            },
            None,
            None,
            status_logger_obj=status_logger_mock,
            resume_agent_workflow_fn=resume_agent_workflow_mock,
        )

        status_logger_mock.push_log.assert_not_called()
        resume_agent_workflow_mock.assert_not_called()

    def test_process_user_answer_skips_terminal_job_from_runtime_registry(self):
        status_logger_mock = Mock()
        resume_agent_workflow_mock = Mock()
        mark_job_terminal(TEST_JOB_ID, "COMPLETED")

        process_user_answer(
            TEST_JOB_ID,
            "중복 답변",
            {"currentQuestion": "질문"},
            6,
            6,
            status_logger_obj=status_logger_mock,
            resume_agent_workflow_fn=resume_agent_workflow_mock,
        )

        status_logger_mock.push_log.assert_not_called()
        resume_agent_workflow_mock.assert_not_called()

    def test_process_user_answer_skips_terminal_snapshot_when_urls_exist(self):
        status_logger_mock = Mock()
        resume_agent_workflow_mock = Mock()

        process_user_answer(
            TEST_JOB_ID,
            "중복 답변",
            {
                "jobStatus": "COMPLETED",
                "guideUrl": "https://cdn.example.com/guide.json",
                "scriptUrl": "https://cdn.example.com/script.md",
            },
            8,
            8,
            status_logger_obj=status_logger_mock,
            resume_agent_workflow_fn=resume_agent_workflow_mock,
        )

        status_logger_mock.push_log.assert_not_called()
        resume_agent_workflow_mock.assert_not_called()

    def test_process_user_answer_skips_immediate_recovery_after_user_answer(self):
        status_logger_mock = Mock()
        resume_agent_workflow_mock = Mock()

        process_user_answer(
            TEST_JOB_ID,
            "첫 답변",
            {"currentQuestion": "질문"},
            10,
            10,
            status_logger_obj=status_logger_mock,
            resume_agent_workflow_fn=resume_agent_workflow_mock,
        )

        process_user_answer(
            TEST_JOB_ID,
            None,
            {"currentQuestion": "질문"},
            10,
            10,
            trigger_type="recovery",
            status_logger_obj=status_logger_mock,
            resume_agent_workflow_fn=resume_agent_workflow_mock,
        )

        self.assertEqual(resume_agent_workflow_mock.call_count, 1)

    def test_safe_basic_nack_skips_when_channel_is_closed(self):
        channel = Mock()
        channel.is_open = False

        _safe_basic_nack(channel, "tag-1")

        channel.basic_nack.assert_not_called()


if __name__ == "__main__":
    unittest.main()
