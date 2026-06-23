import json
from typing import Any
from time import perf_counter

from temporalio import activity

from src.platform.latency_observability import attach_planning_latency_trace
from src.platform.planning.pt1_question_engine import build_fast_pt1_question_result
from src.platform.runtime_entrypoints import build_planning_detail_result_async, build_planning_result_async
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


def _truncate_log_value(value: Any, *, limit: int = 160) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}..."


def _safe_payload(item: dict[str, Any]) -> dict[str, Any]:
    payload = item.get("payload") or {}
    return dict(payload) if isinstance(payload, dict) else {}


def _message_answer_log_summary(item: dict[str, Any]) -> dict[str, Any]:
    payload = _safe_payload(item)
    return {
        "role": _truncate_log_value(item.get("role"), limit=40),
        "message_type": _truncate_log_value(item.get("message_type") or item.get("messageType"), limit=60),
        "content": _truncate_log_value(item.get("content") or item.get("message"), limit=260),
        "event_type": _truncate_log_value(payload.get("event_type") or payload.get("eventType"), limit=80),
        "answer_source": _truncate_log_value(payload.get("answer_source") or payload.get("answerSource"), limit=80),
        "slot_key": _truncate_log_value(payload.get("slot_key") or payload.get("slotKey"), limit=80),
        "question_id": _truncate_log_value(payload.get("question_id") or payload.get("questionId"), limit=100),
        "question_title": _truncate_log_value(payload.get("question_title") or payload.get("questionTitle"), limit=160),
        "question_text": _truncate_log_value(
            payload.get("question_text") or payload.get("questionText") or payload.get("question"),
            limit=300,
        ),
        "raw_answer": _truncate_log_value(
            payload.get("raw_answer")
            or payload.get("rawAnswer")
            or payload.get("custom_value")
            or payload.get("customValue")
            or payload.get("selected_option_value")
            or payload.get("selectedOptionValue")
            or item.get("content"),
            limit=260,
        ),
        "selected_option_id": _truncate_log_value(
            payload.get("selected_option_id") or payload.get("selectedOptionId"),
            limit=80,
        ),
        "field_keys": sorted((payload.get("field_values") or payload.get("fieldValues") or {}).keys())
        if isinstance(payload.get("field_values") or payload.get("fieldValues"), dict)
        else [],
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


def _is_reference_template_slot_values_message(message_type: str) -> bool:
    return str(message_type or "").strip() == REFERENCE_TEMPLATE_SLOT_VALUES_MESSAGE_TYPE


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


def _planning_message_log_summary(context: dict[str, Any]) -> dict[str, Any]:
    messages = list(context.get("messages") or [])
    slot_answers = []
    pt2_answers = []
    for item in messages:
        if not isinstance(item, dict):
            continue
        payload = _safe_payload(item)
        message_type = str(item.get("message_type") or item.get("messageType") or "").strip()
        event_type = str(payload.get("event_type") or payload.get("eventType") or "").strip()
        answer_source = str(payload.get("answer_source") or payload.get("answerSource") or "").strip()
        if message_type == "slot_answer":
            slot_answers.append(_message_answer_log_summary(item))
        if message_type in {"free_text", "revision_note"} and (
            event_type == "pt2_answer" or answer_source == "planning_pt2"
        ):
            pt2_answers.append(_message_answer_log_summary(item))
    latest_message = messages[-1] if messages and isinstance(messages[-1], dict) else {}
    return {
        "latest_message": _message_answer_log_summary(latest_message),
        "pt1_answer_count": len(slot_answers),
        "pt1_answers": slot_answers[-12:],
        "pt2_answer_count": len(pt2_answers),
        "pt2_answers": pt2_answers[-12:],
    }


def _pt1_question_log_summary(result: dict[str, Any]) -> dict[str, Any]:
    slot_state = dict(result.get("canonicalSlotState") or {})
    artifacts = dict(result.get("planningArtifacts") or {})
    pt1_context = dict(artifacts.get("pt1_question_context") or {})
    questions = []
    for index, question in enumerate(result.get("clarifyingQuestions") or [], start=1):
        if not isinstance(question, dict):
            continue
        options = []
        for option in question.get("options") or []:
            if not isinstance(option, dict):
                continue
            options.append({
                "id": _truncate_log_value(option.get("optionId") or option.get("id"), limit=40),
                "label": _truncate_log_value(option.get("label")),
                "value": _truncate_log_value(option.get("value")),
            })
        questions.append({
            "index": index,
            "question_id": _truncate_log_value(question.get("questionId") or question.get("question_id"), limit=80),
            "slot": _truncate_log_value(question.get("slotKey") or question.get("slot_key"), limit=80),
            "title": _truncate_log_value(question.get("title")),
            "question": _truncate_log_value(question.get("question"), limit=240),
            "source": _truncate_log_value(question.get("source"), limit=40),
            "allow_custom": question.get("allowCustom", question.get("allow_custom")),
            "options": options,
        })
    return {
        "mode": result.get("planningMode"),
        "status": result.get("planningStatus"),
        "question_count": len(questions),
        "question_source": pt1_context.get("question_source"),
        "readiness_level": slot_state.get("readiness_level"),
        "missing_slots": list(slot_state.get("missing_slots") or []),
        "blocking_slots": list(slot_state.get("blocking_slots") or []),
        "questions": questions,
    }


def _log_pt1_questions(event_name: str, result: dict[str, Any], summary: dict[str, Any]) -> None:
    log_summary = _pt1_question_log_summary(result)
    activity.logger.info(
        f"{event_name}: {json.dumps(log_summary, ensure_ascii=False, default=str)}",
        extra={
            **summary,
            "pt1_question_count": log_summary["question_count"],
            "pt1_question_source": log_summary["question_source"],
            "pt1_readiness_level": log_summary["readiness_level"],
            "pt1_missing_slots": log_summary["missing_slots"],
            "pt1_blocking_slots": log_summary["blocking_slots"],
        },
    )


def _pt2_question_log_summary(result: dict[str, Any]) -> dict[str, Any]:
    artifacts = dict(result.get("planningArtifacts") or {})
    surface = dict(result.get("planningSurface") or {})
    detail_gap_state = dict(surface.get("detail_gap_state") or artifacts.get("detail_gap_state") or {})
    slot_readiness = dict(surface.get("slot_readiness") or artifacts.get("slot_readiness") or {})
    planning_readiness = dict(surface.get("planning_readiness") or artifacts.get("planning_readiness") or {})
    questions = []
    for index, question in enumerate(result.get("clarifyingQuestions") or [], start=1):
        if not isinstance(question, dict):
            continue
        questions.append({
            "index": index,
            "question_id": _truncate_log_value(question.get("questionId") or question.get("question_id"), limit=100),
            "slot": _truncate_log_value(question.get("slotKey") or question.get("slot_key"), limit=80),
            "title": _truncate_log_value(question.get("title"), limit=160),
            "question": _truncate_log_value(question.get("question"), limit=320),
            "reference_insight": _truncate_log_value(
                question.get("referenceInsight") or question.get("reference_insight"),
                limit=220,
            ),
            "reason_why_asked": _truncate_log_value(
                question.get("reasonWhyAsked") or question.get("reason_why_asked") or question.get("reason"),
                limit=220,
            ),
        })
    readiness_compact = {
        slot: {
            "score": item.get("score"),
            "level": item.get("level"),
            "reason": _truncate_log_value(item.get("reason"), limit=180),
        }
        for slot, item in slot_readiness.items()
        if isinstance(item, dict)
    }
    return {
        "mode": result.get("planningMode"),
        "status": result.get("planningStatus"),
        "question_count": len(questions),
        "ready_to_finalize": surface.get("ready_to_finalize") or artifacts.get("ready_to_finalize"),
        "is_sufficient": detail_gap_state.get("is_sufficient"),
        "remaining_gap_count": detail_gap_state.get("remaining_gap_count"),
        "answered_counts": dict(detail_gap_state.get("answered_counts") or {}),
        "exhausted_slots": list(detail_gap_state.get("exhausted_slots") or []),
        "planning_readiness": {
            "can_generate_filming_guide": planning_readiness.get("can_generate_filming_guide"),
            "blocking_slots": list(planning_readiness.get("blocking_slots") or []),
            "weak_slots": list(planning_readiness.get("weak_slots") or []),
        },
        "slot_readiness": readiness_compact,
        "next_question": {
            "slot": _truncate_log_value((detail_gap_state.get("next_question") or {}).get("slot"), limit=80)
            if isinstance(detail_gap_state.get("next_question"), dict)
            else "",
            "question": _truncate_log_value((detail_gap_state.get("next_question") or {}).get("question"), limit=320)
            if isinstance(detail_gap_state.get("next_question"), dict)
            else "",
        },
        "questions": questions,
    }


def _log_pt2_questions(event_name: str, result: dict[str, Any], summary: dict[str, Any]) -> None:
    log_summary = _pt2_question_log_summary(result)
    activity.logger.info(
        f"{event_name}: {json.dumps(log_summary, ensure_ascii=False, default=str)}",
        extra={
            **summary,
            "pt2_question_count": log_summary["question_count"],
            "pt2_ready_to_finalize": log_summary["ready_to_finalize"],
            "pt2_is_sufficient": log_summary["is_sufficient"],
            "pt2_remaining_gap_count": log_summary["remaining_gap_count"],
        },
    )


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
            if _is_reference_template_flow(context):
                result = _reference_template_intake_result()
            else:
                result = await build_fast_pt1_question_result(context, allow_llm=True)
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
    _log_pt1_questions("planning PT1 질문 생성 결과(intake)", result, summary)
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
            "question_count": len(list(result.get("clarifyingQuestions") or [])),
        },
    )
    activity.logger.info(
        (
            "planning AI activity 완료(intake): "
            f"project_id={summary.get('project_id')} planning_session_id={summary.get('planning_session_id')} "
            f"duration_ms={duration_ms} planning_status={result.get('planningStatus')} "
            f"ready_for_approval={result.get('readyForApproval')} "
            f"question_count={len(list(result.get('clarifyingQuestions') or []))}"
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
    message_log = _planning_message_log_summary(context)
    activity.logger.info(
        f"planning message 입력 요약: {json.dumps(message_log, ensure_ascii=False, default=str)}",
        extra={
            **summary,
            "pt1_answer_count": message_log["pt1_answer_count"],
            "pt2_answer_count": message_log["pt2_answer_count"],
            "latest_message_type": message_log["latest_message"].get("message_type"),
            "signal_message_type": summary.get("signal_message_type"),
            "latest_slot_key": message_log["latest_message"].get("slot_key"),
        },
    )
    latest_message = _latest_message_for_planning(context)
    message_type = str(latest_message.get("message_type") or "free_text")
    try:
        async with async_concurrency_limit(
            "activity.planning",
            settings.planning_activity_concurrency,
            logger=activity.logger,
        ):
            if message_type == "slot_answer":
                result = await build_fast_pt1_question_result(
                    context,
                    allow_llm=True,
                    allow_text_classification=True,
                )
                resolved_planning_mode = "pt1_fast"
                _log_pt1_questions("planning PT1 질문 갱신 결과(slot_answer)", result, summary)
            elif message_type == "finalize_planning":
                result = await build_planning_result_async(
                    context,
                    planning_mode="finalize",
                    force_ready=True,
                )
                resolved_planning_mode = "finalize"
            elif _is_reference_template_slot_values_message(message_type):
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
                result = await build_planning_detail_result_async(
                    context,
                    planning_mode="revise" if message_type != "refresh_request" else "refresh",
                )
                resolved_planning_mode = "detail_interview"
            _log_pt2_questions("planning PT2 질문 생성/충분성 결과(message)", result, summary)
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


@activity.defn
@track_temporal_activity("brief_revision")
async def handle_brief_revision_request(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _planning_context_summary(context)
    log_stage_event(activity.logger, event="stage.started", stage="planning.revision", summary=summary)
    activity.logger.info(
        (
            "planning AI activity 시작(revision): "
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
            result = await build_planning_result_async(context, planning_mode="revise", force_ready=False)
    except Exception as exc:
        failure = classify_project_failure(exc)
        log_stage_event(
            activity.logger,
            event="stage.failed",
            stage="planning.revision",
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
        stage="planning.revision",
        summary=summary,
        started_at=started_at,
        extra={
            "planning_status": result.get("planningStatus"),
            "ready_for_approval": result.get("readyForApproval"),
            "question_count": len(list(result.get("clarifyingQuestions") or [])),
        },
    )
    activity.logger.info(
        (
            "planning AI activity 완료(revision): "
            f"project_id={summary.get('project_id')} planning_session_id={summary.get('planning_session_id')} "
            f"duration_ms={duration_ms} planning_status={result.get('planningStatus')} "
            f"ready_for_approval={result.get('readyForApproval')} "
            f"question_count={len(list(result.get('clarifyingQuestions') or []))}"
        ),
        extra={
            **summary,
            "duration_ms": duration_ms,
            "result_keys": sorted(result.keys()),
            "ready_for_approval": result.get("readyForApproval"),
        },
    )
    return result
