from __future__ import annotations

import asyncio
import os
from time import perf_counter
from typing import Any

import ray

from src.platform.benchmark_fixture_library import (
    build_fixture_benchmark_analysis,
    is_fixture_benchmark_request,
)
from src.platform.benchmark_deep_dive_engine import build_grounded_deep_dive_analysis
from src.platform.evaluation_trace import build_benchmark_evaluation_trace
from src.pipeline.analysis_execution import run_analysis_tasks
from src.pipeline.analysis_quality import (
    build_benchmark_analysis_response,
    build_benchmark_dna_from_analysis,
    build_benchmark_profile,
    build_hook_signal_metrics,
    build_risk_report,
    build_scene_pacing_metrics,
    build_sequence_pattern_metrics,
    build_text_rhythm_metrics,
    build_voice_style_metrics,
    build_windowed_hook_metrics,
    infer_face_presence,
    summarize_analysis_evidence,
)
from src.pipeline.benchmark_analysis_tabs import (
    build_normalized_analysis_tabs,
    enrich_normalized_tabs_with_deep_dive_audience,
    enrich_normalized_tabs_with_deep_dive_viral_points,
)
from src.pipeline.benchmark_media_assets import publish_source_video_asset, publish_thumbnail_asset
from src.pipeline.thumbnail_analysis import analyze_thumbnail_image, build_unavailable_thumbnail_analysis
from src.pipeline.downloader import download_video_with_metadata
from src.pipeline.framebank import build_frame_bank, cleanup_frame_bank, summarize_frame_bank_for_payload
from src.pipeline.scene_capture import capture_scene_images
from src.pipeline.sourcing_task import build_local_source_video_path
from src.utils.artifact_validation import build_generation_validation_context
from src.utils.json_safety import make_json_safe
from src.utils.settings import settings
from src.utils.status_logger import logger


def build_benchmark_analysis(context: dict[str, Any]) -> dict[str, Any]:
    return asyncio.run(build_benchmark_analysis_async(context))


async def build_benchmark_analysis_async(context: dict[str, Any]) -> dict[str, Any]:
    project_id = _string_value(context.get("projectId"), "project")
    benchmark_submission_id = _string_value(context.get("benchmarkSubmissionId"), project_id)
    source_url = _string_value(context.get("normalizedSourceUrl"), _string_value(context.get("sourceUrl"), ""))
    if not source_url:
        raise ValueError("benchmark source url is required")

    if is_fixture_benchmark_request(context):
        result = build_fixture_benchmark_analysis(context)
        result["evaluationTrace"] = build_benchmark_evaluation_trace(context=context, result=result)
        return make_json_safe(result)

    platform_type = _string_value(context.get("platformType"), "")
    requested_points = list(context.get("requestedReferencePoints") or [])
    local_video_path = build_local_source_video_path(benchmark_submission_id)
    thumbnail_asset: dict[str, Any] = {}
    local_thumbnail_path = ""
    benchmark_stage_timings: list[dict[str, Any]] = []

    try:
        stage_started_at = perf_counter()
        source_download = download_video_with_metadata(source_url, local_video_path)
        platform_type = _resolve_platform_type(platform_type, source_download.platform_type)
        source_metadata_payload = source_download.to_public_dict()
        source_asset = _maybe_publish_source_video_asset(
            benchmark_submission_id,
            source_download.local_video_path,
        )
        thumbnail_asset = _maybe_publish_thumbnail_asset(
            benchmark_submission_id=benchmark_submission_id,
            local_video_path=source_download.local_video_path,
            thumbnail_url=source_download.thumbnail_url,
            thumbnail_candidates=source_download.thumbnail_candidates,
        )
        local_thumbnail_path = str(thumbnail_asset.get("local_path") or "").strip()
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "download_and_publish",
            stage_started_at,
            platform_type=platform_type,
            source_asset_status=_string_value(source_asset.get("status"), ""),
            thumbnail_asset_status=_string_value(thumbnail_asset.get("status"), ""),
        )

        stage_started_at = perf_counter()
        thumbnail_analysis = await _maybe_analyze_thumbnail_asset(
            benchmark_submission_id=benchmark_submission_id,
            thumbnail_asset=thumbnail_asset,
            source_metadata=source_download,
        )
        thumbnail_asset = _without_local_path(thumbnail_asset)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "thumbnail_analysis",
            stage_started_at,
            thumbnail_status=_string_value(thumbnail_analysis.get("status"), ""),
        )

        stage_started_at = perf_counter()
        _ensure_ray_initialized()
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "runtime_bootstrap",
            stage_started_at,
            ray_initialized=ray.is_initialized(),
        )

        from src.engine.vision.content_classifier import classify_content_category
        from src.pipeline.analysis_audio_ocr_task import run_audio_ocr_analysis
        from src.pipeline.benchmark_breakdown import build_benchmark_breakdown
        from src.pipeline.analysis_vision_task import run_vision_analysis
        from src.pipeline.local_vlm import build_scene_keyframe_packs, summarize_scenes_with_local_vlm_async

        stage_started_at = perf_counter()
        vision_results, audio_ocr_results = run_analysis_tasks(
            benchmark_submission_id,
            local_video_path,
            run_vision_analysis,
            run_audio_ocr_analysis,
        )
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "analysis_tasks",
            stage_started_at,
            cut_count=len(list(vision_results.get("cuts", []) or [])),
            transcript_segment_count=len(list(audio_ocr_results.get("transcript_segments", []) or [])),
            text_event_count=len(list(audio_ocr_results.get("text_events", []) or [])),
        )

        cuts = list(vision_results.get("cuts", []) or [])
        speech_intervals = list(audio_ocr_results.get("speech_intervals", []) or [])
        stage_started_at = perf_counter()
        frame_bank = _maybe_build_frame_bank(
            benchmark_submission_id=benchmark_submission_id,
            local_video_path=source_download.local_video_path,
            cuts=cuts,
        )
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "frame_bank",
            stage_started_at,
            frame_bank_status=_string_value(frame_bank.get("status"), ""),
            frame_count=int(frame_bank.get("frame_count", 0) or 0),
        )

        stage_started_at = perf_counter()
        enhanced_objects = _maybe_run_object_detection_from_frame_bank(
            benchmark_submission_id=benchmark_submission_id,
            frame_bank=frame_bank,
        )
        if enhanced_objects:
            vision_results.update(enhanced_objects)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "frame_bank_object_enhancement",
            stage_started_at,
            object_timeline_count=len(list(vision_results.get("object_timeline", []) or [])),
        )

        stage_started_at = perf_counter()
        enhanced_ocr = _maybe_run_ocr_from_frame_bank(
            benchmark_submission_id=benchmark_submission_id,
            frame_bank=frame_bank,
        )
        if enhanced_ocr:
            audio_ocr_results.update(enhanced_ocr)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "frame_bank_ocr_enhancement",
            stage_started_at,
            text_event_count=len(list(audio_ocr_results.get("text_events", []) or [])),
        )

        stage_started_at = perf_counter()
        detected_texts = list(audio_ocr_results.get("detected_texts", []) or [])
        scene_pacing_metrics = build_scene_pacing_metrics(cuts)
        sequence_pattern_metrics = build_sequence_pattern_metrics(cuts)
        hook_signal_metrics = build_hook_signal_metrics(cuts, speech_intervals)
        text_rhythm_metrics = build_text_rhythm_metrics(
            detected_texts,
            top_ratio=float(audio_ocr_results.get("text_top_ratio", 0.0) or 0.0),
            mid_ratio=float(audio_ocr_results.get("text_mid_ratio", 0.0) or 0.0),
            bottom_ratio=float(audio_ocr_results.get("text_bottom_ratio", 0.0) or 0.0),
            total_detected_texts=int(audio_ocr_results.get("unique_detected_text_count", 0) or 0),
            text_events=list(audio_ocr_results.get("text_events", []) or []),
        )
        voice_style_metrics = build_voice_style_metrics(
            speech_intervals,
            cps=float(audio_ocr_results.get("cps", 0.0) or 0.0),
            silence_ratio=float(audio_ocr_results.get("silence_ratio", 1.0) or 1.0),
            avg_segment_duration_sec=float(audio_ocr_results.get("avg_segment_duration_sec", 0.0) or 0.0),
            voice_type=str(audio_ocr_results.get("voice_type", "unknown")),
        )
        windowed_hook_metrics = build_windowed_hook_metrics(cuts, speech_intervals, detected_texts)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "metrics",
            stage_started_at,
            detected_text_count=len(detected_texts),
            speech_interval_count=len(speech_intervals),
        )

        stage_started_at = perf_counter()
        clip_result = _maybe_run_clip_classification(
            benchmark_submission_id,
            local_video_path,
            frame_bank=frame_bank,
        )
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "clip_classification",
            stage_started_at,
            clip_category=_string_value(clip_result.get("clip_category"), ""),
            clip_frame_count=int(clip_result.get("clip_frame_count", 0) or 0),
            clip_model_family=_string_value(clip_result.get("clip_model_family"), ""),
            clip_comparison_candidate_count=len(list((clip_result.get("clip_comparison_plan") or {}).get("candidates") or [])),
        )

        stage_started_at = perf_counter()
        content_classification = classify_content_category(
            transcript_preview=str(audio_ocr_results.get("transcript_preview", "")),
            ocr_texts=detected_texts,
            clip_category=str(clip_result.get("clip_category", "미분류")),
            clip_confidence=float(clip_result.get("clip_confidence", 0.0) or 0.0),
        )

        gemini_vision_analysis = _build_gemini_fallback(
            content_classification=content_classification,
            platform_type=platform_type,
            requested_points=requested_points,
        )
        frame_bank_summary = summarize_frame_bank_for_payload(frame_bank)
        scene_keyframe_packs = build_scene_keyframe_packs(
            frame_bank=frame_bank,
            cuts=cuts,
        )
        face_appears_in_video, face_presence = infer_face_presence(vision_results)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "classification_and_packing",
            stage_started_at,
            content_category=_string_value(content_classification.get("content_category"), ""),
            scene_pack_count=len(list(scene_keyframe_packs.get("sceneKeyframePacks") or [])),
        )

        stage_started_at = perf_counter()
        local_vlm_payload = await summarize_scenes_with_local_vlm_async(
            scene_keyframe_packs=scene_keyframe_packs,
            cuts=cuts,
            text_events=list(audio_ocr_results.get("text_events", []) or []),
            object_timeline=list(vision_results.get("object_timeline", []) or []),
            clip_classification=clip_result,
            frame_bank=frame_bank,
        )
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "local_vlm",
            stage_started_at,
            local_vlm_status=_string_value(local_vlm_payload.get("status"), ""),
            local_vlm_mode=_string_value(local_vlm_payload.get("mode"), ""),
            local_vlm_summary_count=int(local_vlm_payload.get("summaryCount", 0) or 0),
            local_vlm_request_count=len(list(local_vlm_payload.get("adapterRequests") or [])),
        )
        logger.info(
            "[BenchmarkLocalVLM] scene summary payload 준비 "
            f"(status={local_vlm_payload.get('status')}, mode={local_vlm_payload.get('mode')}, "
            f"model={local_vlm_payload.get('modelRequested')}, family={local_vlm_payload.get('modelFamily')}, "
            f"adapter={((local_vlm_payload.get('adapterPlan') or {}).get('adapterType'))}, "
            f"input_ready={((local_vlm_payload.get('adapterPlan') or {}).get('inputTransportReady'))}, "
            f"request_count={len(list(local_vlm_payload.get('adapterRequests') or []))}, "
            f"latency_ms={local_vlm_payload.get('latencyMs')}, scenes={local_vlm_payload.get('sceneCount')}, "
            f"keyframes={local_vlm_payload.get('keyframeCount')}, summaries={local_vlm_payload.get('summaryCount')}, "
            f"fallback={local_vlm_payload.get('fallbackReason')})"
        )

        stage_started_at = perf_counter()
        try:
            scene_captures = _maybe_capture_scene_images(
                benchmark_submission_id=benchmark_submission_id,
                local_video_path=source_download.local_video_path,
                cuts=cuts,
                frame_bank=frame_bank,
            )
        finally:
            cleanup_frame_bank(frame_bank)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "scene_capture_and_cleanup",
            stage_started_at,
            scene_capture_count=len(scene_captures),
        )

        stage_started_at = perf_counter()
        benchmark_profile = build_benchmark_profile(
            content_classification,
            scene_pacing_metrics,
            sequence_pattern_metrics,
            text_rhythm_metrics,
            voice_style_metrics,
            {
                **face_presence,
                "face_appears_in_video": face_appears_in_video,
            },
            gemini_vision_analysis=gemini_vision_analysis,
        )
        benchmark_dna = build_benchmark_dna_from_analysis(
            benchmark_profile=benchmark_profile,
            content_classification=content_classification,
            gemini_vision_analysis=gemini_vision_analysis,
            face_appears_in_video=face_appears_in_video,
        )
        risk_report = build_risk_report(
            benchmark_dna=benchmark_dna,
            gemini_vision_analysis=gemini_vision_analysis,
        )
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "profile_and_risk",
            stage_started_at,
            face_present=bool(face_appears_in_video),
        )

        stage_started_at = perf_counter()
        benchmark_breakdown = build_benchmark_breakdown(
            cuts=cuts,
            transcript_segments=list(audio_ocr_results.get("transcript_segments", []) or []),
            text_events=list(audio_ocr_results.get("text_events", []) or []),
            vision_metrics=vision_results,
            gemini_vision_result=gemini_vision_analysis,
            benchmark_profile=benchmark_profile,
            voice_style_metrics=voice_style_metrics,
            clip_classification=clip_result,
            local_vlm_payload=local_vlm_payload,
            scene_captures=scene_captures,
        )
        normalized_analysis_tabs = build_normalized_analysis_tabs(
            source_metadata=source_download,
            source_asset=source_asset,
            thumbnail_asset=thumbnail_asset,
            thumbnail_analysis=thumbnail_analysis,
            benchmark_breakdown=benchmark_breakdown,
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            clip_classification=clip_result,
            content_classification=content_classification,
            text_rhythm_metrics=text_rhythm_metrics,
            voice_style_metrics=voice_style_metrics,
            hook_signal_metrics=hook_signal_metrics,
            scene_pacing_metrics=scene_pacing_metrics,
            face_presence={
                **face_presence,
                "face_appears_in_video": face_appears_in_video,
            },
            text_events=list(audio_ocr_results.get("text_events", []) or []),
            transcript_segments=list(audio_ocr_results.get("transcript_segments", []) or []),
        )
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "breakdown_and_tabs",
            stage_started_at,
            normalized_tab_count=len(list(normalized_analysis_tabs.keys())),
            breakdown_scene_count=len(list(benchmark_breakdown.get("scenes") or [])),
        )

        skeleton_data = {
            "vision_metrics": vision_results,
            "audio_metrics": audio_ocr_results,
            "content_classification": content_classification,
            "benchmark_profile": benchmark_profile,
            "benchmark_dna": benchmark_dna,
            "benchmark_breakdown": benchmark_breakdown,
            "scene_pacing_metrics": scene_pacing_metrics,
            "sequence_pattern_metrics": sequence_pattern_metrics,
            "hook_signal_metrics": hook_signal_metrics,
            "windowed_hook_metrics": windowed_hook_metrics,
            "text_rhythm_metrics": text_rhythm_metrics,
            "voice_style_metrics": voice_style_metrics,
            "face_presence": {
                **face_presence,
                "face_appears_in_video": face_appears_in_video,
            },
            "gemini_vision_analysis": gemini_vision_analysis,
            "clip_classification": clip_result,
            "local_vlm_payload": local_vlm_payload,
            "source_metadata": source_metadata_payload,
            "source_asset": source_asset,
            "thumbnail_asset": thumbnail_asset,
            "thumbnail_analysis": thumbnail_analysis,
            "scene_captures": scene_captures,
            "frame_bank_summary": frame_bank_summary,
            "scene_keyframe_packs": scene_keyframe_packs,
            "benchmark_stage_timings": benchmark_stage_timings,
            "normalized_analysis_tabs": normalized_analysis_tabs,
            "total_cuts": len(cuts),
        }
        analysis_evidence_summary = summarize_analysis_evidence(skeleton_data)
        generation_validation_context = build_generation_validation_context(
            total_cuts=len(cuts),
            cps=float(audio_ocr_results.get("cps", 0.0) or 0.0),
            silence_ratio=float(audio_ocr_results.get("silence_ratio", 1.0) or 1.0),
            face_appears_in_video=face_appears_in_video,
            video_type=str(content_classification.get("content_category", "미분류")),
        )

        analysis_raw_payload = {
            "source_url": source_url,
            "normalized_source_url": source_url,
            "platform_type": platform_type,
            "source_metadata": source_metadata_payload,
            "source_asset": source_asset,
            "thumbnail_asset": thumbnail_asset,
            "thumbnail_analysis": thumbnail_analysis,
            "scene_captures": scene_captures,
            "frame_bank_summary": frame_bank_summary,
            "scene_keyframe_packs": scene_keyframe_packs,
            "benchmark_stage_timings": benchmark_stage_timings,
            "normalized_analysis_tabs": normalized_analysis_tabs,
            "requested_reference_points": requested_points,
            "content_classification": content_classification,
            "analysis_evidence_summary": analysis_evidence_summary,
            "benchmark_breakdown": benchmark_breakdown,
            "local_vlm_payload": local_vlm_payload,
            "generation_validation_context": generation_validation_context,
            "skeleton_data": skeleton_data,
        }
        stage_started_at = perf_counter()
        deep_dive_analysis = await build_grounded_deep_dive_analysis(
            benchmark_submission_id=benchmark_submission_id,
            source_url=source_url,
            platform_type=platform_type,
            benchmark_profile=benchmark_profile,
            benchmark_breakdown=benchmark_breakdown,
            content_classification=content_classification,
            clip_classification=clip_result,
            analysis_evidence_summary=analysis_evidence_summary,
            transcript_segments=list(audio_ocr_results.get("transcript_segments", []) or []),
            text_events=list(audio_ocr_results.get("text_events", []) or []),
            force_refresh=bool(context.get("forceDeepDiveRefresh")),
        )
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "deep_dive",
            stage_started_at,
            deep_dive_status=_string_value(deep_dive_analysis.get("status"), ""),
            deep_dive_model=_string_value(deep_dive_analysis.get("model_name"), ""),
        )
        analysis_raw_payload["deep_dive_analysis"] = deep_dive_analysis
        normalized_analysis_tabs = enrich_normalized_tabs_with_deep_dive_audience(
            normalized_analysis_tabs,
            deep_dive_analysis,
        )
        normalized_analysis_tabs = enrich_normalized_tabs_with_deep_dive_viral_points(
            normalized_analysis_tabs,
            deep_dive_analysis,
        )
        skeleton_data["normalized_analysis_tabs"] = normalized_analysis_tabs
        analysis_raw_payload["normalized_analysis_tabs"] = normalized_analysis_tabs
        analysis_raw_payload["skeleton_data"] = skeleton_data
        analysis_raw_payload["benchmark_stage_timings"] = benchmark_stage_timings
        stage_started_at = perf_counter()
        analysis_response = build_benchmark_analysis_response(
            job_id=benchmark_submission_id,
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            risk_report=risk_report,
            analysis_raw_payload=analysis_raw_payload,
            breakdown_storage_key=f"projects/{project_id}/benchmarks/{benchmark_submission_id}/breakdown.json",
        )
        result = _build_benchmark_result_payload(analysis_response)
        result["evaluationTrace"] = build_benchmark_evaluation_trace(context=context, result=result)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "response_assembly",
            stage_started_at,
            raw_payload_key_count=len(list((result.get("analysisRawPayload") or {}).keys())),
        )
        result["analysisRawPayload"]["benchmark_stage_timings"] = benchmark_stage_timings
        return make_json_safe(result)
    finally:
        if local_video_path and os.path.exists(local_video_path):
            try:
                os.remove(local_video_path)
            except OSError:
                pass
        if local_thumbnail_path and os.path.exists(local_thumbnail_path):
            try:
                os.remove(local_thumbnail_path)
            except OSError:
                pass


def _ensure_ray_initialized() -> None:
    if not ray.is_initialized():
        ray.init(ignore_reinit_error=True, num_gpus=settings.ray_num_gpus or None)


def prewarm_analysis_runtime() -> dict[str, Any]:
    _ensure_ray_initialized()

    if not bool(settings.analysis_actor_pool_enabled):
        logger.info("[AnalysisRuntime] startup prewarm skip (analysis_actor_pool_enabled=false)")
        return {
            "prewarmed": False,
            "reason": "actor_pool_disabled",
            "ray_initialized": ray.is_initialized(),
        }

    if not bool(settings.analysis_actor_warmup_enabled):
        logger.info("[AnalysisRuntime] startup prewarm skip (analysis_actor_warmup_enabled=false)")
        return {
            "prewarmed": False,
            "reason": "actor_warmup_disabled",
            "ray_initialized": ray.is_initialized(),
        }

    from src.pipeline.analysis_lane_pool import get_analysis_lane_pool

    started_at = perf_counter()
    pool = get_analysis_lane_pool()
    snapshot = pool.status_snapshot()
    duration_ms = round((perf_counter() - started_at) * 1000, 2)
    logger.info(
        "[AnalysisRuntime] startup prewarm 완료 "
        f"(duration_ms={duration_ms}, degraded={snapshot.get('degraded_mode')}, "
        f"vision={snapshot.get('vision_actor_count')}, audio={snapshot.get('audio_actor_count')}, "
        f"clip={snapshot.get('clip_actor_count')}, schedulable_ids={snapshot.get('schedulable_gpu_ids')}, "
        f"reserved_ids={snapshot.get('reserved_gpu_ids')})"
    )
    return {
        "prewarmed": True,
        "duration_ms": duration_ms,
        "status": snapshot,
        "ray_initialized": ray.is_initialized(),
    }


def _resolve_platform_type(raw_platform_type: str, detected_platform: str) -> str:
    normalized = _string_value(raw_platform_type, "").upper()
    if normalized and normalized != "OTHER":
        return normalized
    detected = _string_value(detected_platform, "OTHER").upper()
    mapping = {
        "INSTAGRAM": "INSTAGRAM",
        "TIKTOK": "TIKTOK",
        "YOUTUBE": "YOUTUBE",
    }
    return mapping.get(detected, "OTHER")


def _maybe_publish_source_video_asset(job_id: str, local_video_path: str) -> dict[str, Any]:
    if not bool(settings.enable_benchmark_source_video_publication):
        return {"status": "disabled", "storage_key": "", "public_url": ""}
    return publish_source_video_asset(job_id, local_video_path)


def _maybe_publish_thumbnail_asset(
    *,
    benchmark_submission_id: str,
    local_video_path: str,
    thumbnail_url: str,
    thumbnail_candidates: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not bool(settings.enable_benchmark_thumbnail_publication):
        return {
            "status": "disabled",
            "source": "disabled",
            "storage_key": "",
            "public_url": "",
            "original_url": thumbnail_url,
            "dominant_colors": [],
            "local_path": "",
            "attempted_sources": [],
            "fallback_used": False,
        }
    return publish_thumbnail_asset(
        job_id=benchmark_submission_id,
        local_video_path=local_video_path,
        thumbnail_url=thumbnail_url,
        thumbnail_candidates=thumbnail_candidates,
        preserve_local_copy=bool(settings.enable_benchmark_thumbnail_analysis),
    )


def _without_local_path(asset: dict[str, Any]) -> dict[str, Any]:
    public_asset = dict(asset or {})
    public_asset.pop("local_path", None)
    return public_asset


async def _maybe_analyze_thumbnail_asset(
    *,
    benchmark_submission_id: str,
    thumbnail_asset: dict[str, Any],
    source_metadata,
) -> dict[str, Any]:
    if not bool(settings.enable_benchmark_thumbnail_analysis):
        return build_unavailable_thumbnail_analysis("썸네일 이미지 분석이 설정에서 비활성화되어 있습니다.")
    if not thumbnail_asset.get("local_path"):
        return build_unavailable_thumbnail_analysis("분석 가능한 로컬 썸네일 이미지가 없어 분석을 건너뜁니다.")
    return await analyze_thumbnail_image(
        job_id=benchmark_submission_id,
        thumbnail_asset=thumbnail_asset,
        source_metadata=source_metadata,
    )


def _maybe_capture_scene_images(
    *,
    benchmark_submission_id: str,
    local_video_path: str,
    cuts: list[dict[str, Any]],
    frame_bank: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if not bool(settings.enable_benchmark_scene_capture_publication):
        return []
    return capture_scene_images(
        job_id=benchmark_submission_id,
        video_path=local_video_path,
        cuts=cuts,
        max_count=int(settings.benchmark_scene_capture_max_count or 0),
        frame_bank=frame_bank,
    )


def _maybe_build_frame_bank(
    *,
    benchmark_submission_id: str,
    local_video_path: str,
    cuts: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        return build_frame_bank(
            job_id=benchmark_submission_id,
            video_path=local_video_path,
            cuts=cuts,
        )
    except Exception as exc:
        logger.warning(f"[{benchmark_submission_id}] FrameBank skipped after unexpected failure: {exc}")
        return {}


def _maybe_run_clip_classification(
    job_id: str,
    video_path: str,
    *,
    frame_bank: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool

        pool = get_analysis_lane_pool()
        if (
            bool(settings.framebank_enabled)
            and isinstance(frame_bank, dict)
            and bool(frame_bank.get("enabled"))
            and frame_bank.get("status") == "ready"
        ):
            return dict(
                pool.run_clip_classification_from_frame_bank(
                    job_id,
                    frame_bank,
                    settings.gemini_vision_max_frames,
                )
                or {}
            )
        return dict(pool.run_clip_classification(job_id, video_path, settings.gemini_vision_max_frames) or {})
    except Exception as exc:
        logger.warning(
            f"[{job_id}] CLIP classification failed; continuing without clip hints: {exc}"
        )
        return {}


def _maybe_run_object_detection_from_frame_bank(
    *,
    benchmark_submission_id: str,
    frame_bank: dict[str, Any],
) -> dict[str, Any]:
    if not bool(frame_bank.get("enabled")) or frame_bank.get("status") != "ready":
        return {}
    try:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool

        pool = get_analysis_lane_pool()
        return dict(pool.run_object_detection_from_frame_bank(benchmark_submission_id, frame_bank) or {})
    except Exception as exc:
        logger.warning(
            f"[{benchmark_submission_id}] FrameBank object detection failed; keeping original vision metrics: {exc}"
        )
        return {}


def _maybe_run_ocr_from_frame_bank(
    *,
    benchmark_submission_id: str,
    frame_bank: dict[str, Any],
) -> dict[str, Any]:
    if not bool(frame_bank.get("enabled")) or frame_bank.get("status") != "ready":
        return {}
    try:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool

        pool = get_analysis_lane_pool()
        return dict(pool.run_ocr_from_frame_bank(benchmark_submission_id, frame_bank) or {})
    except Exception as exc:
        logger.warning(
            f"[{benchmark_submission_id}] FrameBank OCR failed; keeping original OCR metrics: {exc}"
        )
        return {}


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


def _build_gemini_fallback(
    *,
    content_classification: dict[str, Any],
    platform_type: str,
    requested_points: list[str],
) -> dict[str, Any]:
    content_category = _string_value(content_classification.get("content_category"), "미분류")
    estimated_audience = _string_value(content_classification.get("estimated_audience"), "")
    hook_strategy = {
        "INSTAGRAM": "문제 장면을 먼저 던지고 해결 컷으로 바로 전환",
        "YOUTUBE": "문제 제기 후 데모로 빠르게 진입",
        "TIKTOK": "사용 맥락을 먼저 보여주고 자막으로 문제를 보강",
    }.get(platform_type, "문제 제기 후 해결 장면으로 빠르게 이동")
    story_structure = "hook > problem > demo > proof > cta"
    if requested_points:
        story_structure = "hook > demo > proof > cta"

    return {
        "detected_content_type": content_category,
        "estimated_audience": estimated_audience,
        "hook_strategy": hook_strategy,
        "story_structure": story_structure,
        "visual_style": f"{platform_type.lower()} 기반 숏폼 편집 리듬",
        "editing_points": requested_points,
        "viral_elements": ["빠른 컷 전환", "짧은 자막 강조"],
    }


def _append_benchmark_stage_timing(
    stage_timings: list[dict[str, Any]],
    name: str,
    started_at: float,
    **details: Any,
) -> None:
    taxonomy = _benchmark_stage_taxonomy(name)
    item: dict[str, Any] = {
        "name": _string_value(name, "unknown_stage"),
        "latency_ms": round(max(0.0, (perf_counter() - started_at) * 1000.0), 2),
        "status": "completed",
        **taxonomy,
    }
    for key, value in details.items():
        if value is None:
            continue
        item[str(key)] = value
    stage_timings.append(item)


def _benchmark_stage_taxonomy(name: str) -> dict[str, Any]:
    normalized = _string_value(name, "unknown_stage")
    taxonomy_map: dict[str, dict[str, Any]] = {
        "download_and_publish": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "ingest",
            "capability": "source_io",
            "comparison_axis": "ingest",
            "comparison_lane": "shared",
        },
        "thumbnail_analysis": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "thumbnail",
            "capability": "thumbnail_vision",
            "comparison_axis": "thumbnail",
            "comparison_lane": "shared",
        },
        "runtime_bootstrap": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "runtime",
            "capability": "worker_bootstrap",
            "comparison_axis": "runtime",
            "comparison_lane": "shared",
        },
        "analysis_tasks": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "analysis_base",
            "capability": "scene_and_audio_base",
            "comparison_axis": "base_analysis",
            "comparison_lane": "vision_audio",
        },
        "frame_bank": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "frame_bank",
            "capability": "frame_sampling",
            "comparison_axis": "frame_bank",
            "comparison_lane": "vision",
        },
        "frame_bank_object_enhancement": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "frame_bank_enhancement",
            "capability": "object_detection",
            "comparison_axis": "object_detection",
            "comparison_lane": "vision",
        },
        "frame_bank_ocr_enhancement": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "frame_bank_enhancement",
            "capability": "ocr",
            "comparison_axis": "ocr",
            "comparison_lane": "audio_ocr",
        },
        "metrics": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "metrics",
            "capability": "derived_metrics",
            "comparison_axis": "metrics",
            "comparison_lane": "shared",
        },
        "clip_classification": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "classification",
            "capability": "clip",
            "comparison_axis": "clip",
            "comparison_lane": "clip",
        },
        "classification_and_packing": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "classification",
            "capability": "packing",
            "comparison_axis": "packing",
            "comparison_lane": "shared",
        },
        "local_vlm": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "scene_semantics",
            "capability": "local_vlm",
            "comparison_axis": "local_vlm",
            "comparison_lane": "local_vlm",
        },
        "scene_capture_and_cleanup": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "assetization",
            "capability": "scene_capture",
            "comparison_axis": "scene_capture",
            "comparison_lane": "shared",
        },
        "profile_and_risk": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "synthesis",
            "capability": "profile_risk",
            "comparison_axis": "synthesis",
            "comparison_lane": "shared",
        },
        "breakdown_and_tabs": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "surface",
            "capability": "breakdown_tabs",
            "comparison_axis": "surface",
            "comparison_lane": "shared",
        },
        "deep_dive": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "deep_dive",
            "capability": "grounded_llm",
            "comparison_axis": "deep_dive",
            "comparison_lane": "llm",
        },
        "response_assembly": {
            "taxonomy_version": "2026-04-16.benchmark-stage.v1",
            "phase": "response",
            "capability": "response_assembly",
            "comparison_axis": "response",
            "comparison_lane": "shared",
        },
    }
    return dict(taxonomy_map.get(normalized) or {
        "taxonomy_version": "2026-04-16.benchmark-stage.v1",
        "phase": "unknown",
        "capability": normalized,
        "comparison_axis": "unknown",
        "comparison_lane": "shared",
    })


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback
