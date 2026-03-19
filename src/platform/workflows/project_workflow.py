from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from src.platform.activities.benchmark_activities import (
        handle_benchmark_submission,
        handle_reference_selection,
    )
    from src.platform.activities.generation_activities import (
        handle_brief_approval,
        handle_generation_request,
    )
    from src.platform.activities.planning_activities import (
        handle_brief_revision_request,
        handle_category_selection,
        handle_intake_submission,
        handle_planning_message,
    )
    from src.platform.contracts import (
        ACTIVITY_FETCH_BENCHMARK_CONTEXT,
        ACTIVITY_FETCH_GENERATION_CONTEXT,
        ACTIVITY_FETCH_PLANNING_CONTEXT,
        ACTIVITY_PERSIST_BENCHMARK_ANALYSIS,
        ACTIVITY_PERSIST_GENERATION_RESULT,
        ACTIVITY_PERSIST_PLANNING_RESULT,
        PROJECT_WORKFLOW_NAME,
        SIGNAL_APPROVE_BRIEF,
        SIGNAL_REQUEST_BRIEF_REVISION,
        SIGNAL_REQUEST_GENERATION,
        SIGNAL_SELECT_CATEGORY,
        SIGNAL_SUBMIT_BENCHMARK,
        SIGNAL_SUBMIT_INTAKE,
        SIGNAL_SUBMIT_PLANNING_MESSAGE,
        SIGNAL_SUBMIT_REFERENCE_SELECTION,
        ApproveBriefSignalInput,
        ProjectWorkflowStartInput,
        RequestBriefRevisionSignalInput,
        RequestGenerationSignalInput,
        SelectCategorySignalInput,
        SubmitBenchmarkSignalInput,
        SubmitIntakeSignalInput,
        SubmitPlanningMessageSignalInput,
        SubmitReferenceSelectionSignalInput,
    )
    from src.platform.workflows.models import ProjectWorkflowRuntimeState, QueuedWorkflowEvent
    from src.utils.settings import settings


@workflow.defn(name=PROJECT_WORKFLOW_NAME)
class ProjectWorkflow:
    def __init__(self) -> None:
        self._state = ProjectWorkflowRuntimeState(
            project_id="",
            status="CREATED",
            current_step="PROJECT_CREATED",
        )
        self._pending_events: list[QueuedWorkflowEvent] = []

    @workflow.run
    async def run(self, raw_request: dict[str, Any]) -> None:
        request = ProjectWorkflowStartInput.model_validate(raw_request)
        self._state = ProjectWorkflowRuntimeState(
            project_id=request.project_id,
            status="CREATED",
            current_step="PROJECT_CREATED",
        )

        while True:
            await workflow.wait_condition(lambda: bool(self._pending_events))
            queued_event = self._pending_events.pop(0)
            await self._apply_event(queued_event)

    @workflow.signal(name=SIGNAL_SUBMIT_BENCHMARK)
    def submit_benchmark(self, payload: dict[str, Any]) -> None:
        self._pending_events.append(QueuedWorkflowEvent(SIGNAL_SUBMIT_BENCHMARK, payload))

    @workflow.signal(name=SIGNAL_SUBMIT_REFERENCE_SELECTION)
    def submit_reference_selection(self, payload: dict[str, Any]) -> None:
        self._pending_events.append(QueuedWorkflowEvent(SIGNAL_SUBMIT_REFERENCE_SELECTION, payload))

    @workflow.signal(name=SIGNAL_SELECT_CATEGORY)
    def select_category(self, payload: dict[str, Any]) -> None:
        self._pending_events.append(QueuedWorkflowEvent(SIGNAL_SELECT_CATEGORY, payload))

    @workflow.signal(name=SIGNAL_SUBMIT_INTAKE)
    def submit_intake(self, payload: dict[str, Any]) -> None:
        self._pending_events.append(QueuedWorkflowEvent(SIGNAL_SUBMIT_INTAKE, payload))

    @workflow.signal(name=SIGNAL_SUBMIT_PLANNING_MESSAGE)
    def submit_planning_message(self, payload: dict[str, Any]) -> None:
        self._pending_events.append(QueuedWorkflowEvent(SIGNAL_SUBMIT_PLANNING_MESSAGE, payload))

    @workflow.signal(name=SIGNAL_APPROVE_BRIEF)
    def approve_brief(self, payload: dict[str, Any]) -> None:
        self._pending_events.append(QueuedWorkflowEvent(SIGNAL_APPROVE_BRIEF, payload))

    @workflow.signal(name=SIGNAL_REQUEST_BRIEF_REVISION)
    def request_brief_revision(self, payload: dict[str, Any]) -> None:
        self._pending_events.append(QueuedWorkflowEvent(SIGNAL_REQUEST_BRIEF_REVISION, payload))

    @workflow.signal(name=SIGNAL_REQUEST_GENERATION)
    def request_generation(self, payload: dict[str, Any]) -> None:
        self._pending_events.append(QueuedWorkflowEvent(SIGNAL_REQUEST_GENERATION, payload))

    async def _apply_event(self, queued_event: QueuedWorkflowEvent) -> None:
        self._state.last_signal_name = queued_event.signal_name

        if queued_event.signal_name == SIGNAL_SUBMIT_BENCHMARK:
            payload = SubmitBenchmarkSignalInput.model_validate(queued_event.payload)
            self._state.status = "BENCHMARK_ANALYZING"
            self._state.current_step = "BENCHMARK_ANALYSIS"
            benchmark_context = await workflow.execute_activity(
                ACTIVITY_FETCH_BENCHMARK_CONTEXT,
                {"projectId": payload.project_id},
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            benchmark_result = await workflow.execute_activity(
                handle_benchmark_submission,
                benchmark_context,
                start_to_close_timeout=self._activity_timeout,
            )
            await workflow.execute_activity(
                ACTIVITY_PERSIST_BENCHMARK_ANALYSIS,
                {"projectId": payload.project_id, "payload": benchmark_result},
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            self._state.status = "REFERENCE_SELECTION_READY"
            self._state.current_step = "REFERENCE_SELECTION"
        elif queued_event.signal_name == SIGNAL_SUBMIT_REFERENCE_SELECTION:
            payload = SubmitReferenceSelectionSignalInput.model_validate(queued_event.payload)
            self._state.status = "INTAKE_READY"
            self._state.current_step = "CATEGORY_SELECTION"
            await workflow.execute_activity(
                handle_reference_selection,
                payload.model_dump(by_alias=True),
                start_to_close_timeout=self._activity_timeout,
            )
        elif queued_event.signal_name == SIGNAL_SELECT_CATEGORY:
            payload = SelectCategorySignalInput.model_validate(queued_event.payload)
            self._state.status = "INTAKE_READY"
            self._state.current_step = "INTAKE_FORM"
            await workflow.execute_activity(
                handle_category_selection,
                payload.model_dump(by_alias=True),
                start_to_close_timeout=self._activity_timeout,
            )
        elif queued_event.signal_name == SIGNAL_SUBMIT_INTAKE:
            payload = SubmitIntakeSignalInput.model_validate(queued_event.payload)
            self._state.status = "PLANNING_READY"
            self._state.current_step = "PLANNING"
            planning_context = await workflow.execute_activity(
                ACTIVITY_FETCH_PLANNING_CONTEXT,
                {"projectId": payload.project_id},
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            planning_result = await workflow.execute_activity(
                handle_intake_submission,
                planning_context,
                start_to_close_timeout=self._activity_timeout,
            )
            await workflow.execute_activity(
                ACTIVITY_PERSIST_PLANNING_RESULT,
                {"projectId": payload.project_id, "payload": planning_result},
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            self._apply_planning_state(planning_result)
        elif queued_event.signal_name == SIGNAL_SUBMIT_PLANNING_MESSAGE:
            payload = SubmitPlanningMessageSignalInput.model_validate(queued_event.payload)
            self._state.status = "PLANNING_IN_PROGRESS"
            self._state.current_step = "PLANNING"
            planning_context = await workflow.execute_activity(
                ACTIVITY_FETCH_PLANNING_CONTEXT,
                {"projectId": payload.project_id},
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            planning_result = await workflow.execute_activity(
                handle_planning_message,
                planning_context,
                start_to_close_timeout=self._activity_timeout,
            )
            await workflow.execute_activity(
                ACTIVITY_PERSIST_PLANNING_RESULT,
                {"projectId": payload.project_id, "payload": planning_result},
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            self._apply_planning_state(planning_result)
        elif queued_event.signal_name == SIGNAL_APPROVE_BRIEF:
            payload = ApproveBriefSignalInput.model_validate(queued_event.payload)
            self._state.status = "BRIEF_APPROVED"
            self._state.current_step = "GENERATION"
            await workflow.execute_activity(
                handle_brief_approval,
                payload.model_dump(by_alias=True),
                start_to_close_timeout=self._activity_timeout,
            )
        elif queued_event.signal_name == SIGNAL_REQUEST_BRIEF_REVISION:
            payload = RequestBriefRevisionSignalInput.model_validate(queued_event.payload)
            self._state.status = "PLANNING_IN_PROGRESS"
            self._state.current_step = "PLANNING"
            planning_context = await workflow.execute_activity(
                ACTIVITY_FETCH_PLANNING_CONTEXT,
                {"projectId": payload.project_id},
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            planning_result = await workflow.execute_activity(
                handle_brief_revision_request,
                planning_context,
                start_to_close_timeout=self._activity_timeout,
            )
            await workflow.execute_activity(
                ACTIVITY_PERSIST_PLANNING_RESULT,
                {"projectId": payload.project_id, "payload": planning_result},
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            self._apply_planning_state(planning_result)
        elif queued_event.signal_name == SIGNAL_REQUEST_GENERATION:
            payload = RequestGenerationSignalInput.model_validate(queued_event.payload)
            self._state.status = "GENERATION_IN_PROGRESS"
            self._state.current_step = "GENERATION"
            generation_context = await workflow.execute_activity(
                ACTIVITY_FETCH_GENERATION_CONTEXT,
                {
                    "projectId": payload.project_id,
                    "generationRequestId": payload.generation_request_id,
                },
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            generation_result = await workflow.execute_activity(
                handle_generation_request,
                generation_context,
                start_to_close_timeout=self._activity_timeout,
            )
            await workflow.execute_activity(
                ACTIVITY_PERSIST_GENERATION_RESULT,
                {
                    "projectId": payload.project_id,
                    "generationRequestId": payload.generation_request_id,
                    "payload": generation_result,
                },
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
            )
            self._state.status = "COMPLETED"
            self._state.current_step = "RESULT"

    @property
    def _activity_timeout(self) -> timedelta:
        return timedelta(seconds=settings.temporal_activity_start_to_close_seconds)

    @property
    def _persistence_activity_timeout(self) -> timedelta:
        return timedelta(seconds=settings.temporal_persistence_activity_start_to_close_seconds)

    def _apply_planning_state(self, planning_result: dict[str, Any]) -> None:
        if planning_result.get("readyForApproval"):
            self._state.status = "BRIEF_REVIEW_READY"
            self._state.current_step = "BRIEF_REVIEW"
            return
        self._state.status = "PLANNING_IN_PROGRESS"
        self._state.current_step = "PLANNING"
