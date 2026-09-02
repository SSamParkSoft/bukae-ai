from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio.common import RetryPolicy
from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from src.platform.activities.benchmark_activities import (
        handle_benchmark_submission,
    )
    from src.platform.activities.generation_activities import (
        handle_brief_approval,
        handle_generation_request,
        handle_reference_template_preparation,
    )
    from src.platform.activities.planning_activities import (
        handle_brief_revision_request,
        handle_intake_submission,
        handle_planning_message,
    )
    from src.platform.contracts import (
        ACTIVITY_FETCH_BENCHMARK_CONTEXT,
        ACTIVITY_FETCH_GENERATION_CONTEXT,
        ACTIVITY_FETCH_PLANNING_CONTEXT,
        ACTIVITY_FETCH_REFERENCE_TEMPLATE_PREPARATION_CONTEXT,
        ACTIVITY_PERSIST_BENCHMARK_ANALYSIS,
        ACTIVITY_PERSIST_GENERATION_RESULT,
        ACTIVITY_PERSIST_PLANNING_RESULT,
        ACTIVITY_PERSIST_REFERENCE_TEMPLATE_PREPARATION_RESULT,
        ACTIVITY_RECORD_PROJECT_FAILURE,
        PROJECT_WORKFLOW_NAME,
        SIGNAL_APPROVE_BRIEF,
        SIGNAL_REQUEST_BRIEF_REVISION,
        SIGNAL_REQUEST_GENERATION,
        SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION,
        SIGNAL_SUBMIT_BENCHMARK,
        SIGNAL_SUBMIT_INTAKE,
        SIGNAL_SUBMIT_PLANNING_MESSAGE,
        ApproveBriefSignalInput,
        ProjectWorkflowStartInput,
        RequestBriefRevisionSignalInput,
        RequestGenerationSignalInput,
        RequestReferenceTemplatePreparationSignalInput,
        SubmitBenchmarkSignalInput,
        SubmitIntakeSignalInput,
        SubmitPlanningMessageSignalInput,
    )
    from src.platform.workflows.models import ProjectWorkflowRuntimeState, QueuedWorkflowEvent
    from src.platform.workflows.failure_classification import classify_project_failure, generation_timeout_error
    from src.platform.workflows.failure_persistence_ack import validate_failure_persistence_ack
    from src.platform.workflows.persistence_payloads import (
        build_benchmark_analysis_persistence_payload,
        build_generation_result_persistence_payload,
        build_project_failure_persistence_payload,
        build_reference_template_preparation_persistence_payload,
        build_planning_result_persistence_payload,
    )
    from src.platform.workflows.policies import build_signal_rejection_reason, is_signal_allowed
    from src.platform.workflows.runtime_support import build_failure_logging_extra, build_retry_policy_spec
    from src.platform.workflows.workflow_steps import (
        apply_planning_state_transition,
        handle_brief_approval_step,
        handle_generation_request_step,
        handle_planning_step,
        handle_submit_benchmark_step,
    )
    from src.utils.settings import settings


PLANNING_NON_RETRYABLE_ACTIVITY_ERRORS = (
    "FastPt1QuestionGenerationError",
    "FastPt1TextClassificationError",
    "SlotReadinessEvaluationError",
)
GENERATION_SCHEDULE_TO_START_TIMEOUT = timedelta(minutes=10)
GENERATION_START_TO_CLOSE_TIMEOUT = timedelta(minutes=5)
GENERATION_SCHEDULE_TO_CLOSE_TIMEOUT = timedelta(minutes=15)
GENERATION_MAXIMUM_ATTEMPTS = 3


@workflow.defn(name=PROJECT_WORKFLOW_NAME)
class ProjectWorkflow:
    def __init__(self) -> None:
        self._state = ProjectWorkflowRuntimeState(
            project_id="",
            status="CREATED",
            current_step="PROJECT_CREATED",
        )
        self._pending_events: list[QueuedWorkflowEvent] = []
        self._processed_planning_signal_signatures: set[str] = set()

    @workflow.run
    async def run(self, raw_request: dict[str, Any]) -> None:
        request = ProjectWorkflowStartInput.model_validate(raw_request)
        self._state = ProjectWorkflowRuntimeState(
            project_id=request.project_id,
            status="CREATED",
            current_step="PROJECT_CREATED",
        )
        workflow.logger.info(
            "Project workflow run 시작",
            extra={
                "project_id": request.project_id,
                "user_id": request.user_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "task_queue": getattr(workflow.info(), "task_queue", None),
                "status": self._state.status,
                "current_step": self._state.current_step,
            },
        )

        while True:
            await workflow.wait_condition(lambda: bool(self._pending_events))
            queued_event = self._pending_events.pop(0)
            queued_event = self._coalesce_planning_slot_answer_events(queued_event)
            await self._apply_event(queued_event)

    @workflow.signal(name=SIGNAL_SUBMIT_BENCHMARK)
    def submit_benchmark(self, payload: dict[str, Any]) -> None:
        self._enqueue_signal(SIGNAL_SUBMIT_BENCHMARK, payload)

    @workflow.signal(name=SIGNAL_SUBMIT_INTAKE)
    def submit_intake(self, payload: dict[str, Any]) -> None:
        self._enqueue_signal(SIGNAL_SUBMIT_INTAKE, payload)

    @workflow.signal(name=SIGNAL_SUBMIT_PLANNING_MESSAGE)
    def submit_planning_message(self, payload: dict[str, Any]) -> None:
        self._enqueue_signal(SIGNAL_SUBMIT_PLANNING_MESSAGE, payload)

    @workflow.signal(name=SIGNAL_APPROVE_BRIEF)
    def approve_brief(self, payload: dict[str, Any]) -> None:
        self._enqueue_signal(SIGNAL_APPROVE_BRIEF, payload)

    @workflow.signal(name=SIGNAL_REQUEST_BRIEF_REVISION)
    def request_brief_revision(self, payload: dict[str, Any]) -> None:
        self._enqueue_signal(SIGNAL_REQUEST_BRIEF_REVISION, payload)

    @workflow.signal(name=SIGNAL_REQUEST_GENERATION)
    def request_generation(self, payload: dict[str, Any]) -> None:
        self._enqueue_signal(SIGNAL_REQUEST_GENERATION, payload)

    @workflow.signal(name=SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION)
    def request_reference_template_preparation(self, payload: dict[str, Any]) -> None:
        self._enqueue_signal(SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION, payload)

    def _enqueue_signal(self, signal_name: str, payload: dict[str, Any]) -> None:
        signature = self._planning_slot_answer_signature(signal_name, payload)
        if signature and (
            signature in self._processed_planning_signal_signatures
            or any(self._planning_slot_answer_signature(event.signal_name, event.payload) == signature for event in self._pending_events)
        ):
            payload_summary = self._payload_log_summary(payload)
            workflow.logger.info(
                (
                    "Project workflow duplicate planning slot_answer signal ignored: "
                    f"signal={signal_name} current_step={self._state.current_step} payload={payload_summary}"
                ),
                extra={
                    "project_id": payload.get("projectId", self._state.project_id),
                    "workflow_id": workflow.info().workflow_id,
                    "run_id": workflow.info().run_id,
                    "signal_name": signal_name,
                    "current_step": self._state.current_step,
                    "queue_depth": len(self._pending_events),
                    "payload_keys": sorted(payload.keys()),
                },
            )
            return
        self._pending_events.append(QueuedWorkflowEvent(signal_name, payload))
        payload_summary = self._payload_log_summary(payload)
        workflow.logger.info(
            (
                "Project workflow signal queue 적재: "
                f"signal={signal_name} current_step={self._state.current_step} "
                f"queue_depth={len(self._pending_events)} payload={payload_summary}"
            ),
            extra={
                "project_id": payload.get("projectId", self._state.project_id),
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "signal_name": signal_name,
                "current_step": self._state.current_step,
                "queue_depth": len(self._pending_events),
                "payload_keys": sorted(payload.keys()),
            },
        )

    def _coalesce_planning_slot_answer_events(self, queued_event: QueuedWorkflowEvent) -> QueuedWorkflowEvent:
        if not self._is_planning_slot_answer_event(queued_event):
            return queued_event
        project_id = self._planning_event_project_id(queued_event.payload)
        session_id = self._planning_event_session_id(queued_event.payload)
        latest_event = queued_event
        retained_events: list[QueuedWorkflowEvent] = []
        coalesced_count = 0
        for event in self._pending_events:
            if (
                self._is_planning_slot_answer_event(event)
                and self._planning_event_project_id(event.payload) == project_id
                and self._planning_event_session_id(event.payload) == session_id
            ):
                latest_event = event
                coalesced_count += 1
                continue
            retained_events.append(event)
        if coalesced_count:
            self._pending_events = retained_events
            workflow.logger.info(
                (
                    "Project workflow planning slot_answer signals coalesced: "
                    f"project_id={project_id} planning_session_id={session_id} "
                    f"coalesced_count={coalesced_count} remaining_queue_depth={len(self._pending_events)}"
                ),
                extra={
                    "project_id": project_id,
                    "workflow_id": workflow.info().workflow_id,
                    "run_id": workflow.info().run_id,
                    "planning_session_id": session_id,
                    "coalesced_count": coalesced_count,
                    "remaining_queue_depth": len(self._pending_events),
                },
            )
        return latest_event

    def _is_planning_slot_answer_event(self, event: QueuedWorkflowEvent) -> bool:
        return bool(self._planning_slot_answer_signature(event.signal_name, event.payload))

    def _planning_slot_answer_signature(self, signal_name: str, payload: dict[str, Any]) -> str:
        if signal_name != SIGNAL_SUBMIT_PLANNING_MESSAGE:
            return ""
        message_type = str(payload.get("messageType") or payload.get("message_type") or "").strip()
        if message_type != "slot_answer":
            return ""
        nested_payload = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
        answer_source = str(
            nested_payload.get("answer_source")
            or nested_payload.get("answerSource")
            or payload.get("answerSource")
            or payload.get("answer_source")
            or ""
        ).strip()
        if answer_source != "planning_pt1":
            return ""
        project_id = self._planning_event_project_id(payload)
        session_id = self._planning_event_session_id(payload)
        question_id = str(nested_payload.get("question_id") or nested_payload.get("questionId") or payload.get("questionId") or "").strip()
        slot_key = str(nested_payload.get("slot_key") or nested_payload.get("slotKey") or payload.get("slotKey") or "").strip()
        selected_option_id = str(nested_payload.get("selected_option_id") or nested_payload.get("selectedOptionId") or "").strip()
        selected_option_value = str(nested_payload.get("selected_option_value") or nested_payload.get("selectedOptionValue") or "").strip()
        selected_option_label = str(nested_payload.get("selected_option_label") or nested_payload.get("selectedOptionLabel") or "").strip()
        custom_value = str(nested_payload.get("custom_value") or nested_payload.get("customValue") or "").strip()
        answer_type = str(nested_payload.get("answer_type") or nested_payload.get("answerType") or "").strip()
        field_values = nested_payload.get("field_values") or nested_payload.get("fieldValues") or {}
        field_signature = self._stable_payload_signature(field_values if isinstance(field_values, dict) else {})
        return "|".join(
            [
                project_id,
                session_id,
                question_id,
                slot_key,
                selected_option_id,
                selected_option_value,
                selected_option_label,
                custom_value,
                answer_type,
                field_signature,
            ]
        )

    def _planning_event_project_id(self, payload: dict[str, Any]) -> str:
        return str(payload.get("projectId") or payload.get("project_id") or self._state.project_id or "").strip()

    def _planning_event_session_id(self, payload: dict[str, Any]) -> str:
        nested_payload = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
        return str(
            payload.get("planningSessionId")
            or payload.get("planning_session_id")
            or nested_payload.get("planning_session_id")
            or nested_payload.get("planningSessionId")
            or ""
        ).strip()

    def _stable_payload_signature(self, value: Any) -> str:
        if isinstance(value, dict):
            return "{" + ",".join(f"{key}:{self._stable_payload_signature(value[key])}" for key in sorted(value)) + "}"
        if isinstance(value, list):
            return "[" + ",".join(self._stable_payload_signature(item) for item in value) + "]"
        return str(value).strip()

    async def _apply_event(self, queued_event: QueuedWorkflowEvent) -> None:
        previous_status = self._state.status
        previous_step = self._state.current_step
        self._state.last_signal_name = queued_event.signal_name
        self._state.last_rejected_signal_name = None
        self._state.last_rejected_signal_reason = None
        self._reset_failure_context()
        payload_summary = self._payload_log_summary(queued_event.payload)
        workflow.logger.info(
            (
                "Project workflow signal 처리 시작: "
                f"signal={queued_event.signal_name} status={previous_status} "
                f"current_step={previous_step} remaining_queue_depth={len(self._pending_events)} "
                f"payload={payload_summary}"
            ),
            extra={
                "project_id": self._state.project_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "signal_name": queued_event.signal_name,
                "status": previous_status,
                "current_step": previous_step,
                "remaining_queue_depth": len(self._pending_events),
                "payload_keys": sorted(queued_event.payload.keys()),
            },
        )

        if not is_signal_allowed(self._state.current_step, queued_event.signal_name, queued_event.payload):
            rejection_reason = build_signal_rejection_reason(
                self._state.current_step,
                queued_event.signal_name,
                queued_event.payload,
            )
            workflow.logger.warning(
                (
                    "Rejecting out-of-order project workflow signal: "
                    f"signal={queued_event.signal_name} current_step={self._state.current_step} "
                    f"status={self._state.status} reason={rejection_reason} payload={payload_summary}"
                ),
                extra={
                    "project_id": self._state.project_id,
                    "current_step": self._state.current_step,
                    "signal_name": queued_event.signal_name,
                    "reason": rejection_reason,
                },
            )
            self._state.last_rejected_signal_name = queued_event.signal_name
            self._state.last_rejected_signal_reason = rejection_reason
            return

        failed_operation_name = queued_event.signal_name
        try:
            if queued_event.signal_name == SIGNAL_SUBMIT_BENCHMARK:
                failed_operation_name = "handle_benchmark_submission"
                payload = SubmitBenchmarkSignalInput.model_validate(queued_event.payload)
                await handle_submit_benchmark_step(
                    state=self._state,
                    project_id=payload.project_id,
                    benchmark_submission_id=payload.benchmark_submission_id,
                    fetch_benchmark_context=lambda: self._execute_persistence_activity(
                        ACTIVITY_FETCH_BENCHMARK_CONTEXT,
                        {"projectId": payload.project_id},
                    ),
                    run_benchmark=lambda benchmark_context: self._execute_ai_activity(
                        "handle_benchmark_submission",
                        handle_benchmark_submission,
                        benchmark_context,
                    ),
                    persist_benchmark_result=lambda benchmark_result: self._execute_persistence_activity(
                        ACTIVITY_PERSIST_BENCHMARK_ANALYSIS,
                        build_benchmark_analysis_persistence_payload(payload.project_id, benchmark_result),
                    ),
                )
            elif queued_event.signal_name == SIGNAL_SUBMIT_INTAKE:
                failed_operation_name = "handle_intake_submission"
                payload = SubmitIntakeSignalInput.model_validate(queued_event.payload)
                await self._execute_planning_signal(
                    project_id=payload.project_id,
                    pre_status="PLANNING_READY",
                    activity_name="handle_intake_submission",
                    activity_fn=handle_intake_submission,
                    signal_payload=queued_event.payload,
                )
            elif queued_event.signal_name == SIGNAL_SUBMIT_PLANNING_MESSAGE:
                failed_operation_name = "handle_planning_message"
                payload = SubmitPlanningMessageSignalInput.model_validate(queued_event.payload)
                await self._execute_planning_signal(
                    project_id=payload.project_id,
                    pre_status="PLANNING_IN_PROGRESS",
                    activity_name="handle_planning_message",
                    activity_fn=handle_planning_message,
                    signal_payload=queued_event.payload,
                )
            elif queued_event.signal_name == SIGNAL_APPROVE_BRIEF:
                failed_operation_name = "handle_brief_approval"
                payload = ApproveBriefSignalInput.model_validate(queued_event.payload)
                await handle_brief_approval_step(
                    state=self._state,
                    approve_brief=lambda: self._execute_ai_activity(
                        "handle_brief_approval",
                        handle_brief_approval,
                        payload.model_dump(by_alias=True),
                    ),
                )
            elif queued_event.signal_name == SIGNAL_REQUEST_BRIEF_REVISION:
                failed_operation_name = "handle_brief_revision_request"
                payload = RequestBriefRevisionSignalInput.model_validate(queued_event.payload)
                await self._execute_planning_signal(
                    project_id=payload.project_id,
                    pre_status="PLANNING_IN_PROGRESS",
                    activity_name="handle_brief_revision_request",
                    activity_fn=handle_brief_revision_request,
                    signal_payload=queued_event.payload,
                )
            elif queued_event.signal_name == SIGNAL_REQUEST_GENERATION:
                failed_operation_name = "handle_generation_request"
                payload = RequestGenerationSignalInput.model_validate(queued_event.payload)
                await handle_generation_request_step(
                    state=self._state,
                    fetch_generation_context=lambda: self._execute_persistence_activity(
                        ACTIVITY_FETCH_GENERATION_CONTEXT,
                        {
                            "projectId": payload.project_id,
                            "generationRequestId": payload.generation_request_id,
                        },
                    ),
                    run_generation=lambda generation_context: self._execute_ai_activity(
                        "handle_generation_request",
                        handle_generation_request,
                        generation_context,
                    ),
                    persist_generation_result=lambda generation_result: self._execute_persistence_activity(
                        ACTIVITY_PERSIST_GENERATION_RESULT,
                        build_generation_result_persistence_payload(
                            payload.project_id,
                            payload.generation_request_id,
                            generation_result,
                        ),
                    ),
                )
            elif queued_event.signal_name == SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION:
                failed_operation_name = "handle_reference_template_preparation"
                payload = RequestReferenceTemplatePreparationSignalInput.model_validate(queued_event.payload)
                preparation_context = await self._execute_persistence_activity(
                    ACTIVITY_FETCH_REFERENCE_TEMPLATE_PREPARATION_CONTEXT,
                    {
                        "projectId": payload.project_id,
                        "preparationId": payload.preparation_id,
                    },
                )
                preparation_context = {
                    **dict(preparation_context or {}),
                    "scriptSourceChoice": payload.script_source_choice,
                }
                preparation_result = await self._execute_ai_activity(
                    "handle_reference_template_preparation",
                    handle_reference_template_preparation,
                    preparation_context,
                )
                await self._execute_persistence_activity(
                    ACTIVITY_PERSIST_REFERENCE_TEMPLATE_PREPARATION_RESULT,
                    build_reference_template_preparation_persistence_payload(
                        payload.project_id,
                        payload.preparation_id,
                        preparation_result,
                    ),
                )
        except Exception as exc:
            failure = classify_project_failure(exc)
            self._record_failure_context(
                signal_name=queued_event.signal_name,
                operation_name=failed_operation_name,
                failure=failure,
            )
            failure_persisted = False
            try:
                benchmark_submission_id = (
                    queued_event.payload.get("benchmarkSubmissionId")
                    if queued_event.signal_name == SIGNAL_SUBMIT_BENCHMARK
                    else None
                )
                persistence_response = await self._execute_persistence_activity(
                    ACTIVITY_RECORD_PROJECT_FAILURE,
                    build_project_failure_persistence_payload(
                        project_id=self._state.project_id,
                        benchmark_submission_id=benchmark_submission_id,
                        signal_name=queued_event.signal_name,
                        operation_name=failed_operation_name,
                        failure=failure,
                        current_step=self._state.current_step,
                        planning_session_id=queued_event.payload.get("planningSessionId"),
                        attempt_id=self._planning_attempt_id(queued_event.payload),
                        generation_request_id=queued_event.payload.get("generationRequestId"),
                        reference_template_preparation_id=queued_event.payload.get("preparationId"),
                    ),
                )
                validate_failure_persistence_ack(
                    response=persistence_response,
                    project_id=self._state.project_id,
                    benchmark_submission_id=benchmark_submission_id,
                )
                failure_persisted = True
            except Exception:
                workflow.logger.warning(
                    (
                        "Project workflow failure persistence 기록 실패: "
                        f"signal={queued_event.signal_name} operation={failed_operation_name} "
                        f"status={self._state.status} current_step={self._state.current_step}"
                    ),
                    extra={
                        "project_id": self._state.project_id,
                        "workflow_id": workflow.info().workflow_id,
                        "run_id": workflow.info().run_id,
                        "signal_name": queued_event.signal_name,
                        "operation_name": failed_operation_name,
                    },
                )
            workflow.logger.error(
                (
                    "Project workflow signal 처리 실패: "
                    f"signal={queued_event.signal_name} operation={failed_operation_name} "
                    f"status={self._state.status} current_step={self._state.current_step} "
                    f"failure_category={failure['failureCategory']} retryable={failure['retryable']} "
                    f"summary={failure['summary']} payload={payload_summary}"
                ),
                extra={
                    "project_id": self._state.project_id,
                    "workflow_id": workflow.info().workflow_id,
                    "run_id": workflow.info().run_id,
                    "signal_name": queued_event.signal_name,
                    "operation_name": failed_operation_name,
                    "failure_category": failure["failureCategory"],
                    "retryable": failure["retryable"],
                    "failure_summary": failure["summary"],
                },
            )
            if failure_persisted and failure["retryable"]:
                workflow.logger.info(
                    (
                        "Project workflow retryable failure recorded; keeping workflow alive: "
                        f"signal={queued_event.signal_name} operation={failed_operation_name} "
                        f"status={self._state.status} current_step={self._state.current_step} "
                        f"failure_category={failure['failureCategory']}"
                    ),
                    extra={
                        "project_id": self._state.project_id,
                        "workflow_id": workflow.info().workflow_id,
                        "run_id": workflow.info().run_id,
                        "signal_name": queued_event.signal_name,
                        "operation_name": failed_operation_name,
                        "failure_category": failure["failureCategory"],
                        "retryable": failure["retryable"],
                    },
                )
                return
            raise

        signature = self._planning_slot_answer_signature(queued_event.signal_name, queued_event.payload)
        if signature:
            self._processed_planning_signal_signatures.add(signature)
            if len(self._processed_planning_signal_signatures) > 500:
                self._processed_planning_signal_signatures = set(
                    sorted(self._processed_planning_signal_signatures)[-250:]
                )

        workflow.logger.info(
            (
                "Project workflow signal 처리 완료: "
                f"signal={queued_event.signal_name} status={previous_status}->{self._state.status} "
                f"step={previous_step}->{self._state.current_step} "
                f"remaining_queue_depth={len(self._pending_events)} payload={payload_summary}"
            ),
            extra={
                "project_id": self._state.project_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "signal_name": queued_event.signal_name,
                "previous_status": previous_status,
                "previous_step": previous_step,
                "status": self._state.status,
                "current_step": self._state.current_step,
                "remaining_queue_depth": len(self._pending_events),
            },
        )

    def _payload_log_summary(self, payload: dict[str, Any]) -> dict[str, Any]:
        summary_keys = (
            "projectId",
            "benchmarkSubmissionId",
            "intakeSubmissionId",
            "planningSessionId",
            "messageType",
            "briefVersionId",
            "generationRequestId",
            "generationMode",
            "variantCount",
        )
        summary = {key: payload.get(key) for key in summary_keys if payload.get(key) not in (None, "")}
        nested_payload = payload.get("payload")
        if isinstance(nested_payload, dict):
            for source_key, target_key in (
                ("event_type", "eventType"),
                ("eventType", "eventType"),
                ("answer_source", "answerSource"),
                ("answerSource", "answerSource"),
                ("slot_key", "slotKey"),
                ("slotKey", "slotKey"),
                ("question_id", "questionId"),
                ("questionId", "questionId"),
            ):
                if nested_payload.get(source_key) not in (None, "") and target_key not in summary:
                    summary[target_key] = nested_payload.get(source_key)
        summary["keys"] = sorted(payload.keys())
        return summary

    async def _execute_planning_signal(
        self,
        *,
        project_id: str,
        pre_status: str,
        activity_name: str,
        activity_fn: Any,
        signal_payload: dict[str, Any] | None = None,
    ) -> None:
        await handle_planning_step(
            state=self._state,
            pre_status=pre_status,
            fetch_planning_context=lambda: self._execute_persistence_activity(
                ACTIVITY_FETCH_PLANNING_CONTEXT,
                {"projectId": project_id},
            ),
            run_planning=lambda planning_context: self._execute_ai_activity(
                activity_name,
                activity_fn,
                {
                    **planning_context,
                    "workflowSignalPayload": signal_payload,
                } if signal_payload else planning_context,
            ),
            persist_planning_result=lambda planning_result: self._execute_persistence_activity(
                ACTIVITY_PERSIST_PLANNING_RESULT,
                build_planning_result_persistence_payload(
                    project_id,
                    planning_result,
                    attempt_id=self._planning_attempt_id(signal_payload),
                ),
            ),
            apply_planning_state=apply_planning_state_transition,
        )

    def _planning_attempt_id(self, payload: dict[str, Any] | None) -> str | None:
        if not isinstance(payload, dict):
            return None
        for key in ("attemptId", "planningAttemptId"):
            value = payload.get(key)
            if value not in (None, ""):
                return str(value)
        normalized_payload = payload.get("normalizedPayload") or payload.get("normalized_payload")
        if isinstance(normalized_payload, dict):
            for key in ("attemptId", "planningAttemptId", "__retryAttemptId"):
                value = normalized_payload.get(key)
                if value not in (None, ""):
                    return str(value)
        nested_payload = payload.get("payload")
        if isinstance(nested_payload, dict):
            for key in ("attemptId", "planningAttemptId", "__retryAttemptId"):
                value = nested_payload.get(key)
                if value not in (None, ""):
                    return str(value)
        return None

    def _reset_failure_context(self) -> None:
        self._state.last_failed_signal_name = None
        self._state.last_failed_operation_name = None
        self._state.last_failure_category = None
        self._state.last_failure_summary = None
        self._state.last_failure_retryable = None

    def _record_failure_context(
        self,
        *,
        signal_name: str,
        operation_name: str,
        failure: dict[str, Any],
    ) -> None:
        self._state.last_failed_signal_name = signal_name
        self._state.last_failed_operation_name = operation_name
        self._state.last_failure_category = failure["failureCategory"]
        self._state.last_failure_summary = failure["summary"]
        self._state.last_failure_retryable = failure["retryable"]

    async def _execute_persistence_activity(self, activity_name: str, payload: dict[str, Any]) -> Any:
        workflow.logger.info(
            "Project workflow persistence activity dispatch",
            extra={
                "project_id": self._state.project_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "activity_name": activity_name,
                "task_queue": settings.temporal_project_persistence_task_queue,
                "timeout_seconds": settings.temporal_persistence_activity_start_to_close_seconds,
                "payload_keys": sorted(payload.keys()),
            },
        )
        try:
            result = await workflow.execute_activity(
                activity_name,
                payload,
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
                retry_policy=self._persistence_activity_retry_policy,
            )
        except Exception as exc:
            failure = classify_project_failure(exc)
            workflow.logger.error(
                "Project workflow persistence activity 실패",
                extra=build_failure_logging_extra(
                    project_id=self._state.project_id,
                    workflow_id=workflow.info().workflow_id,
                    run_id=workflow.info().run_id,
                    activity_name=activity_name,
                    failure=failure,
                ),
            )
            raise
        workflow.logger.info(
            "Project workflow persistence activity 완료",
            extra={
                "project_id": self._state.project_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "activity_name": activity_name,
                "result_type": type(result).__name__,
                "result_keys": sorted(result.keys()) if isinstance(result, dict) else None,
            },
        )
        return result

    async def _execute_optional_persistence_activity(self, activity_name: str, payload: dict[str, Any]) -> Any:
        workflow.logger.info(
            "Project workflow optional persistence activity dispatch",
            extra={
                "project_id": self._state.project_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "activity_name": activity_name,
                "task_queue": settings.temporal_project_persistence_task_queue,
                "timeout_seconds": settings.temporal_persistence_activity_start_to_close_seconds,
                "payload_keys": sorted(payload.keys()),
            },
        )
        try:
            result = await workflow.execute_activity(
                activity_name,
                payload,
                start_to_close_timeout=self._persistence_activity_timeout,
                task_queue=settings.temporal_project_persistence_task_queue,
                retry_policy=self._persistence_activity_retry_policy,
            )
        except Exception as exc:
            workflow.logger.warning(
                "Project workflow optional persistence activity 실패 무시",
                extra={
                    "project_id": self._state.project_id,
                    "workflow_id": workflow.info().workflow_id,
                    "run_id": workflow.info().run_id,
                    "activity_name": activity_name,
                    "exception_type": type(exc).__name__,
                    "exception_message": str(exc),
                },
            )
            return None
        workflow.logger.info(
            "Project workflow optional persistence activity 완료",
            extra={
                "project_id": self._state.project_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "activity_name": activity_name,
                "result_type": type(result).__name__,
                "result_keys": sorted(result.keys()) if isinstance(result, dict) else None,
            },
        )
        return result

    async def _execute_ai_activity(self, activity_name: str, activity_fn: Any, payload: dict[str, Any]) -> Any:
        is_generation = activity_name == "handle_generation_request"
        activity_options: dict[str, Any] = {
            "start_to_close_timeout": (
                GENERATION_START_TO_CLOSE_TIMEOUT if is_generation else self._activity_timeout
            ),
            "retry_policy": self._ai_activity_retry_policy(activity_name),
        }
        if is_generation:
            activity_options.update(
                {
                    "schedule_to_start_timeout": GENERATION_SCHEDULE_TO_START_TIMEOUT,
                    "schedule_to_close_timeout": GENERATION_SCHEDULE_TO_CLOSE_TIMEOUT,
                }
            )
        workflow.logger.info(
            "Project workflow AI activity dispatch",
            extra={
                "project_id": self._state.project_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "activity_name": activity_name,
                "task_queue": settings.temporal_project_task_queue,
                "timeout_seconds": activity_options["start_to_close_timeout"].total_seconds(),
                "schedule_to_start_timeout_seconds": (
                    activity_options["schedule_to_start_timeout"].total_seconds() if is_generation else None
                ),
                "schedule_to_close_timeout_seconds": (
                    activity_options["schedule_to_close_timeout"].total_seconds() if is_generation else None
                ),
                "payload_keys": sorted(payload.keys()),
            },
        )
        try:
            result = await workflow.execute_activity(
                activity_fn,
                payload,
                **activity_options,
            )
        except Exception as exc:
            surfaced_exc = generation_timeout_error(exc) if is_generation else exc
            failure = classify_project_failure(surfaced_exc)
            workflow.logger.error(
                "Project workflow AI activity 실패",
                extra=build_failure_logging_extra(
                    project_id=self._state.project_id,
                    workflow_id=workflow.info().workflow_id,
                    run_id=workflow.info().run_id,
                    activity_name=activity_name,
                    failure=failure,
                ),
            )
            if surfaced_exc is not exc:
                raise surfaced_exc from exc
            raise
        workflow.logger.info(
            "Project workflow AI activity 완료",
            extra={
                "project_id": self._state.project_id,
                "workflow_id": workflow.info().workflow_id,
                "run_id": workflow.info().run_id,
                "activity_name": activity_name,
                "result_type": type(result).__name__,
                "result_keys": sorted(result.keys()) if isinstance(result, dict) else None,
            },
        )
        return result

    @property
    def _activity_timeout(self) -> timedelta:
        return timedelta(seconds=settings.temporal_activity_start_to_close_seconds)

    @property
    def _persistence_activity_timeout(self) -> timedelta:
        return timedelta(seconds=settings.temporal_persistence_activity_start_to_close_seconds)

    @property
    def _activity_retry_policy(self) -> RetryPolicy:
        spec = build_retry_policy_spec(
            initial_interval_seconds=settings.temporal_activity_retry_initial_interval_seconds,
            maximum_interval_seconds=30,
            maximum_attempts=settings.temporal_activity_retry_max_attempts,
        )
        return RetryPolicy(
            initial_interval=timedelta(seconds=spec["initial_interval_seconds"]),
            backoff_coefficient=spec["backoff_coefficient"],
            maximum_interval=timedelta(seconds=spec["maximum_interval_seconds"]),
            maximum_attempts=spec["maximum_attempts"],
            non_retryable_error_types=PLANNING_NON_RETRYABLE_ACTIVITY_ERRORS,
        )

    def _ai_activity_retry_policy(self, activity_name: str) -> RetryPolicy:
        if activity_name == "handle_benchmark_submission":
            return RetryPolicy(maximum_attempts=1)
        if activity_name == "handle_generation_request":
            spec = build_retry_policy_spec(
                initial_interval_seconds=settings.temporal_activity_retry_initial_interval_seconds,
                maximum_interval_seconds=30,
                maximum_attempts=GENERATION_MAXIMUM_ATTEMPTS,
            )
            return RetryPolicy(
                initial_interval=timedelta(seconds=spec["initial_interval_seconds"]),
                backoff_coefficient=spec["backoff_coefficient"],
                maximum_interval=timedelta(seconds=spec["maximum_interval_seconds"]),
                maximum_attempts=spec["maximum_attempts"],
                non_retryable_error_types=PLANNING_NON_RETRYABLE_ACTIVITY_ERRORS,
            )
        return self._activity_retry_policy

    @property
    def _persistence_activity_retry_policy(self) -> RetryPolicy:
        spec = build_retry_policy_spec(
            initial_interval_seconds=settings.temporal_persistence_retry_initial_interval_seconds,
            maximum_interval_seconds=10,
            maximum_attempts=settings.temporal_persistence_retry_max_attempts,
        )
        return RetryPolicy(
            initial_interval=timedelta(seconds=spec["initial_interval_seconds"]),
            backoff_coefficient=spec["backoff_coefficient"],
            maximum_interval=timedelta(seconds=spec["maximum_interval_seconds"]),
            maximum_attempts=spec["maximum_attempts"],
        )
