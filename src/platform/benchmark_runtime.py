from __future__ import annotations

import asyncio
import os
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
from src.pipeline.downloader import download_video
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

    platform_type = _string_value(context.get("platformType"), "OTHER")
    requested_points = list(context.get("requestedReferencePoints") or [])
    local_video_path = build_local_source_video_path(benchmark_submission_id)

    try:
        download_video(source_url, local_video_path)
        _ensure_ray_initialized()

        from src.engine.vision.content_classifier import classify_content_category
        from src.pipeline.analysis_audio_ocr_task import run_audio_ocr_analysis
        from src.pipeline.benchmark_breakdown import build_benchmark_breakdown
        from src.pipeline.analysis_vision_task import run_vision_analysis

        vision_results, audio_ocr_results = run_analysis_tasks(
            benchmark_submission_id,
            local_video_path,
            run_vision_analysis,
            run_audio_ocr_analysis,
        )

        clip_result = _maybe_run_clip_classification(benchmark_submission_id, local_video_path)
        content_classification = classify_content_category(
            transcript_preview=str(audio_ocr_results.get("transcript_preview", "")),
            ocr_texts=list(audio_ocr_results.get("detected_texts", []) or []),
            clip_category=str(clip_result.get("clip_category", "미분류")),
            clip_confidence=float(clip_result.get("clip_confidence", 0.0) or 0.0),
        )

        gemini_vision_analysis = _build_gemini_fallback(
            content_classification=content_classification,
            platform_type=platform_type,
            requested_points=requested_points,
        )

        cuts = list(vision_results.get("cuts", []) or [])
        speech_intervals = list(audio_ocr_results.get("speech_intervals", []) or [])
        detected_texts = list(audio_ocr_results.get("detected_texts", []) or [])
        face_appears_in_video, face_presence = infer_face_presence(vision_results)
        scene_pacing_metrics = build_scene_pacing_metrics(cuts)
        sequence_pattern_metrics = build_sequence_pattern_metrics(cuts)
        hook_signal_metrics = build_hook_signal_metrics(cuts, speech_intervals)
        text_rhythm_metrics = build_text_rhythm_metrics(
            detected_texts,
            top_ratio=float(audio_ocr_results.get("text_top_ratio", 0.0) or 0.0),
            mid_ratio=float(audio_ocr_results.get("text_mid_ratio", 0.0) or 0.0),
            bottom_ratio=float(audio_ocr_results.get("text_bottom_ratio", 0.0) or 0.0),
            total_detected_texts=int(audio_ocr_results.get("unique_detected_text_count", 0) or 0),
        )
        voice_style_metrics = build_voice_style_metrics(
            speech_intervals,
            cps=float(audio_ocr_results.get("cps", 0.0) or 0.0),
            silence_ratio=float(audio_ocr_results.get("silence_ratio", 1.0) or 1.0),
            avg_segment_duration_sec=float(audio_ocr_results.get("avg_segment_duration_sec", 0.0) or 0.0),
            voice_type=str(audio_ocr_results.get("voice_type", "unknown")),
        )
        windowed_hook_metrics = build_windowed_hook_metrics(cuts, speech_intervals, detected_texts)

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

        benchmark_breakdown = build_benchmark_breakdown(
            cuts=cuts,
            transcript_segments=list(audio_ocr_results.get("transcript_segments", []) or []),
            text_events=list(audio_ocr_results.get("text_events", []) or []),
            gemini_vision_result=gemini_vision_analysis,
            benchmark_profile=benchmark_profile,
            voice_style_metrics=voice_style_metrics,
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
            "requested_reference_points": requested_points,
            "content_classification": content_classification,
            "analysis_evidence_summary": analysis_evidence_summary,
            "benchmark_breakdown": benchmark_breakdown,
            "generation_validation_context": generation_validation_context,
            "skeleton_data": skeleton_data,
        }
        deep_dive_analysis = await build_grounded_deep_dive_analysis(
            benchmark_submission_id=benchmark_submission_id,
            source_url=source_url,
            platform_type=platform_type,
            benchmark_profile=benchmark_profile,
            benchmark_breakdown=benchmark_breakdown,
            content_classification=content_classification,
            analysis_evidence_summary=analysis_evidence_summary,
            transcript_segments=list(audio_ocr_results.get("transcript_segments", []) or []),
            text_events=list(audio_ocr_results.get("text_events", []) or []),
            force_refresh=bool(context.get("forceDeepDiveRefresh")),
        )
        analysis_raw_payload["deep_dive_analysis"] = deep_dive_analysis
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
        return make_json_safe(result)
    finally:
        if local_video_path and os.path.exists(local_video_path):
            try:
                os.remove(local_video_path)
            except OSError:
                pass


def _ensure_ray_initialized() -> None:
    if not ray.is_initialized():
        ray.init(ignore_reinit_error=True, num_gpus=settings.ray_num_gpus or None)


def _maybe_run_clip_classification(job_id: str, video_path: str) -> dict[str, Any]:
    try:
        from src.pipeline.analysis_lane_pool import get_analysis_lane_pool

        pool = get_analysis_lane_pool()
        return dict(pool.run_clip_classification(job_id, video_path, settings.gemini_vision_max_frames) or {})
    except Exception as exc:
        logger.warning(
            f"[{job_id}] CLIP classification failed; continuing without clip hints: {exc}"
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


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback
