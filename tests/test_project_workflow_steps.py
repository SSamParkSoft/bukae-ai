import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from src.platform.workflows.workflow_steps import (
    apply_planning_state_transition,
    handle_brief_approval_step,
    handle_category_selection_step,
    handle_generation_request_step,
    handle_planning_step,
    handle_reference_selection_step,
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
                fetch_benchmark_context=fetch_benchmark_context,
                run_benchmark=run_benchmark,
                persist_benchmark_result=persist_benchmark_result,
            )
        )

        self.assertEqual(state.status, "REFERENCE_SELECTION_READY")
        self.assertEqual(state.current_step, "REFERENCE_SELECTION")
        fetch_benchmark_context.assert_awaited_once()
        run_benchmark.assert_awaited_once_with({"projectId": "project-1"})
        persist_benchmark_result.assert_awaited_once_with({"benchmarkProfile": {"videoType": "상품홍보"}})

    def test_handle_planning_step_applies_ready_for_approval_transition(self):
        state = SimpleNamespace(status="INTAKE_READY", current_step="INTAKE_FORM")
        fetch_planning_context = AsyncMock(return_value={"projectId": "project-1"})
        run_planning = AsyncMock(return_value={"readyForApproval": True})
        persist_planning_result = AsyncMock()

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

        self.assertEqual(state.status, "BRIEF_REVIEW_READY")
        self.assertEqual(state.current_step, "BRIEF_REVIEW")
        persist_planning_result.assert_awaited_once_with({"readyForApproval": True})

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

    def test_simple_steps_only_update_state_and_delegate_once(self):
        state = SimpleNamespace(status="CREATED", current_step="PROJECT_CREATED")
        reference_selection = AsyncMock()
        category_selection = AsyncMock()
        brief_approval = AsyncMock()

        asyncio.run(handle_reference_selection_step(state=state, submit_reference_selection=reference_selection))
        self.assertEqual(state.current_step, "CATEGORY_SELECTION")

        asyncio.run(handle_category_selection_step(state=state, select_category=category_selection))
        self.assertEqual(state.current_step, "INTAKE_FORM")

        asyncio.run(handle_brief_approval_step(state=state, approve_brief=brief_approval))
        self.assertEqual(state.status, "BRIEF_APPROVED")
        self.assertEqual(state.current_step, "GENERATION")

        reference_selection.assert_awaited_once()
        category_selection.assert_awaited_once()
        brief_approval.assert_awaited_once()

    def test_apply_planning_state_transition_falls_back_to_planning(self):
        state = SimpleNamespace(status="PLANNING_READY", current_step="PLANNING")

        apply_planning_state_transition(state, {"readyForApproval": False})

        self.assertEqual(state.status, "PLANNING_IN_PROGRESS")
        self.assertEqual(state.current_step, "PLANNING")


if __name__ == "__main__":
    unittest.main()
