from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Any

from google.genai import types

from src.platform.benchmark.engines.base import BenchmarkAnalysisEngineContext
from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate, GeminiVideoPartFactory
from src.platform.benchmark.prompts.gemini_narration_extraction_prompt import (
    GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA,
    build_gemini_benchmark_narration_chunk_prompt,
    build_gemini_benchmark_narration_compact_retry_prompt,
    build_gemini_benchmark_narration_extraction_prompt,
)
from src.platform.benchmark.prompts.gemini_subtitle_ocr_extraction_prompt import (
    GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT,
    GEMINI_BENCHMARK_SUBTITLE_OCR_RESPONSE_SCHEMA,
    build_gemini_benchmark_subtitle_ocr_chunk_prompt,
    build_gemini_benchmark_subtitle_ocr_compact_retry_prompt,
)
from src.platform.benchmark.prompts.gemini_transcript_boundary_prompt import (
    GEMINI_TRANSCRIPT_BOUNDARY_RESPONSE_SCHEMA,
    build_gemini_transcript_boundary_prompt,
)
from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.platform.benchmark.speech_transcription import (
    BenchmarkSpeechTranscriptionError,
    is_faster_whisper_enabled,
    transcribe_benchmark_speech_with_faster_whisper,
)
from src.platform.benchmark.transcript_chunk_boundaries import (
    boundary_candidate_for_selection,
    build_chunk_ranges_from_boundaries,
    build_transcript_boundary_candidates,
    fallback_transcript_boundary,
    previous_tail_from_chunk_payload,
    safe_cut_for_boundary,
)
from src.platform.benchmark.transcript_chunk_inputs import TranscriptChunkInputBuilder
from src.platform.benchmark.transcript_extraction import (
    merge_benchmark_transcript_chunks,
    merge_speech_transcript_with_screen_text,
    normalize_benchmark_transcript_payload,
)
from src.platform.benchmark.transcript_resume_planner import (
    TranscriptRetryRange,
    build_retry_subranges,
    order_retry_ranges,
)
from src.platform.benchmark.workflow_logging import log_benchmark_workflow
from src.platform.observability.ai_events import emit_gemini_observability_event_sync
from src.utils.runtime_logger import logger
from src.utils.settings import settings


class GeminiBenchmarkTranscriptExtractionRunner:
    def __init__(
        self,
        *,
        create_client: Callable[[], Any],
        close_client: Callable[[Any], None],
        parse_response_payload: Callable[[Any], dict[str, Any]],
        emit_progress: Callable[
            [
                BenchmarkAnalysisEngineContext,
            ],
            None,
        ],
        analysis_response_error_type: type[BaseException],
    ) -> None:
        self._create_client = create_client
        self._close_client = close_client
        self._parse_response_payload = parse_response_payload
        self._emit_progress = emit_progress
        self._analysis_response_error_type = analysis_response_error_type

    def probe_speech_with_faster_whisper(
        self,
        *,
        prepared_source: PreparedBenchmarkSource,
        source_video_asset: Any = None,
        context: BenchmarkAnalysisEngineContext,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        if not is_faster_whisper_enabled():
            return _skip_speech_probe(
                transcript_payload=None,
                transcript_trace={"enabled": False, "status": "disabled"},
                context=context,
                reason="speech transcription provider is not faster_whisper",
                duration_sec=_duration_sec(prepared_source.duration_sec),
                max_duration_sec=max(0.0, float(settings.benchmark_speech_probe_max_duration_seconds or 0.0)),
                local_path_present=prepared_source.local_path is not None,
            )
        duration_sec = _duration_sec(prepared_source.duration_sec)
        max_duration_sec = max(0.0, float(settings.benchmark_speech_probe_max_duration_seconds or 0.0))
        speech_path = getattr(source_video_asset, "local_path", None) or prepared_source.local_path
        if max_duration_sec <= 0.0:
            return _skip_speech_probe(
                transcript_payload=None,
                transcript_trace={"enabled": True, "provider": "faster_whisper"},
                context=context,
                reason="speech probe is disabled",
                duration_sec=duration_sec,
                max_duration_sec=max_duration_sec,
                local_path_present=speech_path is not None,
            )
        if duration_sec is None or duration_sec > max_duration_sec or speech_path is None:
            reason = "source duration is unavailable" if duration_sec is None else (
                "source duration exceeds speech probe limit"
                if duration_sec > max_duration_sec
                else "local video source is unavailable"
            )
            return _skip_speech_probe(
                transcript_payload=None,
                transcript_trace={"enabled": True, "provider": "faster_whisper"},
                context=context,
                reason=reason,
                duration_sec=duration_sec,
                max_duration_sec=max_duration_sec,
                local_path_present=speech_path is not None,
            )

        self._emit_progress(
            context,
            stage="speech_probe",
            stage_label="영상의 음성 흐름을 먼저 확인하고 있습니다.",
            stage_index=3,
            percent=30,
        )
        log_benchmark_workflow(
            logger,
            message="faster-whisper 음성 신호 탐지 실행",
            step="speech_probe_generate_start",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            duration_sec=duration_sec,
            max_duration_sec=max_duration_sec,
        )
        try:
            speech_payload, speech_trace = transcribe_benchmark_speech_with_faster_whisper(speech_path)
            faster_whisper_segments = [
                dict(segment)
                for segment in (speech_trace.get("faster_whisper_segments") or speech_payload.get("segments") or [])
                if isinstance(segment, dict)
            ]
            route_metrics = _speech_probe_route_metrics(
                duration_sec=duration_sec,
                segments=faster_whisper_segments,
            )
            route = route_metrics["pipeline_route"]
            log_benchmark_workflow(
                logger,
                message="나레이션 영상으로 판단" if route == "mixed_narration_subtitle" else "자막 중심 영상으로 판단",
                step="speech_probe_route_decision",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                pipeline_route=route,
                route_decision=route,
                speech_unit_count=route_metrics["speech_unit_count"],
                speech_unit_threshold=route_metrics["speech_unit_threshold"],
                speech_units_per_10_sec=route_metrics["speech_units_per_10_sec"],
                speech_units_per_10_sec_threshold=route_metrics["speech_units_per_10_sec_threshold"],
                speech_end_ratio=route_metrics["speech_end_ratio"],
                speech_end_ratio_threshold=route_metrics["speech_end_ratio_threshold"],
                speech_avg_sec_per_unit=route_metrics["speech_avg_sec_per_unit"],
                speech_avg_sec_per_unit_threshold=route_metrics["speech_avg_sec_per_unit_threshold"],
                speech_tail_reached=route_metrics["speech_tail_reached"],
                speech_tail_gap_sec=route_metrics["speech_tail_gap_sec"],
                speech_route_reason=route_metrics["speech_route_reason"],
            )
            return speech_payload, {
                **speech_trace,
                **route_metrics,
                "faster_whisper_segment_count": route_metrics["speech_unit_count"],
                "faster_whisper_segments": faster_whisper_segments,
                "source_local_path": str(speech_path),
            }
        except BenchmarkSpeechTranscriptionError as exc:
            logger.warning(
                "[GeminiDirectBenchmarkAnalysisEngine] faster-whisper speech probe failed "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"type={type(exc).__name__} detail={exc}"
            )
            return None, {
                "enabled": True,
                "provider": "faster_whisper",
                "status": "failed",
                "reason": str(exc),
                "pipeline_route": "subtitle_dominant",
                "speech_unit_count": 0,
                "speech_unit_threshold": benchmark_speech_probe_unit_threshold(),
            }

    def extract_subtitle_ocr_with_timeout(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
        prepared_source: PreparedBenchmarkSource | None = None,
        duration_sec: float | None = None,
        clip_dir_name: str = "transcript_clips_subtitle",
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        transcript_model_name = benchmark_transcript_model_name(model_name)
        started_at = time.perf_counter()
        timeout_seconds = max(1.0, float(settings.benchmark_transcript_extraction_timeout_seconds or 45.0))
        chunk_builder = TranscriptChunkInputBuilder()
        chunk_ranges = chunk_builder.chunk_ranges(duration_sec)
        if len(chunk_ranges) > 1:
            payload, trace = self._extract_chunked_transcript(
                model_name=transcript_model_name,
                context=context,
                video_input=video_input,
                prepared_source=prepared_source,
                chunk_builder=chunk_builder,
                started_at=started_at,
                timeout_seconds=timeout_seconds,
                duration_sec=duration_sec,
                chunk_ranges=chunk_ranges,
                clip_dir_name=clip_dir_name,
                prompt_builder=build_gemini_benchmark_subtitle_ocr_chunk_prompt,
                compact_prompt_builder=build_gemini_benchmark_subtitle_ocr_compact_retry_prompt,
                response_schema=GEMINI_BENCHMARK_SUBTITLE_OCR_RESPONSE_SCHEMA,
                prompt_name="benchmark_subtitle_ocr_extraction_chunk",
                mode="benchmark_subtitle_ocr_extraction_chunk",
                progress_stage="subtitle_chunk_extraction",
                progress_complete_stage="subtitle_chunk_extracted",
                progress_stage_label="화면 자막만 구간별로 추출하고 있습니다.",
                progress_complete_stage_label="화면 자막 구간 추출을 완료했습니다.",
            )
            return payload, {
                **trace,
                "mode": "benchmark_subtitle_ocr_extraction",
            }
        return self._extract_single_transcript_payload(
            model_name=transcript_model_name,
            video_part=video_part,
            context=context,
            video_input=video_input,
            prompt_text=GEMINI_BENCHMARK_SUBTITLE_OCR_EXTRACTION_PROMPT,
            response_schema=GEMINI_BENCHMARK_SUBTITLE_OCR_RESPONSE_SCHEMA,
            prompt_name="benchmark_subtitle_ocr_extraction",
            mode="benchmark_subtitle_ocr_extraction",
            stage="subtitle_extraction",
            stage_label="화면 자막만 분리해서 추출하고 있습니다.",
            percent=35,
        )

    def extract_narration_with_timeout(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
        speech_payload: dict[str, Any] | None,
        speech_trace: dict[str, Any] | None,
        prepared_source: PreparedBenchmarkSource | None = None,
        duration_sec: float | None = None,
        clip_dir_name: str = "transcript_clips_narration",
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        transcript_model_name = benchmark_transcript_model_name(model_name)
        started_at = time.perf_counter()
        timeout_seconds = max(1.0, float(settings.benchmark_transcript_extraction_timeout_seconds or 45.0))
        chunk_builder = TranscriptChunkInputBuilder()
        chunk_ranges = chunk_builder.chunk_ranges(duration_sec)
        boundary_selection_trace: dict[str, Any] | None = None
        if len(chunk_ranges) > 1:
            chunk_ranges, boundary_selection_trace = self._select_narration_chunk_boundaries(
                model_name=transcript_model_name,
                video_part=video_part,
                speech_trace=speech_trace,
                duration_sec=duration_sec,
                chunk_ranges=chunk_ranges,
            )
            payload, trace = self._extract_chunked_transcript(
                model_name=transcript_model_name,
                context=context,
                video_input=video_input,
                prepared_source=prepared_source,
                chunk_builder=chunk_builder,
                started_at=started_at,
                timeout_seconds=timeout_seconds,
                duration_sec=duration_sec,
                chunk_ranges=chunk_ranges,
                clip_dir_name=clip_dir_name,
                prompt_builder=lambda **kwargs: build_gemini_benchmark_narration_chunk_prompt(
                    speech_payload=speech_payload,
                    speech_trace=speech_trace,
                    **kwargs,
                ),
                compact_prompt_builder=lambda **kwargs: build_gemini_benchmark_narration_compact_retry_prompt(
                    speech_payload=speech_payload,
                    speech_trace=speech_trace,
                    **kwargs,
                ),
                response_schema=GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA,
                prompt_name="benchmark_narration_extraction_chunk",
                mode="benchmark_narration_extraction_chunk",
                progress_stage="narration_chunk_extraction",
                progress_complete_stage="narration_chunk_extracted",
                progress_stage_label="나레이션 문장을 구간별로 추출하고 있습니다.",
                progress_complete_stage_label="나레이션 구간 추출을 완료했습니다.",
                use_previous_narration_tail_context=True,
            )
            return payload, {
                **trace,
                "mode": "benchmark_narration_extraction",
                **({"boundary_selection": boundary_selection_trace} if boundary_selection_trace else {}),
            }
        prompt_text = build_gemini_benchmark_narration_extraction_prompt(
            speech_payload=speech_payload,
            speech_trace=speech_trace,
        )
        return self._extract_single_transcript_payload(
            model_name=transcript_model_name,
            video_part=video_part,
            context=context,
            video_input=video_input,
            prompt_text=prompt_text,
            response_schema=GEMINI_BENCHMARK_NARRATION_RESPONSE_SCHEMA,
            prompt_name="benchmark_narration_extraction",
            mode="benchmark_narration_extraction",
            stage="narration_extraction",
            stage_label="나레이션 문장을 추출하고 있습니다.",
            percent=40,
        )

    def _extract_single_transcript_payload(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
        prompt_text: str,
        response_schema: dict[str, Any],
        prompt_name: str,
        mode: str,
        stage: str,
        stage_label: str,
        percent: int,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        started_at = time.perf_counter()
        timeout_seconds = max(1.0, float(settings.benchmark_transcript_extraction_timeout_seconds or 45.0))
        self._emit_progress(
            context,
            stage=stage,
            stage_label=stage_label,
            stage_index=4,
            percent=percent,
        )
        log_benchmark_workflow(
            logger,
            message="단일 구간 transcript 추출 실행",
            step=f"{mode}_single_start",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            transcript_mode=mode,
            input_method=video_input.method,
            model=model_name,
            timeout_seconds=timeout_seconds,
        )
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=mode.replace("_", "-"))
        future = executor.submit(
            self._generate_transcript_extraction_response,
            model_name=model_name,
            video_part=video_part,
            prompt_text=prompt_text,
            response_schema=response_schema,
        )
        try:
            response = future.result(timeout=timeout_seconds)
            raw_payload = self._parse_response_payload(response)
            payload = normalize_benchmark_transcript_payload(raw_payload)
            trace = {
                "enabled": True,
                "status": "success",
                "mode": mode,
                "model": model_name,
                "raw_payload": raw_payload,
                "response_char_count": len(str(getattr(response, "text", "") or "")),
                "finish_reason": finish_reason(response),
                "latency_ms": int((time.perf_counter() - started_at) * 1000),
                "segment_count": len(payload.get("segments") or []),
                **usage_payload(response),
            }
            log_benchmark_workflow(
                logger,
                message="단일 구간 transcript 추출 완료",
                step=f"{mode}_single_complete",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                transcript_mode=mode,
                status="success",
                segment_count=len(payload.get("segments") or []),
                finish_reason=finish_reason(response),
                latency_ms=trace["latency_ms"],
            )
            emit_gemini_observability_event_sync(
                event_name="llm:call_complete",
                model_name=model_name,
                model_route="benchmark",
                prompt_name=prompt_name,
                usage_metadata=getattr(response, "usage_metadata", None),
                latency_ms=int(trace["latency_ms"]),
                finish_reason=finish_reason(response),
                validation_status="passed",
                payload_summary={
                    "mode": mode,
                    "project_id": context.project_id,
                    "benchmark_submission_id": context.benchmark_submission_id,
                    "source_platform": context.platform_type,
                    "input_method": video_input.method,
                    "segment_count": len(payload.get("segments") or []),
                },
            )
            return payload, trace
        except FutureTimeoutError as exc:
            future.cancel()
            return None, self._record_transcript_extraction_failure(
                exc,
                context=context,
                model_name=model_name,
                video_input=video_input,
                started_at=started_at,
                status="timeout",
                timeout_seconds=timeout_seconds,
            )
        except Exception as exc:
            return None, self._record_transcript_extraction_failure(
                exc,
                context=context,
                model_name=model_name,
                video_input=video_input,
                started_at=started_at,
                status=transcript_failure_status(exc),
                timeout_seconds=timeout_seconds,
            )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def extract_with_timeout(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
        generation_started_at: float,
        prepared_source: PreparedBenchmarkSource | None = None,
        duration_sec: float | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        raise RuntimeError(
            "Legacy integrated transcript extraction is disabled. "
            "Use extract_subtitle_ocr_with_timeout and extract_narration_with_timeout."
        )

    def replace_speech_transcript_with_faster_whisper(
        self,
        *,
        transcript_payload: dict[str, Any] | None,
        transcript_trace: dict[str, Any],
        prepared_source: PreparedBenchmarkSource,
        context: BenchmarkAnalysisEngineContext,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        if not is_faster_whisper_enabled():
            logger.info(
                "[GeminiDirectBenchmarkAnalysisEngine] faster-whisper 음성 추출 스킵 "
                f"project_id={context.project_id} "
                f"benchmark_submission_id={context.benchmark_submission_id} "
                f"reason=speech transcription provider is not faster_whisper "
                f"provider={settings.benchmark_speech_transcription_provider!r}"
            )
            return transcript_payload, transcript_trace
        duration_sec = _duration_sec(prepared_source.duration_sec)
        max_duration_sec = max(0.0, float(settings.benchmark_short_video_speech_transcription_max_seconds or 0.0))
        local_path_present = prepared_source.local_path is not None
        logger.info(
            "[GeminiDirectBenchmarkAnalysisEngine] faster-whisper 짧은 영상 음성 확인 조건 확인 "
            f"project_id={context.project_id} "
            f"benchmark_submission_id={context.benchmark_submission_id} "
            f"duration_sec={duration_sec} "
            f"max_duration_sec={max_duration_sec} "
            f"local_path_present={local_path_present}"
        )
        if max_duration_sec <= 0.0:
            return _skip_faster_whisper(
                transcript_payload=transcript_payload,
                transcript_trace=transcript_trace,
                context=context,
                reason="short video speech transcription is disabled",
                duration_sec=duration_sec,
                max_duration_sec=max_duration_sec,
                local_path_present=local_path_present,
            )
        if duration_sec is None:
            return _skip_faster_whisper(
                transcript_payload=transcript_payload,
                transcript_trace=transcript_trace,
                context=context,
                reason="source duration is unavailable",
                duration_sec=duration_sec,
                max_duration_sec=max_duration_sec,
                local_path_present=local_path_present,
            )
        if duration_sec > max_duration_sec:
            return _skip_faster_whisper(
                transcript_payload=transcript_payload,
                transcript_trace=transcript_trace,
                context=context,
                reason="source duration exceeds short video speech transcription limit",
                duration_sec=duration_sec,
                max_duration_sec=max_duration_sec,
                local_path_present=local_path_present,
            )
        if prepared_source.local_path is None:
            return _skip_faster_whisper(
                transcript_payload=transcript_payload,
                transcript_trace=transcript_trace,
                context=context,
                reason="local video source is unavailable",
                duration_sec=duration_sec,
                max_duration_sec=max_duration_sec,
                local_path_present=local_path_present,
            )

        self._emit_progress(
            context,
            stage="speech_transcription_started",
            stage_label="실제 들리는 나레이션을 음성 인식으로 확인하고 있습니다.",
            stage_index=7,
            percent=42,
        )
        try:
            logger.info(
                "[GeminiDirectBenchmarkAnalysisEngine] faster-whisper 음성 추출 시작 "
                f"project_id={context.project_id} "
                f"benchmark_submission_id={context.benchmark_submission_id} "
                f"duration_sec={duration_sec} "
                f"local_path={prepared_source.local_path}"
            )
            speech_payload, speech_trace = transcribe_benchmark_speech_with_faster_whisper(prepared_source.local_path)
            merged_payload = merge_speech_transcript_with_screen_text(
                screen_text_payload=transcript_payload,
                speech_payload=speech_payload,
            )
            self._emit_progress(
                context,
                stage="speech_transcription_completed",
                stage_label="나레이션 음성 확인을 마무리했습니다.",
                stage_index=7,
                percent=45,
            )
            return merged_payload, {
                **transcript_trace,
                "speech_transcription": {
                    **speech_trace,
                    "duration_sec": duration_sec,
                    "max_duration_sec": max_duration_sec,
                },
                "speech_source": "gemini",
                "speech_confirmation_source": "faster_whisper",
            }
        except BenchmarkSpeechTranscriptionError as exc:
            logger.warning(
                "[GeminiDirectBenchmarkAnalysisEngine] faster-whisper 음성 추출 실패, Gemini transcript 유지 "
                f"project_id={context.project_id} "
                f"benchmark_submission_id={context.benchmark_submission_id} "
                f"type={type(exc).__name__} detail={exc}"
            )
            return transcript_payload, {
                **transcript_trace,
                "speech_transcription": {
                    "enabled": True,
                    "provider": "faster_whisper",
                    "status": "failed",
                    "reason": str(exc),
                },
            }

    def is_compact_retry_eligible(self, exc: BaseException) -> bool:
        if not isinstance(exc, self._analysis_response_error_type):
            return False
        return transcript_failure_status(exc) == "max_tokens"

    def _extract_chunked_transcript(
        self,
        *,
        model_name: str,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
        prepared_source: PreparedBenchmarkSource | None,
        chunk_builder: TranscriptChunkInputBuilder,
        started_at: float,
        timeout_seconds: float,
        duration_sec: float | None,
        chunk_ranges: list[tuple[float, float]],
        clip_dir_name: str = "transcript_clips",
        prompt_builder: Callable[..., str] | None = None,
        compact_prompt_builder: Callable[..., str] | None = None,
        response_schema: dict[str, Any] | None = None,
        prompt_name: str = "gemini_benchmark_transcript_extraction_chunk",
        mode: str = "gemini_benchmark_transcript_extraction_chunk",
        progress_stage: str = "transcript_chunk_extraction",
        progress_complete_stage: str = "transcript_chunk_extracted",
        progress_stage_label: str = "자막과 대사 흐름을 구간별로 추출하고 있습니다.",
        progress_complete_stage_label: str = "자막과 대사 흐름 구간 추출을 완료했습니다.",
        use_previous_narration_tail_context: bool = False,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        prompt_builder = _require_transcript_prompt_builder(prompt_builder, mode=mode)
        compact_prompt_builder = _require_transcript_prompt_builder(compact_prompt_builder, mode=mode)
        response_schema = _require_transcript_response_schema(response_schema, mode=mode)
        chunks: list[dict[str, Any]] = []
        failed_chunks: list[dict[str, Any]] = []
        chunk_traces: list[dict[str, Any]] = []
        retry_max_attempts = max(1, int(settings.benchmark_transcript_extraction_chunk_retry_max_attempts or 1))
        previous_narration_tail: dict[str, Any] | None = None
        chunk_input_plan = chunk_builder.build(
            prepared_source=prepared_source,
            fallback_video_input=video_input,
            chunk_ranges=chunk_ranges,
            duration_sec=duration_sec,
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            clip_dir_name=clip_dir_name,
        )
        chunk_count = max(1, len(chunk_input_plan.inputs))

        try:
            for chunk_input in chunk_input_plan.inputs:
                chunk_index = chunk_input.index
                chunk_start = chunk_input.start_time_sec
                chunk_end = chunk_input.end_time_sec
                chunk_video_part = GeminiVideoPartFactory().build(video_input=chunk_input.video_input)
                self._emit_progress(
                    context,
                    stage=progress_stage,
                    stage_label=f"{progress_stage_label} ({chunk_index}/{chunk_count})",
                    stage_index=7,
                    percent=transcript_chunk_progress_percent(chunk_index - 1, chunk_count),
                )
                attempt = 1
                while attempt <= retry_max_attempts:
                    chunk_started_at = time.perf_counter()
                    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gemini-transcript-chunk")
                    future = executor.submit(
                        self._generate_transcript_extraction_response,
                        model_name=model_name,
                        video_part=chunk_video_part,
                        prompt_text=prompt_builder(
                            start_time_sec=chunk_input.prompt_start_time_sec,
                            end_time_sec=chunk_input.prompt_end_time_sec,
                            local_clip=chunk_input.clipped,
                            original_start_time_sec=chunk_start,
                            original_end_time_sec=chunk_end,
                            **(
                                {"previous_narration_tail": previous_narration_tail}
                                if use_previous_narration_tail_context
                                else {}
                            ),
                        ),
                        response_schema=response_schema,
                    )
                    try:
                        transcript_response = future.result(timeout=timeout_seconds)
                        raw_payload = self._parse_response_payload(transcript_response)
                        transcript_payload = normalize_benchmark_transcript_payload(raw_payload)
                        chunk_trace = {
                            "chunk_index": chunk_index,
                            "start_time_sec": round(chunk_start, 3),
                            "end_time_sec": round(chunk_end, 3),
                            "status": "success",
                            "attempt": attempt,
                            "input_method": chunk_input.video_input.method,
                            "clipped": chunk_input.clipped,
                            "raw_payload": raw_payload,
                            "segment_count": len(transcript_payload.get("segments") or []),
                            "response_char_count": len(str(getattr(transcript_response, "text", "") or "")),
                            "finish_reason": finish_reason(transcript_response),
                            "latency_ms": int((time.perf_counter() - chunk_started_at) * 1000),
                            **(
                                {
                                    "previous_tail_context_used": bool(previous_narration_tail),
                                    "previous_narration_tail_text": str(
                                        (previous_narration_tail or {}).get("text") or ""
                                    ),
                                }
                                if use_previous_narration_tail_context
                                else {}
                            ),
                            **usage_payload(transcript_response),
                        }
                        chunks.append(
                            {
                                "chunk_index": chunk_index,
                                "start_time_sec": chunk_start,
                                "end_time_sec": chunk_end,
                                "payload": transcript_payload,
                                "input_method": chunk_input.video_input.method,
                                "clipped": chunk_input.clipped,
                            }
                        )
                        if use_previous_narration_tail_context:
                            previous_narration_tail = previous_tail_from_chunk_payload(transcript_payload)
                        chunk_traces.append(chunk_trace)
                        self._emit_chunk_observability(
                            model_name=model_name,
                            context=context,
                            chunk_trace=chunk_trace,
                            chunk_input=chunk_input,
                            transcript_response=transcript_response,
                            prompt_name=prompt_name,
                            mode=mode,
                        )
                        self._emit_progress(
                            context,
                            stage=progress_complete_stage,
                            stage_label=f"{progress_complete_stage_label} ({chunk_index}/{chunk_count})",
                            stage_index=7,
                            percent=transcript_chunk_progress_percent(chunk_index, chunk_count),
                        )
                        break
                    except FutureTimeoutError as exc:
                        future.cancel()
                        chunk_trace = transcript_chunk_failure_trace(
                            exc,
                            chunk_index=chunk_index,
                            chunk_start=chunk_start,
                            chunk_end=chunk_end,
                            attempt=attempt,
                            status="timeout",
                            started_at=chunk_started_at,
                        )
                        chunk_traces.append(chunk_trace)
                        if attempt >= retry_max_attempts:
                            failed_chunks.append(chunk_trace)
                        else:
                            logger.warning(
                                "[GeminiDirectBenchmarkAnalysisEngine] transcript chunk timeout; retrying "
                                f"project_id={context.project_id} "
                                f"benchmark_submission_id={context.benchmark_submission_id} "
                                f"chunk_index={chunk_index} attempt={attempt}/{retry_max_attempts}"
                            )
                    except Exception as exc:
                        chunk_trace = transcript_chunk_failure_trace(
                            exc,
                            chunk_index=chunk_index,
                            chunk_start=chunk_start,
                            chunk_end=chunk_end,
                            attempt=attempt,
                            status=transcript_failure_status(exc),
                            started_at=chunk_started_at,
                        )
                        chunk_trace["input_method"] = chunk_input.video_input.method
                        chunk_trace["clipped"] = chunk_input.clipped
                        chunk_traces.append(chunk_trace)
                        if self.is_compact_retry_eligible(exc):
                            subrange_retry = self._try_subrange_transcript_chunk_retry(
                                model_name=model_name,
                                chunk_builder=chunk_builder,
                                prepared_source=prepared_source,
                                context=context,
                                fallback_video_input=video_input,
                                chunk_index=chunk_index,
                                chunk_count=chunk_count,
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                                duration_sec=duration_sec,
                                timeout_seconds=timeout_seconds,
                                failure_exc=exc,
                                clip_dir_name=clip_dir_name,
                                prompt_builder=prompt_builder,
                                compact_prompt_builder=compact_prompt_builder,
                                response_schema=response_schema,
                                prompt_name=f"{prompt_name}_subrange_retry",
                                mode=f"{mode}_subrange_retry",
                            )
                            if subrange_retry is not None:
                                chunks.extend(subrange_retry["chunks"])
                                chunk_traces.extend(subrange_retry["traces"])
                                failed_chunks.extend(subrange_retry["failed_chunks"])
                                break
                            compact_chunk = self._try_compact_transcript_chunk_retry(
                                model_name=model_name,
                                video_part=chunk_video_part,
                                context=context,
                                video_input=chunk_input.video_input,
                                chunk_index=chunk_index,
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                                timeout_seconds=timeout_seconds,
                                failure_exc=exc,
                                compact_prompt_builder=compact_prompt_builder,
                                response_schema=response_schema,
                                prompt_name=f"{prompt_name}_compact_retry",
                                mode=f"{mode}_compact_retry",
                                progress_percent=transcript_chunk_retry_progress_percent(chunk_index, chunk_count),
                            )
                            if compact_chunk is not None:
                                chunks.append(compact_chunk["chunk"])
                                chunk_traces.append(compact_chunk["trace"])
                                break
                            failed_chunks.append(chunk_trace)
                            logger.warning(
                                "[GeminiDirectBenchmarkAnalysisEngine] transcript chunk max_tokens retry failed; "
                                "continuing "
                                f"project_id={context.project_id} "
                                f"benchmark_submission_id={context.benchmark_submission_id} "
                                f"chunk_index={chunk_index} status={chunk_trace['status']} "
                                f"type={type(exc).__name__} detail={exc}"
                            )
                            break
                        if attempt >= retry_max_attempts:
                            failed_chunks.append(chunk_trace)
                            logger.warning(
                                "[GeminiDirectBenchmarkAnalysisEngine] transcript chunk extraction failed; continuing "
                                f"project_id={context.project_id} "
                                f"benchmark_submission_id={context.benchmark_submission_id} "
                                f"chunk_index={chunk_index} status={chunk_trace['status']} "
                                f"type={type(exc).__name__} detail={exc}"
                            )
                        else:
                            logger.warning(
                                "[GeminiDirectBenchmarkAnalysisEngine] transcript chunk extraction failed; retrying "
                                f"project_id={context.project_id} "
                                f"benchmark_submission_id={context.benchmark_submission_id} "
                                f"chunk_index={chunk_index} attempt={attempt}/{retry_max_attempts} "
                                f"type={type(exc).__name__} detail={exc}"
                            )
                    finally:
                        executor.shutdown(wait=False, cancel_futures=True)
                    attempt += 1
        finally:
            chunk_input_plan.cleanup()

        if not chunks:
            return None, {
                "enabled": True,
                "status": "failed",
                "model": model_name,
                "chunked": True,
                "chunk_count": len(chunk_ranges),
                "failed_chunk_count": len(failed_chunks),
                "chunks": chunk_traces,
                "timeout_seconds": timeout_seconds,
                "latency_ms": int((time.perf_counter() - started_at) * 1000),
            }

        merged_payload = merge_benchmark_transcript_chunks(
            chunks,
            duration_sec=duration_sec,
            failed_chunks=failed_chunks,
        )
        status = "partial_success" if failed_chunks else "success"
        transcript_trace = {
            "enabled": True,
            "status": status,
            "model": model_name,
            "chunked": True,
            "chunk_count": len(chunk_ranges),
            "successful_chunk_count": len(chunks),
            "failed_chunk_count": len(failed_chunks),
            "clip_chunked": any(bool(chunk.get("clipped")) for chunk in chunks),
            "segment_count": len(merged_payload.get("segments") or []),
            "coverage_report": merged_payload.get("coverage_report") or {},
            "chunks": chunk_traces,
            "timeout_seconds": timeout_seconds,
            "latency_ms": int((time.perf_counter() - started_at) * 1000),
        }
        logger.info(
            "[GeminiDirectBenchmarkAnalysisEngine] transcript chunk extraction complete "
            f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
            f"status={status} chunk_count={len(chunk_ranges)} "
            f"successful_chunk_count={len(chunks)} failed_chunk_count={len(failed_chunks)} "
            f"segment_count={transcript_trace['segment_count']}"
        )
        log_benchmark_workflow(
            logger,
            message="구간별 transcript 추출 완료",
            step=f"{mode}_chunk_complete",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            transcript_mode=mode,
            status=status,
            chunk_count=len(chunk_ranges),
            successful_chunk_count=len(chunks),
            failed_chunk_count=len(failed_chunks),
            segment_count=transcript_trace["segment_count"],
        )
        return merged_payload, transcript_trace

    def _select_narration_chunk_boundaries(
        self,
        *,
        model_name: str,
        video_part: Any,
        speech_trace: dict[str, Any] | None,
        duration_sec: float | None,
        chunk_ranges: list[tuple[float, float]],
    ) -> tuple[list[tuple[float, float]], dict[str, Any]]:
        duration = float(duration_sec or 0.0)
        if duration <= 0.0 or len(chunk_ranges) <= 1:
            return chunk_ranges, {"mode": "not_applicable", "selected_boundaries": []}
        words = [
            dict(segment)
            for segment in (speech_trace or {}).get("faster_whisper_segments") or []
            if isinstance(segment, dict)
        ]
        if not words:
            return chunk_ranges, {"mode": "no_speech_probe_words", "selected_boundaries": []}

        selected_boundaries: list[float] = []
        decisions: list[dict[str, Any]] = []
        for target_sec in [end for _start, end in chunk_ranges[:-1]]:
            candidates = build_transcript_boundary_candidates(words, target_sec=float(target_sec))
            if not candidates:
                selected_boundaries.append(float(target_sec))
                decisions.append(
                    {
                        "target_sec": round(float(target_sec), 3),
                        "status": "fallback_no_candidates",
                        "selected_boundary_sec": round(float(target_sec), 3),
                        "candidate_count": 0,
                    }
                )
                continue

            selected = fallback_transcript_boundary(candidates, target_sec=float(target_sec), hard_end_sec=duration)
            status = "fallback_nearest_candidate"
            try:
                response = self._generate_transcript_extraction_response(
                    model_name=model_name,
                    video_part=video_part,
                    prompt_text=build_gemini_transcript_boundary_prompt(
                        target_sec=float(target_sec),
                        candidates=candidates,
                    ),
                    response_schema=GEMINI_TRANSCRIPT_BOUNDARY_RESPONSE_SCHEMA,
                )
                payload = self._parse_response_payload(response)
                candidate_selected = _optional_float(payload.get("selected_boundary_sec"))
                if candidate_selected is not None and boundary_candidate_for_selection(candidate_selected, candidates):
                    selected = candidate_selected
                    status = "llm_selected"
            except Exception as exc:
                logger.warning(
                    "[GeminiDirectBenchmarkAnalysisEngine] narration chunk boundary chooser failed; using fallback "
                    f"type={type(exc).__name__} detail={exc}"
                )

            safe_cut = safe_cut_for_boundary(candidates, selected_boundary_sec=float(selected), hard_end_sec=duration)
            selected_boundaries.append(float(safe_cut))
            matched_candidate = boundary_candidate_for_selection(float(selected), candidates) or {}
            decisions.append(
                {
                    "target_sec": round(float(target_sec), 3),
                    "status": status,
                    "selected_boundary_sec": round(float(selected), 3),
                    "safe_cut_sec": round(float(safe_cut), 3),
                    **(
                        {"next_speech_start_sec": matched_candidate["next_speech_start_sec"]}
                        if "next_speech_start_sec" in matched_candidate
                        else {}
                    ),
                    **(
                        {"padding_sec": matched_candidate["padding_sec"]}
                        if "padding_sec" in matched_candidate
                        else {}
                    ),
                    "candidate_count": len(candidates),
                }
            )

        ranges = build_chunk_ranges_from_boundaries(duration_sec=duration, selected_boundaries=selected_boundaries)
        return ranges, {
            "mode": "llm_selected_sentence_boundary",
            "selected_boundaries": [round(value, 3) for value in selected_boundaries],
            "chunk_ranges": [{"start_time_sec": start, "end_time_sec": end} for start, end in ranges],
            "decisions": decisions,
        }

    def _try_subrange_transcript_chunk_retry(
        self,
        *,
        model_name: str,
        chunk_builder: TranscriptChunkInputBuilder,
        prepared_source: PreparedBenchmarkSource | None,
        context: BenchmarkAnalysisEngineContext,
        fallback_video_input: GeminiVideoInputCandidate,
        chunk_index: int,
        chunk_count: int,
        chunk_start: float,
        chunk_end: float,
        duration_sec: float | None,
        timeout_seconds: float,
        failure_exc: BaseException,
        clip_dir_name: str = "transcript_clips",
        prompt_builder: Callable[..., str] | None = None,
        compact_prompt_builder: Callable[..., str] | None = None,
        response_schema: dict[str, Any] | None = None,
        prompt_name: str = "gemini_benchmark_transcript_extraction_chunk_subrange_retry",
        mode: str = "gemini_benchmark_transcript_extraction_chunk_subrange_retry",
    ) -> dict[str, Any] | None:
        prompt_builder = _require_transcript_prompt_builder(prompt_builder, mode=mode)
        compact_prompt_builder = _require_transcript_prompt_builder(compact_prompt_builder, mode=mode)
        response_schema = _require_transcript_response_schema(response_schema, mode=mode)
        retry_ranges = order_retry_ranges(
            build_retry_subranges(
                parent_chunk_index=chunk_index,
                start_time_sec=chunk_start,
                end_time_sec=chunk_end,
                retry_depth=1,
                target_subrange_seconds=max(
                    1.0,
                    float(settings.benchmark_transcript_extraction_subrange_retry_seconds or 8.0),
                ),
            )
        )
        if len(retry_ranges) <= 1:
            logger.info(
                "[GeminiDirectBenchmarkAnalysisEngine] transcript subrange retry skipped "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"chunk_index={chunk_index} reason=range_too_small"
            )
            return None

        subrange_input_plan = chunk_builder.build(
            prepared_source=prepared_source,
            fallback_video_input=fallback_video_input,
            chunk_ranges=[(item.start_time_sec, item.end_time_sec) for item in retry_ranges],
            duration_sec=duration_sec,
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            clip_dir_name=f"{clip_dir_name}_retry_{chunk_index:03d}",
        )
        subrange_chunks: list[dict[str, Any]] = []
        subrange_traces: list[dict[str, Any]] = []
        failed_subranges: list[dict[str, Any]] = []
        try:
            for retry_range, subrange_input in zip(retry_ranges, subrange_input_plan.inputs, strict=True):
                progress_percent = transcript_chunk_retry_progress_percent(
                    chunk_index,
                    chunk_count,
                    subchunk_index=retry_range.subchunk_index,
                    subchunk_count=len(retry_ranges),
                )
                self._emit_progress(
                    context,
                    stage="transcript_subrange_retry",
                    stage_label=(
                        "문제가 생긴 구간만 나누어 다시 추출하고 있습니다. "
                        f"({retry_range.subchunk_index}/{len(retry_ranges)})"
                    ),
                    stage_index=7,
                    percent=progress_percent,
                    metadata={
                        "parent_chunk_index": chunk_index,
                        "subchunk_index": retry_range.subchunk_index,
                        "retry_depth": retry_range.retry_depth,
                    },
                )
                subrange_video_part = GeminiVideoPartFactory().build(video_input=subrange_input.video_input)
                subrange_result = self._try_single_transcript_subrange(
                    model_name=model_name,
                    video_part=subrange_video_part,
                    context=context,
                    video_input=subrange_input.video_input,
                    retry_range=retry_range,
                    prompt_start_time_sec=subrange_input.prompt_start_time_sec,
                    prompt_end_time_sec=subrange_input.prompt_end_time_sec,
                    original_start_time_sec=subrange_input.start_time_sec,
                    original_end_time_sec=subrange_input.end_time_sec,
                    timeout_seconds=timeout_seconds,
                    prompt_builder=prompt_builder,
                    response_schema=response_schema,
                    prompt_name=prompt_name,
                    mode=mode,
                )
                if subrange_result is not None:
                    subrange_chunks.append(subrange_result["chunk"])
                    subrange_traces.append(subrange_result["trace"])
                    continue

                compact_chunk = self._try_compact_transcript_chunk_retry(
                    model_name=model_name,
                    video_part=subrange_video_part,
                    context=context,
                    video_input=subrange_input.video_input,
                    chunk_index=chunk_index,
                    chunk_start=retry_range.start_time_sec,
                    chunk_end=retry_range.end_time_sec,
                    timeout_seconds=timeout_seconds,
                    failure_exc=failure_exc,
                    parent_chunk_index=retry_range.parent_chunk_index,
                    subchunk_index=retry_range.subchunk_index,
                    retry_depth=retry_range.retry_depth,
                    parent_start_time_sec=retry_range.parent_start_time_sec,
                    parent_end_time_sec=retry_range.parent_end_time_sec,
                    compact_prompt_builder=compact_prompt_builder,
                    response_schema=response_schema,
                    prompt_name=f"{prompt_name}_compact_retry",
                    mode=f"{mode}_compact_retry",
                    progress_percent=progress_percent,
                )
                if compact_chunk is not None:
                    subrange_chunks.append(compact_chunk["chunk"])
                    subrange_traces.append(compact_chunk["trace"])
                    continue

                failed_trace = {
                    "chunk_index": chunk_index,
                    "parent_chunk_index": retry_range.parent_chunk_index,
                    "subchunk_index": retry_range.subchunk_index,
                    "retry_depth": retry_range.retry_depth,
                    "start_time_sec": retry_range.start_time_sec,
                    "end_time_sec": retry_range.end_time_sec,
                    "parent_start_time_sec": retry_range.parent_start_time_sec,
                    "parent_end_time_sec": retry_range.parent_end_time_sec,
                    "status": "max_tokens",
                    "retry_mode": "subrange",
                    "reason": str(failure_exc)[:240],
                }
                failed_subranges.append(failed_trace)
                subrange_traces.append(failed_trace)
        finally:
            subrange_input_plan.cleanup()

        if not subrange_chunks:
            return None

        logger.info(
            "[GeminiDirectBenchmarkAnalysisEngine] transcript subrange retry complete "
            f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
            f"chunk_index={chunk_index} successful_subrange_count={len(subrange_chunks)} "
            f"failed_subrange_count={len(failed_subranges)}"
        )
        return {
            "chunks": subrange_chunks,
            "traces": subrange_traces,
            "failed_chunks": failed_subranges,
        }

    def _try_single_transcript_subrange(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
        retry_range: TranscriptRetryRange,
        prompt_start_time_sec: float,
        prompt_end_time_sec: float,
        original_start_time_sec: float,
        original_end_time_sec: float,
        timeout_seconds: float,
        prompt_builder: Callable[..., str] | None = None,
        response_schema: dict[str, Any] | None = None,
        prompt_name: str = "gemini_benchmark_transcript_extraction_chunk_subrange_retry",
        mode: str = "gemini_benchmark_transcript_extraction_chunk_subrange_retry",
    ) -> dict[str, Any] | None:
        prompt_builder = _require_transcript_prompt_builder(prompt_builder, mode=mode)
        response_schema = _require_transcript_response_schema(response_schema, mode=mode)
        subrange_started_at = time.perf_counter()
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gemini-transcript-subrange-retry")
        future = executor.submit(
            self._generate_transcript_extraction_response,
            model_name=model_name,
            video_part=video_part,
            prompt_text=prompt_builder(
                start_time_sec=prompt_start_time_sec,
                end_time_sec=prompt_end_time_sec,
                local_clip=video_input.method == "inline_clip_data",
                original_start_time_sec=original_start_time_sec,
                original_end_time_sec=original_end_time_sec,
            ),
            response_schema=response_schema,
        )
        try:
            transcript_response = future.result(timeout=timeout_seconds)
            raw_payload = self._parse_response_payload(transcript_response)
            transcript_payload = normalize_benchmark_transcript_payload(raw_payload)
            chunk_trace = {
                "chunk_index": retry_range.parent_chunk_index,
                "parent_chunk_index": retry_range.parent_chunk_index,
                "subchunk_index": retry_range.subchunk_index,
                "retry_depth": retry_range.retry_depth,
                "start_time_sec": round(retry_range.start_time_sec, 3),
                "end_time_sec": round(retry_range.end_time_sec, 3),
                "parent_start_time_sec": round(retry_range.parent_start_time_sec, 3),
                "parent_end_time_sec": round(retry_range.parent_end_time_sec, 3),
                "status": "success",
                "attempt": 1,
                "retry_mode": "subrange",
                "input_method": video_input.method,
                "clipped": video_input.method == "inline_clip_data",
                "raw_payload": raw_payload,
                "segment_count": len(transcript_payload.get("segments") or []),
                "response_char_count": len(str(getattr(transcript_response, "text", "") or "")),
                "finish_reason": finish_reason(transcript_response),
                "latency_ms": int((time.perf_counter() - subrange_started_at) * 1000),
                **usage_payload(transcript_response),
            }
            emit_gemini_observability_event_sync(
                event_name="llm:call_complete",
                model_name=model_name,
                model_route="benchmark",
                prompt_name=prompt_name,
                usage_metadata=getattr(transcript_response, "usage_metadata", None),
                latency_ms=int(chunk_trace["latency_ms"]),
                finish_reason=finish_reason(transcript_response),
                validation_status="passed",
                payload_summary={
                    "mode": mode,
                    "project_id": context.project_id,
                    "benchmark_submission_id": context.benchmark_submission_id,
                    "source_platform": context.platform_type,
                    "input_method": video_input.method,
                    "parent_chunk_index": retry_range.parent_chunk_index,
                    "subchunk_index": retry_range.subchunk_index,
                    "retry_depth": retry_range.retry_depth,
                    "start_time_sec": retry_range.start_time_sec,
                    "end_time_sec": retry_range.end_time_sec,
                    "segment_count": chunk_trace["segment_count"],
                },
            )
            return {
                "chunk": {
                    "chunk_index": retry_range.parent_chunk_index,
                    "parent_chunk_index": retry_range.parent_chunk_index,
                    "subchunk_index": retry_range.subchunk_index,
                    "retry_depth": retry_range.retry_depth,
                    "start_time_sec": retry_range.start_time_sec,
                    "end_time_sec": retry_range.end_time_sec,
                    "parent_start_time_sec": retry_range.parent_start_time_sec,
                    "parent_end_time_sec": retry_range.parent_end_time_sec,
                    "payload": transcript_payload,
                    "input_method": video_input.method,
                    "clipped": video_input.method == "inline_clip_data",
                    "retry_mode": "subrange",
                },
                "trace": chunk_trace,
            }
        except FutureTimeoutError:
            future.cancel()
            logger.warning(
                "[GeminiDirectBenchmarkAnalysisEngine] transcript subrange retry timeout "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"chunk_index={retry_range.parent_chunk_index} subchunk_index={retry_range.subchunk_index}"
            )
            return None
        except Exception as exc:
            logger.warning(
                "[GeminiDirectBenchmarkAnalysisEngine] transcript subrange retry failed "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"chunk_index={retry_range.parent_chunk_index} subchunk_index={retry_range.subchunk_index} "
                f"type={type(exc).__name__} detail={exc}"
            )
            return None
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _try_compact_transcript_chunk_retry(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: GeminiVideoInputCandidate,
        chunk_index: int,
        chunk_start: float,
        chunk_end: float,
        timeout_seconds: float,
        failure_exc: BaseException,
        parent_chunk_index: int | None = None,
        subchunk_index: int | None = None,
        retry_depth: int | None = None,
        parent_start_time_sec: float | None = None,
        parent_end_time_sec: float | None = None,
        compact_prompt_builder: Callable[..., str] | None = None,
        response_schema: dict[str, Any] | None = None,
        prompt_name: str = "gemini_benchmark_transcript_extraction_chunk_compact_retry",
        mode: str = "gemini_benchmark_transcript_extraction_chunk_compact_retry",
        progress_percent: int = 74,
    ) -> dict[str, Any] | None:
        compact_prompt_builder = _require_transcript_prompt_builder(compact_prompt_builder, mode=mode)
        response_schema = _require_transcript_response_schema(response_schema, mode=mode)
        self._emit_progress(
            context,
            stage="transcript_compact_retry",
            stage_label="반복되는 자막과 대사를 정리해 더 정확한 분석을 준비하고 있습니다.",
            stage_index=7,
            percent=progress_percent,
        )
        compact_started_at = time.perf_counter()
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gemini-transcript-compact-retry")
        future = executor.submit(
            self._generate_transcript_extraction_response,
            model_name=model_name,
            video_part=video_part,
            prompt_text=compact_prompt_builder(
                start_time_sec=chunk_start,
                end_time_sec=chunk_end,
                failure_excerpt=str(failure_exc),
            ),
            response_schema=response_schema,
        )
        try:
            transcript_response = future.result(timeout=timeout_seconds)
            raw_payload = self._parse_response_payload(transcript_response)
            transcript_payload = normalize_benchmark_transcript_payload(raw_payload)
            chunk_trace = {
                "chunk_index": chunk_index,
                **({"parent_chunk_index": parent_chunk_index} if parent_chunk_index is not None else {}),
                **({"subchunk_index": subchunk_index} if subchunk_index is not None else {}),
                **({"retry_depth": retry_depth} if retry_depth is not None else {}),
                "start_time_sec": round(chunk_start, 3),
                "end_time_sec": round(chunk_end, 3),
                **(
                    {"parent_start_time_sec": round(parent_start_time_sec, 3)}
                    if parent_start_time_sec is not None
                    else {}
                ),
                **(
                    {"parent_end_time_sec": round(parent_end_time_sec, 3)}
                    if parent_end_time_sec is not None
                    else {}
                ),
                "status": "success",
                "attempt": 1,
                "retry_mode": "compact",
                "raw_payload": raw_payload,
                "segment_count": len(transcript_payload.get("segments") or []),
                "response_char_count": len(str(getattr(transcript_response, "text", "") or "")),
                "finish_reason": finish_reason(transcript_response),
                "latency_ms": int((time.perf_counter() - compact_started_at) * 1000),
                **usage_payload(transcript_response),
            }
            emit_gemini_observability_event_sync(
                event_name="llm:call_complete",
                model_name=model_name,
                model_route="benchmark",
                prompt_name=prompt_name,
                usage_metadata=getattr(transcript_response, "usage_metadata", None),
                latency_ms=int(chunk_trace["latency_ms"]),
                finish_reason=finish_reason(transcript_response),
                validation_status="passed",
                payload_summary={
                    "mode": mode,
                    "project_id": context.project_id,
                    "benchmark_submission_id": context.benchmark_submission_id,
                    "source_platform": context.platform_type,
                    "input_method": video_input.method,
                    "chunk_index": chunk_index,
                    **({"parent_chunk_index": parent_chunk_index} if parent_chunk_index is not None else {}),
                    **({"subchunk_index": subchunk_index} if subchunk_index is not None else {}),
                    **({"retry_depth": retry_depth} if retry_depth is not None else {}),
                    "segment_count": chunk_trace["segment_count"],
                },
            )
            logger.info(
                "[GeminiDirectBenchmarkAnalysisEngine] transcript compact retry succeeded "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"chunk_index={chunk_index} segment_count={chunk_trace['segment_count']}"
            )
            return {
                "chunk": {
                    "chunk_index": chunk_index,
                    **({"parent_chunk_index": parent_chunk_index} if parent_chunk_index is not None else {}),
                    **({"subchunk_index": subchunk_index} if subchunk_index is not None else {}),
                    **({"retry_depth": retry_depth} if retry_depth is not None else {}),
                    "start_time_sec": chunk_start,
                    "end_time_sec": chunk_end,
                    **(
                        {"parent_start_time_sec": parent_start_time_sec}
                        if parent_start_time_sec is not None
                        else {}
                    ),
                    **(
                        {"parent_end_time_sec": parent_end_time_sec}
                        if parent_end_time_sec is not None
                        else {}
                    ),
                    "payload": transcript_payload,
                    "retry_mode": "compact",
                },
                "trace": chunk_trace,
            }
        except FutureTimeoutError:
            future.cancel()
            logger.warning(
                "[GeminiDirectBenchmarkAnalysisEngine] transcript compact retry timeout "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"chunk_index={chunk_index}"
            )
            return None
        except Exception as exc:
            logger.warning(
                "[GeminiDirectBenchmarkAnalysisEngine] transcript compact retry failed "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"chunk_index={chunk_index} type={type(exc).__name__} detail={exc}"
            )
            return None
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _record_transcript_extraction_failure(
        self,
        exc: BaseException,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
        video_input: GeminiVideoInputCandidate,
        started_at: float,
        status: str,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        transcript_trace = {
            "enabled": True,
            "status": status,
            "model": model_name,
            "failure_category": type(exc).__name__,
            "failure_reason": str(exc),
            "timeout_seconds": timeout_seconds,
            "latency_ms": int((time.perf_counter() - started_at) * 1000),
        }
        if status == "max_tokens":
            transcript_trace["finish_reason"] = "MAX_TOKENS"
        logger.warning(
            "[GeminiDirectBenchmarkAnalysisEngine] transcript extraction failed; "
            "continuing with benchmark transcript "
            f"project_id={context.project_id} "
            f"benchmark_submission_id={context.benchmark_submission_id} "
            f"status={status} type={type(exc).__name__} detail={exc}"
        )
        log_benchmark_workflow(
            logger,
            message="transcript 추출 실패 후 fallback 진행",
            step="transcript_extraction_failed",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
            status=status,
            failure_category=type(exc).__name__,
            timeout_seconds=timeout_seconds,
        )
        emit_gemini_observability_event_sync(
            event_name="llm:json_parse_failed",
            model_name=model_name,
            model_route="benchmark",
            prompt_name="gemini_benchmark_transcript_extraction",
            usage_metadata=None,
            latency_ms=int(transcript_trace["latency_ms"]),
            finish_reason="",
            validation_status="failed",
            failure_category=type(exc).__name__,
            failure_reason=str(exc),
            payload_summary={
                "mode": "gemini_benchmark_transcript_extraction",
                "project_id": context.project_id,
                "benchmark_submission_id": context.benchmark_submission_id,
                "source_platform": context.platform_type,
                "input_method": video_input.method,
                "status": status,
            },
        )
        return transcript_trace

    def _generate_transcript_extraction_response(
        self,
        *,
        model_name: str,
        video_part: Any,
        prompt_text: str,
        response_schema: dict[str, Any] | None = None,
    ) -> Any:
        transcript_client = self._create_client()
        try:
            contents = types.Content(
                parts=[
                    video_part,
                    types.Part(text=prompt_text),
                ]
            )
            config = types.GenerateContentConfig(
                temperature=0.0,
                max_output_tokens=benchmark_transcript_extraction_max_output_tokens(),
                response_mime_type="application/json",
                response_schema=response_schema,
                thinking_config=None,
            )
            return transcript_client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
        finally:
            self._close_client(transcript_client)

    def _emit_chunk_observability(
        self,
        *,
        model_name: str,
        context: BenchmarkAnalysisEngineContext,
        chunk_trace: dict[str, Any],
        chunk_input: Any,
        transcript_response: Any,
        prompt_name: str = "gemini_benchmark_transcript_extraction_chunk",
        mode: str = "gemini_benchmark_transcript_extraction_chunk",
    ) -> None:
        emit_gemini_observability_event_sync(
            event_name="llm:call_complete",
            model_name=model_name,
            model_route="benchmark",
            prompt_name=prompt_name,
            usage_metadata=getattr(transcript_response, "usage_metadata", None),
            latency_ms=int(chunk_trace["latency_ms"]),
            finish_reason=finish_reason(transcript_response),
            validation_status="passed",
            payload_summary={
                "mode": mode,
                "project_id": context.project_id,
                "benchmark_submission_id": context.benchmark_submission_id,
                "source_platform": context.platform_type,
                "input_method": chunk_input.video_input.method,
                "chunk_index": chunk_input.index,
                "clipped": chunk_input.clipped,
                "segment_count": chunk_trace["segment_count"],
            },
        )

    def _emit_transcript_completed(self, context: BenchmarkAnalysisEngineContext) -> None:
        self._emit_progress(
            context,
            stage="transcript_extraction_completed",
            stage_label="자막과 대사 흐름 추출을 마무리했습니다.",
            stage_index=7,
            percent=45,
        )


def usage_payload(response: Any) -> dict[str, Any]:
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


def finish_reason(response: Any | None) -> str:
    if response is None:
        return ""
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return ""
    first_candidate = candidates[0]
    response_finish_reason = getattr(first_candidate, "finish_reason", "") or ""
    return str(getattr(response_finish_reason, "name", response_finish_reason) or "")


def benchmark_transcript_model_name(fallback_model_name: str) -> str:
    return (
        settings.benchmark_transcript_extraction_model_name
        or fallback_model_name
        or settings.benchmark_analysis_model_name
        or settings.gemini_quality_model_name
        or settings.gemini_model_name
    )


def benchmark_transcript_extraction_max_output_tokens() -> int:
    return max(1024, int(settings.benchmark_transcript_extraction_max_output_tokens or 12000))


def _require_transcript_prompt_builder(
    prompt_builder: Callable[..., str] | None,
    *,
    mode: str,
) -> Callable[..., str]:
    if prompt_builder is None:
        raise RuntimeError(f"Transcript prompt builder is required for active mode: {mode}")
    return prompt_builder


def _require_transcript_response_schema(
    response_schema: dict[str, Any] | None,
    *,
    mode: str,
) -> dict[str, Any]:
    if response_schema is None:
        raise RuntimeError(f"Transcript response schema is required for active mode: {mode}")
    return response_schema


def benchmark_speech_probe_unit_threshold() -> int:
    return max(1, int(getattr(settings, "benchmark_speech_probe_unit_threshold", 7) or 7))


def benchmark_speech_probe_min_units_per_10_sec() -> float:
    return max(0.0, float(getattr(settings, "benchmark_speech_probe_min_units_per_10_sec", 6.0) or 0.0))


def benchmark_speech_probe_min_end_ratio() -> float:
    return max(0.0, float(getattr(settings, "benchmark_speech_probe_min_end_ratio", 0.55) or 0.0))


def benchmark_speech_probe_max_avg_sec_per_unit() -> float:
    configured = float(getattr(settings, "benchmark_speech_probe_max_avg_sec_per_unit", 1.5) or 0.0)
    return configured if configured > 0.0 else 1.5


def _speech_probe_route_metrics(
    *,
    duration_sec: float | None,
    segments: list[dict[str, Any]],
) -> dict[str, Any]:
    speech_unit_count = len(segments)
    unit_threshold = benchmark_speech_probe_unit_threshold()
    units_per_10_sec_threshold = benchmark_speech_probe_min_units_per_10_sec()
    end_ratio_threshold = benchmark_speech_probe_min_end_ratio()
    avg_sec_per_unit_threshold = benchmark_speech_probe_max_avg_sec_per_unit()
    tail_gap_sec = _speech_tail_gap_sec(duration_sec=duration_sec, segments=segments)
    tail_reached = tail_gap_sec is not None and tail_gap_sec <= 5.0
    valid_end_times = [
        end_time
        for end_time in (
            _optional_float(segment.get("end_time_sec"))
            for segment in segments
            if isinstance(segment, dict)
        )
        if end_time is not None
    ]
    last_end_sec = max(valid_end_times) if valid_end_times else None

    speech_units_per_10_sec = None
    speech_end_ratio = None
    speech_avg_sec_per_unit = None
    route = "subtitle_dominant"
    reason = "insufficient_speech_signal"

    if duration_sec is None or duration_sec <= 0.0:
        reason = "invalid_duration"
    elif speech_unit_count <= 0:
        reason = "no_speech_units"
    elif last_end_sec is None:
        reason = "no_valid_speech_end_time"
    else:
        speech_units_per_10_sec = round((speech_unit_count / duration_sec) * 10.0, 3)
        speech_end_ratio = round(last_end_sec / duration_sec, 3)
        speech_avg_sec_per_unit = round(last_end_sec / speech_unit_count, 3)
        passes_unit_count = speech_unit_count >= unit_threshold
        passes_density = speech_units_per_10_sec >= units_per_10_sec_threshold
        passes_end_ratio = speech_end_ratio >= end_ratio_threshold
        passes_avg_unit = speech_avg_sec_per_unit <= avg_sec_per_unit_threshold
        if passes_unit_count and passes_density and passes_end_ratio and passes_avg_unit:
            route = "mixed_narration_subtitle"
            reason = "speech_signal_passed_density_end_ratio_and_avg_unit"
        else:
            failed_checks = []
            if not passes_unit_count:
                failed_checks.append("unit_count")
            if not passes_density:
                failed_checks.append("units_per_10_sec")
            if not passes_end_ratio:
                failed_checks.append("end_ratio")
            if not passes_avg_unit:
                failed_checks.append("avg_sec_per_unit")
            reason = "failed_" + "_".join(failed_checks)

    return {
        "speech_unit_count": speech_unit_count,
        "speech_unit_threshold": unit_threshold,
        "speech_units_per_10_sec": speech_units_per_10_sec,
        "speech_units_per_10_sec_threshold": units_per_10_sec_threshold,
        "speech_end_ratio": speech_end_ratio,
        "speech_end_ratio_threshold": end_ratio_threshold,
        "speech_avg_sec_per_unit": speech_avg_sec_per_unit,
        "speech_avg_sec_per_unit_threshold": avg_sec_per_unit_threshold,
        "speech_last_end_sec": round(last_end_sec, 3) if last_end_sec is not None else None,
        "speech_tail_gap_sec": tail_gap_sec,
        "speech_tail_reached": tail_reached,
        "speech_tail_tolerance_sec": 5.0,
        "speech_route_reason": reason,
        "pipeline_route": route,
    }


def _speech_tail_gap_sec(*, duration_sec: float | None, segments: list[dict[str, Any]]) -> float | None:
    if duration_sec is None or duration_sec <= 0.0 or not segments:
        return None
    end_times = [
        _optional_float(segment.get("end_time_sec"))
        for segment in segments
        if isinstance(segment, dict)
    ]
    valid_end_times = [end_time for end_time in end_times if end_time is not None]
    if not valid_end_times:
        return None
    return round(max(0.0, duration_sec - max(valid_end_times)), 3)


def _optional_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def transcript_chunk_failure_trace(
    exc: BaseException,
    *,
    chunk_index: int,
    chunk_start: float,
    chunk_end: float,
    attempt: int,
    status: str,
    started_at: float,
) -> dict[str, Any]:
    trace = {
        "chunk_index": chunk_index,
        "start_time_sec": round(chunk_start, 3),
        "end_time_sec": round(chunk_end, 3),
        "status": status,
        "attempt": attempt,
        "failure_category": type(exc).__name__,
        "failure_reason": str(exc),
        "latency_ms": int((time.perf_counter() - started_at) * 1000),
    }
    if status == "max_tokens":
        trace["finish_reason"] = "MAX_TOKENS"
    return trace


def transcript_chunk_progress_percent(completed_chunks: int, chunk_count: int) -> int:
    total = max(1, int(chunk_count or 1))
    completed = max(0, min(int(completed_chunks or 0), total))
    progress_window = 10
    percent = 35 + round((completed / total) * progress_window)
    return max(35, min(45, int(percent)))


def transcript_chunk_retry_progress_percent(
    chunk_index: int,
    chunk_count: int,
    *,
    subchunk_index: int = 1,
    subchunk_count: int = 1,
) -> int:
    base = transcript_chunk_progress_percent(max(0, int(chunk_index) - 1), chunk_count)
    chunk_done = transcript_chunk_progress_percent(int(chunk_index), chunk_count)
    if chunk_done <= base:
        return base
    subchunk_total = max(1, int(subchunk_count or 1))
    subchunk_done = max(1, min(int(subchunk_index or 1), subchunk_total))
    step = round(((chunk_done - base) * subchunk_done) / (subchunk_total + 1))
    return max(base, min(chunk_done - 1, base + max(1, step)))


def _duration_sec(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0.0 else None


def _skip_faster_whisper(
    *,
    transcript_payload: dict[str, Any] | None,
    transcript_trace: dict[str, Any],
    context: BenchmarkAnalysisEngineContext,
    reason: str,
    duration_sec: float | None,
    max_duration_sec: float,
    local_path_present: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    logger.info(
        "[GeminiDirectBenchmarkAnalysisEngine] faster-whisper 음성 추출 스킵 "
        f"project_id={context.project_id} "
        f"benchmark_submission_id={context.benchmark_submission_id} "
        f"reason={reason} "
        f"duration_sec={duration_sec} "
        f"max_duration_sec={max_duration_sec} "
        f"local_path_present={local_path_present}"
    )
    return transcript_payload, {
        **transcript_trace,
        "speech_transcription": _faster_whisper_skip_trace(
            reason=reason,
            duration_sec=duration_sec,
            max_duration_sec=max_duration_sec,
        ),
    }


def _skip_speech_probe(
    *,
    transcript_payload: dict[str, Any] | None,
    transcript_trace: dict[str, Any],
    context: BenchmarkAnalysisEngineContext,
    reason: str,
    duration_sec: float | None,
    max_duration_sec: float,
    local_path_present: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    payload, trace = _skip_faster_whisper(
        transcript_payload=transcript_payload,
        transcript_trace=transcript_trace,
        context=context,
        reason=reason,
        duration_sec=duration_sec,
        max_duration_sec=max_duration_sec,
        local_path_present=local_path_present,
    )
    return payload, {
        **trace,
        "status": "skipped",
        "reason": reason,
        "pipeline_route": "subtitle_dominant",
        "speech_unit_count": 0,
        "speech_unit_threshold": benchmark_speech_probe_unit_threshold(),
    }


def _faster_whisper_skip_trace(
    *,
    reason: str,
    duration_sec: float | None,
    max_duration_sec: float,
) -> dict[str, Any]:
    return {
        "enabled": True,
        "provider": "faster_whisper",
        "status": "skipped",
        "reason": reason,
        "duration_sec": duration_sec,
        "max_duration_sec": max_duration_sec,
    }


def transcript_failure_status(exc: BaseException) -> str:
    text = str(exc or "").lower()
    if "max_tokens" in text or "finish_reason=max_tokens" in text:
        return "max_tokens"
    return "failed"


def is_transcript_compact_retry_eligible(
    exc: BaseException,
    *,
    analysis_response_error_type: type[BaseException],
) -> bool:
    if not isinstance(exc, analysis_response_error_type):
        return False
    return transcript_failure_status(exc) == "max_tokens"


def benchmark_analysis_thinking_config(model_name: str) -> tuple[Any | None, dict[str, Any]]:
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


def _benchmark_analysis_thinking_budget() -> int | None:
    value = int(settings.benchmark_analysis_thinking_budget or 0)
    if value <= 0:
        return None
    return value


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
