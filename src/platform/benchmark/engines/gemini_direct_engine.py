from __future__ import annotations

import asyncio
import json
import time
from json import JSONDecodeError
from typing import Any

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
from src.platform.observability.ai_events import emit_gemini_observability_event_sync
from src.utils.runtime_logger import logger
from src.utils.concurrency import thread_concurrency_limit
from src.utils.settings import settings


class GeminiDirectAnalysisResponseError(RuntimeError):
    """Raised when Gemini direct benchmark analysis returns unusable JSON."""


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
        normalized_payload = normalize_gemini_frontend_analysis(
            raw_payload,
            source_url=context.source_url,
        )
        public_token_probe = {
            key: value
            for key, value in token_probe.items()
            if key not in {"thumbnail_asset", "source_video_asset"}
        }
        analysis_raw_payload = build_gemini_direct_analysis_raw_payload(
            normalized_payload,
            source_url=context.source_url,
            token_probe=public_token_probe,
        )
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
        uploaded_file_name = ""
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
            source_video_asset = create_benchmark_source_video_asset(
                prepared_source=prepared_source,
                project_id=context.project_id,
                user_id=context.user_id,
                benchmark_submission_id=context.benchmark_submission_id,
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
                        "max_duration_sec": float(settings.benchmark_source_max_duration_seconds or 90.0),
                    },
                )
            )
            file_uri = prepared_source.file_uri
            mime_type = prepared_source.mime_type
            if prepared_source.local_path is not None:
                self._emit_progress(
                    context,
                    stage="gemini_file_upload",
                    stage_label="Gemini 분석용 영상 파일을 업로드하고 있습니다.",
                    stage_index=3,
                    percent=30,
                )
                upload_started_at = time.perf_counter()
                uploaded_file = client.files.upload(
                    file=prepared_source.local_path,
                    config=types.UploadFileConfig(
                        mime_type=prepared_source.mime_type,
                        display_name=f"benchmark-{context.benchmark_submission_id}",
                    ),
                )
                stage_timings.append(
                    _stage_timing(
                        name="gemini_file_upload",
                        display_name="Gemini file upload",
                        started_at=upload_started_at,
                        metadata={"mime_type": prepared_source.mime_type},
                    )
                )
                self._emit_progress(
                    context,
                    stage="gemini_file_processing",
                    stage_label="업로드된 영상을 Gemini가 처리하고 있습니다.",
                    stage_index=4,
                    percent=45,
                )
                processing_started_at = time.perf_counter()
                uploaded_file = self._wait_for_uploaded_file(
                    client=client,
                    uploaded_file=uploaded_file,
                )
                stage_timings.append(
                    _stage_timing(
                        name="gemini_file_processing",
                        display_name="Gemini file processing",
                        started_at=processing_started_at,
                    )
                )
                uploaded_file_name = str(getattr(uploaded_file, "name", "") or "")
                file_uri = str(getattr(uploaded_file, "uri", "") or "")
                mime_type = str(getattr(uploaded_file, "mime_type", "") or prepared_source.mime_type)
                if not file_uri:
                    raise RuntimeError("Gemini uploaded file did not return a file URI")

            self._emit_progress(
                context,
                stage="gemini_token_count",
                stage_label="영상 분석 입력 규모를 확인하고 있습니다.",
                stage_index=5,
                percent=55,
            )
            contents = types.Content(
                parts=[
                    types.Part(
                        file_data=types.FileData(file_uri=file_uri, mime_type=mime_type),
                        video_metadata=types.VideoMetadata(fps=1.0),
                    ),
                    types.Part(text=GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT),
                ]
            )
            token_started_at = time.perf_counter()
            token_result = client.models.count_tokens(model=model_name, contents=contents)
            stage_timings.append(
                _stage_timing(
                    name="gemini_count_tokens",
                    display_name="Gemini count tokens",
                    started_at=token_started_at,
                    metadata={"input_token_count": int(getattr(token_result, "total_tokens", 0) or 0)},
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
            self._emit_progress(
                context,
                stage="gemini_generate_content",
                stage_label="후킹, 전개, CTA, 연출 포인트를 분석하고 있습니다.",
                stage_index=6,
                percent=70,
            )
            generation_started_at = time.perf_counter()
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
            logger.info(
                "[GeminiDirectBenchmarkAnalysisEngine] Gemini 분석 응답 수신 "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
                f"model={model_name} response_chars={len(str(getattr(response, 'text', '') or ''))} "
                f"finish_reason={_finish_reason(response)} usage={_json_log_payload(_usage_payload(response))}"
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
                        **thinking_trace,
                        **_usage_payload(response),
                    },
                )
            )
        finally:
            if uploaded_file_name:
                self._emit_progress(
                    context,
                    stage="gemini_file_cleanup",
                    stage_label="Gemini 임시 업로드 파일을 정리하고 있습니다.",
                    stage_index=7,
                    percent=85,
                )
                cleanup_started_at = time.perf_counter()
                self._delete_uploaded_file(client, uploaded_file_name)
                stage_timings.append(
                    _stage_timing(
                        name="gemini_file_cleanup",
                        display_name="Gemini file cleanup",
                        started_at=cleanup_started_at,
                    )
                )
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
            "response_char_count": len(str(getattr(response, "text", "") or "")),
            "finish_reason": _finish_reason(response),
            "max_output_tokens": max_output_tokens,
            **thinking_trace,
            "stage_timings": stage_timings,
            "thumbnail_asset": thumbnail_asset,
            "source_video_asset": source_video_asset,
            **_usage_payload(response),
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

    def _wait_for_uploaded_file(self, *, client: Any, uploaded_file: Any) -> Any:
        deadline = time.monotonic() + float(settings.gemini_file_processing_timeout_seconds)
        current_file = uploaded_file
        while True:
            state = _file_state_name(current_file)
            if state in {"ACTIVE", "SUCCEEDED", ""}:
                return current_file
            if state in {"FAILED", "ERROR"}:
                raise RuntimeError(f"Gemini uploaded file processing failed: {state}")
            if time.monotonic() >= deadline:
                raise RuntimeError("Gemini uploaded file processing timed out")
            time.sleep(max(0.2, float(settings.gemini_file_processing_poll_seconds)))
            current_file = client.files.get(name=current_file.name)

    @staticmethod
    def _delete_uploaded_file(client: Any, file_name: str) -> None:
        try:
            client.files.delete(name=file_name)
        except Exception as exc:
            logger.warning(f"[GeminiDirectBenchmarkAnalysisEngine] uploaded file delete warning: {exc}")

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
