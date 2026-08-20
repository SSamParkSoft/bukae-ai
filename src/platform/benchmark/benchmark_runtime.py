from __future__ import annotations

import asyncio
from concurrent.futures import TimeoutError as FutureTimeoutError
from time import perf_counter
from typing import Any, Awaitable, Callable
from uuid import UUID

from src.platform.benchmark.engine_resolver import resolve_benchmark_analysis_engine
from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.platform.evaluation.benchmark_fixture_library import (
    build_fixture_benchmark_analysis,
    is_fixture_benchmark_request,
)
from src.platform.evaluation.evaluation_trace import build_benchmark_evaluation_trace
from src.utils.json_safety import make_json_safe
from src.utils.runtime_logger import logger


BenchmarkProgressCallback = Callable[[dict[str, Any]], Awaitable[None]]


class BenchmarkAnalysisQualityError(RuntimeError):
    """Raised when required benchmark analysis content is missing or invalid."""


def prewarm_analysis_runtime() -> dict[str, Any]:
    return {
        "prewarmed": False,
        "reason": "gemini_direct_does_not_require_local_analysis_prewarm",
    }


def build_benchmark_analysis(context: dict[str, Any]) -> dict[str, Any]:
    return asyncio.run(build_benchmark_analysis_async(context))


async def build_benchmark_analysis_async(
    context: dict[str, Any],
    progress_callback: BenchmarkProgressCallback | None = None,
) -> dict[str, Any]:
    project_id = _string_value(context.get("projectId"), "project")
    user_id = _string_value(context.get("userId"), "")
    benchmark_submission_id = _string_value(context.get("benchmarkSubmissionId"), project_id)
    source_url = _string_value(context.get("normalizedSourceUrl"), _string_value(context.get("sourceUrl"), ""))
    platform_type = _string_value(context.get("platformType"), "")
    reference_mode = _string_value(context.get("referenceMode"), "")
    source_payload = context.get("source")
    source_duration_sec = context.get("durationSec")
    if source_duration_sec is None and isinstance(source_payload, dict):
        source_duration_sec = source_payload.get("durationSec")
    if reference_mode == "REFERENCE_V1":
        try:
            reference_analysis_id = str(UUID(_string_value(context.get("referenceAnalysisId"), "")))
        except (ValueError, AttributeError) as exc:
            raise ValueError("referenceAnalysisId is required for REFERENCE_V1 analysis") from exc
        project_id = f"reference-{reference_analysis_id}"
        benchmark_submission_id = project_id
    if not source_url:
        raise ValueError("benchmark source url is required")

    if is_fixture_benchmark_request(context):
        result = build_fixture_benchmark_analysis(context)
        result["evaluationTrace"] = build_benchmark_evaluation_trace(context=context, result=result)
        return make_json_safe(result)

    started_at = perf_counter()
    loop = asyncio.get_running_loop()

    def _engine_progress(progress: dict[str, Any]) -> None:
        future = asyncio.run_coroutine_threadsafe(
            _emit_progress(
                progress_callback,
                project_id=project_id,
                benchmark_submission_id=benchmark_submission_id,
                stage=_string_value(progress.get("stage"), "benchmark_analysis"),
                stage_label=_string_value(progress.get("stageLabel"), "벤치마크 분석을 진행하고 있습니다."),
                stage_index=int(progress.get("stageIndex") or 1),
                stage_total=int(progress.get("stageTotal") or 16),
                percent=int(progress.get("percent") or 15),
                status=_string_value(progress.get("status"), "RUNNING"),
                latency_ms=progress.get("latencyMs"),
            ),
            loop,
        )
        try:
            future.result(timeout=3)
        except FutureTimeoutError:
            logger.warning(
                "[BenchmarkRuntime] progress callback timed out "
                f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
                f"stage={progress.get('stage')}"
            )

    await _emit_progress(
        progress_callback,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        stage="source_preparing",
        stage_label="레퍼런스 영상 소스를 준비하고 있습니다.",
        stage_index=1,
        stage_total=16,
        percent=5,
        status="RUNNING",
    )

    engine = resolve_benchmark_analysis_engine()
    engine_result = await engine.analyze(
        BenchmarkAnalysisEngineContext(
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            source_url=source_url,
            user_id=user_id,
            reference_analysis_id=_string_value(context.get("referenceAnalysisId"), ""),
            source_id=_string_value(context.get("sourceId"), ""),
            platform_type=platform_type,
            reference_mode=reference_mode,
            source_duration_sec=source_duration_sec,
            progress_callback=_engine_progress,
        )
    )
    result = engine_result.to_runtime_payload()
    stage_timing = {
        "name": "benchmark_analysis_total",
        "display_name": "Benchmark analysis total",
        "status": "success",
        "latency_ms": round((perf_counter() - started_at) * 1000, 2),
        "phase": "benchmark",
        "capability": "video_analysis",
        "comparison_axis": "direct_multimodal",
        "comparison_lane": "gemini",
        "required": True,
    }
    analysis_raw_payload = dict(result.get("analysisRawPayload") or {})
    token_probe = analysis_raw_payload.get("token_probe") if isinstance(analysis_raw_payload.get("token_probe"), dict) else {}
    engine_stage_timings = list(analysis_raw_payload.get("benchmark_stage_timings") or [])
    engine_stage_timings.extend(list(token_probe.get("stage_timings") or []))
    analysis_raw_payload["benchmark_stage_timings"] = [*engine_stage_timings, stage_timing]
    result["analysisRawPayload"] = analysis_raw_payload
    result["evaluationTrace"] = build_benchmark_evaluation_trace(context=context, result=result)

    await _emit_progress(
        progress_callback,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        stage="completed",
        stage_label="벤치마크 분석이 완료되었습니다.",
        stage_index=16,
        stage_total=16,
        percent=100,
        status="COMPLETED",
        latency_ms=stage_timing["latency_ms"],
    )

    logger.info(
        "[BenchmarkRuntime] Gemini direct benchmark 분석 완료 "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"latency_ms={stage_timing['latency_ms']}"
    )
    return make_json_safe(result)


def _build_benchmark_result_payload(analysis_response: dict[str, Any]) -> dict[str, Any]:
    return {
        "analysisVersion": analysis_response["analysis_version"],
        "videoTypeGuess": analysis_response["video_type_guess"],
        "hookSummary": analysis_response["hook_summary"],
        "editPace": analysis_response["edit_pace"],
        "subtitleStyleSummary": analysis_response["subtitle_style_summary"],
        "narrationStyleSummary": analysis_response["narration_style_summary"],
        "persuasionStructureSummary": analysis_response["persuasion_structure_summary"],
        "targetAudienceGuess": analysis_response["target_audience_guess"],
        "adaptableElements": list(analysis_response.get("adaptable_elements") or []),
        "doNotCopyElements": list(analysis_response.get("do_not_copy_elements") or []),
        "benchmarkProfile": dict(analysis_response.get("benchmark_profile") or {}),
        "benchmarkDna": dict(analysis_response.get("benchmark_dna") or {}),
        "riskReport": dict(analysis_response.get("risk_report") or {}),
        "analysisRawPayload": dict(analysis_response.get("analysis_raw_payload") or {}),
    }


async def _emit_progress(
    progress_callback: BenchmarkProgressCallback | None,
    *,
    project_id: str,
    benchmark_submission_id: str,
    stage: str,
    stage_label: str,
    stage_index: int,
    stage_total: int,
    percent: int,
    status: str,
    latency_ms: float | None = None,
) -> None:
    if progress_callback is None:
        return
    progress = {
        "projectId": project_id,
        "benchmarkSubmissionId": benchmark_submission_id,
        "stage": stage,
        "stageLabel": stage_label,
        "stageIndex": stage_index,
        "stageTotal": stage_total,
        "percent": percent,
        "status": status,
    }
    if latency_ms is not None:
        progress["latencyMs"] = latency_ms
    await progress_callback(progress)


def _string_value(value: Any, default: str = "") -> str:
    text = str(value or "").strip()
    return text if text else default
