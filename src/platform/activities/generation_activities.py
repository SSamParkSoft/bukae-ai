from typing import Any
from time import perf_counter

from temporalio import activity

from src.platform.latency_observability import attach_generation_latency_trace
from src.platform.generation.reference_captures import attach_reference_captures_to_generation_result
from src.platform.observability.stage_logging import log_stage_event
from src.platform.reference_template.runtime import build_reference_template_preparation_async
from src.platform.runtime_entrypoints import build_generation_result_async
from src.platform.workflows.failure_classification import classify_project_failure
from src.utils.concurrency import async_concurrency_limit
from src.utils.metrics import track_temporal_activity
from src.utils.settings import settings

SCRIPT_LOG_PREVIEW_CHARS = 800


def _generation_context_summary(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "project_id": payload.get("projectId"),
        "generation_request_id": payload.get("generationRequestId"),
        "brief_version_id": payload.get("briefVersionId"),
        "generation_mode": payload.get("generationMode"),
        "variant_count": payload.get("variantCount"),
        "keys": sorted(payload.keys()),
    }


def _script_preview(result: dict[str, Any]) -> tuple[int, str]:
    script_content = str(result.get("scriptContent") or "")
    if not script_content:
        guide_content = dict(result.get("guideContent") or {})
        script_content = str(guide_content.get("script_markdown") or "")
        if not script_content:
            script_payload = dict(guide_content.get("script_payload") or {})
            script_content = str(script_payload.get("markdown_table") or "")
    normalized_preview = script_content[:SCRIPT_LOG_PREVIEW_CHARS].replace("\n", "\\n")
    return len(script_content), normalized_preview


@activity.defn
@track_temporal_activity("brief_approval")
async def handle_brief_approval(payload: dict[str, Any]) -> dict[str, Any]:
    activity.logger.info(
        (
            "brief approval signal 수신: "
            f"project_id={payload.get('projectId')} brief_version_id={payload.get('briefVersionId')} "
            f"approved_by_user_id={payload.get('approvedByUserId')}"
        ),
        extra={
            "project_id": payload.get("projectId"),
            "brief_version_id": payload.get("briefVersionId"),
            "approved_by_user_id": payload.get("approvedByUserId"),
        },
    )
    return {"accepted": True, "signal": "approveBrief"}


@activity.defn
@track_temporal_activity("generation")
async def handle_generation_request(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _generation_context_summary(context)
    log_stage_event(activity.logger, event="stage.started", stage="generation.guide", summary=summary)
    activity.logger.info(
        (
            "generation AI activity 시작: "
            f"project_id={summary.get('project_id')} "
            f"generation_request_id={summary.get('generation_request_id')} "
            f"brief_version_id={summary.get('brief_version_id')} "
            f"generation_mode={summary.get('generation_mode')} variant_count={summary.get('variant_count')}"
        ),
        extra=summary,
    )
    try:
        async with async_concurrency_limit(
            "activity.generation",
            settings.generation_activity_concurrency,
            logger=activity.logger,
        ):
            result = await build_generation_result_async(context)
            result = attach_reference_captures_to_generation_result(result, context=context)
    except Exception as exc:
        failure = classify_project_failure(exc)
        log_stage_event(
            activity.logger,
            event="stage.failed",
            stage="generation.guide",
            summary=summary,
            started_at=started_at,
            failure=failure,
            exception=exc,
        )
        raise
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    attach_generation_latency_trace(result, total_latency_ms=duration_ms)
    artifact_count = len(list(result.get("artifacts") or []))
    has_scorecard = result.get("generationScorecard") is not None
    script_length, script_preview = _script_preview(result)
    log_stage_event(
        activity.logger,
        event="stage.completed",
        stage="generation.guide",
        summary=summary,
        started_at=started_at,
        extra={
            "artifact_count": artifact_count,
            "has_scorecard": has_scorecard,
            "script_length": script_length,
        },
    )
    activity.logger.info(
        (
            "generation AI activity 완료: "
            f"project_id={summary.get('project_id')} "
            f"generation_request_id={summary.get('generation_request_id')} "
            f"duration_ms={duration_ms} artifact_count={artifact_count} has_scorecard={has_scorecard} "
            f"script_length={script_length} script_preview={script_preview}"
        ),
        extra={
            **summary,
            "duration_ms": duration_ms,
            "result_keys": sorted(result.keys()),
            "artifact_count": artifact_count,
            "has_scorecard": has_scorecard,
            "script_length": script_length,
            "script_preview": script_preview,
        },
    )
    return result


@activity.defn
@track_temporal_activity("reference_template_preparation")
async def handle_reference_template_preparation(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = {
        "project_id": context.get("projectId"),
        "preparation_id": context.get("preparationId"),
        "benchmark_analysis_id": context.get("benchmarkAnalysisId"),
        "keys": sorted(context.keys()),
    }
    log_stage_event(
        activity.logger,
        event="stage.started",
        stage="generation.reference_template.prepare",
        summary=summary,
    )
    activity.logger.info(
        (
            "reference template preparation AI activity 시작: "
            f"project_id={summary.get('project_id')} preparation_id={summary.get('preparation_id')} "
            f"benchmark_analysis_id={summary.get('benchmark_analysis_id')}"
        ),
        extra=summary,
    )
    try:
        async with async_concurrency_limit(
            "activity.reference_template_preparation",
            settings.generation_activity_concurrency,
            logger=activity.logger,
        ):
            result = await build_reference_template_preparation_async(context)
    except Exception as exc:
        failure = classify_project_failure(exc)
        log_stage_event(
            activity.logger,
            event="stage.failed",
            stage="generation.reference_template.prepare",
            summary=summary,
            started_at=started_at,
            failure=failure,
            exception=exc,
        )
        raise
    log_stage_event(
        activity.logger,
        event="stage.completed",
        stage="generation.reference_template.prepare",
        summary=summary,
        started_at=started_at,
        extra={"slot_count": len(list(result.get("slots") or []))},
    )
    activity.logger.info(
        (
            "reference template preparation AI activity 완료: "
            f"project_id={summary.get('project_id')} preparation_id={summary.get('preparation_id')} "
            f"slot_count={len(list(result.get('slots') or []))}"
        ),
        extra={
            **summary,
            "result_keys": sorted(result.keys()),
            "slot_count": len(list(result.get("slots") or [])),
        },
    )
    return result
