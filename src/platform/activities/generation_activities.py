from typing import Any
from time import perf_counter

from temporalio import activity

from src.platform.latency_observability import attach_generation_latency_trace
from src.platform.runtime_entrypoints import build_generation_result_async


def _generation_context_summary(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "project_id": payload.get("projectId"),
        "generation_request_id": payload.get("generationRequestId"),
        "brief_version_id": payload.get("briefVersionId"),
        "generation_mode": payload.get("generationMode"),
        "variant_count": payload.get("variantCount"),
        "keys": sorted(payload.keys()),
    }


@activity.defn
async def handle_brief_approval(payload: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info(
        "brief approval signal 수신",
        extra={
            "project_id": payload.get("projectId"),
            "brief_version_id": payload.get("briefVersionId"),
            "approved_by_user_id": payload.get("approvedByUserId"),
        },
    )
    return {"accepted": True, "signal": "approveBrief"}


@activity.defn
async def handle_generation_request(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _generation_context_summary(context)
    activity.logger.info("generation AI activity 시작", extra=summary)
    result = await build_generation_result_async(context)
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    attach_generation_latency_trace(result, total_latency_ms=duration_ms)
    activity.logger.info(
        "generation AI activity 완료",
        extra={
            **summary,
            "duration_ms": duration_ms,
            "result_keys": sorted(result.keys()),
            "artifact_count": len(list(result.get("artifacts") or [])),
            "has_scorecard": result.get("generationScorecard") is not None,
        },
    )
    return result
