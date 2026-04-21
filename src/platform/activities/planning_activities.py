import json
from typing import Any
from time import perf_counter

from temporalio import activity

from src.platform.latency_observability import attach_planning_latency_trace
from src.platform.planning.pt1_question_engine import build_fast_pt1_question_result
from src.platform.runtime_entrypoints import build_planning_result_async


def _planning_context_summary(payload: dict[str, Any]) -> dict[str, Any]:
    messages = list(payload.get("messages") or [])
    return {
        "project_id": payload.get("projectId"),
        "category": payload.get("category"),
        "planning_session_id": payload.get("planningSessionId"),
        "message_count": len(messages),
        "latest_message_type": (messages[-1].get("message_type") if messages else None),
        "keys": sorted(payload.keys()),
    }


def _truncate_log_value(value: Any, *, limit: int = 160) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}..."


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


@activity.defn
async def handle_category_selection(payload: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info(
        "category selection signal 수신",
        extra={
            "project_id": payload.get("projectId"),
            "category": payload.get("category"),
        },
    )
    return {"accepted": True, "signal": "selectCategory"}


@activity.defn
async def handle_intake_submission(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _planning_context_summary(context)
    activity.logger.info("planning AI activity 시작(intake)", extra=summary)
    result = await build_fast_pt1_question_result(context, allow_llm=True)
    _log_pt1_questions("planning PT1 질문 생성 결과(intake)", result, summary)
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    attach_planning_latency_trace(result, total_latency_ms=duration_ms)
    activity.logger.info(
        "planning AI activity 완료(intake)",
        extra={
            **summary,
            "duration_ms": duration_ms,
            "result_keys": sorted(result.keys()),
            "ready_for_approval": result.get("readyForApproval"),
        },
    )
    return result


@activity.defn
async def handle_planning_message(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _planning_context_summary(context)
    activity.logger.info("planning AI activity 시작(message)", extra=summary)
    latest_messages = list(context.get("messages") or [])
    latest_message = latest_messages[-1] if latest_messages else {}
    message_type = str(latest_message.get("message_type") or "free_text")
    if message_type == "slot_answer":
        result = await build_fast_pt1_question_result(
            context,
            allow_llm=False,
            allow_text_classification=True,
        )
        resolved_planning_mode = "pt1_fast"
        _log_pt1_questions("planning PT1 질문 갱신 결과(slot_answer)", result, summary)
    else:
        result = await build_planning_result_async(
            context,
            planning_mode="revise" if message_type != "refresh_request" else "refresh",
            force_ready=False,
        )
        resolved_planning_mode = "revise" if message_type != "refresh_request" else "refresh"
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    attach_planning_latency_trace(result, total_latency_ms=duration_ms)
    activity.logger.info(
        "planning AI activity 완료(message)",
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
async def handle_brief_revision_request(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _planning_context_summary(context)
    activity.logger.info("planning AI activity 시작(revision)", extra=summary)
    result = await build_planning_result_async(context, planning_mode="revise", force_ready=False)
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    attach_planning_latency_trace(result, total_latency_ms=duration_ms)
    activity.logger.info(
        "planning AI activity 완료(revision)",
        extra={
            **summary,
            "duration_ms": duration_ms,
            "result_keys": sorted(result.keys()),
            "ready_for_approval": result.get("readyForApproval"),
        },
    )
    return result
