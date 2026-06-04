from __future__ import annotations

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from json import JSONDecodeError
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from google import genai
from google.genai import types

from src.platform.benchmark.engines.base import (
    BenchmarkAnalysisEngineContext,
    BenchmarkAnalysisEngineResult,
)
from src.platform.benchmark.normalizers.gemini_frontend_analysis import (
    build_gemini_direct_analysis_raw_payload,
    normalize_gemini_frontend_analysis,
)
from src.platform.benchmark.prompts.gemini_direct_analysis_prompt import (
    GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT,
    GEMINI_DIRECT_BENCHMARK_ANALYSIS_RESPONSE_SCHEMA,
)
from src.platform.benchmark.prompts.gemini_transcript_extraction_prompt import (
    GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_PROMPT,
    GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_RESPONSE_SCHEMA,
    build_gemini_benchmark_transcript_compact_retry_prompt,
)
from src.platform.benchmark.source_materializer import (
    PreparedBenchmarkSource,
    cleanup_prepared_benchmark_source,
    prepare_benchmark_source,
)
from src.platform.benchmark.speech_transcription import (
    BenchmarkSpeechTranscriptionError,
    is_faster_whisper_enabled,
    transcribe_benchmark_speech_with_faster_whisper,
)
from src.platform.benchmark.transcript_extraction import (
    apply_transcript_payload_to_normalized_analysis,
    merge_benchmark_transcript_chunks,
    merge_speech_transcript_with_screen_text,
    normalize_benchmark_transcript_payload,
)
from src.platform.benchmark.source_video_assets import (
    attach_source_video_asset_to_analysis_raw_payload,
    create_benchmark_source_video_asset,
)
from src.platform.benchmark.thumbnail_assets import (
    attach_thumbnail_asset_to_analysis_raw_payload,
    create_benchmark_thumbnail_asset,
)
from src.platform.observability.ai_events import emit_gemini_observability_event_sync
from src.utils.runtime_logger import logger
from src.utils.concurrency import thread_concurrency_limit
from src.utils.settings import settings


class GeminiDirectAnalysisResponseError(RuntimeError):
    """Raised when Gemini direct benchmark analysis returns unusable JSON."""


@dataclass(frozen=True)
class _GeminiVideoInputCandidate:
    method: str
    file_uri: str = ""
    mime_type: str = ""
    local_path: Path | None = None


class GeminiDirectBenchmarkAnalysisEngine:
    async def analyze(self, context: BenchmarkAnalysisEngineContext) -> BenchmarkAnalysisEngineResult:
        started_at = time.perf_counter()
        model_name = (
            settings.benchmark_analysis_model_name
            or settings.gemini_quality_model_name
            or settings.gemini_model_name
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
        )
        if isinstance(transcript_payload, dict):
            normalized_payload = apply_transcript_payload_to_normalized_analysis(
                normalized_payload,
                transcript_payload,
            )
        public_token_probe = {
            key: value
            for key, value in token_probe.items()
            if key not in {"thumbnail_asset", "source_video_asset", "benchmark_transcript"}
        }
        analysis_raw_payload = build_gemini_direct_analysis_raw_payload(
            normalized_payload,
            source_url=context.source_url,
            token_probe=public_token_probe,
        )
        if isinstance(transcript_payload, dict):
            analysis_raw_payload["benchmark_transcript"] = transcript_payload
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
            self._emit_progress(
                context,
                stage="source_materialization",
                stage_label="레퍼런스 영상 원본을 준비하고 있습니다.",
                stage_index=2,
                percent=15,
            )
            prepared_source = prepare_benchmark_source(
                source_url=context.source_url,
                platform_type=context.platform_type,
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
            )
            self._emit_progress(
                context,
                stage="source_video_asset_upload",
                stage_label="분석용 영상 자산을 저장하고 있습니다.",
                stage_index=3,
                percent=30,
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
                percent=40,
            )
            thumbnail_asset = create_benchmark_thumbnail_asset(
                prepared_source=prepared_source,
                project_id=context.project_id,
                user_id=context.user_id,
                benchmark_submission_id=context.benchmark_submission_id,
                source_url=context.source_url,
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
            input_candidates = _build_gemini_video_input_candidates(
                context=context,
                prepared_source=prepared_source,
                source_video_asset=source_video_asset,
            )
            response = None
            token_result = None
            generation_started_at = time.perf_counter()
            transcript_payload: dict[str, Any] | None = None
            transcript_trace: dict[str, Any] = {"enabled": bool(settings.benchmark_transcript_extraction_enabled)}
            selected_input_method = ""

            for input_index, video_input in enumerate(input_candidates):
                is_last_input = input_index >= len(input_candidates) - 1
                try:
                    video_part = self._prepare_video_part_for_candidate(video_input=video_input)
                    self._emit_progress(
                        context,
                        stage="gemini_token_count",
                        stage_label="영상 분석 입력 규모를 확인하고 있습니다.",
                        stage_index=5,
                        percent=55,
                    )
                    contents = types.Content(
                        parts=[
                            video_part,
                            types.Part(text=GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT),
                        ]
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
                            },
                        )
                    )
                    self._emit_progress(
                        context,
                        stage="gemini_generate_content",
                        stage_label="후킹, 전개, CTA, 연출 포인트를 분석하고 있습니다.",
                        stage_index=6,
                        percent=70,
                    )
                    generation_started_at = time.perf_counter()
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
                        stage_index=7,
                        percent=75,
                    )
                    if settings.benchmark_transcript_extraction_enabled:
                        transcript_payload, transcript_trace = self._extract_transcript_with_timeout(
                            model_name=model_name,
                            video_part=video_part,
                            context=context,
                            video_input=video_input,
                            generation_started_at=generation_started_at,
                            duration_sec=prepared_source.duration_sec,
                        )
                        transcript_payload, transcript_trace = self._replace_speech_transcript_with_faster_whisper(
                            transcript_payload=transcript_payload,
                            transcript_trace=transcript_trace,
                            prepared_source=prepared_source,
                            context=context,
                        )
                    selected_input_method = video_input.method
                    break
                except Exception as exc:
                    if is_last_input or not _is_retryable_gemini_video_input_error(exc):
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
        finally:
            if prepared_source is not None:
                cleanup_prepared_benchmark_source(prepared_source)
            self._close_client(client)
        self._emit_progress(
            context,
            stage="analysis_normalization",
            stage_label="프론트 표시용 분석 결과를 정리하고 있습니다.",
            stage_index=8,
            percent=90,
        )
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

    def _replace_speech_transcript_with_faster_whisper(
        self,
        *,
        transcript_payload: dict[str, Any] | None,
        transcript_trace: dict[str, Any],
        prepared_source: PreparedBenchmarkSource,
        context: BenchmarkAnalysisEngineContext,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        if not is_faster_whisper_enabled():
            return transcript_payload, transcript_trace
        if prepared_source.local_path is None:
            return transcript_payload, {
                **transcript_trace,
                "speech_transcription": {
                    "enabled": True,
                    "provider": "faster_whisper",
                    "status": "skipped",
                    "reason": "local video source is unavailable",
                },
            }

        self._emit_progress(
            context,
            stage="speech_transcription_started",
            stage_label="실제 들리는 나레이션을 음성 인식으로 추출하고 있습니다.",
            stage_index=7,
            percent=86,
        )
        try:
            speech_payload, speech_trace = transcribe_benchmark_speech_with_faster_whisper(prepared_source.local_path)
            merged_payload = merge_speech_transcript_with_screen_text(
                screen_text_payload=transcript_payload,
                speech_payload=speech_payload,
            )
            self._emit_progress(
                context,
                stage="speech_transcription_completed",
                stage_label="나레이션 음성 추출을 마무리했습니다.",
                stage_index=7,
                percent=88,
            )
            return merged_payload, {
                **transcript_trace,
                "speech_transcription": speech_trace,
                "speech_source": "faster_whisper",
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

    @staticmethod
    def _emit_progress(
        context: BenchmarkAnalysisEngineContext,
        *,
        stage: str,
        stage_label: str,
        stage_index: int,
        percent: int,
    ) -> None:
        if context.progress_callback is None:
            return
        context.progress_callback(
            {
                "stage": stage,
                "stageLabel": stage_label,
                "stageIndex": stage_index,
                "stageTotal": 9,
                "percent": percent,
                "status": "RUNNING",
            }
        )

    def _prepare_video_part_for_candidate(
        self,
        *,
        video_input: _GeminiVideoInputCandidate,
    ) -> Any:
        if video_input.method == "inline_data":
            if video_input.local_path is None:
                raise RuntimeError("Gemini inline input requires local_path")
            return _inline_video_part(local_path=video_input.local_path, mime_type=video_input.mime_type)

        if not video_input.file_uri:
            raise RuntimeError(f"Gemini video input candidate has no file_uri: {video_input.method}")
        return _file_data_video_part(file_uri=video_input.file_uri, mime_type=video_input.mime_type)

    def _generate_benchmark_response_with_retry(
        self,
        *,
        client: Any,
        model_name: str,
        contents: Any,
        config: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: _GeminiVideoInputCandidate,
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
                retryable = _is_retryable_gemini_video_input_error(exc)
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
        video_input: _GeminiVideoInputCandidate,
    ) -> Any:
        max_attempts = max(1, int(settings.benchmark_analysis_generate_max_attempts or 1))
        retry_delay_seconds = max(0.0, float(settings.benchmark_analysis_generate_retry_delay_seconds or 0.0))
        for attempt in range(1, max_attempts + 1):
            try:
                return client.models.count_tokens(model=model_name, contents=contents)
            except Exception as exc:
                retryable = _is_retryable_gemini_video_input_error(exc)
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

    def _extract_transcript_with_timeout(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: _GeminiVideoInputCandidate,
        generation_started_at: float,
        duration_sec: float | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        transcript_model_name = _benchmark_transcript_model_name(model_name)
        transcript_started_at = time.perf_counter()
        timeout_seconds = max(1.0, float(settings.benchmark_transcript_extraction_timeout_seconds or 45.0))
        chunk_ranges = _benchmark_transcript_chunk_ranges(duration_sec)
        self._emit_progress(
            context,
            stage="transcript_extraction_started",
            stage_label="자막과 대사 흐름을 정밀 추출하고 있습니다.",
            stage_index=7,
            percent=78,
        )
        if len(chunk_ranges) > 1:
            transcript_payload, transcript_trace = self._extract_chunked_transcript(
                model_name=transcript_model_name,
                video_part=video_part,
                context=context,
                video_input=video_input,
                started_at=transcript_started_at,
                timeout_seconds=timeout_seconds,
                duration_sec=duration_sec,
                chunk_ranges=chunk_ranges,
            )
            self._emit_progress(
                context,
                stage="transcript_extraction_completed",
                stage_label="자막과 대사 흐름 추출을 마무리했습니다.",
                stage_index=7,
                percent=88,
            )
            return transcript_payload, transcript_trace
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gemini-transcript")
        future = executor.submit(
            self._generate_transcript_extraction_response,
            model_name=transcript_model_name,
            video_part=video_part,
            prompt_text=GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_PROMPT,
        )
        try:
            transcript_response = future.result(timeout=timeout_seconds)
            transcript_payload = normalize_benchmark_transcript_payload(
                self._parse_response_payload(transcript_response)
            )
            transcript_trace = {
                "enabled": True,
                "status": "success",
                "model": transcript_model_name,
                "response_char_count": len(str(getattr(transcript_response, "text", "") or "")),
                "finish_reason": _finish_reason(transcript_response),
                "latency_ms": int((time.perf_counter() - transcript_started_at) * 1000),
                **_usage_payload(transcript_response),
            }
            emit_gemini_observability_event_sync(
                event_name="llm:call_complete",
                model_name=transcript_model_name,
                model_route="benchmark",
                prompt_name="gemini_benchmark_transcript_extraction",
                usage_metadata=getattr(transcript_response, "usage_metadata", None),
                latency_ms=int(transcript_trace["latency_ms"]),
                finish_reason=_finish_reason(transcript_response),
                validation_status="passed",
                payload_summary={
                    "mode": "gemini_benchmark_transcript_extraction",
                    "project_id": context.project_id,
                    "benchmark_submission_id": context.benchmark_submission_id,
                    "source_platform": context.platform_type,
                    "input_method": video_input.method,
                    "segment_count": len(transcript_payload.get("segments") or []),
                },
            )
            self._emit_progress(
                context,
                stage="transcript_extraction_completed",
                stage_label="자막과 대사 흐름 추출을 마무리했습니다.",
                stage_index=7,
                percent=88,
            )
            return transcript_payload, transcript_trace
        except FutureTimeoutError as exc:
            future.cancel()
            return None, self._record_transcript_extraction_failure(
                exc,
                context=context,
                model_name=transcript_model_name,
                video_input=video_input,
                started_at=transcript_started_at,
                status="timeout",
                timeout_seconds=timeout_seconds,
            )
        except Exception as exc:
            if _is_transcript_compact_retry_eligible(exc):
                compact_chunk = self._try_compact_transcript_chunk_retry(
                    model_name=transcript_model_name,
                    video_part=video_part,
                    context=context,
                    video_input=video_input,
                    chunk_index=1,
                    chunk_start=0.0,
                    chunk_end=float(duration_sec or 0.0),
                    timeout_seconds=timeout_seconds,
                    failure_exc=exc,
                )
                if compact_chunk is not None:
                    transcript_payload = compact_chunk["chunk"]["payload"]
                    compact_trace = compact_chunk["trace"]
                    self._emit_progress(
                        context,
                        stage="transcript_extraction_completed",
                        stage_label="자막과 대사 흐름 추출을 마무리했습니다.",
                        stage_index=7,
                        percent=88,
                    )
                    return transcript_payload, {
                        "enabled": True,
                        "status": "success",
                        "model": transcript_model_name,
                        "chunked": False,
                        "compact_retry": True,
                        "segment_count": len(transcript_payload.get("segments") or []),
                        "chunks": [compact_trace],
                        "timeout_seconds": timeout_seconds,
                        "latency_ms": int((time.perf_counter() - transcript_started_at) * 1000),
                    }
            return None, self._record_transcript_extraction_failure(
                exc,
                context=context,
                model_name=transcript_model_name,
                video_input=video_input,
                started_at=transcript_started_at or generation_started_at,
                status=_transcript_failure_status(exc),
                timeout_seconds=timeout_seconds,
            )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _extract_chunked_transcript(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: _GeminiVideoInputCandidate,
        started_at: float,
        timeout_seconds: float,
        duration_sec: float | None,
        chunk_ranges: list[tuple[float, float]],
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        chunks: list[dict[str, Any]] = []
        failed_chunks: list[dict[str, Any]] = []
        chunk_traces: list[dict[str, Any]] = []
        retry_max_attempts = max(1, int(settings.benchmark_transcript_extraction_chunk_retry_max_attempts or 1))
        chunk_count = max(1, len(chunk_ranges))

        for chunk_index, (chunk_start, chunk_end) in enumerate(chunk_ranges, 1):
            self._emit_progress(
                context,
                stage="transcript_chunk_extraction",
                stage_label=f"자막과 대사 흐름을 구간별로 추출하고 있습니다. ({chunk_index}/{chunk_count})",
                stage_index=7,
                percent=_transcript_chunk_progress_percent(chunk_index - 1, chunk_count),
            )
            attempt = 1
            while attempt <= retry_max_attempts:
                chunk_started_at = time.perf_counter()
                executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gemini-transcript-chunk")
                future = executor.submit(
                    self._generate_transcript_extraction_response,
                    model_name=model_name,
                    video_part=video_part,
                    prompt_text=_transcript_chunk_prompt(chunk_start, chunk_end),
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
                        "segment_count": len(transcript_payload.get("segments") or []),
                        "response_char_count": len(str(getattr(transcript_response, "text", "") or "")),
                        "finish_reason": _finish_reason(transcript_response),
                        "latency_ms": int((time.perf_counter() - chunk_started_at) * 1000),
                        **_usage_payload(transcript_response),
                    }
                    chunks.append(
                        {
                            "chunk_index": chunk_index,
                            "start_time_sec": chunk_start,
                            "end_time_sec": chunk_end,
                            "payload": transcript_payload,
                        }
                    )
                    chunk_traces.append(chunk_trace)
                    emit_gemini_observability_event_sync(
                        event_name="llm:call_complete",
                        model_name=model_name,
                        model_route="benchmark",
                        prompt_name="gemini_benchmark_transcript_extraction_chunk",
                        usage_metadata=getattr(transcript_response, "usage_metadata", None),
                        latency_ms=int(chunk_trace["latency_ms"]),
                        finish_reason=_finish_reason(transcript_response),
                        validation_status="passed",
                        payload_summary={
                            "mode": "gemini_benchmark_transcript_extraction_chunk",
                            "project_id": context.project_id,
                            "benchmark_submission_id": context.benchmark_submission_id,
                            "source_platform": context.platform_type,
                            "input_method": video_input.method,
                            "chunk_index": chunk_index,
                            "segment_count": chunk_trace["segment_count"],
                        },
                    )
                    self._emit_progress(
                        context,
                        stage="transcript_chunk_extracted",
                        stage_label=f"자막과 대사 흐름 구간 추출을 완료했습니다. ({chunk_index}/{chunk_count})",
                        stage_index=7,
                        percent=_transcript_chunk_progress_percent(chunk_index, chunk_count),
                    )
                    break
                except FutureTimeoutError as exc:
                    future.cancel()
                    chunk_trace = _transcript_chunk_failure_trace(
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
                            f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                            f"chunk_index={chunk_index} attempt={attempt}/{retry_max_attempts}"
                        )
                except Exception as exc:
                    chunk_trace = _transcript_chunk_failure_trace(
                        exc,
                        chunk_index=chunk_index,
                        chunk_start=chunk_start,
                        chunk_end=chunk_end,
                        attempt=attempt,
                        status=_transcript_failure_status(exc),
                        started_at=chunk_started_at,
                    )
                    chunk_traces.append(chunk_trace)
                    if attempt >= retry_max_attempts:
                        if _is_transcript_compact_retry_eligible(exc):
                            compact_chunk = self._try_compact_transcript_chunk_retry(
                                model_name=model_name,
                                video_part=video_part,
                                context=context,
                                video_input=video_input,
                                chunk_index=chunk_index,
                                chunk_start=chunk_start,
                                chunk_end=chunk_end,
                                timeout_seconds=timeout_seconds,
                                failure_exc=exc,
                            )
                            if compact_chunk is not None:
                                chunks.append(compact_chunk["chunk"])
                                chunk_traces.append(compact_chunk["trace"])
                                break
                        failed_chunks.append(chunk_trace)
                        logger.warning(
                            "[GeminiDirectBenchmarkAnalysisEngine] transcript chunk extraction failed; continuing "
                            f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                            f"chunk_index={chunk_index} status={chunk_trace['status']} type={type(exc).__name__} detail={exc}"
                        )
                    else:
                        logger.warning(
                            "[GeminiDirectBenchmarkAnalysisEngine] transcript chunk extraction failed; retrying "
                            f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                            f"chunk_index={chunk_index} attempt={attempt}/{retry_max_attempts} "
                            f"type={type(exc).__name__} detail={exc}"
                        )
                finally:
                    executor.shutdown(wait=False, cancel_futures=True)
                attempt += 1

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
        return merged_payload, transcript_trace

    def _try_compact_transcript_chunk_retry(
        self,
        *,
        model_name: str,
        video_part: Any,
        context: BenchmarkAnalysisEngineContext,
        video_input: _GeminiVideoInputCandidate,
        chunk_index: int,
        chunk_start: float,
        chunk_end: float,
        timeout_seconds: float,
        failure_exc: BaseException,
    ) -> dict[str, Any] | None:
        self._emit_progress(
            context,
            stage="transcript_compact_retry",
            stage_label="반복되는 자막과 대사를 정리해 더 정확한 분석을 준비하고 있습니다.",
            stage_index=7,
            percent=85,
        )
        compact_started_at = time.perf_counter()
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gemini-transcript-compact-retry")
        future = executor.submit(
            self._generate_transcript_extraction_response,
            model_name=model_name,
            video_part=video_part,
            prompt_text=build_gemini_benchmark_transcript_compact_retry_prompt(
                start_time_sec=chunk_start,
                end_time_sec=chunk_end,
                failure_excerpt=str(failure_exc),
            ),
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
                "attempt": 1,
                "retry_mode": "compact",
                "segment_count": len(transcript_payload.get("segments") or []),
                "response_char_count": len(str(getattr(transcript_response, "text", "") or "")),
                "finish_reason": _finish_reason(transcript_response),
                "latency_ms": int((time.perf_counter() - compact_started_at) * 1000),
                **_usage_payload(transcript_response),
            }
            emit_gemini_observability_event_sync(
                event_name="llm:call_complete",
                model_name=model_name,
                model_route="benchmark",
                prompt_name="gemini_benchmark_transcript_extraction_chunk_compact_retry",
                usage_metadata=getattr(transcript_response, "usage_metadata", None),
                latency_ms=int(chunk_trace["latency_ms"]),
                finish_reason=_finish_reason(transcript_response),
                validation_status="passed",
                payload_summary={
                    "mode": "gemini_benchmark_transcript_extraction_chunk_compact_retry",
                    "project_id": context.project_id,
                    "benchmark_submission_id": context.benchmark_submission_id,
                    "source_platform": context.platform_type,
                    "input_method": video_input.method,
                    "chunk_index": chunk_index,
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
                    "start_time_sec": chunk_start,
                    "end_time_sec": chunk_end,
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

    @staticmethod
    def _record_transcript_extraction_failure(
        exc: BaseException,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
        video_input: _GeminiVideoInputCandidate,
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
    ) -> Any:
        transcript_client = self._create_client()
        try:
            thinking_config, _ = _benchmark_analysis_thinking_config(model_name)
            contents = types.Content(
                parts=[
                    video_part,
                    types.Part(text=prompt_text),
                ]
            )
            config = types.GenerateContentConfig(
                temperature=0.0,
                max_output_tokens=_benchmark_transcript_extraction_max_output_tokens(),
                response_mime_type="application/json",
                response_schema=GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_RESPONSE_SCHEMA,
                thinking_config=thinking_config,
            )
            return transcript_client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
        finally:
            self._close_client(transcript_client)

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


def _benchmark_analysis_max_output_tokens() -> int:
    return max(1024, int(settings.benchmark_analysis_max_output_tokens or 16000))


def _benchmark_transcript_model_name(fallback_model_name: str) -> str:
    return (
        settings.benchmark_transcript_extraction_model_name
        or fallback_model_name
        or settings.benchmark_analysis_model_name
        or settings.gemini_quality_model_name
        or settings.gemini_model_name
    )


def _benchmark_transcript_extraction_max_output_tokens() -> int:
    return max(1024, int(settings.benchmark_transcript_extraction_max_output_tokens or 12000))


def _benchmark_transcript_chunk_ranges(duration_sec: float | None) -> list[tuple[float, float]]:
    if not bool(settings.benchmark_transcript_extraction_chunked_enabled):
        return [(0.0, float(duration_sec or 0.0))]
    duration = float(duration_sec or 0.0)
    chunk_seconds = max(5.0, float(settings.benchmark_transcript_extraction_chunk_seconds or 20.0))
    overlap_seconds = max(0.0, float(settings.benchmark_transcript_extraction_chunk_overlap_seconds or 0.0))
    overlap_seconds = min(overlap_seconds, chunk_seconds / 2)
    if duration <= 0 or duration <= chunk_seconds:
        return [(0.0, duration)]

    ranges: list[tuple[float, float]] = []
    step = max(1.0, chunk_seconds - overlap_seconds)
    start = 0.0
    while start < duration:
        end = min(duration, start + chunk_seconds)
        ranges.append((round(start, 3), round(end, 3)))
        if end >= duration:
            break
        start += step
    return ranges


def _transcript_chunk_prompt(start_time_sec: float, end_time_sec: float) -> str:
    return (
        f"{GEMINI_BENCHMARK_TRANSCRIPT_EXTRACTION_PROMPT}\n\n"
        "추가 범위 제한:\n"
        f"- 이번 호출에서는 영상 전체가 아니라 {start_time_sec:.1f}초부터 {end_time_sec:.1f}초까지의 구간만 전사합니다.\n"
        "- start_time_sec와 end_time_sec는 반드시 전체 영상 기준 절대 시간으로 작성합니다.\n"
        "- 지정 구간 밖에서만 등장하는 발화/화면 텍스트는 포함하지 않습니다.\n"
        "- 구간 경계에 걸친 문장은 들리는 만큼만 포함하고 confidence를 PARTIAL로 둡니다.\n"
    )


def _transcript_chunk_failure_trace(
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


def _transcript_chunk_progress_percent(completed_chunks: int, chunk_count: int) -> int:
    total = max(1, int(chunk_count or 1))
    completed = max(0, min(int(completed_chunks or 0), total))
    progress_window = 6
    percent = 78 + round((completed / total) * progress_window)
    return max(78, min(84, int(percent)))


def _transcript_failure_status(exc: BaseException) -> str:
    text = str(exc or "").lower()
    if "max_tokens" in text or "finish_reason=max_tokens" in text:
        return "max_tokens"
    return "failed"


def _is_transcript_compact_retry_eligible(exc: BaseException) -> bool:
    if not isinstance(exc, GeminiDirectAnalysisResponseError):
        return False
    return _transcript_failure_status(exc) == "max_tokens"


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


def _preview_text(text: str) -> str:
    return str(text or "").replace("\n", "\\n").replace("\r", "\\r")[:500]


def _json_log_payload(payload: dict[str, Any]) -> str:
    if not payload:
        return "{}"
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _file_size_bytes(path: Path) -> int:
    try:
        return int(Path(path).stat().st_size)
    except OSError:
        return 0


def _build_gemini_video_input_candidates(
    *,
    context: BenchmarkAnalysisEngineContext,
    prepared_source: PreparedBenchmarkSource,
    source_video_asset: Any,
) -> list[_GeminiVideoInputCandidate]:
    candidates: list[_GeminiVideoInputCandidate] = []
    seen: set[tuple[str, str]] = set()

    def add(candidate: _GeminiVideoInputCandidate) -> None:
        key = (candidate.method, candidate.file_uri or str(candidate.local_path or ""))
        if key in seen:
            return
        seen.add(key)
        candidates.append(candidate)

    if bool(settings.gemini_youtube_url_input_enabled) and _is_youtube_source(
        source_url=context.source_url,
        platform_type=context.platform_type,
    ):
        add(_GeminiVideoInputCandidate(method="youtube_url", file_uri=str(context.source_url or "").strip()))

    if prepared_source.local_path is not None and bool(settings.gemini_inline_video_input_enabled):
        max_inline_bytes = max(0, int(settings.gemini_inline_video_max_bytes or 0))
        if max_inline_bytes > 0 and _file_size_bytes(prepared_source.local_path) <= max_inline_bytes:
            add(
                _GeminiVideoInputCandidate(
                    method="inline_data",
                    mime_type=prepared_source.mime_type,
                    local_path=prepared_source.local_path,
                )
            )

    public_url = str(getattr(source_video_asset, "public_url", "") or "").strip()
    if bool(settings.gemini_signed_url_input_enabled) and public_url and prepared_source.local_path is None:
        add(
            _GeminiVideoInputCandidate(
                method="supabase_signed_url",
                file_uri=public_url,
                mime_type=str(getattr(source_video_asset, "content_type", "") or prepared_source.mime_type),
            )
        )

    if prepared_source.local_path is None and prepared_source.file_uri:
        add(
            _GeminiVideoInputCandidate(
                method=prepared_source.mode or "direct_url",
                file_uri=prepared_source.file_uri,
                mime_type=prepared_source.mime_type,
            )
        )

    if not candidates:
        raise RuntimeError("No Gemini benchmark video input candidates are available")
    return candidates


def _file_data_video_part(*, file_uri: str, mime_type: str) -> Any:
    file_uri = str(file_uri or "").strip()
    mime_type = str(mime_type or "").strip()
    file_data = (
        types.FileData(file_uri=file_uri, mime_type=mime_type)
        if mime_type
        else types.FileData(file_uri=file_uri)
    )
    return types.Part(
        file_data=file_data,
        video_metadata=types.VideoMetadata(fps=1.0),
    )


def _inline_video_part(*, local_path: Path, mime_type: str) -> Any:
    return types.Part(
        inline_data=types.Blob(
            data=Path(local_path).read_bytes(),
            mime_type=str(mime_type or "video/mp4"),
        ),
        video_metadata=types.VideoMetadata(fps=1.0),
    )


def _is_youtube_source(*, source_url: str, platform_type: str) -> bool:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    return platform == "YOUTUBE" or "youtube.com" in host or "youtu.be" in host


def _is_retryable_gemini_video_input_error(exc: BaseException) -> bool:
    status_code = int(getattr(exc, "status_code", 0) or getattr(exc, "code", 0) or 0)
    text = str(exc or "").lower()
    retryable_status = status_code in {408, 409, 425, 429, 500, 502, 503, 504}
    retryable_text = any(
        marker in text
        for marker in (
            "cannot fetch content",
            "bad gateway",
            "502",
            "503",
            "504",
            "invalid or unsupported file uri",
            "file uri",
            "file not found",
            "not found",
            "permission denied",
            "forbidden",
            "service unavailable",
            "temporarily unavailable",
            "unavailable",
            "deadline exceeded",
            "timed out",
            "timeout",
            "connection reset",
            "connection aborted",
            "broken pipe",
        )
    )
    return retryable_status or retryable_text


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
