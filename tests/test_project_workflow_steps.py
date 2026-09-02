import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from src.platform.workflows.workflow_steps import (
    PlanningPersistenceResultError,
    apply_planning_state_transition,
    handle_brief_approval_step,
    handle_generation_request_step,
    handle_planning_step,
    handle_submit_benchmark_step,
)


class ProjectWorkflowStepsTest(unittest.TestCase):
    def test_handle_submit_benchmark_step_updates_state_and_executes_pipeline(self):
        state = SimpleNamespace(status="CREATED", current_step="PROJECT_CREATED")
        fetch_benchmark_context = AsyncMock(return_value={"projectId": "project-1"})
        run_benchmark = AsyncMock(return_value={"benchmarkProfile": {"videoType": "상품홍보"}})
        persist_benchmark_result = AsyncMock()

        asyncio.run(
            handle_submit_benchmark_step(
                state=state,
                project_id="project-1",
                benchmark_submission_id="benchmark-1",
                fetch_benchmark_context=fetch_benchmark_context,
                run_benchmark=run_benchmark,
                persist_benchmark_result=persist_benchmark_result,
            )
        )

        self.assertEqual(state.status, "INTAKE_READY")
        self.assertEqual(state.current_step, "INTAKE_FORM")
        fetch_benchmark_context.assert_awaited_once()
        run_benchmark.assert_awaited_once_with({"projectId": "project-1"})
        persist_benchmark_result.assert_awaited_once_with({"benchmarkProfile": {"videoType": "상품홍보"}})

    def test_handle_planning_step_applies_finalize_ready_transition(self):
        state = SimpleNamespace(status="INTAKE_READY", current_step="INTAKE_FORM")
        fetch_planning_context = AsyncMock(return_value={"projectId": "project-1"})
        run_planning = AsyncMock(return_value={"planningMode": "finalize", "readyForApproval": True})
        persist_planning_result = AsyncMock(return_value=None)

        asyncio.run(
            handle_planning_step(
                state=state,
                pre_status="PLANNING_READY",
                fetch_planning_context=fetch_planning_context,
                run_planning=run_planning,
                persist_planning_result=persist_planning_result,
                apply_planning_state=apply_planning_state_transition,
            )
        )

        self.assertEqual(state.status, "BRIEF_APPROVED")
        self.assertEqual(state.current_step, "GENERATION")
        persist_planning_result.assert_awaited_once_with({"planningMode": "finalize", "readyForApproval": True})

    def test_handle_planning_step_applies_transition_when_persistence_applied(self):
        state = SimpleNamespace(status="INTAKE_READY", current_step="INTAKE_FORM")
        fetch_planning_context = AsyncMock(return_value={"projectId": "project-1"})
        run_planning = AsyncMock(return_value={"planningMode": "finalize", "readyForApproval": True})
        persist_planning_result = AsyncMock(return_value={"applied": True, "ignored": False})

        asyncio.run(
            handle_planning_step(
                state=state,
                pre_status="PLANNING_READY",
                fetch_planning_context=fetch_planning_context,
                run_planning=run_planning,
                persist_planning_result=persist_planning_result,
                apply_planning_state=apply_planning_state_transition,
            )
        )

        self.assertEqual(state.status, "BRIEF_APPROVED")
        self.assertEqual(state.current_step, "GENERATION")

    def test_handle_planning_step_does_not_advance_when_persistence_ignored(self):
        state = SimpleNamespace(status="INTAKE_READY", current_step="INTAKE_FORM")
        fetch_planning_context = AsyncMock(return_value={"projectId": "project-1"})
        run_planning = AsyncMock(return_value={"planningMode": "finalize", "readyForApproval": True})
        persist_planning_result = AsyncMock(
            return_value={
                "applied": False,
                "ignored": True,
                "ignoreReason": "STALE_ATTEMPT",
                "projectStatus": "PLANNING_IN_PROGRESS",
                "currentStep": "PLANNING",
            }
        )

        asyncio.run(
            handle_planning_step(
                state=state,
                pre_status="PLANNING_READY",
                fetch_planning_context=fetch_planning_context,
                run_planning=run_planning,
                persist_planning_result=persist_planning_result,
                apply_planning_state=apply_planning_state_transition,
            )
        )

        self.assertEqual(state.status, "PLANNING_IN_PROGRESS")
        self.assertEqual(state.current_step, "PLANNING")

    def test_handle_planning_step_rejects_malformed_persistence_response(self):
        state = SimpleNamespace(status="INTAKE_READY", current_step="INTAKE_FORM")
        fetch_planning_context = AsyncMock(return_value={"projectId": "project-1"})
        run_planning = AsyncMock(return_value={"planningMode": "finalize", "readyForApproval": True})
        persist_planning_result = AsyncMock(return_value={"projectStatus": "BRIEF_APPROVED"})

        with self.assertRaises(PlanningPersistenceResultError):
            asyncio.run(
                handle_planning_step(
                    state=state,
                    pre_status="PLANNING_READY",
                    fetch_planning_context=fetch_planning_context,
                    run_planning=run_planning,
                    persist_planning_result=persist_planning_result,
                    apply_planning_state=apply_planning_state_transition,
                )
            )

    def test_handle_generation_request_step_completes_workflow(self):
        state = SimpleNamespace(status="BRIEF_APPROVED", current_step="GENERATION")
        fetch_generation_context = AsyncMock(return_value={"projectId": "project-1", "generationRequestId": "gen-1"})
        run_generation = AsyncMock(return_value={"guide": {"title": "초안"}})
        persist_generation_result = AsyncMock()

        asyncio.run(
            handle_generation_request_step(
                state=state,
                fetch_generation_context=fetch_generation_context,
                run_generation=run_generation,
                persist_generation_result=persist_generation_result,
            )
        )

        self.assertEqual(state.status, "COMPLETED")
        self.assertEqual(state.current_step, "RESULT")
        persist_generation_result.assert_awaited_once_with({"guide": {"title": "초안"}})

    def test_handle_generation_request_step_does_not_persist_after_activity_timeout(self):
        state = SimpleNamespace(status="BRIEF_APPROVED", current_step="GENERATION")
        fetch_generation_context = AsyncMock(return_value={"projectId": "project-1", "generationRequestId": "gen-1"})
        run_generation = AsyncMock(side_effect=RuntimeError("generation Temporal timeout: START_TO_CLOSE"))
        persist_generation_result = AsyncMock()

        with self.assertRaisesRegex(RuntimeError, "START_TO_CLOSE"):
            asyncio.run(
                handle_generation_request_step(
                    state=state,
                    fetch_generation_context=fetch_generation_context,
                    run_generation=run_generation,
                    persist_generation_result=persist_generation_result,
                )
            )

        persist_generation_result.assert_not_awaited()

    def test_brief_approval_step_only_updates_state_and_delegates_once(self):
        state = SimpleNamespace(status="CREATED", current_step="PROJECT_CREATED")
        brief_approval = AsyncMock()

        asyncio.run(handle_brief_approval_step(state=state, approve_brief=brief_approval))
        self.assertEqual(state.status, "BRIEF_APPROVED")
        self.assertEqual(state.current_step, "GENERATION")

        brief_approval.assert_awaited_once()

    def test_apply_planning_state_transition_falls_back_to_planning(self):
        state = SimpleNamespace(status="PLANNING_READY", current_step="PLANNING")

        apply_planning_state_transition(state, {"readyForApproval": False})

        self.assertEqual(state.status, "PLANNING_IN_PROGRESS")
        self.assertEqual(state.current_step, "PLANNING")


if __name__ == "__main__":
    unittest.main()
