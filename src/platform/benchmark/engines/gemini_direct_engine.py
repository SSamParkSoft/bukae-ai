from __future__ import annotations

import asyncio
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from json import JSONDecodeError
from typing import Any

from google import genai
from google.genai import types

from src.platform.benchmark.engines.base import (
    BenchmarkAnalysisEngineContext,
    BenchmarkAnalysisEngineResult,
)
from src.platform.benchmark.engines.gemini_transcript_extraction_runner import (
    GeminiBenchmarkTranscriptExtractionRunner,
    is_transcript_compact_retry_eligible,
)
from src.platform.benchmark.gemini_video_inputs import (
    GeminiVideoInputCandidate,
    GeminiVideoInputCandidateBuilder,
    GeminiVideoPartFactory,
    is_retryable_gemini_video_input_error,
)
from src.platform.benchmark.normalizers.gemini_frontend_analysis import (
    BenchmarkSceneValidationResult,
    GeminiFrontendAnalysisNormalizationError,
    build_gemini_direct_analysis_raw_payload,
    normalize_gemini_frontend_analysis,
    validate_gemini_frontend_analysis_scene_contract,
)
from src.platform.benchmark.prompts.gemini_direct_analysis_prompt import (
    GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT,
    GEMINI_DIRECT_BENCHMARK_ANALYSIS_RESPONSE_SCHEMA,
)
from src.platform.benchmark.scene_script_resolution import (
    resolve_scene_display_scripts_from_transcript_evidence,
)
from src.platform.benchmark.scene_transcript_sanitizer import sanitize_scene_transcript_repetition
from src.platform.benchmark.source_materializer import (
    PreparedBenchmarkSource,
    cleanup_prepared_benchmark_source,
    prepare_benchmark_source,
)
from src.platform.benchmark.source_video_assets import (
    attach_source_video_asset_to_analysis_raw_payload,
    create_benchmark_source_video_asset,
)
from src.platform.benchmark.thumbnail_assets import (
    attach_thumbnail_asset_to_analysis_raw_payload,
    create_benchmark_thumbnail_asset,
)
from src.platform.benchmark.transcript_extraction import (
    apply_transcript_payload_to_normalized_analysis,
    build_benchmark_transcript_context,
    merge_speech_transcript_with_screen_text,
)
from src.platform.benchmark.visual_motion_analysis import build_visual_motion_analysis
from src.platform.benchmark.workflow_logging import log_benchmark_workflow
from src.platform.observability.ai_events import emit_gemini_observability_event_sync
from src.utils.concurrency import thread_concurrency_limit
from src.utils.runtime_logger import logger
from src.utils.settings import settings


class GeminiDirectAnalysisResponseError(RuntimeError):
    """Raised when Gemini direct benchmark analysis returns unusable JSON."""


_BENCHMARK_ANALYSIS_REPAIR_MAX_ATTEMPTS = 2
_BENCHMARK_ANALYSIS_MAX_SCENE_DURATION_SEC = 10.0


class GeminiDirectBenchmarkAnalysisEngine:
    async def analyze(self, context: BenchmarkAnalysisEngineContext) -> BenchmarkAnalysisEngineResult:
        started_at = time.perf_counter()
        model_name = (
            settings.benchmark_analysis_model_name
            or settings.gemini_quality_model_name
            or settings.gemini_model_name
        )
        log_benchmark_workflow(
            logger,
            message="벤치마크 분석 workflow 실행",
            step="analysis_start",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            model=model_name,
            source_url=context.source_url,
            platform_type=context.platform_type,
        )
        raw_payload, token_probe = await asyncio.to_thread(
            self._analyze_sync_with_limiter,
            context=context,
            model_name=model_name,
        )
        transcript_payload = token_probe.get("benchmark_transcript")
        normalized_payload = normalize_gemini_frontend_analysis(
            raw_payload,
            source_url=context.source_url,
            source_duration_sec=_optional_float(token_probe.get("source_duration_sec")),
        )
        if isinstance(transcript_payload, dict):
            log_benchmark_workflow(
                logger,
                message="자막/나레이션 추출 결과를 분석 payload에 반영 실행",
                step="transcript_apply_start",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                pipeline_route=transcript_payload.get("pipeline_route"),
                segment_count=len(transcript_payload.get("segments") or []),
            )
            normalized_payload = apply_transcript_payload_to_normalized_analysis(
                normalized_payload,
                transcript_payload,
            )
            log_benchmark_workflow(
                logger,
                message="씬별 자막/나레이션 문장 배정 실행",
                step="scene_script_resolution_start",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                pipeline_route=transcript_payload.get("pipeline_route"),
            )
            normalized_payload = await asyncio.to_thread(
                resolve_scene_display_scripts_from_transcript_evidence,
                normalized_payload=normalized_payload,
                transcript_payload=transcript_payload,
                model_name=model_name,
                create_client=self._create_client,
                close_client=self._close_client,
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
            )
            log_benchmark_workflow(
                logger,
                message="씬별 자막/나레이션 문장 배정 완료",
                step="scene_script_resolution_complete",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                pipeline_route=transcript_payload.get("pipeline_route"),
                scene_count=len(
                    ((normalized_payload.get("normalizedAnalysisTabs") or {}).get("structure") or {}).get("scenes")
                    or []
                ),
            )
        normalized_payload = sanitize_scene_transcript_repetition(normalized_payload)
        self._emit_progress(
            context,
            stage="analysis_normalization",
            stage_label="분석 결과를 바로 활용할 수 있는 형태로 준비하고 있습니다.",
            stage_index=15,
            percent=96,
        )
        subtitle_ocr_raw_payload = _subtitle_ocr_raw_payload(token_probe.get("transcript_extraction"))
        public_token_probe = {
            key: _strip_transcript_raw_payload(value) if key == "transcript_extraction" else value
            for key, value in token_probe.items()
            if key not in {"thumbnail_asset", "source_video_asset", "benchmark_transcript"}
        }
        analysis_raw_payload = build_gemini_direct_analysis_raw_payload(
            normalized_payload,
            source_url=context.source_url,
            token_probe=public_token_probe,
        )
        log_benchmark_workflow(
            logger,
            message="분석 raw payload 생성 실행",
            step="analysis_raw_payload_build",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            has_transcript_payload=isinstance(transcript_payload, dict),
        )
        if isinstance(transcript_payload, dict):
            analysis_raw_payload["benchmark_transcript"] = transcript_payload
        if isinstance(subtitle_ocr_raw_payload, dict):
            analysis_raw_payload["benchmark_subtitle_ocr_raw_payload"] = subtitle_ocr_raw_payload
        analysis_raw_payload = attach_source_video_asset_to_analysis_raw_payload(
            analysis_raw_payload,
            token_probe.get("source_video_asset"),
        )
        analysis_raw_payload = attach_thumbnail_asset_to_analysis_raw_payload(
            analysis_raw_payload,
            token_probe.get("thumbnail_asset"),
        )
        elapsed_ms = int((time.perf_counter() - started_at) * 1000)
        logger.info(
            "[GeminiDirectBenchmarkAnalysisEngine] benchmark 분석 완료 "
            f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
            f"model={model_name} elapsed_ms={elapsed_ms} input_tokens={token_probe.get('input_token_count')}"
        )
        log_benchmark_workflow(
            logger,
            message="벤치마크 분석 workflow 완료",
            step="analysis_complete",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            model=model_name,
            elapsed_ms=elapsed_ms,
            input_tokens=token_probe.get("input_token_count"),
        )
        return BenchmarkAnalysisEngineResult(
            analysis_version=str(normalized_payload.get("analysisVersion") or "temporal.benchmark.v3"),
            video_type_guess=str(normalized_payload.get("videoTypeGuess") or ""),
            hook_summary=str(normalized_payload.get("hookSummary") or ""),
            edit_pace=str(normalized_payload.get("editPace") or ""),
            subtitle_style_summary=str(normalized_payload.get("subtitleStyleSummary") or ""),
            narration_style_summary=str(normalized_payload.get("narrationStyleSummary") or ""),
            persuasion_structure_summary=str(normalized_payload.get("persuasionStructureSummary") or ""),
            target_audience_guess=str(normalized_payload.get("targetAudienceGuess") or ""),
            adaptable_elements=list(normalized_payload.get("adaptableElements") or []),
            do_not_copy_elements=list(normalized_payload.get("doNotCopyElements") or []),
            benchmark_profile=dict(normalized_payload.get("benchmarkProfile") or {}),
            benchmark_dna=dict(normalized_payload.get("benchmarkDna") or {}),
            risk_report=dict(normalized_payload.get("riskReport") or {}),
            analysis_raw_payload=analysis_raw_payload,
        )

    def _analyze_sync_with_limiter(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        with thread_concurrency_limit(
            "gemini.benchmark",
            settings.gemini_benchmark_concurrency,
            logger=logger,
        ):
            return self._analyze_sync(context=context, model_name=model_name)

    def _analyze_sync(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not settings.gemini_api_key and not settings.vertex_ai_enabled:
            raise RuntimeError("Gemini API key is not configured")
        client = self._create_client()
        prepared_source: PreparedBenchmarkSource | None = None
        thumbnail_asset = None
        source_video_asset = None
        stage_timings: list[dict[str, Any]] = []
        try:
            source_started_at = time.perf_counter()
            log_benchmark_workflow(
                logger,
                message="레퍼런스 원본 영상 준비 실행",
                step="source_materialization_start",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                source_url=context.source_url,
                platform_type=context.platform_type,
            )
            self._emit_progress(
                context,
                stage="source_materialization",
                stage_label="레퍼런스 영상 원본을 준비하고 있습니다.",
                stage_index=2,
                percent=12,
            )
            prepared_source = prepare_benchmark_source(
                source_url=context.source_url,
                platform_type=context.platform_type,
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
            )
            log_benchmark_workflow(
                logger,
                message="레퍼런스 원본 영상 준비 완료",
                step="source_materialization_complete",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                source_mode=prepared_source.mode,
                duration_sec=prepared_source.duration_sec,
            )
            self._emit_progress(
                context,
                stage="source_video_asset_upload",
                stage_label="분석용 영상 자산을 저장하고 있습니다.",
                stage_index=3,
                percent=20,
            )
            source_video_asset = create_benchmark_source_video_asset(
                prepared_source=prepared_source,
                project_id=context.project_id,
                user_id=context.user_id,
                benchmark_submission_id=context.benchmark_submission_id,
            )
            self._emit_progress(
                context,
                stage="thumbnail_materialization",
                stage_label="레퍼런스 썸네일을 준비하고 있습니다.",
                stage_index=4,
                percent=25,
            )
            thumbnail_asset = create_benchmark_thumbnail_asset(
                prepared_source=prepared_source,
                project_id=context.project_id,
                user_id=context.user_id,
                benchmark_submission_id=context.benchmark_submission_id,
                source_url=context.source_url,
            )
            speech_payload: dict[str, Any] | None = None
            speech_trace: dict[str, Any] = {"enabled": False, "status": "disabled"}
            pipeline_route = "subtitle_dominant"
            if settings.benchmark_transcript_extraction_enabled:
                transcript_runner = self._transcript_extraction_runner()
                log_benchmark_workflow(
                    logger,
                    message="음성 신호 기반 영상 타입 판단 실행",
                    step="speech_probe_start",
                    project_id=context.project_id,
                    benchmark_submission_id=context.benchmark_submission_id,
                )
                speech_payload, speech_trace = transcript_runner.probe_speech_with_faster_whisper(
                    prepared_source=prepared_source,
                    source_video_asset=source_video_asset,
                    context=context,
                )
                pipeline_route = str(speech_trace.get("pipeline_route") or "subtitle_dominant")
                log_benchmark_workflow(
                    logger,
                    message="나레이션 영상으로 판단" if pipeline_route == "mixed_narration_subtitle" else "자막 중심 영상으로 판단",
                    step="pipeline_route_decision",
                    project_id=context.project_id,
                    benchmark_submission_id=context.benchmark_submission_id,
                    pipeline_route=pipeline_route,
                    route_decision=pipeline_route,
                    speech_unit_count=speech_trace.get("speech_unit_count"),
                    speech_unit_threshold=speech_trace.get("speech_unit_threshold"),
                    speech_tail_reached=speech_trace.get("speech_tail_reached"),
                    speech_tail_gap_sec=speech_trace.get("speech_tail_gap_sec"),
                )
                log_benchmark_workflow(
                    logger,
                    message=(
                        "벤치마크 route 실행: 자막 OCR과 나레이션 추출 후 메인 분석"
                        if pipeline_route == "mixed_narration_subtitle"
                        else "벤치마크 route 실행: 자막 OCR 단독 추출 후 메인 분석"
                    ),
                    step="benchmark_pipeline_route_selected",
                    project_id=context.project_id,
                    benchmark_submission_id=context.benchmark_submission_id,
                    pipeline_route=pipeline_route,
                )
                self._emit_progress(
                    context,
                    stage="pipeline_routing",
                    stage_label="영상이 자막 중심인지, 나레이션+자막형인지 분류하고 있습니다.",
                    stage_index=4,
                    percent=28,
                )
            stage_timings.append(
                _stage_timing(
                    name="source_materialization",
                    display_name="Source materialization",
                    started_at=source_started_at,
                    metadata={
                        "mode": prepared_source.mode,
                        "duration_sec": prepared_source.duration_sec,
                        "max_duration_sec": float(settings.benchmark_source_max_duration_seconds or 180.0),
                    },
                )
            )
            max_output_tokens = _benchmark_analysis_max_output_tokens()
            thinking_config, thinking_trace = _benchmark_analysis_thinking_config(model_name)
            config = types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=max_output_tokens,
                response_mime_type="application/json",
                response_schema=GEMINI_DIRECT_BENCHMARK_ANALYSIS_RESPONSE_SCHEMA,
                thinking_config=thinking_config,
            )
            input_candidates = GeminiVideoInputCandidateBuilder().build(
                source_url=context.source_url,
                platform_type=context.platform_type,
                prepared_source=prepared_source,
                source_video_asset=source_video_asset,
            )
            response = None
            token_result = None
            generation_started_at = time.perf_counter()
            transcript_payload: dict[str, Any] | None = None
            transcript_trace: dict[str, Any] = {
                "enabled": bool(settings.benchmark_transcript_extraction_enabled),
                "speech_probe": speech_trace,
                "pipeline_route": pipeline_route,
            }
            selected_input_method = ""
            selected_video_part: Any | None = None
            parsed_payload: dict[str, Any] | None = None
            transcript_context: dict[str, Any] | None = None

            for input_index, video_input in enumerate(input_candidates):
                is_last_input = input_index >= len(input_candidates) - 1
                try:
                    video_part = GeminiVideoPartFactory().build(video_input=video_input)
                    transcript_payload = None
                    transcript_context = None
                    transcript_trace = {
                        "enabled": bool(settings.benchmark_transcript_extraction_enabled),
                        "speech_probe": speech_trace,
                        "pipeline_route": pipeline_route,
                    }
                    if settings.benchmark_transcript_extraction_enabled:
                        transcript_runner = self._transcript_extraction_runner()
                        subtitle_video_input = self._subtitle_ocr_video_input(
                            source_video_asset=source_video_asset,
                            fallback_video_input=video_input,
                        )
                        narration_payload: dict[str, Any] | None = None
                        should_extract_narration = pipeline_route == "mixed_narration_subtitle"
                        narration_trace: dict[str, Any] = {
                            "enabled": bool(should_extract_narration),
                            "status": "pending" if should_extract_narration else "skipped",
                            "reason": "pipeline_route_is_subtitle_dominant"
                            if pipeline_route != "mixed_narration_subtitle"
                            else "pipeline_route_is_mixed_narration_subtitle",
                            "pipeline_route": pipeline_route,
                            "speech_unit_count": speech_trace.get("speech_unit_count"),
                            "speech_unit_threshold": speech_trace.get("speech_unit_threshold"),
                            "speech_units_per_10_sec": speech_trace.get("speech_units_per_10_sec"),
                            "speech_units_per_10_sec_threshold": speech_trace.get(
                                "speech_units_per_10_sec_threshold"
                            ),
                            "speech_end_ratio": speech_trace.get("speech_end_ratio"),
                            "speech_end_ratio_threshold": speech_trace.get("speech_end_ratio_threshold"),
                            "speech_avg_sec_per_unit": speech_trace.get("speech_avg_sec_per_unit"),
                            "speech_avg_sec_per_unit_threshold": speech_trace.get(
                                "speech_avg_sec_per_unit_threshold"
                            ),
                            "speech_route_reason": speech_trace.get("speech_route_reason"),
                            "speech_tail_gap_sec": speech_trace.get("speech_tail_gap_sec"),
                            "speech_tail_reached": speech_trace.get("speech_tail_reached"),
                            "speech_tail_tolerance_sec": speech_trace.get("speech_tail_tolerance_sec"),
                        }
                        subtitle_video_part = GeminiVideoPartFactory().build(video_input=subtitle_video_input)
                        if should_extract_narration:
                            parallel_context = _without_progress_callback(context)
                            log_benchmark_workflow(
                                logger,
                                message="자막 OCR과 나레이션 추출 병렬 실행",
                                step="transcript_parallel_extraction_start",
                                project_id=context.project_id,
                                benchmark_submission_id=context.benchmark_submission_id,
                                pipeline_route=pipeline_route,
                            )
                            self._emit_progress(
                                context,
                                stage="transcript_parallel_extraction",
                                stage_label="화면 자막과 나레이션을 동시에 분리하고 있습니다.",
                                stage_index=6,
                                percent=35,
                            )
                            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="benchmark-transcript") as executor:
                                subtitle_future = executor.submit(
                                    transcript_runner.extract_subtitle_ocr_with_timeout,
                                    model_name=model_name,
                                    video_part=subtitle_video_part,
                                    context=parallel_context,
                                    video_input=subtitle_video_input,
                                    prepared_source=prepared_source,
                                    duration_sec=prepared_source.duration_sec,
                                    clip_dir_name="transcript_clips_subtitle",
                                )
                                narration_future = executor.submit(
                                    transcript_runner.extract_narration_with_timeout,
                                    model_name=model_name,
                                    video_part=video_part,
                                    context=parallel_context,
                                    video_input=video_input,
                                    speech_payload=speech_payload,
                                    speech_trace=speech_trace,
                                    prepared_source=prepared_source,
                                    duration_sec=prepared_source.duration_sec,
                                    clip_dir_name="transcript_clips_narration",
                                )
                                subtitle_payload, subtitle_trace = subtitle_future.result()
                                narration_payload, narration_trace = narration_future.result()
                            log_benchmark_workflow(
                                logger,
                                message="자막 OCR과 나레이션 추출 병렬 완료",
                                step="transcript_parallel_extraction_complete",
                                project_id=context.project_id,
                                benchmark_submission_id=context.benchmark_submission_id,
                                pipeline_route=pipeline_route,
                                subtitle_status=subtitle_trace.get("status"),
                                narration_status=narration_trace.get("status"),
                                subtitle_segment_count=len((subtitle_payload or {}).get("segments") or []),
                                narration_segment_count=len((narration_payload or {}).get("segments") or []),
                            )
                            self._emit_progress(
                                context,
                                stage="transcript_parallel_extracted",
                                stage_label="화면 자막과 나레이션 분리를 완료했습니다.",
                                stage_index=6,
                                percent=45,
                            )
                        else:
                            log_benchmark_workflow(
                                logger,
                                message="자막 중심 영상으로 자막 OCR 단독 추출 실행",
                                step="subtitle_only_extraction_start",
                                project_id=context.project_id,
                                benchmark_submission_id=context.benchmark_submission_id,
                                pipeline_route=pipeline_route,
                                narration_skip_reason=narration_trace.get("reason"),
                            )
                            subtitle_payload, subtitle_trace = transcript_runner.extract_subtitle_ocr_with_timeout(
                                model_name=model_name,
                                video_part=subtitle_video_part,
                                context=context,
                                video_input=subtitle_video_input,
                                prepared_source=prepared_source,
                                duration_sec=prepared_source.duration_sec,
                                clip_dir_name="transcript_clips_subtitle",
                            )
                            log_benchmark_workflow(
                                logger,
                                message="자막 OCR 단독 추출 완료",
                                step="subtitle_only_extraction_complete",
                                project_id=context.project_id,
                                benchmark_submission_id=context.benchmark_submission_id,
                                pipeline_route=pipeline_route,
                                subtitle_status=subtitle_trace.get("status"),
                                subtitle_segment_count=len((subtitle_payload or {}).get("segments") or []),
                            )
                        transcript_payload = merge_speech_transcript_with_screen_text(
                            screen_text_payload=subtitle_payload,
                            speech_payload=narration_payload,
                            speech_confirmation_payload=speech_payload,
                            use_speech_payload_segments=bool(narration_payload),
                            pipeline_route=pipeline_route,
                        )
                        transcript_trace = {
                            "enabled": True,
                            "status": "success" if transcript_payload else "empty",
                            "pipeline_route": pipeline_route,
                            "speech_probe": speech_trace,
                            "subtitle_extraction": subtitle_trace,
                            "narration_extraction": narration_trace,
                            "speech_source": "narration_llm" if narration_payload else "none",
                        }
                        log_benchmark_workflow(
                            logger,
                            message="자막/나레이션 추출 결과 병합 완료",
                            step="transcript_merge_complete",
                            project_id=context.project_id,
                            benchmark_submission_id=context.benchmark_submission_id,
                            pipeline_route=pipeline_route,
                            transcript_status=transcript_trace.get("status"),
                            speech_source=transcript_trace.get("speech_source"),
                            segment_count=len((transcript_payload or {}).get("segments") or []),
                        )
                    if isinstance(transcript_payload, dict):
                        transcript_context = build_benchmark_transcript_context(transcript_payload)
                        context_summary = dict(transcript_context.get("summary") or {})
                        log_benchmark_workflow(
                            logger,
                            message="transcript context 생성 실행",
                            step="transcript_context_build",
                            project_id=context.project_id,
                            benchmark_submission_id=context.benchmark_submission_id,
                            pipeline_route=transcript_context.get("pipeline_route"),
                            segment_count=context_summary.get("segment_count"),
                            spoken_sentence_count=context_summary.get("spoken_sentence_count"),
                            display_sentence_count=context_summary.get("display_sentence_count"),
                        )
                    contents = _build_benchmark_analysis_contents(
                        video_part=video_part,
                        transcript_context=transcript_context,
                    )
                    log_benchmark_workflow(
                        logger,
                        message="메인 벤치마크 분석 입력에 transcript context 적용",
                        step="gemini_analysis_context_apply",
                        project_id=context.project_id,
                        benchmark_submission_id=context.benchmark_submission_id,
                        pipeline_route=(transcript_context or {}).get("pipeline_route"),
                        has_transcript_context=isinstance(transcript_context, dict),
                        content_part_count=len(getattr(contents, "parts", []) or []),
                    )
                    self._emit_progress(
                        context,
                        stage="gemini_token_count",
                        stage_label="영상 분석 입력 규모를 확인하고 있습니다.",
                        stage_index=9,
                        percent=58,
                    )
                    token_started_at = time.perf_counter()
                    token_result = self._count_tokens_with_retry(
                        client=client,
                        model_name=model_name,
                        contents=contents,
                        context=context,
                        video_input=video_input,
                    )
                    stage_timings.append(
                        _stage_timing(
                            name="gemini_count_tokens",
                            display_name="Gemini count tokens",
                            started_at=token_started_at,
                            metadata={
                                "input_token_count": int(getattr(token_result, "total_tokens", 0) or 0),
                                "input_method": video_input.method,
                                "has_transcript_context": isinstance(transcript_context, dict),
                            },
                        )
                    )
                    self._emit_progress(
                        context,
                        stage="gemini_generate_content",
                        stage_label="후킹, 전개, CTA, 연출 포인트를 분석하고 있습니다.",
                        stage_index=10,
                        percent=66,
                    )
                    generation_started_at = time.perf_counter()
                    log_benchmark_workflow(
                        logger,
                        message="Gemini 메인 벤치마크 분석 요청 실행",
                        step="gemini_analysis_request_start",
                        project_id=context.project_id,
                        benchmark_submission_id=context.benchmark_submission_id,
                        model=model_name,
                        input_method=video_input.method,
                        pipeline_route=pipeline_route,
                    )
                    response = self._generate_benchmark_response_with_retry(
                        client=client,
                        model_name=model_name,
                        contents=contents,
                        config=config,
                        context=context,
                        video_input=video_input,
                    )
                    self._emit_progress(
                        context,
                        stage="gemini_response_received",
                        stage_label="영상 분석 응답을 수신해 후처리하고 있습니다.",
                        stage_index=11,
                        percent=74,
                    )
                    selected_input_method = video_input.method
                    selected_video_part = video_part
                    break
                except Exception as exc:
                    if is_last_input or not is_retryable_gemini_video_input_error(exc):
                        raise
                    logger.warning(
                        "[GeminiDirectBenchmarkAnalysisEngine] Gemini 영상 입력 경로 실패, 다음 후보로 전환 "
                        f"project_id={context.project_id} "
                        f"benchmark_submission_id={context.benchmark_submission_id} "
                        f"input_method={video_input.method} "
                        f"next_input_method={input_candidates[input_index + 1].method} "
                        f"type={type(exc).__name__} detail={exc}"
                    )
                    continue

            if response is None or token_result is None:
                raise RuntimeError("Gemini benchmark analysis did not produce a response")
            logger.info(
                "[GeminiDirectBenchmarkAnalysisEngine] Gemini 분석 응답 수신 "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"model={model_name} response_chars={len(str(getattr(response, 'text', '') or ''))} "
                f"finish_reason={_finish_reason(response)} usage={_json_log_payload(_usage_payload(response))} "
                f"transcript_status={transcript_trace.get('status', 'disabled')} "
                f"input_method={selected_input_method}"
            )
            log_benchmark_workflow(
                logger,
                message="Gemini 메인 벤치마크 분석 응답 수신",
                step="gemini_analysis_response_received",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                model=model_name,
                input_method=selected_input_method,
                transcript_status=transcript_trace.get("status", "disabled"),
                response_chars=len(str(getattr(response, "text", "") or "")),
                finish_reason=_finish_reason(response),
            )
            stage_timings.append(
                _stage_timing(
                    name="gemini_generate_content",
                    display_name="Gemini generate content",
                    started_at=generation_started_at,
                    metadata={
                        "response_char_count": len(str(getattr(response, "text", "") or "")),
                        "finish_reason": _finish_reason(response),
                        "max_output_tokens": max_output_tokens,
                        "input_method": selected_input_method,
                        "transcript_extraction": transcript_trace,
                        **thinking_trace,
                        **_usage_payload(response),
                    },
                )
            )
            parsed_payload = self._parse_and_emit_benchmark_response(
                response=response,
                model_name=model_name,
                generation_started_at=generation_started_at,
                max_output_tokens=max_output_tokens,
                thinking_trace=thinking_trace,
                context=context,
            )
            if selected_video_part is None:
                raise RuntimeError("Gemini benchmark analysis did not retain selected video input")
            parsed_payload = self._repair_analysis_payload_if_needed(
                client=client,
                model_name=model_name,
                video_part=selected_video_part,
                config=config,
                parsed_payload=parsed_payload,
                context=context,
                source_duration_sec=prepared_source.duration_sec,
                stage_timings=stage_timings,
                transcript_payload=transcript_payload,
            )
            visual_motion_started_at = time.perf_counter()
            self._emit_progress(
                context,
                stage="visual_motion_analysis",
                stage_label="인물의 표정과 손동작, 화면 움직임을 분석하고 있습니다.",
                stage_index=14,
                percent=95,
            )
            visual_motion_analysis = build_visual_motion_analysis(
                local_video_path=prepared_source.local_path,
                scenes=_analysis_scenes(parsed_payload),
                duration_sec=prepared_source.duration_sec,
            )
            parsed_payload["visual_motion_analysis"] = visual_motion_analysis
            stage_timings.append(
                _stage_timing(
                    name="visual_motion_analysis",
                    display_name="Visual motion analysis",
                    started_at=visual_motion_started_at,
                    metadata={
                        "status": visual_motion_analysis.get("status"),
                        "sampled_frame_count": visual_motion_analysis.get("sampled_frame_count"),
                        "scene_count": len(list(visual_motion_analysis.get("scenes") or [])),
                    },
                )
            )
        finally:
            if prepared_source is not None:
                cleanup_prepared_benchmark_source(prepared_source)
            self._close_client(client)
        if parsed_payload is None:
            raise RuntimeError("Gemini benchmark analysis did not produce a parsed payload")
        return parsed_payload, {
            "mode": prepared_source.mode if prepared_source is not None else "unknown",
            "model": model_name,
            "source_platform": context.platform_type,
            "input_token_count": int(getattr(token_result, "total_tokens", 0) or 0),
            "source_duration_sec": prepared_source.duration_sec if prepared_source is not None else None,
            "gemini_input_method": selected_input_method,
            "response_char_count": len(str(getattr(response, "text", "") or "")),
            "finish_reason": _finish_reason(response),
            "max_output_tokens": max_output_tokens,
            **thinking_trace,
            "stage_timings": stage_timings,
            "thumbnail_asset": thumbnail_asset,
            "source_video_asset": source_video_asset,
            "benchmark_transcript": transcript_payload,
            "transcript_extraction": transcript_trace,
            **_usage_payload(response),
        }

    def _parse_and_emit_benchmark_response(
        self,
        *,
        response: Any,
        model_name: str,
        generation_started_at: float,
        max_output_tokens: int,
        thinking_trace: dict[str, Any],
        context: BenchmarkAnalysisEngineContext,
    ) -> dict[str, Any]:
        try:
            parsed_payload = self._parse_response_payload(response)
        except Exception as exc:
            emit_gemini_observability_event_sync(
                event_name="llm:json_parse_failed",
                model_name=model_name,
                model_route="benchmark",
                prompt_name="gemini_direct_benchmark_analysis",
                usage_metadata=getattr(response, "usage_metadata", None),
                latency_ms=int((time.perf_counter() - generation_started_at) * 1000),
                finish_reason=_finish_reason(response),
                validation_status="failed",
                failure_category=type(exc).__name__,
                failure_reason=str(exc),
                payload_summary={
                    "mode": "gemini_direct_benchmark",
                    "project_id": context.project_id,
                    "benchmark_submission_id": context.benchmark_submission_id,
                    "source_platform": context.platform_type,
                    "response_char_count": len(str(getattr(response, "text", "") or "")),
                    "max_output_tokens": max_output_tokens,
                    **thinking_trace,
                },
            )
            raise
        emit_gemini_observability_event_sync(
            event_name="llm:call_complete",
            model_name=model_name,
            model_route="benchmark",
            prompt_name="gemini_direct_benchmark_analysis",
            usage_metadata=getattr(response, "usage_metadata", None),
            latency_ms=int((time.perf_counter() - generation_started_at) * 1000),
            finish_reason=_finish_reason(response),
            validation_status="passed",
            payload_summary={
                "mode": "gemini_direct_benchmark",
                "project_id": context.project_id,
                "benchmark_submission_id": context.benchmark_submission_id,
                "source_platform": context.platform_type,
                "response_char_count": len(str(getattr(response, "text", "") or "")),
                "root_keys": list(parsed_payload.keys())[:8],
                "max_output_tokens": max_output_tokens,
                **thinking_trace,
            },
        )
        return parsed_payload

    def _repair_analysis_payload_if_needed(
        self,
        *,
        client: Any,
        model_name: str,
        video_part: Any,
        config: Any,
        parsed_payload: dict[str, Any],
        context: BenchmarkAnalysisEngineContext,
        source_duration_sec: float | None,
        stage_timings: list[dict[str, Any]],
        transcript_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(parsed_payload.get("normalized_analysis_tabs"), dict):
            return parsed_payload
        parsed_payload = sanitize_scene_transcript_repetition(parsed_payload)

        self._emit_progress(
            context,
            stage="analysis_refinement",
            stage_label="부캐AI가 레퍼런스가 주목받은 흐름을 정리하고 있습니다.",
            stage_index=12,
            percent=84,
        )
        validation = validate_gemini_frontend_analysis_scene_contract(
            parsed_payload,
            source_url=context.source_url,
            source_duration_sec=source_duration_sec,
            transcript_payload=transcript_payload,
        )
        if validation.passed:
            log_benchmark_workflow(
                logger,
                message="장면 구조 검증 통과",
                step="analysis_scene_validation_passed",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                scene_count=len(_analysis_scenes(parsed_payload)),
            )
            return parsed_payload

        repaired_payload = parsed_payload
        for attempt in range(1, _BENCHMARK_ANALYSIS_REPAIR_MAX_ATTEMPTS + 1):
            repair_started_at = time.perf_counter()
            repair_prompt = _build_benchmark_analysis_repair_prompt(
                payload=repaired_payload,
                validation=validation,
                source_duration_sec=source_duration_sec,
                transcript_payload=transcript_payload,
            )
            self._emit_progress(
                context,
                stage="analysis_refinement",
                stage_label="장면마다 참고할 만한 표현을 자연스럽게 다듬고 있습니다.",
                stage_index=13,
                percent=88,
            )
            logger.warning(
                "[GeminiDirectBenchmarkAnalysisEngine] benchmark 분석 보정 요청 "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"attempt={attempt}/{_BENCHMARK_ANALYSIS_REPAIR_MAX_ATTEMPTS} "
                f"issues={_validation_issue_summary(validation)}"
            )
            response = client.models.generate_content(
                model=model_name,
                contents=types.Content(
                    parts=[
                        video_part,
                        types.Part(text=repair_prompt),
                    ]
                ),
                config=config,
            )
            candidate_payload = self._parse_response_payload(response)
            candidate_payload = sanitize_scene_transcript_repetition(candidate_payload)
            candidate_payload = _merge_repaired_scenes(
                original_payload=repaired_payload,
                candidate_payload=candidate_payload,
            )
            candidate_payload = sanitize_scene_transcript_repetition(candidate_payload)
            self._emit_progress(
                context,
                stage="analysis_refinement",
                stage_label="레퍼런스의 강점이 잘 드러나도록 문장을 정리하고 있습니다.",
                stage_index=14,
                percent=92,
            )
            validation = validate_gemini_frontend_analysis_scene_contract(
                candidate_payload,
                source_url=context.source_url,
                source_duration_sec=source_duration_sec,
                transcript_payload=transcript_payload,
            )
            if _has_only_auto_splittable_scene_issues(validation):
                candidate_payload = _expand_repaired_scenes_for_minimum_count(
                    payload=candidate_payload,
                    validation=validation,
                )
                validation = validate_gemini_frontend_analysis_scene_contract(
                    candidate_payload,
                    source_url=context.source_url,
                    source_duration_sec=source_duration_sec,
                    transcript_payload=transcript_payload,
                )
            stage_timings.append(
                _stage_timing(
                    name="gemini_analysis_repair",
                    display_name="Gemini analysis repair",
                    started_at=repair_started_at,
                    metadata={
                        "attempt": attempt,
                        "response_char_count": len(str(getattr(response, "text", "") or "")),
                        "finish_reason": _finish_reason(response),
                        "validation_passed": validation.passed,
                        "issues": _validation_issue_summary(validation),
                        **_usage_payload(response),
                    },
                )
            )
            if validation.passed:
                logger.info(
                    "[GeminiDirectBenchmarkAnalysisEngine] benchmark 분석 보정 완료 "
                    f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                    f"attempt={attempt} scene_count={len(_analysis_scenes(candidate_payload))}"
                )
                return candidate_payload
            repaired_payload = candidate_payload

        raise GeminiFrontendAnalysisNormalizationError(
            "Gemini benchmark analysis repair failed validation: "
            f"{_validation_issue_summary(validation)}"
        )

    def _transcript_extraction_runner(self) -> GeminiBenchmarkTranscriptExtractionRunner:
        return GeminiBenchmarkTranscriptExtractionRunner(
            create_client=self._create_client,
            close_client=self._close_client,
            parse_response_payload=self._parse_response_payload,
            emit_progress=self._emit_progress,
            analysis_response_error_type=GeminiDirectAnalysisResponseError,
        )

    def _subtitle_ocr_video_input(
        self,
        *,
        source_video_asset: Any,
        fallback_video_input: GeminiVideoInputCandidate,
    ) -> GeminiVideoInputCandidate:
        subtitle_ocr_fps = max(0.1, float(settings.benchmark_subtitle_ocr_video_fps or 2.0))
        muted_local_path = getattr(source_video_asset, "muted_ocr_local_path", None)
        if muted_local_path is not None:
            return GeminiVideoInputCandidate(
                method="inline_muted_ocr_data",
                mime_type=str(getattr(source_video_asset, "muted_ocr_content_type", "") or "video/webm"),
                local_path=muted_local_path,
                fps=subtitle_ocr_fps,
            )
        muted_public_url = str(getattr(source_video_asset, "muted_ocr_public_url", "") or "").strip()
        if muted_public_url:
            return GeminiVideoInputCandidate(
                method="supabase_muted_ocr_signed_url",
                file_uri=muted_public_url,
                mime_type=str(getattr(source_video_asset, "muted_ocr_content_type", "") or "video/webm"),
                fps=subtitle_ocr_fps,
            )
        return fallback_video_input

    @staticmethod
    def _emit_progress(
        context: BenchmarkAnalysisEngineContext,
        *,
        stage: str,
        stage_label: str,
        stage_index: int,
        percent: int,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if context.progress_callback is None:
            return
        context.progress_callback(
            {
                "stage": stage,
                "stageLabel": stage_label,
                "stageIndex": stage_index,
                "stageTotal": 16,
                "percent": percent,
                "status": "RUNNING",
            }
        )

    def _generate_benchmark_response_with_retry(
        self,
        *,
        client: Any,
        model_name: str,
        contents: Any,
        config: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
    ) -> Any:
        max_attempts = max(1, int(settings.benchmark_analysis_generate_max_attempts or 1))
        retry_delay_seconds = max(0.0, float(settings.benchmark_analysis_generate_retry_delay_seconds or 0.0))
        for attempt in range(1, max_attempts + 1):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                retryable = is_retryable_gemini_video_input_error(exc)
                if attempt >= max_attempts or not retryable:
                    raise
                logger.warning(
                    "[GeminiDirectBenchmarkAnalysisEngine] Gemini benchmark generateContent 재시도 "
                    f"project_id={context.project_id} "
                    f"benchmark_submission_id={context.benchmark_submission_id} "
                    f"input_method={video_input.method} attempt={attempt}/{max_attempts} "
                    f"retry_delay_seconds={retry_delay_seconds} "
                    f"type={type(exc).__name__} detail={exc}"
                )
                if retry_delay_seconds > 0:
                    time.sleep(retry_delay_seconds)

        raise RuntimeError("Gemini benchmark generateContent retry loop exited unexpectedly")

    def _count_tokens_with_retry(
        self,
        *,
        client: Any,
        model_name: str,
        contents: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
    ) -> Any:
        max_attempts = max(1, int(settings.benchmark_analysis_generate_max_attempts or 1))
        retry_delay_seconds = max(0.0, float(settings.benchmark_analysis_generate_retry_delay_seconds or 0.0))
        for attempt in range(1, max_attempts + 1):
            try:
                return client.models.count_tokens(model=model_name, contents=contents)
            except Exception as exc:
                retryable = is_retryable_gemini_video_input_error(exc)
                if attempt >= max_attempts or not retryable:
                    raise
                logger.warning(
                    "[GeminiDirectBenchmarkAnalysisEngine] Gemini countTokens 재시도 "
                    f"project_id={context.project_id} "
                    f"benchmark_submission_id={context.benchmark_submission_id} "
                    f"input_method={video_input.method} attempt={attempt}/{max_attempts} "
                    f"retry_delay_seconds={retry_delay_seconds} "
                    f"type={type(exc).__name__} detail={exc}"
                )
                if retry_delay_seconds > 0:
                    time.sleep(retry_delay_seconds)

        raise RuntimeError("Gemini countTokens retry loop exited unexpectedly")

    def _create_client(self):
        if settings.vertex_ai_enabled:
            return genai.Client(
                vertexai=True,
                project=settings.google_cloud_project,
                location=settings.google_cloud_location,
            )
        return genai.Client(api_key=settings.gemini_api_key)

    @staticmethod
    def _close_client(client) -> None:
        try:
            client.close()
        except Exception as exc:
            logger.warning(f"[GeminiDirectBenchmarkAnalysisEngine] client close warning: {exc}")

    @staticmethod
    def _parse_response_payload(response: Any) -> dict[str, Any]:
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, dict):
            return parsed
        if parsed is not None and callable(getattr(parsed, "model_dump", None)):
            dumped = parsed.model_dump()
            if isinstance(dumped, dict):
                return dumped
        return GeminiDirectBenchmarkAnalysisEngine._parse_response_text(
            getattr(response, "text", "") or "",
            response=response,
        )

    @staticmethod
    def _parse_response_text(text: str, *, response: Any | None = None) -> dict[str, Any]:
        normalized = str(text or "").strip()
        if not normalized:
            raise GeminiDirectAnalysisResponseError("Gemini direct benchmark analysis returned an empty response")
        try:
            return json.loads(normalized)
        except JSONDecodeError as exc:
            diagnostics = _json_error_diagnostics(normalized, exc)
            is_truncated = _finish_reason(response) == "MAX_TOKENS"
            prefix = (
                "Gemini direct benchmark analysis was truncated before valid JSON"
                if is_truncated
                else "Gemini direct benchmark analysis returned malformed JSON"
            )
            message = (
                f"{prefix}: "
                f"line={diagnostics['line']} column={diagnostics['column']} pos={diagnostics['position']} "
                f"response_chars={len(normalized)} "
                f"brace_balance={diagnostics['open_braces'] - diagnostics['close_braces']} "
                f"bracket_balance={diagnostics['open_brackets'] - diagnostics['close_brackets']} "
                f"finish_reason={_finish_reason(response)} "
                f"usage={_json_log_payload(_usage_payload(response))} "
                f"near_error={diagnostics['near_error']} "
                f"tail={_preview_text(normalized[-500:])}"
            )
            logger.error(f"[GeminiDirectBenchmarkAnalysisEngine] {message}")
            raise GeminiDirectAnalysisResponseError(message) from exc


def _usage_payload(response: Any) -> dict[str, Any]:
    if response is None:
        return {}
    metadata = getattr(response, "usage_metadata", None)
    if metadata is None:
        return {}
    return {
        "prompt_token_count": getattr(metadata, "prompt_token_count", None),
        "candidates_token_count": getattr(metadata, "candidates_token_count", None),
        "thoughts_token_count": getattr(metadata, "thoughts_token_count", None),
        "total_token_count": getattr(metadata, "total_token_count", None),
    }


def _finish_reason(response: Any | None) -> str:
    if response is None:
        return ""
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return ""
    first_candidate = candidates[0]
    finish_reason = getattr(first_candidate, "finish_reason", "") or ""
    return str(getattr(finish_reason, "name", finish_reason) or "")


def _without_progress_callback(context: BenchmarkAnalysisEngineContext) -> BenchmarkAnalysisEngineContext:
    if context.progress_callback is None:
        return context
    return replace(context, progress_callback=None)


def _build_benchmark_analysis_contents(
    *,
    video_part: Any,
    transcript_context: dict[str, Any] | None = None,
) -> types.Content:
    parts = [
        video_part,
        types.Part(text=GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT),
    ]
    if isinstance(transcript_context, dict) and transcript_context:
        parts.append(types.Part(text=_benchmark_transcript_context_prompt(transcript_context)))
    return types.Content(parts=parts)


def _benchmark_transcript_context_prompt(transcript_context: dict[str, Any]) -> str:
    compact_context = _strip_transcript_raw_payload(transcript_context)
    return (
        "앞단 transcript context입니다.\n"
        "이 JSON은 별도 OCR/나레이션 추출 단계에서 만든 근거이므로 scene boundary와 scene_transcript 작성 시 우선 참고하세요.\n"
        "단, 최종 응답 schema는 기존 benchmark analysis JSON만 유지하고 이 context 객체 자체를 출력하지 마세요.\n"
        "각 sentence는 정확히 한 scene에만 배정하되, 한 scene에는 여러 sentence가 들어갈 수 있습니다.\n"
        "기본은 완결 문장 단위로 끊고, 너무 짧은 문장은 실제 흐름이 이어질 때 10초 이내 scene 안에 함께 배정하세요.\n"
        "display와 narration은 같은 scene timing에 맞춰 정렬하세요. subtitle_dominant route에서는 display timing을 우선 근거로 삼으세요.\n"
        f"{json.dumps(compact_context, ensure_ascii=False, separators=(',', ':'))}"
    )


def _benchmark_analysis_max_output_tokens() -> int:
    return max(1024, int(settings.benchmark_analysis_max_output_tokens or 16000))


def _build_benchmark_analysis_repair_prompt(
    *,
    payload: dict[str, Any],
    validation: BenchmarkSceneValidationResult,
    source_duration_sec: float | None,
    transcript_payload: dict[str, Any] | None = None,
) -> str:
    scenes = _analysis_scenes(payload)
    issue_lines = [
        f"- kind={issue.kind}, scene_number={issue.scene_number}, "
        f"start={issue.start_time_sec}, end={issue.end_time_sec}, "
        f"expected={issue.expected_time_sec}, fragments={issue.fragment_count}: {issue.message}"
        for issue in validation.issues
    ]
    transcript_context = (
        build_benchmark_transcript_context(transcript_payload)
        if isinstance(transcript_payload, dict) and transcript_payload
        else None
    )
    transcript_context_json = (
        json.dumps(_strip_transcript_raw_payload(transcript_context), ensure_ascii=False, separators=(",", ":"))
        if isinstance(transcript_context, dict) and transcript_context
        else "없음"
    )
    return (
        "아래 JSON은 숏폼 벤치마크 영상 분석 결과입니다. 서버 검증에서 실패했습니다.\n"
        "같은 영상을 다시 보고, 기존 JSON 전체 구조를 유지한 채 normalized_analysis_tabs.structure.scenes를 보정한 전체 JSON만 반환하세요.\n"
        "보정 대상은 normalized_analysis_tabs.structure.scenes입니다. editingDirections, viralPointCards, thumbnail, hook 등 다른 필드는 줄이거나 삭제하지 마세요.\n"
        "다른 설명, markdown, 코드블록은 쓰지 마세요.\n\n"
        f"원본 영상 길이: {round(float(source_duration_sec or validation.duration_sec or 0.0), 3)}초\n"
        f"현재 분석 마지막 end_time_sec: {validation.last_end_time_sec}초\n"
        "검증 실패 사유:\n"
        + "\n".join(issue_lines)
        + "\n\n"
        "보정 규칙:\n"
        "- coverage_end 실패가 있으면 현재 마지막으로 분석된 시점 이후부터 영상 끝까지 누락된 scene을 이어서 작성하세요.\n"
        "- coverage_start 실패가 있으면 영상 시작부 누락 scene을 앞에 추가하세요.\n"
        "- timeline_gap 실패가 있으면 끝 누락으로 처리하지 말고, 기존 앞/뒤 scene 사이에 빠진 중간 구간만 다시 관찰해서 scene을 삽입하세요.\n"
        "- timeline_gap 보정 시 기존 뒤쪽 scene을 앞으로 당겨 덮어쓰지 말고, 비어 있는 start/end 사이에 실제로 보이는 장면과 자막만 채우세요.\n"
        f"- scene_duration 실패가 있으면 해당 scene을 실제 시간 흐름에 맞춰 {_BENCHMARK_ANALYSIS_MAX_SCENE_DURATION_SEC:g}초 이하 scene 여러 개로 분리하세요.\n"
        "- dense_scene 실패가 있으면 해당 scene 안에 몰린 자막/나레이션/행동 단계를 시간 순서대로 여러 scene으로 분리하세요.\n"
        "- 빠진 transcript sentence가 있으면 해당 sentence를 정확히 한 scene에는 배정하세요. 같은 sentence를 여러 scene에 중복 배정하지 마세요.\n"
        "- 한 scene에 여러 transcript sentence가 들어갈 수 있습니다.\n"
        f"- 가능한 각 scene은 {_BENCHMARK_ANALYSIS_MAX_SCENE_DURATION_SEC:g}초 이내를 유지하세요.\n"
        "- 문장 중간에서 scene을 끊지 마세요.\n"
        "- display와 narration은 동일 scene timing에 맞춰 정렬하되, subtitle_dominant route에서는 display timing을 우선하세요.\n"
        "- scene_role은 hook, problem_setup, proof_or_demo, payoff, cta, resolution 중 하나만 쓰세요. context, intro, setup 같은 임의 라벨은 쓰지 마세요.\n"
        "- 앞에 이미 나온 문장을 이유 없이 뒤로 회귀시키지 마세요. 단, 영상 뒤에서 실제로 다시 나온 문장은 해당 뒤 구간에 유지하세요.\n"
        "- scene start_time_sec/end_time_sec는 0초부터 원본 영상 마지막 초까지 2초 이내 오차로 이어져야 합니다.\n"
        f"- 모든 scene duration_sec는 {_BENCHMARK_ANALYSIS_MAX_SCENE_DURATION_SEC:g}초 이하여야 합니다.\n"
        "- 20초 이상 영상은 최소 3개, 30초 이상 영상은 최소 4개, 40초 이상 영상은 최소 6개, 60초 이상 영상은 최소 8개 scene으로 전체 흐름을 따라가야 합니다.\n"
        "- 관찰하지 않은 장면, 자막, 나레이션을 만들지 마세요.\n\n"
        "앞단 transcript evidence:\n"
        f"{transcript_context_json}\n\n"
        "현재 scenes 요약:\n"
        f"{json.dumps(_compact_scenes_for_repair(scenes), ensure_ascii=False)}\n\n"
        "기존 전체 JSON:\n"
        f"{json.dumps(payload, ensure_ascii=False)}"
    )


def _compact_scenes_for_repair(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    compacted: list[dict[str, Any]] = []
    for scene in scenes:
        transcript = dict(scene.get("scene_transcript") or {})
        compacted.append(
            {
                "scene_number": scene.get("scene_number"),
                "start_time_sec": scene.get("start_time_sec"),
                "end_time_sec": scene.get("end_time_sec"),
                "duration_sec": scene.get("duration_sec"),
                "scene_point": _preview_text(scene.get("scene_point"), limit=180),
                "spoken_transcript": _preview_text(transcript.get("spoken_transcript"), limit=180),
                "on_screen_text": list(transcript.get("on_screen_text") or [])[:8],
            }
        )
    return compacted


def _analysis_scenes(payload: dict[str, Any]) -> list[dict[str, Any]]:
    tabs = dict(payload.get("normalized_analysis_tabs") or {})
    structure = dict(tabs.get("structure") or {})
    return [scene for scene in list(structure.get("scenes") or []) if isinstance(scene, dict)]


def _merge_repaired_scenes(
    *,
    original_payload: dict[str, Any],
    candidate_payload: dict[str, Any],
) -> dict[str, Any]:
    candidate_scenes = _analysis_scenes(candidate_payload)
    if not candidate_scenes:
        return candidate_payload

    merged_payload = deepcopy(original_payload)
    tabs = merged_payload.setdefault("normalized_analysis_tabs", {})
    if not isinstance(tabs, dict):
        return candidate_payload
    structure = tabs.setdefault("structure", {})
    if not isinstance(structure, dict):
        return candidate_payload
    structure["scenes"] = candidate_scenes
    return merged_payload


def _has_only_auto_splittable_scene_issues(validation: BenchmarkSceneValidationResult) -> bool:
    issue_kinds = {issue.kind for issue in validation.issues}
    return bool(issue_kinds) and issue_kinds <= {"scene_count", "scene_duration", "dense_scene"}


def _expand_repaired_scenes_for_minimum_count(
    *,
    payload: dict[str, Any],
    validation: BenchmarkSceneValidationResult,
) -> dict[str, Any]:
    required_count = _minimum_repair_scene_count(validation.duration_sec)
    scenes = _analysis_scenes(payload)
    if len(scenes) >= required_count:
        if not any(_scene_duration_sec(scene) > _BENCHMARK_ANALYSIS_MAX_SCENE_DURATION_SEC for scene in scenes):
            return payload

    expanded_scenes = [deepcopy(scene) for scene in scenes]
    while len(expanded_scenes) < required_count or any(
        _scene_duration_sec(scene) > _BENCHMARK_ANALYSIS_MAX_SCENE_DURATION_SEC for scene in expanded_scenes
    ):
        split_index = _longest_splittable_scene_index(expanded_scenes)
        if split_index is None:
            break
        scene = expanded_scenes.pop(split_index)
        first_scene, second_scene = _split_repaired_scene(scene)
        expanded_scenes.insert(split_index, second_scene)
        expanded_scenes.insert(split_index, first_scene)

    expanded_scenes = _renumber_repaired_scenes(expanded_scenes)
    expanded_payload = deepcopy(payload)
    tabs = expanded_payload.setdefault("normalized_analysis_tabs", {})
    structure = tabs.setdefault("structure", {}) if isinstance(tabs, dict) else {}
    if not isinstance(structure, dict):
        return payload
    structure["scenes"] = expanded_scenes
    return expanded_payload


def _minimum_repair_scene_count(duration_sec: float) -> int:
    duration = float(duration_sec or 0.0)
    if duration >= 60.0:
        return 8
    if duration >= 40.0:
        return 6
    if duration >= 30.0:
        return 4
    if duration >= 20.0:
        return 3
    return 2


def _longest_splittable_scene_index(scenes: list[dict[str, Any]]) -> int | None:
    best_index: int | None = None
    best_duration = 0.0
    for index, scene in enumerate(scenes):
        duration = _scene_duration_sec(scene)
        if duration > best_duration and duration >= 2.0:
            best_index = index
            best_duration = duration
    return best_index


def _split_repaired_scene(scene: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    first_scene = deepcopy(scene)
    second_scene = deepcopy(scene)
    start_time_sec = _float_value(scene.get("start_time_sec"))
    end_time_sec = _float_value(scene.get("end_time_sec"))
    if end_time_sec <= start_time_sec:
        duration_sec = max(0.0, _float_value(scene.get("duration_sec")))
        end_time_sec = start_time_sec + duration_sec
    midpoint_sec = round(start_time_sec + ((end_time_sec - start_time_sec) / 2.0), 3)
    first_scene.update(
        {
            "end_time_sec": midpoint_sec,
            "duration_sec": round(max(0.0, midpoint_sec - start_time_sec), 3),
            "time_range": _format_repair_time_range(start_time_sec, midpoint_sec),
        }
    )
    second_scene.update(
        {
            "start_time_sec": midpoint_sec,
            "duration_sec": round(max(0.0, end_time_sec - midpoint_sec), 3),
            "time_range": _format_repair_time_range(midpoint_sec, end_time_sec),
        }
    )
    _split_repaired_scene_transcript(first_scene, second_scene)
    return first_scene, second_scene


def _split_repaired_scene_transcript(first_scene: dict[str, Any], second_scene: dict[str, Any]) -> None:
    first_transcript = dict(first_scene.get("scene_transcript") or {})
    second_transcript = dict(second_scene.get("scene_transcript") or {})
    spoken_first, spoken_second = _split_repair_text(str(first_transcript.get("spoken_transcript") or ""))
    display_first, display_second = _split_repair_text(str(first_transcript.get("display_script") or ""))
    on_screen_first, on_screen_second = _split_repair_items(list(first_transcript.get("on_screen_text") or []))
    first_transcript["spoken_transcript"] = spoken_first
    second_transcript["spoken_transcript"] = spoken_second
    first_transcript["display_script"] = display_first or spoken_first
    second_transcript["display_script"] = display_second or spoken_second
    first_transcript["on_screen_text"] = on_screen_first
    second_transcript["on_screen_text"] = on_screen_second
    _downgrade_empty_repair_transcript(first_transcript)
    _downgrade_empty_repair_transcript(second_transcript)
    first_scene["scene_transcript"] = first_transcript
    second_scene["scene_transcript"] = second_transcript


def _downgrade_empty_repair_transcript(transcript: dict[str, Any]) -> None:
    has_text = bool(
        str(transcript.get("spoken_transcript") or "").strip()
        or str(transcript.get("display_script") or "").strip()
        or list(transcript.get("on_screen_text") or [])
    )
    if has_text:
        return
    transcript["transcript_availability"] = "UNCLEAR"
    transcript["confidence"] = "PARTIAL"


def _split_repair_text(value: str) -> tuple[str, str]:
    text = str(value or "").strip()
    if not text:
        return "", ""
    parts = [part.strip() for part in re.split(r"(?<=[.!?。！？…])\s+|\n+", text) if part.strip()]
    if len(parts) <= 1:
        return text, ""
    midpoint = max(1, len(parts) // 2)
    return " ".join(parts[:midpoint]).strip(), " ".join(parts[midpoint:]).strip()


def _split_repair_items(items: list[Any]) -> tuple[list[Any], list[Any]]:
    cleaned = [item for item in items if item]
    if len(cleaned) <= 1:
        return cleaned, []
    midpoint = max(1, len(cleaned) // 2)
    return cleaned[:midpoint], cleaned[midpoint:]


def _renumber_repaired_scenes(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(
        scenes,
        key=lambda scene: (
            _float_value(scene.get("start_time_sec")),
            _float_value(scene.get("end_time_sec")),
        ),
    )
    for index, scene in enumerate(ordered, start=1):
        scene["scene_number"] = index
    return ordered


def _scene_duration_sec(scene: dict[str, Any]) -> float:
    start_time_sec = _float_value(scene.get("start_time_sec"))
    end_time_sec = _float_value(scene.get("end_time_sec"))
    if end_time_sec > start_time_sec:
        return end_time_sec - start_time_sec
    return _float_value(scene.get("duration_sec"))


def _float_value(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _format_repair_time_range(start_time_sec: float, end_time_sec: float) -> str:
    return f"{_format_repair_timestamp(start_time_sec)} - {_format_repair_timestamp(end_time_sec)}"


def _format_repair_timestamp(value: float) -> str:
    seconds = max(0, int(round(value)))
    minutes, remainder = divmod(seconds, 60)
    return f"{minutes:02d}:{remainder:02d}"


def _validation_issue_summary(validation: BenchmarkSceneValidationResult) -> list[dict[str, Any]]:
    return [
        {
            "kind": issue.kind,
            "scene_number": issue.scene_number,
            "start_time_sec": issue.start_time_sec,
            "end_time_sec": issue.end_time_sec,
            "expected_time_sec": issue.expected_time_sec,
            "fragment_count": issue.fragment_count,
        }
        for issue in validation.issues
    ]


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _subtitle_ocr_raw_payload(transcript_trace: Any) -> dict[str, Any] | None:
    if not isinstance(transcript_trace, dict):
        return None
    subtitle_trace = transcript_trace.get("subtitle_extraction")
    if isinstance(subtitle_trace, dict) and isinstance(subtitle_trace.get("raw_payload"), dict):
        return dict(subtitle_trace["raw_payload"])
    if isinstance(subtitle_trace, dict):
        chunked_payload = _chunked_transcript_raw_payload(subtitle_trace)
        if chunked_payload is not None:
            return chunked_payload
    if transcript_trace.get("mode") == "benchmark_subtitle_ocr_extraction" and isinstance(
        transcript_trace.get("raw_payload"),
        dict,
    ):
        return dict(transcript_trace["raw_payload"])
    chunked_payload = _chunked_transcript_raw_payload(transcript_trace)
    if chunked_payload is not None:
        return chunked_payload
    return None


def _chunked_transcript_raw_payload(transcript_trace: dict[str, Any]) -> dict[str, Any] | None:
    chunks = transcript_trace.get("chunks")
    if not isinstance(chunks, list):
        return None
    raw_chunks: list[dict[str, Any]] = []
    raw_segments: list[dict[str, Any]] = []
    for chunk in chunks:
        if not isinstance(chunk, dict) or not isinstance(chunk.get("raw_payload"), dict):
            continue
        raw_payload = dict(chunk["raw_payload"])
        raw_chunk = {
            "chunk_index": chunk.get("chunk_index"),
            "start_time_sec": chunk.get("start_time_sec"),
            "end_time_sec": chunk.get("end_time_sec"),
            "parent_chunk_index": chunk.get("parent_chunk_index"),
            "subchunk_index": chunk.get("subchunk_index"),
            "retry_depth": chunk.get("retry_depth"),
            "retry_mode": chunk.get("retry_mode"),
            "raw_payload": raw_payload,
        }
        raw_chunks.append({key: value for key, value in raw_chunk.items() if value is not None})
        for segment in raw_payload.get("segments") or []:
            if not isinstance(segment, dict):
                continue
            segment_context = {
                "chunk_index": chunk.get("chunk_index"),
                "subchunk_index": chunk.get("subchunk_index"),
                "retry_mode": chunk.get("retry_mode"),
            }
            raw_segments.append(
                {
                    **{key: value for key, value in segment_context.items() if value is not None},
                    **segment,
                }
            )
    if not raw_chunks:
        return None
    return {
        "chunked": True,
        "chunk_count": len(raw_chunks),
        "segments": raw_segments,
        "chunks": raw_chunks,
    }


def _strip_transcript_raw_payload(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    result = dict(value)
    result.pop("raw_payload", None)
    for key in ("subtitle_extraction", "narration_extraction"):
        nested = result.get(key)
        if isinstance(nested, dict):
            cleaned = dict(nested)
            cleaned.pop("raw_payload", None)
            cleaned_chunks = _strip_trace_chunk_raw_payloads(cleaned.get("chunks"))
            if cleaned_chunks is not None:
                cleaned["chunks"] = cleaned_chunks
            result[key] = cleaned
    cleaned_chunks = _strip_trace_chunk_raw_payloads(result.get("chunks"))
    if cleaned_chunks is not None:
        result["chunks"] = cleaned_chunks
    return result


def _strip_trace_chunk_raw_payloads(chunks: Any) -> Any:
    if not isinstance(chunks, list):
        return chunks
    cleaned_chunks = []
    for chunk in chunks:
        if not isinstance(chunk, dict):
            cleaned_chunks.append(chunk)
            continue
        cleaned = dict(chunk)
        cleaned.pop("raw_payload", None)
        cleaned_chunks.append(cleaned)
    return cleaned_chunks


def _is_transcript_compact_retry_eligible(exc: BaseException) -> bool:
    return is_transcript_compact_retry_eligible(
        exc,
        analysis_response_error_type=GeminiDirectAnalysisResponseError,
    )


def _benchmark_analysis_thinking_budget() -> int | None:
    value = int(settings.benchmark_analysis_thinking_budget or 0)
    if value <= 0:
        return None
    return value


def _benchmark_analysis_thinking_config(model_name: str) -> tuple[types.ThinkingConfig | None, dict[str, Any]]:
    if _is_gemini_3_model(model_name):
        level = _benchmark_analysis_thinking_level()
        if not level:
            return None, {"thinking_level": None, "thinking_budget": None}
        return types.ThinkingConfig(thinking_level=level), {
            "thinking_level": level,
            "thinking_budget": None,
        }

    thinking_budget = _benchmark_analysis_thinking_budget()
    return (
        types.ThinkingConfig(thinking_budget=thinking_budget)
        if thinking_budget is not None
        else None,
        {"thinking_level": None, "thinking_budget": thinking_budget},
    )


def _benchmark_analysis_thinking_level() -> str | None:
    value = str(getattr(settings, "benchmark_analysis_thinking_level", "") or "").strip().lower()
    if not value:
        return None
    allowed = {"minimal", "low", "medium", "high"}
    if value in allowed:
        return value
    logger.warning(
        f"[GeminiDirectBenchmarkAnalysisEngine] invalid BENCHMARK_ANALYSIS_THINKING_LEVEL={value}; falling back to low"
    )
    return "low"


def _is_gemini_3_model(model_name: str) -> bool:
    normalized = str(model_name or "").strip().lower()
    if normalized.startswith("models/"):
        normalized = normalized.removeprefix("models/")
    return normalized.startswith("gemini-3")


def _json_error_diagnostics(raw_text: str, error: JSONDecodeError) -> dict[str, Any]:
    return {
        "line": error.lineno,
        "column": error.colno,
        "position": error.pos,
        "open_braces": raw_text.count("{"),
        "close_braces": raw_text.count("}"),
        "open_brackets": raw_text.count("["),
        "close_brackets": raw_text.count("]"),
        "near_error": _preview_text(raw_text[max(0, error.pos - 160): error.pos + 160]),
    }


def _preview_text(text: Any, *, limit: int = 500) -> str:
    return str(text or "").replace("\n", "\\n").replace("\r", "\\r")[:limit]


def _json_log_payload(payload: dict[str, Any]) -> str:
    if not payload:
        return "{}"
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _stage_timing(
    *,
    name: str,
    display_name: str,
    started_at: float,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "name": name,
        "display_name": display_name,
        "status": "success",
        "latency_ms": round((time.perf_counter() - started_at) * 1000, 2),
        "phase": "benchmark",
        "capability": "video_analysis",
        "comparison_axis": "direct_multimodal",
        "comparison_lane": "gemini",
        "required": True,
    }
    if metadata:
        payload["metadata"] = metadata
    return payload


def _file_state_name(file: Any) -> str:
    state = getattr(file, "state", "") or ""
    return str(getattr(state, "name", state) or "").upper()
