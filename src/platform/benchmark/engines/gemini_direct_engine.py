from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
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
from src.utils.runtime_logger import logger
from src.utils.settings import settings


class GeminiDirectBenchmarkAnalysisEngine:
    async def analyze(self, context: BenchmarkAnalysisEngineContext) -> BenchmarkAnalysisEngineResult:
        started_at = time.perf_counter()
        model_name = (
            settings.benchmark_deep_dive_model_name
            or settings.gemini_quality_model_name
            or settings.gemini_model_name
        )
        raw_payload, token_probe = await asyncio.to_thread(
            self._analyze_sync,
            context=context,
            model_name=model_name,
        )
        normalized_payload = normalize_gemini_frontend_analysis(
            raw_payload,
            source_url=context.source_url,
        )
        analysis_raw_payload = build_gemini_direct_analysis_raw_payload(
            normalized_payload,
            source_url=context.source_url,
            token_probe=token_probe,
        )
        elapsed_ms = int((time.perf_counter() - started_at) * 1000)
        logger.info(
            "[GeminiDirectBenchmarkAnalysisEngine] benchmark 분석 완료 "
            f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} "
            f"model={model_name} elapsed_ms={elapsed_ms} input_tokens={token_probe.get('input_token_count')}"
        )
        return BenchmarkAnalysisEngineResult(
            analysis_version=str(normalized_payload.get("analysisVersion") or "gemini_direct_frontend_analysis.v1"),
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
        uploaded_file_name = ""
        try:
            prepared_source = prepare_benchmark_source(
                source_url=context.source_url,
                platform_type=context.platform_type,
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
            )
            file_uri = prepared_source.file_uri
            mime_type = prepared_source.mime_type
            if prepared_source.local_path is not None:
                uploaded_file = self._upload_local_video(
                    client=client,
                    local_path=prepared_source.local_path,
                    mime_type=prepared_source.mime_type,
                    display_name=f"benchmark-{context.benchmark_submission_id}",
                )
                uploaded_file_name = str(getattr(uploaded_file, "name", "") or "")
                file_uri = str(getattr(uploaded_file, "uri", "") or "")
                mime_type = str(getattr(uploaded_file, "mime_type", "") or prepared_source.mime_type)
                if not file_uri:
                    raise RuntimeError("Gemini uploaded file did not return a file URI")

            contents = types.Content(
                parts=[
                    types.Part(
                        file_data=types.FileData(file_uri=file_uri, mime_type=mime_type),
                        video_metadata=types.VideoMetadata(fps=1.0),
                    ),
                    types.Part(text=GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT),
                ]
            )
            token_result = client.models.count_tokens(model=model_name, contents=contents)
            config = types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=GEMINI_DIRECT_BENCHMARK_ANALYSIS_RESPONSE_SCHEMA,
            )
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config,
            )
        finally:
            if uploaded_file_name:
                self._delete_uploaded_file(client, uploaded_file_name)
            if prepared_source is not None:
                cleanup_prepared_benchmark_source(prepared_source)
            self._close_client(client)
        return self._parse_response_text(response.text), {
            "mode": prepared_source.mode if prepared_source is not None else "unknown",
            "model": model_name,
            "source_platform": context.platform_type,
            "input_token_count": int(getattr(token_result, "total_tokens", 0) or 0),
            **_usage_payload(response),
        }

    def _upload_local_video(
        self,
        *,
        client: Any,
        local_path: Path,
        mime_type: str,
        display_name: str,
    ) -> Any:
        uploaded_file = client.files.upload(
            file=local_path,
            config=types.UploadFileConfig(
                mime_type=mime_type,
                display_name=display_name,
            ),
        )
        return self._wait_for_uploaded_file(client=client, uploaded_file=uploaded_file)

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
    def _parse_response_text(text: str) -> dict[str, Any]:
        normalized = str(text or "").strip()
        if not normalized:
            raise RuntimeError("Gemini direct benchmark analysis returned an empty response")
        return json.loads(normalized)


def _usage_payload(response: Any) -> dict[str, Any]:
    metadata = getattr(response, "usage_metadata", None)
    if metadata is None:
        return {}
    return {
        "prompt_token_count": getattr(metadata, "prompt_token_count", None),
        "candidates_token_count": getattr(metadata, "candidates_token_count", None),
        "thoughts_token_count": getattr(metadata, "thoughts_token_count", None),
        "total_token_count": getattr(metadata, "total_token_count", None),
    }


def _file_state_name(file: Any) -> str:
    state = getattr(file, "state", "") or ""
    return str(getattr(state, "name", state) or "").upper()
