from __future__ import annotations

import asyncio
import os
from time import perf_counter
from typing import Any, Awaitable, Callable, TypedDict

import ray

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
from src.pipeline.downloader import download_video_with_metadata
from src.pipeline.framebank import build_frame_bank, cleanup_frame_bank, summarize_frame_bank_for_payload
from src.pipeline.scene_capture import capture_scene_images
from src.pipeline.benchmark_source_paths import build_local_source_video_path
from src.pipeline.thumbnail_analysis import analyze_thumbnail_image, build_unavailable_thumbnail_analysis
from src.platform.benchmark.benchmark_deep_dive_engine import build_grounded_deep_dive_analysis
from src.platform.benchmark.engine_resolver import resolve_benchmark_analysis_engine
from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.platform.evaluation.benchmark_fixture_library import (
    build_fixture_benchmark_analysis,
    is_fixture_benchmark_request,
)
from src.platform.evaluation.evaluation_trace import build_benchmark_evaluation_trace
from src.utils.artifact_validation import build_generation_validation_context
from src.utils.json_safety import make_json_safe
from src.utils.settings import settings
from src.utils.runtime_logger import logger


class BenchmarkAnalysisQualityError(RuntimeError):
    """Raised when a required benchmark analysis stage only produced fallback-quality output."""


BenchmarkProgressCallback = Callable[[dict[str, Any]], Awaitable[None]]


class BenchmarkStageTrace(TypedDict, total=False):
    name: str
    display_name: str
    legacy_stage_name: str
    status: str
    latency_ms: float
    attempt: int
    phase: str
    capability: str
    comparison_axis: str
    comparison_lane: str
    required: bool
    quality_source: str
    quality_gate: str


def build_benchmark_analysis(context: dict[str, Any]) -> dict[str, Any]:
    return asyncio.run(build_benchmark_analysis_async(context))


async def build_benchmark_analysis_async(
    context: dict[str, Any],
    progress_callback: BenchmarkProgressCallback | None = None,
) -> dict[str, Any]:
    project_id = _string_value(context.get("projectId"), "project")
    benchmark_submission_id = _string_value(context.get("benchmarkSubmissionId"), project_id)
    source_url = _string_value(context.get("normalizedSourceUrl"), _string_value(context.get("sourceUrl"), ""))
    if not source_url:
        raise ValueError("benchmark source url is required")

    if is_fixture_benchmark_request(context):
        result = build_fixture_benchmark_analysis(context)
        result["evaluationTrace"] = build_benchmark_evaluation_trace(context=context, result=result)
        return make_json_safe(result)

    direct_engine = resolve_benchmark_analysis_engine()
    if direct_engine is not None:
        engine_result = await direct_engine.analyze(
            BenchmarkAnalysisEngineContext(
                project_id=project_id,
                benchmark_submission_id=benchmark_submission_id,
                source_url=source_url,
                platform_type=_string_value(context.get("platformType"), ""),
            )
        )
        result = engine_result.to_runtime_payload()
        result["evaluationTrace"] = build_benchmark_evaluation_trace(context=context, result=result)
        return make_json_safe(result)

    platform_type = _string_value(context.get("platformType"), "")
    local_video_path = build_local_source_video_path(benchmark_submission_id)
    thumbnail_asset: dict[str, Any] = {}
    local_thumbnail_path = ""
    benchmark_stage_timings: list[BenchmarkStageTrace] = []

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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
        )

        stage_started_at = perf_counter()
        _ensure_ray_initialized()
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "runtime_bootstrap",
            stage_started_at,
            ray_initialized=ray.is_initialized(),
        )
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
        )

        from src.engine.vision.content_classifier import classify_content_category
        from src.pipeline.analysis_audio_ocr_task import run_audio_ocr_analysis
        from src.pipeline.analysis_vision_task import run_vision_analysis
        from src.pipeline.benchmark_breakdown import build_benchmark_breakdown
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
        )

        stage_started_at = perf_counter()
        framebank_enhancement_refs = _maybe_submit_framebank_enhancements(
            benchmark_submission_id=benchmark_submission_id,
            local_video_path=local_video_path,
            frame_bank=frame_bank,
        )
        framebank_enhancement_results = _collect_framebank_enhancements(
            benchmark_submission_id=benchmark_submission_id,
            refs=framebank_enhancement_refs,
        )
        enhanced_objects = dict(framebank_enhancement_results.get("objects") or {})
        if enhanced_objects:
            vision_results.update(enhanced_objects)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "frame_bank_object_enhancement",
            stage_started_at,
            object_timeline_count=len(list(vision_results.get("object_timeline", []) or [])),
            parallel_group="framebank_enhancements",
            submitted_in_parallel=bool(framebank_enhancement_refs),
        )
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
        )

        stage_started_at = perf_counter()
        enhanced_ocr = dict(framebank_enhancement_results.get("ocr") or {})
        if enhanced_ocr:
            audio_ocr_results.update(enhanced_ocr)
        _append_benchmark_stage_timing(
            benchmark_stage_timings,
            "frame_bank_ocr_enhancement",
            stage_started_at,
            text_event_count=len(list(audio_ocr_results.get("text_events", []) or [])),
            parallel_group="framebank_enhancements",
            submitted_in_parallel=bool(framebank_enhancement_refs),
        )
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
        )

        stage_started_at = perf_counter()
        clip_result = dict(framebank_enhancement_results.get("clip") or {})
        if not clip_result:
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
            clip_comparison_candidate_count=len(
                list((clip_result.get("clip_comparison_plan") or {}).get("candidates") or [])
            ),
            parallel_group="framebank_enhancements",
            submitted_in_parallel=bool(framebank_enhancement_refs),
        )
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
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
            scene_summary_status=_string_value(local_vlm_payload.get("status"), ""),
            scene_summary_mode=_string_value(local_vlm_payload.get("mode"), ""),
            scene_summary_count=int(local_vlm_payload.get("summaryCount", 0) or 0),
            scene_summary_request_count=len(list(local_vlm_payload.get("adapterRequests") or [])),
            local_vlm_status=_string_value(local_vlm_payload.get("status"), ""),
            local_vlm_mode=_string_value(local_vlm_payload.get("mode"), ""),
            local_vlm_summary_count=int(local_vlm_payload.get("summaryCount", 0) or 0),
            local_vlm_request_count=len(list(local_vlm_payload.get("adapterRequests") or [])),
        )
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
        )
        _assert_required_scene_summary_quality(local_vlm_payload)
        logger.info(
            "[BenchmarkSceneSummary] scene summary payload 준비 "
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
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
            "scene_detection_trace": dict(vision_results.get("scene_detection_trace") or {}),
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
            "content_classification": content_classification,
            "analysis_evidence_summary": analysis_evidence_summary,
            "benchmark_breakdown": benchmark_breakdown,
            "local_vlm_payload": local_vlm_payload,
            "generation_validation_context": generation_validation_context,
            "scene_detection_trace": dict(vision_results.get("scene_detection_trace") or {}),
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
        )
        _assert_required_deep_dive_quality(deep_dive_analysis)
        analysis_raw_payload["deep_dive_analysis"] = deep_dive_analysis
        analysis_quality_trace = _build_analysis_quality_trace(
            benchmark_stage_timings=benchmark_stage_timings,
            local_vlm_payload=local_vlm_payload,
            deep_dive_analysis=deep_dive_analysis,
        )
        analysis_raw_payload["analysis_quality_trace"] = analysis_quality_trace
        analysis_raw_payload["analysisQualityTrace"] = analysis_quality_trace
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
        analysis_quality_trace = _build_analysis_quality_trace(
            benchmark_stage_timings=benchmark_stage_timings,
            local_vlm_payload=local_vlm_payload,
            deep_dive_analysis=deep_dive_analysis,
        )
        analysis_raw_payload["analysis_quality_trace"] = analysis_quality_trace
        analysis_raw_payload["analysisQualityTrace"] = analysis_quality_trace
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
        await _emit_benchmark_progress_from_last_stage(
            benchmark_stage_timings,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            progress_callback=progress_callback,
        )
        result["analysisRawPayload"]["benchmark_stage_timings"] = benchmark_stage_timings
        analysis_quality_trace = _build_analysis_quality_trace(
            benchmark_stage_timings=benchmark_stage_timings,
            local_vlm_payload=local_vlm_payload,
            deep_dive_analysis=deep_dive_analysis,
        )
        result["analysisRawPayload"]["analysis_quality_trace"] = analysis_quality_trace
        result["analysisRawPayload"]["analysisQualityTrace"] = analysis_quality_trace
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


def _assert_required_scene_summary_quality(local_vlm_payload: dict[str, Any]) -> None:
    status = _string_value(local_vlm_payload.get("status"), "").lower()
    mode = _string_value(local_vlm_payload.get("mode"), "").lower()
    fallback_reason = _string_value(local_vlm_payload.get("fallbackReason"), "")
    backend_meta = local_vlm_payload.get("backendMeta") if isinstance(local_vlm_payload.get("backendMeta"), dict) else {}
    heuristic_only = bool(local_vlm_payload.get("heuristicOnly") or backend_meta.get("heuristicOnly"))
    if status in {"fallback_heuristic", "partial_fallback", "oom_fallback", "backend_ready_heuristic"}:
        raise BenchmarkAnalysisQualityError(
            "benchmark analysis quality gate failed: scene_summary fallback "
            f"status={status} reason={fallback_reason}"
        )
    if "fallback" in mode or heuristic_only:
        raise BenchmarkAnalysisQualityError(
            "benchmark analysis quality gate failed: scene_summary heuristic output "
            f"mode={mode} reason={fallback_reason}"
        )


def _assert_required_deep_dive_quality(deep_dive_analysis: dict[str, Any]) -> None:
    status = _string_value(deep_dive_analysis.get("status"), "").upper()
    if status in {"FAILED", "DISABLED"}:
        raise BenchmarkAnalysisQualityError(
            "benchmark analysis quality gate failed: deep_dive "
            f"status={status} error={_string_value(deep_dive_analysis.get('error_message'), '')}"
        )
    final_deep_dive = deep_dive_analysis.get("final_deep_dive")
    if not isinstance(final_deep_dive, dict) or not _string_value(final_deep_dive.get("analysis_summary_long"), ""):
        raise BenchmarkAnalysisQualityError(
            "benchmark analysis quality gate failed: deep_dive missing final summary"
        )


def _build_analysis_quality_trace(
    *,
    benchmark_stage_timings: list[BenchmarkStageTrace],
    local_vlm_payload: dict[str, Any],
    deep_dive_analysis: dict[str, Any],
) -> dict[str, Any]:
    required_stages = [
        dict(item)
        for item in benchmark_stage_timings
        if bool((item or {}).get("required"))
    ]
    scene_backend_meta = (
        local_vlm_payload.get("backendMeta")
        if isinstance(local_vlm_payload.get("backendMeta"), dict)
        else {}
    )
    scene_heuristic_only = bool(local_vlm_payload.get("heuristicOnly") or scene_backend_meta.get("heuristicOnly"))
    scene_status = _string_value(local_vlm_payload.get("status"), "")
    scene_mode = _string_value(local_vlm_payload.get("mode"), "")
    scene_fallback_reason = _string_value(local_vlm_payload.get("fallbackReason"), "")
    deep_dive_status = _string_value(deep_dive_analysis.get("status"), "")
    final_deep_dive = deep_dive_analysis.get("final_deep_dive") if isinstance(deep_dive_analysis.get("final_deep_dive"), dict) else {}
    fallback_sources = []
    if scene_fallback_reason or "fallback" in scene_status.lower() or "fallback" in scene_mode.lower() or scene_heuristic_only:
        fallback_sources.append(
            {
                "stage": "scene_summary",
                "status": scene_status,
                "mode": scene_mode,
                "reason": scene_fallback_reason,
                "heuristicOnly": scene_heuristic_only,
            }
        )
    return {
        "version": "2026-04-30.analysis-quality-trace.v1",
        "requiredStageCount": len(required_stages),
        "requiredStages": [
            {
                "name": _string_value(stage.get("display_name") or stage.get("name"), "unknown_stage"),
                "legacyName": _string_value(stage.get("legacy_stage_name"), ""),
                "status": _string_value(stage.get("status"), ""),
                "latencyMs": stage.get("latency_ms"),
                "qualitySource": _string_value(stage.get("quality_source"), ""),
                "qualityGate": _string_value(stage.get("quality_gate"), ""),
            }
            for stage in required_stages
        ],
        "fallbackSources": fallback_sources,
        "sceneSummary": {
            "status": scene_status,
            "mode": scene_mode,
            "backendType": _string_value(local_vlm_payload.get("backendType"), ""),
            "modelUsed": _string_value(local_vlm_payload.get("modelUsed") or local_vlm_payload.get("modelRequested"), ""),
            "summaryCount": int(local_vlm_payload.get("summaryCount", 0) or 0),
            "heuristicOnly": scene_heuristic_only,
            "fallbackReason": scene_fallback_reason,
            "inputMetrics": dict(local_vlm_payload.get("inputMetrics") or {}),
        },
        "deepDive": {
            "status": deep_dive_status,
            "modelName": _string_value(deep_dive_analysis.get("model_name"), ""),
            "cacheStatus": _string_value(deep_dive_analysis.get("cache_status"), ""),
            "queryHintCount": len(list(deep_dive_analysis.get("query_hints") or [])),
            "hasFinalSummary": bool(_string_value(final_deep_dive.get("analysis_summary_long"), "")),
            "inputMetrics": dict(deep_dive_analysis.get("llm_input_metrics") or {}),
        },
    }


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


def _maybe_submit_framebank_enhancements(
    *,
    benchmark_submission_id: str,
    local_video_path: str,
    frame_bank: dict[str, Any],
) -> dict[str, Any]:
    skip_reason = _framebank_parallel_skip_reason(frame_bank)
    if skip_reason:
        logger.info(
            f"[{benchmark_submission_id}] FrameBank parallel enhancements skipped "
            f"(reason={skip_reason}, framebank_enabled={bool(settings.framebank_enabled)}, "
            f"framebank_status={_string_value((frame_bank or {}).get('status'), '')}, "
            f"frame_count={_framebank_frame_count(frame_bank)})"
        )
        return {}
    refs: dict[str, Any] = {}
    try:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool

        pool = get_analysis_lane_pool()
    except Exception as exc:
        raise BenchmarkAnalysisQualityError(
            "benchmark analysis quality gate failed: framebank enhancements lane pool unavailable "
            f"error={exc}"
        )

    submit_plan = (
        ("objects", lambda: pool.submit_object_detection_from_frame_bank(benchmark_submission_id, frame_bank)),
        ("ocr", lambda: pool.submit_ocr_from_frame_bank(benchmark_submission_id, frame_bank)),
        (
            "clip",
            lambda: pool.submit_clip_classification_from_frame_bank(
                benchmark_submission_id,
                frame_bank,
                settings.gemini_vision_max_frames,
            ),
        ),
    )
    for key, submit in submit_plan:
        try:
            refs[key] = submit()
        except Exception as exc:
            raise BenchmarkAnalysisQualityError(
                "benchmark analysis quality gate failed: framebank enhancement submit failed "
                f"stage={key} error={exc}"
            )
    logger.info(
        f"[{benchmark_submission_id}] FrameBank enhancements submitted "
        f"(parallel={bool(refs)}, lanes={sorted(refs.keys())}, video_path_present={bool(local_video_path)})"
    )
    return refs


def _framebank_parallel_skip_reason(frame_bank: dict[str, Any] | None) -> str:
    if not bool(settings.framebank_enabled):
        return "framebank_disabled"
    if not isinstance(frame_bank, dict) or not frame_bank:
        return "framebank_missing"
    if not bool(frame_bank.get("enabled")):
        return "framebank_not_enabled"
    if frame_bank.get("status") != "ready":
        return f"framebank_status_{_string_value(frame_bank.get('status'), 'unknown')}"
    if _framebank_frame_count(frame_bank) <= 0:
        return "framebank_empty"
    return ""


def _framebank_frame_count(frame_bank: dict[str, Any] | None) -> int:
    if not isinstance(frame_bank, dict):
        return 0
    explicit_count = int(frame_bank.get("frame_count", 0) or 0)
    if explicit_count > 0:
        return explicit_count
    return len(list(frame_bank.get("frames") or []))


def _collect_framebank_enhancements(
    *,
    benchmark_submission_id: str,
    refs: dict[str, Any],
) -> dict[str, Any]:
    if not refs:
        return {}
    try:
        keys = list(refs.keys())
        values = ray.get([refs[key] for key in keys])
    except Exception as exc:
        raise BenchmarkAnalysisQualityError(
            "benchmark analysis quality gate failed: framebank enhancement collect failed "
            f"error={exc}"
        )
    results: dict[str, Any] = {}
    for key, value in zip(keys, values):
        if not isinstance(value, dict):
            raise BenchmarkAnalysisQualityError(
                "benchmark analysis quality gate failed: framebank enhancement returned invalid payload "
                f"stage={key}"
            )
        _assert_framebank_enhancement_quality(key=key, payload=value)
        results[key] = dict(value)
    return results


def _assert_framebank_enhancement_quality(*, key: str, payload: dict[str, Any]) -> None:
    if key in {"objects", "ocr"}:
        sampled_count = int(payload.get("sampled_count", 0) or 0)
        if sampled_count <= 0:
            raise BenchmarkAnalysisQualityError(
                "benchmark analysis quality gate failed: framebank enhancement has no sampled frames "
                f"stage={key}"
            )
    if key == "clip":
        clip_available = bool(payload.get("clip_available", True))
        clip_frame_count = int(payload.get("clip_frame_count", 0) or 0)
        if not clip_available or clip_frame_count <= 0:
            raise BenchmarkAnalysisQualityError(
                "benchmark analysis quality gate failed: framebank clip has no usable frame evidence"
            )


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
) -> dict[str, Any]:
    content_category = _string_value(content_classification.get("content_category"), "미분류")
    estimated_audience = _string_value(content_classification.get("estimated_audience"), "")
    hook_strategy = {
        "INSTAGRAM": "문제 장면을 먼저 던지고 해결 컷으로 바로 전환",
        "YOUTUBE": "문제 제기 후 데모로 빠르게 진입",
        "TIKTOK": "사용 맥락을 먼저 보여주고 자막으로 문제를 보강",
    }.get(platform_type, "문제 제기 후 해결 장면으로 빠르게 이동")
    story_structure = "hook > problem > demo > proof > cta"

    return {
        "detected_content_type": content_category,
        "estimated_audience": estimated_audience,
        "hook_strategy": hook_strategy,
        "story_structure": story_structure,
        "visual_style": f"{platform_type.lower()} 기반 숏폼 편집 리듬",
        "editing_points": [],
        "viral_elements": ["빠른 컷 전환", "짧은 자막 강조"],
    }


def _append_benchmark_stage_timing(
    stage_timings: list[BenchmarkStageTrace],
    name: str,
    started_at: float,
    **details: Any,
) -> None:
    taxonomy = _benchmark_stage_taxonomy(name)
    item: BenchmarkStageTrace = {
        "name": _string_value(name, "unknown_stage"),
        "latency_ms": round(max(0.0, (perf_counter() - started_at) * 1000.0), 2),
        "status": "completed",
        **taxonomy,
        "attempt": 1,
        "required": bool(taxonomy.get("required", False)),
        "quality_source": _string_value(taxonomy.get("quality_source"), "deterministic"),
        "quality_gate": _string_value(taxonomy.get("quality_gate"), "none"),
    }
    for key, value in details.items():
        if value is None:
            continue
        item[str(key)] = value
    stage_timings.append(item)


async def _emit_benchmark_progress_from_last_stage(
    stage_timings: list[dict[str, Any]],
    *,
    project_id: str,
    benchmark_submission_id: str,
    progress_callback: BenchmarkProgressCallback | None = None,
) -> None:
    if not stage_timings:
        return
    stage = dict(stage_timings[-1])
    stage_name = _string_value(stage.get("name"), "unknown_stage")
    progress_meta = _benchmark_stage_progress_meta(stage_name)
    progress = {
        "projectId": project_id,
        "benchmarkSubmissionId": benchmark_submission_id,
        "stage": stage_name,
        "stageLabel": progress_meta["stageLabel"],
        "stageIndex": progress_meta["stageIndex"],
        "stageTotal": progress_meta["stageTotal"],
        "percent": progress_meta["percent"],
        "status": _string_value(stage.get("status"), "completed").upper(),
        "latencyMs": stage.get("latency_ms"),
        "phase": _string_value(stage.get("phase"), ""),
        "capability": _string_value(stage.get("capability"), ""),
        "comparisonAxis": _string_value(stage.get("comparison_axis"), ""),
        "comparisonLane": _string_value(stage.get("comparison_lane"), ""),
        "required": bool(stage.get("required", False)),
        "qualitySource": _string_value(stage.get("quality_source"), ""),
        "qualityGate": _string_value(stage.get("quality_gate"), ""),
    }
    logger.info(
        "[BenchmarkProgress] stage completed: "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"stage={stage_name} percent={progress['percent']} latency_ms={progress.get('latencyMs')}"
    )
    if not progress_callback:
        return
    try:
        await progress_callback(make_json_safe(progress))
    except Exception as exc:
        logger.warning(
            "[BenchmarkProgress] progress callback failed: "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"stage={stage_name} error={exc}"
        )


def _benchmark_stage_progress_meta(name: str) -> dict[str, Any]:
    normalized = _string_value(name, "unknown_stage")
    stage_total = 16
    progress_map: dict[str, tuple[int, int, str]] = {
        "download_and_publish": (1, 8, "원본 영상을 내려받고 분석 자산을 준비하고 있습니다."),
        "thumbnail_analysis": (2, 12, "썸네일과 첫인상 요소를 분석하고 있습니다."),
        "runtime_bootstrap": (3, 15, "분석 런타임과 GPU 작업 레인을 준비하고 있습니다."),
        "analysis_tasks": (4, 30, "장면, 음성, 자막의 기본 신호를 추출하고 있습니다."),
        "frame_bank": (5, 38, "영상의 핵심 프레임 뱅크를 생성하고 있습니다."),
        "frame_bank_object_enhancement": (6, 44, "프레임 단위 피사체와 오브젝트 신호를 보강하고 있습니다."),
        "frame_bank_ocr_enhancement": (7, 50, "프레임 단위 자막과 화면 텍스트를 보강하고 있습니다."),
        "metrics": (8, 55, "템포, 훅, 자막 리듬 지표를 계산하고 있습니다."),
        "clip_classification": (9, 60, "CLIP 기반 콘텐츠 분류와 시각 힌트를 생성하고 있습니다."),
        "classification_and_packing": (10, 65, "콘텐츠 분류와 장면별 키프레임 패키지를 정리하고 있습니다."),
        "local_vlm": (11, 72, "장면별 시각 요약을 생성하고 있습니다."),
        "scene_capture_and_cleanup": (12, 78, "대표 장면 이미지를 정리하고 임시 파일을 정리하고 있습니다."),
        "profile_and_risk": (13, 83, "벤치마크 프로필, DNA, 리스크 리포트를 생성하고 있습니다."),
        "breakdown_and_tabs": (14, 88, "분석 탭과 장면별 breakdown을 구성하고 있습니다."),
        "deep_dive": (15, 94, "실시간 근거 기반 deep dive 분석을 생성하고 있습니다."),
        "response_assembly": (16, 98, "최종 분석 결과 payload를 조립하고 있습니다."),
    }
    stage_index, percent, label = progress_map.get(
        normalized,
        (stage_total, 98, "벤치마크 분석 결과를 정리하고 있습니다."),
    )
    return {
        "stageIndex": stage_index,
        "stageTotal": stage_total,
        "percent": percent,
        "stageLabel": label,
    }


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
            "capability": "scene_summary",
            "comparison_axis": "scene_summary",
            "comparison_lane": "llm",
            "display_name": "scene_summary",
            "legacy_stage_name": "local_vlm",
            "required": True,
            "quality_source": "gemini_scene_summary_or_local_vlm",
            "quality_gate": "hard_fail_no_heuristic_fallback",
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
            "required": True,
            "quality_source": "grounded_llm",
            "quality_gate": "hard_fail_final_summary_required",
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
