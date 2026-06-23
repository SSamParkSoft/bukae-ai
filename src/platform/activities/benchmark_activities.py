from typing import Any
import asyncio
from time import perf_counter

import requests
from temporalio import activity
from temporalio.exceptions import ApplicationError

from src.platform.latency_observability import attach_benchmark_latency_trace
from src.platform.benchmark.benchmark_runtime import build_benchmark_analysis_async
from src.utils.concurrency import async_concurrency_limit
from src.utils.json_safety import make_json_safe
from src.utils.metrics import track_temporal_activity
from src.utils.settings import settings
from src.platform.workflows.failure_classification import classify_project_failure
from src.platform.observability.stage_logging import benchmark_progress_stage, log_stage_event


def _payload_summary(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "project_id": payload.get("projectId"),
        "benchmark_submission_id": payload.get("benchmarkSubmissionId"),
        "platform_type": payload.get("platformType"),
        "keys": sorted(payload.keys()),
    }


def _nested_map(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _nested_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _benchmark_result_summary(result: dict[str, Any]) -> dict[str, Any]:
    analysis_raw_payload = _nested_map(result.get("analysisRawPayload"))
    normalized_tabs = _nested_map(analysis_raw_payload.get("normalized_analysis_tabs"))
    benchmark_breakdown = _nested_map(analysis_raw_payload.get("benchmark_breakdown"))
    frame_bank_summary = _nested_map(analysis_raw_payload.get("frame_bank_summary"))
    deep_dive_analysis = _nested_map(analysis_raw_payload.get("deep_dive_analysis"))
    evidence_summary = _nested_map(analysis_raw_payload.get("analysis_evidence_summary"))
    skeleton_data = _nested_map(analysis_raw_payload.get("skeleton_data"))
    audio_metrics = _nested_map(skeleton_data.get("audio_metrics"))
    vision_metrics = _nested_map(skeleton_data.get("vision_metrics"))
    clip_classification = _nested_map(skeleton_data.get("clip_classification"))
    latency_trace = _nested_map(analysis_raw_payload.get("latency_trace"))
    benchmark_stage_timings = _nested_list(analysis_raw_payload.get("benchmark_stage_timings"))

    return {
        "analysis_version": result.get("analysisVersion"),
        "video_type_guess": result.get("videoTypeGuess"),
        "raw_payload_keys": sorted(analysis_raw_payload.keys()),
        "normalized_tabs": sorted(normalized_tabs.keys()),
        "scene_count": len(_nested_list(benchmark_breakdown.get("scenes"))),
        "scene_capture_count": len(_nested_list(analysis_raw_payload.get("scene_captures"))),
        "frame_bank_frames": frame_bank_summary.get("frame_count", 0),
        "ocr_text_event_count": len(_nested_list(audio_metrics.get("text_events"))),
        "object_timeline_count": len(_nested_list(vision_metrics.get("object_timeline"))),
        "clip_category": clip_classification.get("clip_category"),
        "clip_frame_evidence_count": len(_nested_list(clip_classification.get("clip_frame_evidence"))),
        "benchmark_stage_count": len(benchmark_stage_timings),
        "latency_segment_count": int(latency_trace.get("segment_count", 0) or 0),
        "deep_dive_present": bool(deep_dive_analysis),
        "deep_dive_sections": sorted(deep_dive_analysis.keys()),
        "evidence_summary_keys": sorted(evidence_summary.keys()),
    }


def _progress_sink_enabled() -> bool:
    return bool(
        settings.benchmark_progress_db_sink_enabled
        and settings.bukae_api_internal_base_url.strip()
        and settings.bukae_api_internal_token.strip()
    )


def _post_benchmark_progress_sync(progress: dict[str, Any]) -> None:
    base_url = settings.bukae_api_internal_base_url.strip().rstrip("/")
    project_id = str(progress.get("projectId") or "").strip()
    benchmark_submission_id = str(progress.get("benchmarkSubmissionId") or "").strip()
    if not base_url or not project_id or not benchmark_submission_id:
        return
    url = (
        f"{base_url}/api/internal/project-runtime/projects/"
        f"{project_id}/benchmark-submissions/{benchmark_submission_id}/progress"
    )
    response = requests.post(
        url,
        json=make_json_safe(progress),
        headers={"X-Bukae-Internal-Token": settings.bukae_api_internal_token.strip()},
        timeout=float(settings.benchmark_progress_db_sink_timeout_seconds),
    )
    response.raise_for_status()


async def _persist_benchmark_progress(progress: dict[str, Any]) -> None:
    if not _progress_sink_enabled():
        return
    await asyncio.to_thread(_post_benchmark_progress_sync, progress)


@activity.defn
@track_temporal_activity("benchmark")
async def handle_benchmark_submission(context: dict[str, Any]) -> dict[str, Any]:
    started_at = perf_counter()
    summary = _payload_summary(context)
    log_stage_event(activity.logger, event="stage.started", stage="benchmark.analysis", summary=summary)
    activity.logger.info(
        (
            "benchmark AI activity 시작: "
            f"project_id={summary.get('project_id')} "
            f"benchmark_submission_id={summary.get('benchmark_submission_id')} "
            f"platform_type={summary.get('platform_type')}"
        ),
        extra=summary,
    )
    async def _heartbeat_progress(progress: dict[str, Any]) -> None:
        activity.heartbeat(progress)
        try:
            await _persist_benchmark_progress(progress)
        except Exception as exc:
            activity.logger.warning(
                (
                    "benchmark progress DB sink 실패 무시: "
                    f"project_id={progress.get('projectId')} "
                    f"benchmark_submission_id={progress.get('benchmarkSubmissionId')} "
                    f"stage={progress.get('stage')} error={exc}"
                ),
                extra={**progress, "error": str(exc)},
            )
        activity.logger.info(
            (
                "benchmark progress heartbeat: "
                f"project_id={progress.get('projectId')} "
                f"benchmark_submission_id={progress.get('benchmarkSubmissionId')} "
                f"stage={progress.get('stage')} percent={progress.get('percent')} "
                f"latency_ms={progress.get('latencyMs')}"
            ),
            extra=progress,
        )
        log_stage_event(
            activity.logger,
            event="stage.progress",
            stage=benchmark_progress_stage(progress.get("stage")),
            summary=summary,
            extra={
                "percent": progress.get("percent"),
                "latency_ms": progress.get("latencyMs"),
                "progress_stage": progress.get("stage"),
            },
        )

    async with async_concurrency_limit(
        "activity.benchmark",
        settings.benchmark_activity_concurrency,
        logger=activity.logger,
    ):
        try:
            result = await build_benchmark_analysis_async(context, progress_callback=_heartbeat_progress)
        except Exception as exc:
            failure = classify_project_failure(exc)
            log_stage_event(
                activity.logger,
                event="stage.failed",
                stage="benchmark.analysis",
                summary=summary,
                started_at=started_at,
                failure=failure,
                exception=exc,
            )
            activity.logger.error(
                (
                    "benchmark AI activity 실패 분류: "
                    f"project_id={summary.get('project_id')} "
                    f"benchmark_submission_id={summary.get('benchmark_submission_id')} "
                    f"failure_category={failure['failureCategory']} retryable={failure['retryable']} "
                    f"type={type(exc).__name__} detail={exc}"
                ),
                extra={
                    **summary,
                    "failure_category": failure["failureCategory"],
                    "retryable": failure["retryable"],
                    "failure_summary": failure["summary"],
                    "exception_type": type(exc).__name__,
                },
            )
            raise ApplicationError(
                failure["summary"],
                type=failure["failureCategory"],
                non_retryable=not failure["retryable"],
            ) from exc
    result["benchmarkSubmissionId"] = context["benchmarkSubmissionId"]
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    analysis_raw_payload = _nested_map(result.get("analysisRawPayload"))
    benchmark_stage_timings = _nested_list(analysis_raw_payload.get("benchmark_stage_timings"))
    attach_benchmark_latency_trace(
        result,
        total_latency_ms=duration_ms,
        source="activity+runtime" if benchmark_stage_timings else "activity",
        segments=benchmark_stage_timings,
    )
    result_summary = _benchmark_result_summary(result)
    log_stage_event(
        activity.logger,
        event="stage.completed",
        stage="benchmark.analysis",
        summary=summary,
        started_at=started_at,
        extra={
            "scene_count": result_summary.get("scene_count"),
            "frame_bank_frames": result_summary.get("frame_bank_frames"),
            "clip_category": result_summary.get("clip_category"),
        },
    )
    activity.logger.info(
        (
            "benchmark AI activity 완료: "
            f"project_id={summary.get('project_id')} "
            f"benchmark_submission_id={summary.get('benchmark_submission_id')} "
            f"duration_ms={duration_ms} scene_count={result_summary.get('scene_count')} "
            f"frame_bank_frames={result_summary.get('frame_bank_frames')} "
            f"clip_category={result_summary.get('clip_category')}"
        ),
        extra={
            **summary,
            "duration_ms": duration_ms,
            "result_keys": sorted(result.keys()),
            **result_summary,
        },
    )
    return make_json_safe(result)
