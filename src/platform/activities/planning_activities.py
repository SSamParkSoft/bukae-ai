from typing import Any
from time import perf_counter

from temporalio import activity

from src.platform.latency_observability import attach_planning_latency_trace
from src.platform.pt1_question_engine import build_fast_pt1_question_result
from src.platform.runtime_logic import build_planning_result_async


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
        result = await build_fast_pt1_question_result(context, allow_llm=False)
        resolved_planning_mode = "pt1_fast"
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
