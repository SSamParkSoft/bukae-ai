from typing import Any
from time import perf_counter

from temporalio import activity

from src.platform.latency_observability import attach_planning_latency_trace
from src.platform.runtime_entrypoints import build_planning_result_async
from src.platform.observability.stage_logging import log_stage_event
from src.platform.workflows.failure_classification import classify_project_failure
from src.utils.concurrency import async_concurrency_limit
from src.utils.metrics import track_temporal_activity
from src.utils.settings import settings

REFERENCE_TEMPLATE_SLOT_VALUES_MESSAGE_TYPE = "reference_template_slot_values"
REFERENCE_TEMPLATE_CREATION_MODE = "reference_template"


def _planning_context_summary(payload: dict[str, Any]) -> dict[str, Any]:
    messages = list(payload.get("messages") or [])
    signal_message = _message_from_workflow_signal(payload.get("workflowSignalPayload"))
    return {
        "project_id": payload.get("projectId"),
        "category": payload.get("category"),
        "planning_session_id": payload.get("planningSessionId"),
        "message_count": len(messages),
        "latest_message_type": (messages[-1].get("message_type") if messages else None),
        "signal_message_type": signal_message.get("message_type") if signal_message else None,
        "keys": sorted(payload.keys()),
    }


def _message_from_workflow_signal(raw_signal: Any) -> dict[str, Any]:
    signal = dict(raw_signal) if isinstance(raw_signal, dict) else {}
    if not signal:
        return {}
    nested_payload = signal.get("payload") if isinstance(signal.get("payload"), dict) else {}
    message_type = (
        signal.get("messageType")
        or signal.get("message_type")
        or nested_payload.get("messageType")
        or nested_payload.get("message_type")
        or ""
    )
    if not message_type:
        return {}
    content = signal.get("message") or signal.get("content") or nested_payload.get("message") or nested_payload.get("content") or ""
    payload = {
        **nested_payload,
        "event_type": (
            signal.get("eventType")
            or signal.get("event_type")
            or nested_payload.get("eventType")
            or nested_payload.get("event_type")
            or ""
        ),
        "planning_session_id": (
            signal.get("planningSessionId")
            or signal.get("planning_session_id")
            or nested_payload.get("planningSessionId")
            or nested_payload.get("planning_session_id")
            or ""
        ),
    }
    return {
        "role": signal.get("role") or "user",
        "message_type": message_type,
        "content": content,
        "payload": payload,
    }


def _latest_message_for_planning(context: dict[str, Any]) -> dict[str, Any]:
    signal_message = _message_from_workflow_signal(context.get("workflowSignalPayload"))
    if signal_message:
        return signal_message
    latest_messages = list(context.get("messages") or [])
    return latest_messages[-1] if latest_messages and isinstance(latest_messages[-1], dict) else {}


def _selected_creation_mode(context: dict[str, Any]) -> str:
    intake = context.get("intakeContext")
    intake_context = dict(intake) if isinstance(intake, dict) else {}
    return str(
        context.get("selectedCreationMode")
        or context.get("selected_creation_mode")
        or intake_context.get("selectedCreationMode")
        or intake_context.get("selected_creation_mode")
        or ""
    ).strip()


def _is_reference_template_flow(context: dict[str, Any]) -> bool:
    return _selected_creation_mode(context) == REFERENCE_TEMPLATE_CREATION_MODE


def _reference_template_intake_result() -> dict[str, Any]:
    return {
        "planningMode": "reference_template_intake",
        "planningStatus": "WAITING_FOR_USER",
        "readyForApproval": False,
        "clarifyingQuestions": [],
        "candidateAngles": [],
        "decisionCards": [],
        "canonicalSlotState": {},
        "planningArtifacts": {
            "selected_creation_mode": REFERENCE_TEMPLATE_CREATION_MODE,
            "ready_to_finalize": False,
        },
        "planningSurface": {
            "ready_to_finalize": False,
        },
    }


@activity.defn
@track_temporal_activity("planning_intake")
async def handle_intake_submission(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _planning_context_summary(context)
    log_stage_event(activity.logger, event="stage.started", stage="planning.intake", summary=summary)
    activity.logger.info(
        (
            "planning AI activity 시작(intake): "
            f"project_id={summary.get('project_id')} category={summary.get('category')} "
            f"planning_session_id={summary.get('planning_session_id')} "
            f"message_count={summary.get('message_count')}"
        ),
        extra=summary,
    )
    try:
        async with async_concurrency_limit(
            "activity.planning",
            settings.planning_activity_concurrency,
            logger=activity.logger,
        ):
            if not _is_reference_template_flow(context):
                raise ValueError("non-template planning intake is retired")
            result = _reference_template_intake_result()
    except Exception as exc:
        failure = classify_project_failure(exc)
        log_stage_event(
            activity.logger,
            event="stage.failed",
            stage="planning.intake",
            summary=summary,
            started_at=started_at,
            failure=failure,
            exception=exc,
        )
        raise
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    attach_planning_latency_trace(result, total_latency_ms=duration_ms)
    log_stage_event(
        activity.logger,
        event="stage.completed",
        stage="planning.intake",
        summary=summary,
        started_at=started_at,
        extra={
            "planning_status": result.get("planningStatus"),
            "ready_for_approval": result.get("readyForApproval"),
            "question_count": 0,
        },
    )
    activity.logger.info(
        (
            "planning AI activity 완료(intake): "
            f"project_id={summary.get('project_id')} planning_session_id={summary.get('planning_session_id')} "
            f"duration_ms={duration_ms} planning_status={result.get('planningStatus')} "
            f"ready_for_approval={result.get('readyForApproval')} "
            "question_count=0"
        ),
        extra={
            **summary,
            "duration_ms": duration_ms,
            "result_keys": sorted(result.keys()),
            "ready_for_approval": result.get("readyForApproval"),
        },
    )
    return result

@activity.defn
@track_temporal_activity("planning_message")
async def handle_planning_message(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _planning_context_summary(context)
    log_stage_event(activity.logger, event="stage.started", stage="planning.message", summary=summary)
    activity.logger.info(
        (
            "planning AI activity 시작(message): "
            f"project_id={summary.get('project_id')} category={summary.get('category')} "
            f"planning_session_id={summary.get('planning_session_id')} "
            f"latest_message_type={summary.get('latest_message_type')} "
            f"message_count={summary.get('message_count')}"
        ),
        extra=summary,
    )
    if not _is_reference_template_flow(context):
        raise ValueError("non-template planning messages are retired")
    latest_message = _latest_message_for_planning(context)
    message_type = str(latest_message.get("message_type") or latest_message.get("messageType") or "").strip()
    try:
        async with async_concurrency_limit(
            "activity.planning",
            settings.planning_activity_concurrency,
            logger=activity.logger,
        ):
            if message_type in {"finalize_planning", "reference_template_slot_values", "referenceTemplateSlotValues"}:
                result = await build_planning_result_async(
                    context,
                    planning_mode="finalize",
                    force_ready=True,
                )
                result["clarifyingQuestions"] = []
                result["planningMode"] = "finalize"
                result["planningStatus"] = "READY_FOR_APPROVAL"
                result["readyForApproval"] = True
                result.setdefault("planningArtifacts", {})["ready_to_finalize"] = True
                result.setdefault("planningSurface", {})["ready_to_finalize"] = True
                resolved_planning_mode = "reference_template_finalize"
            else:
                raise ValueError(f"unsupported reference-template planning message type: {message_type or 'missing'}")
    except Exception as exc:
        failure = classify_project_failure(exc)
        log_stage_event(
            activity.logger,
            event="stage.failed",
            stage="planning.message",
            summary=summary,
            started_at=started_at,
            failure=failure,
            exception=exc,
            extra={"message_type": message_type},
        )
        raise
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    attach_planning_latency_trace(result, total_latency_ms=duration_ms)
    log_stage_event(
        activity.logger,
        event="stage.completed",
        stage="planning.message",
        summary=summary,
        started_at=started_at,
        extra={
            "message_type": message_type,
            "resolved_planning_mode": resolved_planning_mode,
            "planning_status": result.get("planningStatus"),
            "ready_for_approval": result.get("readyForApproval"),
            "question_count": len(list(result.get("clarifyingQuestions") or [])),
        },
    )
    activity.logger.info(
        (
            "planning AI activity 완료(message): "
            f"project_id={summary.get('project_id')} planning_session_id={summary.get('planning_session_id')} "
            f"resolved_planning_mode={resolved_planning_mode} duration_ms={duration_ms} "
            f"planning_status={result.get('planningStatus')} ready_for_approval={result.get('readyForApproval')} "
            f"question_count={len(list(result.get('clarifyingQuestions') or []))}"
        ),
        extra={
            **summary,
            "duration_ms": duration_ms,
            "resolved_planning_mode": resolved_planning_mode,
            "result_keys": sorted(result.keys()),
            "ready_for_approval": result.get("readyForApproval"),
        },
    )
    return result
