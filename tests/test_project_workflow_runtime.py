import asyncio
import importlib
import sys
import types
import unittest
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch


def _install_temporalio_stubs() -> None:
    if "temporalio" in sys.modules:
        return

    temporalio_module = types.ModuleType("temporalio")
    common_module = types.ModuleType("temporalio.common")
    exceptions_module = types.ModuleType("temporalio.exceptions")

    class RetryPolicy:
        def __init__(
            self,
            *,
            initial_interval=None,
            backoff_coefficient=None,
            maximum_interval=None,
            maximum_attempts=None,
            non_retryable_error_types=None,
        ):
            self.initial_interval = initial_interval
            self.backoff_coefficient = backoff_coefficient
            self.maximum_interval = maximum_interval
            self.maximum_attempts = maximum_attempts
            self.non_retryable_error_types = tuple(non_retryable_error_types or ())

    common_module.RetryPolicy = RetryPolicy

    class WorkflowStub:
        logger = Mock()

        @staticmethod
        def defn(*args, **kwargs):
            def decorator(target):
                return target

            return decorator

        @staticmethod
        def signal(*args, **kwargs):
            def decorator(target):
                return target

            return decorator

        @staticmethod
        def run(target):
            return target

        @staticmethod
        @contextmanager
        def imports_passed_through():
            yield

        unsafe = types.SimpleNamespace(imports_passed_through=imports_passed_through)
        execute_activity = AsyncMock()
        wait_condition = AsyncMock()
        info = Mock(return_value=SimpleNamespace(workflow_id="wf-stub", run_id="run-stub", task_queue="stub"))

    class ActivityStub:
        logger = Mock()

        @staticmethod
        def defn(target):
            return target

    class ApplicationError(Exception):
        pass

    temporalio_module.workflow = WorkflowStub
    temporalio_module.activity = ActivityStub
    exceptions_module.ApplicationError = ApplicationError
    sys.modules["temporalio"] = temporalio_module
    sys.modules["temporalio.common"] = common_module
    sys.modules["temporalio.exceptions"] = exceptions_module


_install_temporalio_stubs()
project_workflow = importlib.import_module("src.platform.workflows.project_workflow")
from src.platform.workflows.failure_classification import GenerationProcessingTimeoutError


class ProjectWorkflowRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.workflow = project_workflow.ProjectWorkflow()
        self.workflow._state.project_id = "project-1"
        project_workflow.workflow.logger = Mock()
        project_workflow.workflow.info = Mock(
            return_value=SimpleNamespace(workflow_id="wf-1", run_id="run-1", task_queue="project-lifecycle")
        )
        project_workflow.workflow.execute_activity = AsyncMock(return_value={})

    def test_activity_retry_policy_uses_configured_intervals_and_attempts(self):
        with patch.object(project_workflow.settings, "temporal_activity_retry_initial_interval_seconds", 3), \
             patch.object(project_workflow.settings, "temporal_activity_retry_max_attempts", 5), \
             patch.object(project_workflow.settings, "temporal_persistence_retry_initial_interval_seconds", 2), \
             patch.object(project_workflow.settings, "temporal_persistence_retry_max_attempts", 4):
            activity_policy = self.workflow._activity_retry_policy
            persistence_policy = self.workflow._persistence_activity_retry_policy

        self.assertEqual(activity_policy.initial_interval, timedelta(seconds=3))
        self.assertEqual(activity_policy.maximum_interval, timedelta(seconds=30))
        self.assertEqual(activity_policy.maximum_attempts, 5)
        self.assertEqual(activity_policy.backoff_coefficient, 2.0)
        self.assertIn("FastPt1QuestionGenerationError", activity_policy.non_retryable_error_types)
        self.assertIn("FastPt1TextClassificationError", activity_policy.non_retryable_error_types)
        self.assertIn("SlotReadinessEvaluationError", activity_policy.non_retryable_error_types)
        self.assertEqual(persistence_policy.initial_interval, timedelta(seconds=2))
        self.assertEqual(persistence_policy.maximum_interval, timedelta(seconds=10))
        self.assertEqual(persistence_policy.maximum_attempts, 4)

    def test_enqueue_planning_slot_answer_ignores_duplicate_pending_signal(self):
        payload = {
            "projectId": "project-1",
            "planningSessionId": "session-1",
            "messageType": "slot_answer",
            "payload": {
                "answer_source": "planning_pt1",
                "question_id": "q_target_audience",
                "slot_key": "target_audience",
                "selected_option_id": "a",
                "selected_option_value": "맞벌이 부부",
            },
        }

        self.workflow._enqueue_signal(project_workflow.SIGNAL_SUBMIT_PLANNING_MESSAGE, payload)
        self.workflow._enqueue_signal(project_workflow.SIGNAL_SUBMIT_PLANNING_MESSAGE, payload)

        self.assertEqual(len(self.workflow._pending_events), 1)

    def test_coalesce_planning_slot_answers_processes_latest_event_once(self):
        first = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_PLANNING_MESSAGE,
            {
                "projectId": "project-1",
                "planningSessionId": "session-1",
                "messageType": "slot_answer",
                "payload": {
                    "answer_source": "planning_pt1",
                    "question_id": "q_core_subject",
                    "slot_key": "core_subject",
                    "field_values": {"product_name": "에리카로봇청소기", "key_features": "자동세척"},
                },
            },
        )
        second = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_PLANNING_MESSAGE,
            {
                "projectId": "project-1",
                "planningSessionId": "session-1",
                "messageType": "slot_answer",
                "payload": {
                    "answer_source": "planning_pt1",
                    "question_id": "q_target_audience",
                    "slot_key": "target_audience",
                    "selected_option_id": "a",
                    "selected_option_value": "청소 시간이 부족한 맞벌이 부부",
                },
            },
        )
        third = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_PLANNING_MESSAGE,
            {
                "projectId": "project-1",
                "planningSessionId": "session-1",
                "messageType": "slot_answer",
                "payload": {
                    "answer_source": "planning_pt1",
                    "question_id": "q_cta_goal",
                    "slot_key": "cta_goal",
                    "selected_option_id": "b",
                    "selected_option_value": "특가 구매",
                },
            },
        )
        self.workflow._pending_events = [second, third]

        selected = self.workflow._coalesce_planning_slot_answer_events(first)

        self.assertIs(selected, third)
        self.assertEqual(self.workflow._pending_events, [])

    def test_execute_ai_activity_logs_failure_classification(self):
        project_workflow.workflow.execute_activity = AsyncMock(
            side_effect=RuntimeError("activity timed out while waiting for worker")
        )

        with self.assertRaises(RuntimeError):
            asyncio.run(
                self.workflow._execute_ai_activity(
                    "handle_generation_request",
                    object(),
                    {"projectId": "project-1"},
                )
            )

        project_workflow.workflow.logger.error.assert_called_once()
        extra = project_workflow.workflow.logger.error.call_args.kwargs["extra"]
        self.assertEqual(extra["activity_name"], "handle_generation_request")
        self.assertEqual(extra["failure_category"], "timeout")
        self.assertTrue(extra["retryable"])
        self.assertEqual(extra["exception_type"], "RuntimeError")

    def test_generation_activity_uses_frozen_temporal_timeouts_and_three_attempts(self):
        asyncio.run(
            self.workflow._execute_ai_activity(
                "handle_generation_request",
                object(),
                {"projectId": "project-1"},
            )
        )

        kwargs = project_workflow.workflow.execute_activity.await_args.kwargs
        self.assertEqual(kwargs["schedule_to_start_timeout"], timedelta(minutes=10))
        self.assertEqual(kwargs["start_to_close_timeout"], timedelta(minutes=5))
        self.assertEqual(kwargs["schedule_to_close_timeout"], timedelta(minutes=15))
        self.assertEqual(kwargs["retry_policy"].maximum_attempts, 3)

    def test_generation_temporal_timeouts_are_wrapped_to_terminal_categories(self):
        class TimeoutError(RuntimeError):
            def __init__(self, timeout_name):
                super().__init__(timeout_name)
                self.type = SimpleNamespace(name=timeout_name)

        cases = (
            ("SCHEDULE_TO_START", "generation_queue_timeout"),
            ("START_TO_CLOSE", "generation_processing_timeout"),
            ("SCHEDULE_TO_CLOSE", "generation_deadline_timeout"),
        )
        for timeout_name, category in cases:
            with self.subTest(timeout_name=timeout_name):
                project_workflow.workflow.execute_activity = AsyncMock(side_effect=TimeoutError(timeout_name))
                project_workflow.workflow.logger = Mock()

                with self.assertRaisesRegex(RuntimeError, timeout_name):
                    asyncio.run(
                        self.workflow._execute_ai_activity(
                            "handle_generation_request",
                            object(),
                            {"projectId": "project-1"},
                        )
                    )

                extra = project_workflow.workflow.logger.error.call_args.kwargs["extra"]
                self.assertEqual(extra["failure_category"], category)
                self.assertFalse(extra["retryable"])

    def test_generation_timeout_records_failure_once_and_skips_success_path(self):
        self.workflow._state.current_step = "GENERATION"
        self.workflow._execute_persistence_activity = AsyncMock(
            return_value={
                "status": "APPLIED",
                "projectId": "project-1",
                "projectStatus": "FAILED",
            }
        )
        queued_event = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_REQUEST_GENERATION,
            {
                "projectId": "project-1",
                "generationRequestId": "gen-1",
                "briefVersionId": "brief-1",
                "generationMode": "GUIDE",
            },
        )

        with patch.object(
            project_workflow,
            "handle_generation_request_step",
            AsyncMock(side_effect=GenerationProcessingTimeoutError("START_TO_CLOSE")),
        ), self.assertRaises(GenerationProcessingTimeoutError):
            asyncio.run(self.workflow._apply_event(queued_event))

        self.workflow._execute_persistence_activity.assert_awaited_once()
        activity_name, payload = self.workflow._execute_persistence_activity.await_args.args
        self.assertEqual(activity_name, project_workflow.ACTIVITY_RECORD_PROJECT_FAILURE)
        self.assertEqual(payload["payload"]["failureCategory"], "generation_processing_timeout")
        self.assertEqual(payload["generationRequestId"], "gen-1")

    def test_optional_persistence_activity_logs_and_suppresses_failure(self):
        project_workflow.workflow.execute_activity = AsyncMock(
            side_effect=RuntimeError("progress update failed")
        )

        result = asyncio.run(
            self.workflow._execute_optional_persistence_activity(
                "updateBenchmarkProgress",
                {"projectId": "project-1", "benchmarkSubmissionId": "benchmark-1"},
            )
        )

        self.assertIsNone(result)
        project_workflow.workflow.logger.warning.assert_called_once()
        extra = project_workflow.workflow.logger.warning.call_args.kwargs["extra"]
        self.assertEqual(extra["activity_name"], "updateBenchmarkProgress")
        self.assertEqual(extra["exception_type"], "RuntimeError")

    def test_apply_event_records_failure_context_for_signal_pipeline(self):
        self.workflow._state.current_step = "INTAKE_FORM"
        self.workflow._execute_persistence_activity = AsyncMock(
            return_value={
                "status": "APPLIED",
                "projectId": "project-1",
                "projectStatus": "FAILED",
            }
        )
        queued_event = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_INTAKE,
            {
                "projectId": "project-1",
                "intakeSubmissionId": "intake-1",
                "category": "PRODUCT_PROMOTION",
                "normalizedPayload": {},
            },
        )

        with patch.object(
            project_workflow,
            "handle_planning_step",
            AsyncMock(side_effect=RuntimeError("activity timed out while waiting for worker")),
        ):
            asyncio.run(self.workflow._apply_event(queued_event))

        self.assertEqual(self.workflow._state.last_failed_signal_name, project_workflow.SIGNAL_SUBMIT_INTAKE)
        self.assertEqual(self.workflow._state.last_failed_operation_name, "handle_intake_submission")
        self.assertEqual(self.workflow._state.last_failure_category, "timeout")
        self.assertTrue(self.workflow._state.last_failure_retryable)

    def test_retryable_planning_failure_persistence_includes_workflow_attempt_id(self):
        self.workflow._state.current_step = "INTAKE_FORM"
        attempt_id = "attempt-pt1-1"
        queued_event = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_INTAKE,
            {
                "projectId": "project-1",
                "intakeSubmissionId": "intake-1",
                "category": "PRODUCT_PROMOTION",
                "normalizedPayload": {
                    "attemptId": attempt_id,
                    "category": "PRODUCT_PROMOTION",
                },
            },
        )

        async def persistence_side_effect(activity_name, payload):
            if activity_name == project_workflow.ACTIVITY_RECORD_PROJECT_FAILURE:
                return {
                    "status": "APPLIED",
                    "projectId": "project-1",
                    "projectStatus": "FAILED",
                }
            raise AssertionError(f"unexpected persistence activity: {activity_name}")

        self.workflow._execute_persistence_activity = AsyncMock(side_effect=persistence_side_effect)

        with patch.object(
            project_workflow,
            "handle_planning_step",
            AsyncMock(side_effect=RuntimeError("Gemini model timed out while generating PT1 questions")),
        ):
            asyncio.run(self.workflow._apply_event(queued_event))

        failure_payload = self.workflow._execute_persistence_activity.await_args.args[1]
        self.assertEqual(failure_payload["attemptId"], attempt_id)
        self.assertEqual(failure_payload["payload"]["attemptId"], attempt_id)
        self.assertEqual(self.workflow._state.last_failure_category, "llm_timeout")

    def test_retryable_benchmark_failure_requires_committed_ack_before_workflow_continues(self):
        self.workflow._state.current_step = "BENCHMARK_ANALYSIS"
        submission_id = "submission-1"
        queued_event = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_BENCHMARK,
            {
                "projectId": "project-1",
                "benchmarkSubmissionId": submission_id,
                "sourceUrl": "https://example.test/video",
                "normalizedSourceUrl": "https://example.test/video",
                "platformType": "YOUTUBE",
            },
        )

        async def persistence_side_effect(activity_name, payload):
            if activity_name == project_workflow.ACTIVITY_FETCH_BENCHMARK_CONTEXT:
                return {"projectId": "project-1"}
            if activity_name == project_workflow.ACTIVITY_RECORD_PROJECT_FAILURE:
                self.assertEqual(payload["benchmarkSubmissionId"], submission_id)
                self.assertEqual(payload["payload"]["benchmarkSubmissionId"], submission_id)
                return {
                    "status": "APPLIED",
                    "projectId": "project-1",
                    "benchmarkSubmissionId": submission_id,
                    "projectStatus": "FAILED",
                    "submissionStatus": "FAILED",
                    "creditStatus": "RELEASED",
                    "releasedAmount": 400,
                }
            raise AssertionError(f"unexpected persistence activity: {activity_name}")

        self.workflow._execute_persistence_activity = AsyncMock(side_effect=persistence_side_effect)
        self.workflow._execute_ai_activity = AsyncMock(
            side_effect=RuntimeError("Gemini model timed out while analyzing benchmark")
        )

        asyncio.run(self.workflow._apply_event(queued_event))

        failure_payload = self.workflow._execute_persistence_activity.await_args.args[1]
        self.assertEqual(failure_payload["benchmarkSubmissionId"], submission_id)
        self.assertEqual(self.workflow._state.last_failure_category, "llm_timeout")

    def test_benchmark_failure_does_not_continue_on_unverified_ack(self):
        self.workflow._state.current_step = "BENCHMARK_ANALYSIS"
        queued_event = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_BENCHMARK,
            {
                "projectId": "project-1",
                "benchmarkSubmissionId": "submission-1",
                "sourceUrl": "https://example.test/video",
                "normalizedSourceUrl": "https://example.test/video",
                "platformType": "YOUTUBE",
            },
        )

        async def persistence_side_effect(activity_name, payload):
            if activity_name == project_workflow.ACTIVITY_FETCH_BENCHMARK_CONTEXT:
                return {"projectId": "project-1"}
            if activity_name == project_workflow.ACTIVITY_RECORD_PROJECT_FAILURE:
                return {
                    "status": "APPLIED",
                    "projectId": "project-1",
                    "benchmarkSubmissionId": "submission-1",
                    "projectStatus": "ANALYZING",
                    "submissionStatus": "ANALYZING",
                    "creditStatus": "RESERVED",
                }
            raise AssertionError(f"unexpected persistence activity: {activity_name}")

        self.workflow._execute_persistence_activity = AsyncMock(side_effect=persistence_side_effect)
        self.workflow._execute_ai_activity = AsyncMock(
            side_effect=RuntimeError("Gemini model timed out while analyzing benchmark")
        )

        with self.assertRaisesRegex(RuntimeError, "timed out while analyzing benchmark"):
            asyncio.run(self.workflow._apply_event(queued_event))

    def test_submit_intake_persists_planning_result_with_workflow_attempt_id(self):
        self.workflow._state.current_step = "INTAKE_FORM"
        attempt_id = "attempt-pt1-1"
        queued_event = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_INTAKE,
            {
                "projectId": "project-1",
                "intakeSubmissionId": "intake-1",
                "category": "PRODUCT_PROMOTION",
                "normalizedPayload": {
                    "attemptId": attempt_id,
                    "category": "PRODUCT_PROMOTION",
                },
            },
        )
        planning_result = {
            "planningSessionId": "session-1",
            "planningMode": "pt1",
            "readyForApproval": False,
            "evaluationTrace": {"stage": "planning_pt1"},
        }

        async def persistence_side_effect(activity_name, payload):
            if activity_name == project_workflow.ACTIVITY_FETCH_PLANNING_CONTEXT:
                return {"projectId": "project-1"}
            if activity_name == project_workflow.ACTIVITY_PERSIST_PLANNING_RESULT:
                return {"applied": True, "ignored": False}
            raise AssertionError(f"unexpected persistence activity: {activity_name}")

        self.workflow._execute_persistence_activity = AsyncMock(side_effect=persistence_side_effect)
        self.workflow._execute_ai_activity = AsyncMock(return_value=planning_result)

        asyncio.run(self.workflow._apply_event(queued_event))

        persist_payload = self.workflow._execute_persistence_activity.await_args_list[1].args[1]
        ai_context = self.workflow._execute_ai_activity.await_args.args[2]
        self.assertEqual(persist_payload["attemptId"], attempt_id)
        self.assertEqual(persist_payload["payload"]["attemptId"], attempt_id)
        self.assertEqual(ai_context["workflowSignalPayload"]["normalizedPayload"]["attemptId"], attempt_id)

    def test_apply_event_reraises_non_retryable_failure_after_persistence(self):
        self.workflow._state.current_step = "INTAKE_FORM"
        queued_event = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_INTAKE,
            {
                "projectId": "project-1",
                "intakeSubmissionId": "intake-1",
                "category": "PRODUCT_PROMOTION",
                "normalizedPayload": {},
            },
        )

        with patch.object(
            project_workflow,
            "handle_planning_step",
            AsyncMock(side_effect=ValueError("benchmark source url is required")),
        ):
            with self.assertRaises(ValueError):
                asyncio.run(self.workflow._apply_event(queued_event))

        self.assertEqual(self.workflow._state.last_failure_category, "validation")
        self.assertFalse(self.workflow._state.last_failure_retryable)

    def test_apply_event_reraises_retryable_failure_when_failure_persistence_fails(self):
        self.workflow._state.current_step = "INTAKE_FORM"
        self.workflow._execute_persistence_activity = AsyncMock(side_effect=RuntimeError("failure persistence down"))
        queued_event = project_workflow.QueuedWorkflowEvent(
            project_workflow.SIGNAL_SUBMIT_INTAKE,
            {
                "projectId": "project-1",
                "intakeSubmissionId": "intake-1",
                "category": "PRODUCT_PROMOTION",
                "normalizedPayload": {},
            },
        )

        with patch.object(
            project_workflow,
            "handle_planning_step",
            AsyncMock(side_effect=RuntimeError("activity timed out while waiting for worker")),
        ):
            with self.assertRaises(RuntimeError) as context:
                asyncio.run(self.workflow._apply_event(queued_event))

        self.assertEqual(str(context.exception), "activity timed out while waiting for worker")
        self.assertTrue(self.workflow._state.last_failure_retryable)


if __name__ == "__main__":
    unittest.main()
