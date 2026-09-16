from __future__ import annotations

import asyncio
import json
import tempfile
import time
from copy import deepcopy
from decimal import Decimal
from json import JSONDecodeError
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from src.platform.benchmark.engines.base import (
    BenchmarkAnalysisEngineContext,
    BenchmarkAnalysisEngineResult,
    duration_sec_to_json_number,
)
from src.platform.benchmark.gemini_video_inputs import (
    GeminiVideoInputCandidateBuilder,
    GeminiVideoPartFactory,
    is_retryable_gemini_video_input_error,
)
from src.platform.benchmark.gemini_files_fallback import uploaded_gemini_video_file
from src.platform.benchmark.prompts.reference_analysis_prompt import (
    REFERENCE_ANALYSIS_RESPONSE_SCHEMA,
    build_reference_analysis_prompt,
    build_framework_stage_repair_transcript_context,
    build_reference_analysis_repair_prompt,
    build_reference_analysis_repair_schema,
)
from src.platform.benchmark.reference_analysis_timestamps import normalize_reference_analysis_timestamps
from src.platform.reference_intelligence.contracts import (
    ReferenceIntelligenceContractError,
    build_reference_analysis_result,
    reference_validation_is_semantic,
    reference_validation_repair_family,
)
from src.platform.benchmark.source_materializer import (
    BenchmarkSourceMaterializationError,
    BenchmarkSourceDurationExceededError,
    PreparedBenchmarkSource,
    cleanup_prepared_benchmark_source,
    normalize_duration_sec,
    prepare_benchmark_source,
)
from src.platform.benchmark.apify_social_video_uri import cleanup_tiktok_kvs_record
from src.platform.benchmark.trusted_video_download import download_trusted_video_uri
from src.platform.benchmark.thumbnail_assets import create_benchmark_thumbnail_asset_opportunistic
from src.platform.benchmark.workflow_logging import log_benchmark_workflow
from src.utils.runtime_logger import logger
from src.utils.settings import settings


class GeminiDirectAnalysisResponseError(RuntimeError):
    """Raised when Gemini direct benchmark analysis returns unusable JSON."""

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        provider_diagnostics: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.provider_diagnostics = provider_diagnostics or {}


class ReferenceAnalysisGenerationError(RuntimeError):
    """Typed terminal error after the Reference application retry budget."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        stage: str,
        application_attempt: int,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.stage = stage
        self.application_attempt = application_attempt
        self.retryable = retryable


_REFERENCE_VALIDATION_REPAIR_MAX_ROUNDS = 3
_REFERENCE_EMPTY_RESPONSE_MAX_ATTEMPTS = 3


def _reference_generation_status_code(exc: BaseException) -> int:
    try:
        return int(getattr(exc, "status_code", 0) or getattr(exc, "code", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _reference_generation_failure_code(exc: BaseException) -> str:
    status_code = _reference_generation_status_code(exc)
    return "PROVIDER_RATE_LIMITED" if status_code == 429 or "429" in str(exc or "") else "INTERNAL"


def _reference_repair_allowed_scene_ids(payload: dict[str, Any], *, family: str) -> list[str] | None:
    if family != "frameworkStages":
        return None
    scenes = payload.get("scenes")
    if not isinstance(scenes, list):
        return None
    scene_ids: list[str] = []
    seen: set[str] = set()
    for scene in scenes:
        if not isinstance(scene, dict):
            return None
        scene_id = scene.get("id")
        if not isinstance(scene_id, str) or not scene_id.strip() or scene_id in seen:
            return None
        seen.add(scene_id)
        scene_ids.append(scene_id)
    return scene_ids or None


def _merge_reference_validation_repair(payload: dict[str, Any], *, family: str, repair: dict[str, Any]) -> dict[str, Any]:
    """Return a new V3 payload after a single closed replacement family."""
    if set(repair) != {family}:
        raise GeminiDirectAnalysisResponseError("reference repair returned keys outside its declared family")
    merged = deepcopy(payload)
    replacement = repair[family]
    if family == "videoEvidence":
        if not isinstance(replacement, dict) or set(replacement) != {"stageId", "videoEvidence"}:
            raise GeminiDirectAnalysisResponseError("videoEvidence repair has an invalid closed shape")
        stage_id = replacement["stageId"]
        stages = merged.get("frameworkStages")
        if not isinstance(stage_id, str) or not isinstance(stages, list):
            raise GeminiDirectAnalysisResponseError("videoEvidence repair cannot resolve its stage")
        matches = [stage for stage in stages if isinstance(stage, dict) and stage.get("id") == stage_id]
        if len(matches) != 1:
            raise GeminiDirectAnalysisResponseError("videoEvidence repair cannot resolve exactly one stage")
        matches[0]["videoEvidence"] = replacement["videoEvidence"]
        return merged
    merged[family] = replacement
    return merged


class GeminiDirectBenchmarkAnalysisEngine:
    async def analyze(self, context: BenchmarkAnalysisEngineContext) -> BenchmarkAnalysisEngineResult:
        if context.reference_mode != "REFERENCE_V1":
            raise ValueError("benchmark analysis only supports REFERENCE_V1")
        model_name = (
            settings.benchmark_analysis_model_name
            or settings.gemini_quality_model_name
            or settings.gemini_model_name
        )
        return await self._analyze_reference_single_call(
            context=context,
            model_name=model_name,
        )

    async def _analyze_reference_single_call(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
    ) -> BenchmarkAnalysisEngineResult:
        """Run the approved one-call Reference path and join its private thumbnail task."""
        source_task = asyncio.create_task(
            asyncio.to_thread(
                self._prepare_reference_source_with_retry,
                context=context,
            )
        )
        try:
            prepared_source = await asyncio.shield(source_task)
        except asyncio.CancelledError:
            try:
                prepared_source = await asyncio.shield(source_task)
            except asyncio.CancelledError:
                prepared_source = None
            if prepared_source is not None:
                await asyncio.to_thread(cleanup_prepared_benchmark_source, prepared_source)
            raise
        thumbnail_task = asyncio.create_task(
            create_benchmark_thumbnail_asset_opportunistic(
                prepared_source=prepared_source,
                project_id=context.project_id,
                user_id=context.user_id,
                benchmark_submission_id=context.benchmark_submission_id,
                source_url=context.source_url,
            )
        )
        analysis_task = asyncio.create_task(
            asyncio.to_thread(
                self._run_reference_single_call,
                context=context,
                model_name=model_name,
                prepared_source=prepared_source,
            )
        )
        try:
            canonical, application_attempt, canonical_duration_sec = await asyncio.shield(analysis_task)
            try:
                thumbnail_asset = await thumbnail_task
            except Exception as exc:
                logger.warning("Reference thumbnail failed; continuing without private thumbnail: %s", type(exc).__name__)
                thumbnail_asset = None
            return BenchmarkAnalysisEngineResult(
                reference_thumbnail_storage_key=getattr(thumbnail_asset, "storage_key", None),
                reference_analysis_result=canonical,
                reference_application_attempt=application_attempt,
                reference_duration_sec=canonical_duration_sec,
            )
        except asyncio.CancelledError:
            try:
                await asyncio.shield(analysis_task)
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
            raise
        finally:
            if not thumbnail_task.done():
                thumbnail_task.cancel()
            try:
                await thumbnail_task
            except (asyncio.CancelledError, Exception):
                pass
            if not analysis_task.done():
                try:
                    await asyncio.shield(analysis_task)
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
            await asyncio.to_thread(cleanup_prepared_benchmark_source, prepared_source)

    def _run_reference_generation_attempt(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
        client: Any,
        video_input: GeminiVideoInputCandidate,
        canonical_reference_duration_sec: Decimal,
        application_attempt: int,
    ) -> tuple[dict[str, Any], int, Decimal]:
        video_part = GeminiVideoPartFactory().build(video_input=video_input)
        config = types.GenerateContentConfig(
            max_output_tokens=int(settings.benchmark_analysis_max_output_tokens or 32768),
            response_mime_type="application/json",
            response_json_schema=deepcopy(REFERENCE_ANALYSIS_RESPONSE_SCHEMA),
            media_resolution=types.MediaResolution.MEDIA_RESOLUTION_HIGH,
            thinking_config=types.ThinkingConfig(thinking_level="low"),
        )
        contents = types.Content(
            parts=[
                video_part,
                types.Part(text=build_reference_analysis_prompt(duration_sec=canonical_reference_duration_sec)),
            ]
        )
        primary_generation_failed = False
        try:
            try:
                payload = self._generate_reference_payload_with_empty_response_retry(
                    client=client,
                    model_name=model_name,
                    contents=contents,
                    config=config,
                    context=context,
                    application_attempt=application_attempt,
                    phase="primary",
                )
            except Exception:
                primary_generation_failed = True
                raise
            repair_round = 0
            while True:
                try:
                    canonical = build_reference_analysis_result(
                        normalize_reference_analysis_timestamps(payload),
                        reference_analysis_id=context.reference_analysis_id,
                        source_id=context.source_id,
                        duration_sec=canonical_reference_duration_sec,
                    )
                    break
                except ReferenceIntelligenceContractError as validation_error:
                    diagnostic = validation_error.diagnostic
                    family = reference_validation_repair_family(diagnostic)
                    if repair_round >= _REFERENCE_VALIDATION_REPAIR_MAX_ROUNDS:
                        if reference_validation_is_semantic(diagnostic):
                            canonical = build_reference_analysis_result(
                                normalize_reference_analysis_timestamps(payload),
                                reference_analysis_id=context.reference_analysis_id,
                                source_id=context.source_id,
                                duration_sec=canonical_reference_duration_sec,
                                allow_semantic_warnings=True,
                            )
                            log_benchmark_workflow(
                                logger,
                                message="레퍼런스 의미 품질 경고로 결과 반환",
                                step="reference_result_validation_warning",
                                project_id=context.project_id,
                                benchmark_submission_id=context.benchmark_submission_id,
                                reference_analysis_id=context.reference_analysis_id,
                                validation_path=diagnostic.validation_path if diagnostic else "reference_result",
                                validation_rule=diagnostic.validation_rule if diagnostic else "contract",
                            )
                            break
                        raise
                    if family is None:
                        raise
                    allowed_scene_ids = _reference_repair_allowed_scene_ids(payload, family=family)
                    allowed_transcript_ids = None
                    transcript_context_json = None
                    if family == "frameworkStages":
                        try:
                            allowed_transcript_ids, transcript_context_json = build_framework_stage_repair_transcript_context(
                                payload.get("transcriptSegments")
                            )
                        except ValueError as exc:
                            raise GeminiDirectAnalysisResponseError("reference repair transcript context is invalid") from exc
                    repair_config = types.GenerateContentConfig(
                        max_output_tokens=int(settings.benchmark_analysis_max_output_tokens or 32768),
                        response_mime_type="application/json",
                        response_json_schema=build_reference_analysis_repair_schema(
                            family,
                            allowed_scene_ids=allowed_scene_ids,
                            allowed_transcript_ids=allowed_transcript_ids,
                        ),
                        media_resolution=types.MediaResolution.MEDIA_RESOLUTION_HIGH,
                        thinking_config=types.ThinkingConfig(thinking_level="low"),
                    )
                    repair_contents = types.Content(
                        parts=[
                            video_part,
                            types.Part(
                                text=build_reference_analysis_repair_prompt(
                                    family=family,
                                    validation_path=diagnostic.validation_path if diagnostic else "reference_result",
                                    validation_rule=diagnostic.validation_rule if diagnostic else "contract",
                                    duration_sec=canonical_reference_duration_sec,
                                    allowed_scene_ids=allowed_scene_ids,
                                    transcript_context_json=transcript_context_json,
                                )
                            ),
                        ]
                    )
                    repair = self._generate_reference_payload_with_empty_response_retry(
                        client=client,
                        model_name=model_name,
                        contents=repair_contents,
                        config=repair_config,
                        context=context,
                        application_attempt=application_attempt,
                        phase="repair",
                    )
                    payload = _merge_reference_validation_repair(payload, family=family, repair=repair)
                    repair_round += 1
            return canonical, application_attempt, canonical_reference_duration_sec
        except Exception as exc:
            if isinstance(exc, ReferenceIntelligenceContractError) and exc.diagnostic is not None:
                diagnostic = exc.diagnostic
                log_benchmark_workflow(
                    logger,
                    message="레퍼런스 결과 계약 검증 실패",
                    step="reference_result_validation_failed",
                    project_id=context.project_id,
                    benchmark_submission_id=context.benchmark_submission_id,
                    reference_analysis_id=context.reference_analysis_id,
                    reference_application_attempt=application_attempt,
                    validation_path=diagnostic.validation_path,
                    validation_rule=diagnostic.validation_rule,
                    expected_category=diagnostic.expected_category,
                    actual_type=diagnostic.actual_type,
                    actual_count=diagnostic.actual_count,
                )
            if isinstance(exc, GeminiDirectAnalysisResponseError):
                inner_reason = "RESPONSE_VALIDATION"
            elif isinstance(exc, (ReferenceIntelligenceContractError, ValueError)):
                inner_reason = "RESULT_VALIDATION"
            elif _reference_generation_failure_code(exc) == "PROVIDER_RATE_LIMITED":
                inner_reason = "PROVIDER_RATE_LIMIT"
            else:
                inner_reason = "GENERATION_INTERNAL"
            stage = "VALIDATION" if isinstance(exc, (GeminiDirectAnalysisResponseError, ValueError)) else "GEMINI"
            log_benchmark_workflow(
                logger,
                message="레퍼런스 생성 실패",
                step="reference_generation_failed",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                reference_analysis_id=context.reference_analysis_id,
                reference_failure_stage=stage,
                reference_inner_reason=inner_reason,
                reference_application_attempt=application_attempt,
            )
            code = _reference_generation_failure_code(exc)
            raise ReferenceAnalysisGenerationError(
                f"reference Gemini generation failed: {type(exc).__name__}",
                code=code,
                stage=stage,
                application_attempt=application_attempt,
                retryable=primary_generation_failed and self._raw_reference_error_is_retryable(exc),
            ) from exc

    @staticmethod
    def _generate_reference_payload_with_empty_response_retry(
        *,
        client: Any,
        model_name: str,
        contents: Any,
        config: Any,
        context: BenchmarkAnalysisEngineContext,
        application_attempt: int,
        phase: str,
    ) -> dict[str, Any]:
        retry_delay_seconds = max(0.0, float(settings.benchmark_analysis_generate_retry_delay_seconds or 0.0))
        for response_attempt in range(1, _REFERENCE_EMPTY_RESPONSE_MAX_ATTEMPTS + 1):
            response = client.models.generate_content(model=model_name, contents=contents, config=config)
            log_benchmark_workflow(
                logger,
                message="레퍼런스 Gemini 토큰 사용량",
                step="reference_gemini_usage",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                reference_analysis_id=context.reference_analysis_id,
                model_name=model_name,
                reference_application_attempt=application_attempt,
                reference_generation_phase=phase,
                reference_response_attempt=response_attempt,
                gemini_finish_reason=_finish_reason(response),
                max_output_tokens=getattr(config, "max_output_tokens", None),
                **_usage_payload(response),
            )
            try:
                return GeminiDirectBenchmarkAnalysisEngine._parse_response_payload(response)
            except GeminiDirectAnalysisResponseError as exc:
                if not exc.retryable:
                    raise
                log_benchmark_workflow(
                    logger,
                    message="레퍼런스 Gemini 빈 응답",
                    step="reference_empty_response",
                    project_id=context.project_id,
                    benchmark_submission_id=context.benchmark_submission_id,
                    reference_analysis_id=context.reference_analysis_id,
                    reference_application_attempt=application_attempt,
                    reference_generation_phase=phase,
                    reference_empty_response_attempt=response_attempt,
                    reference_empty_response_max_attempts=_REFERENCE_EMPTY_RESPONSE_MAX_ATTEMPTS,
                    **exc.provider_diagnostics,
                )
                if response_attempt >= _REFERENCE_EMPTY_RESPONSE_MAX_ATTEMPTS:
                    raise
                log_benchmark_workflow(
                    logger,
                    message="레퍼런스 Gemini 빈 응답 재시도",
                    step="reference_empty_response_retry",
                    project_id=context.project_id,
                    benchmark_submission_id=context.benchmark_submission_id,
                    reference_analysis_id=context.reference_analysis_id,
                    reference_application_attempt=application_attempt,
                    reference_generation_phase=phase,
                    reference_empty_response_attempt=response_attempt,
                    reference_empty_response_max_attempts=_REFERENCE_EMPTY_RESPONSE_MAX_ATTEMPTS,
                    retry_delay_seconds=retry_delay_seconds,
                )
                if retry_delay_seconds > 0:
                    time.sleep(retry_delay_seconds)
        raise RuntimeError("reference empty response retry loop exited unexpectedly")

    @staticmethod
    def _raw_reference_error_is_retryable(exc: BaseException) -> bool:
        try:
            return is_retryable_gemini_video_input_error(exc)
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _reference_error_is_retryable(exc: BaseException) -> bool:
        if isinstance(exc, ReferenceAnalysisGenerationError):
            return exc.retryable
        return GeminiDirectBenchmarkAnalysisEngine._raw_reference_error_is_retryable(exc)

    @staticmethod
    def _cleanup_reference_external_source(prepared_source: PreparedBenchmarkSource) -> None:
        if prepared_source.apify_kvs_store_id and prepared_source.apify_kvs_record_key:
            cleanup_tiktok_kvs_record(
                store_id=prepared_source.apify_kvs_store_id,
                record_key=prepared_source.apify_kvs_record_key,
                token=str(settings.apify_token or ""),
            )

    def _run_reference_single_call(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
        prepared_source: PreparedBenchmarkSource,
    ) -> tuple[dict[str, Any], int, Decimal]:
        raw_duration_sec = prepared_source.duration_sec
        if raw_duration_sec is None:
            raise ReferenceAnalysisGenerationError(
                "reference source duration is unavailable",
                code="DURATION_CONTRACT_INVALID",
                stage="SOURCE",
                application_attempt=1,
            )
        try:
            canonical_reference_duration_sec = normalize_duration_sec(raw_duration_sec)
        except BenchmarkSourceMaterializationError as exc:
            raise ReferenceAnalysisGenerationError(
                "reference source duration is not canonical",
                code="DURATION_CONTRACT_INVALID",
                stage="SOURCE",
                application_attempt=1,
            ) from exc
        client = self._create_client()
        try:
            if prepared_source.mode != "apify_external_uri":
                candidates = GeminiVideoInputCandidateBuilder().build(
                    source_url=context.source_url,
                    platform_type=context.platform_type,
                    prepared_source=prepared_source,
                    source_video_asset=None,
                )
                if not candidates:
                    raise GeminiDirectAnalysisResponseError("reference source produced no Gemini input")
                return self._run_reference_generation_attempt(
                    context=context,
                    model_name=model_name,
                    client=client,
                    video_input=candidates[0],
                    canonical_reference_duration_sec=canonical_reference_duration_sec,
                    application_attempt=1,
                )

            try:
                candidates = GeminiVideoInputCandidateBuilder().build(
                    source_url=context.source_url,
                    platform_type=context.platform_type,
                    prepared_source=prepared_source,
                    source_video_asset=None,
                )
                if not candidates:
                    raise GeminiDirectAnalysisResponseError("reference source produced no Gemini input")
                try:
                    return self._run_reference_generation_attempt(
                        context=context,
                        model_name=model_name,
                        client=client,
                        video_input=candidates[0],
                        canonical_reference_duration_sec=canonical_reference_duration_sec,
                        application_attempt=1,
                    )
                except ReferenceAnalysisGenerationError as exc:
                    if not self._reference_error_is_retryable(exc):
                        raise
            finally:
                self._cleanup_reference_external_source(prepared_source)

            refreshed_source = prepare_benchmark_source(
                source_url=context.source_url,
                platform_type=context.platform_type,
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
            )
            try:
                refreshed_candidates = GeminiVideoInputCandidateBuilder().build(
                    source_url=context.source_url,
                    platform_type=context.platform_type,
                    prepared_source=refreshed_source,
                    source_video_asset=None,
                )
                if not refreshed_candidates:
                    raise GeminiDirectAnalysisResponseError("refreshed reference source produced no Gemini input")
                try:
                    return self._run_reference_generation_attempt(
                        context=context,
                        model_name=model_name,
                        client=client,
                        video_input=refreshed_candidates[0],
                        canonical_reference_duration_sec=canonical_reference_duration_sec,
                        application_attempt=2,
                    )
                except ReferenceAnalysisGenerationError as exc:
                    if not self._reference_error_is_retryable(exc):
                        raise

                with tempfile.TemporaryDirectory(prefix="reference-trusted-video-") as fallback_dir:
                    fallback_path = download_trusted_video_uri(
                        uri=refreshed_source.file_uri,
                        output_dir=Path(fallback_dir),
                        timeout_seconds=float(settings.apify_instagram_download_timeout_seconds or 180.0),
                        max_bytes=int(settings.benchmark_source_video_asset_max_upload_bytes or 0),
                    )
                    with uploaded_gemini_video_file(
                        client=client,
                        local_path=fallback_path,
                        mime_type=refreshed_source.mime_type or "video/mp4",
                    ) as fallback_input:
                        return self._run_reference_generation_attempt(
                            context=context,
                            model_name=model_name,
                            client=client,
                            video_input=fallback_input,
                            canonical_reference_duration_sec=canonical_reference_duration_sec,
                            application_attempt=2,
                        )
            finally:
                self._cleanup_reference_external_source(refreshed_source)
        finally:
            if prepared_source.mode != "apify_external_uri":
                self._cleanup_reference_external_source(prepared_source)
            self._close_client(client)

    @staticmethod
    def _prepare_reference_source_with_retry(
        *,
        context: BenchmarkAnalysisEngineContext,
    ) -> PreparedBenchmarkSource:
        last_error: Exception | None = None
        for application_attempt in range(1, 3):
            try:
                return prepare_benchmark_source(
                    source_url=context.source_url,
                    platform_type=context.platform_type,
                    project_id=context.project_id,
                    benchmark_submission_id=context.benchmark_submission_id,
                )
            except BenchmarkSourceDurationExceededError:
                raise
            except BenchmarkSourceMaterializationError as exc:
                last_error = exc
                try:
                    setattr(exc, "application_attempt", application_attempt)
                except Exception:
                    pass
                if application_attempt == 2:
                    raise
                time.sleep(float(settings.benchmark_analysis_generate_retry_delay_seconds or 30.0))
        raise last_error or RuntimeError("reference source preparation retry exhausted")

    def _create_client(self):
        http_options = types.HttpOptions(
            timeout=600000,
            retry_options=types.HttpRetryOptions(attempts=0),
        )
        if settings.vertex_ai_enabled:
            return genai.Client(
                vertexai=True,
                project=settings.google_cloud_project,
                location=settings.google_cloud_location,
                http_options=http_options,
            )
        return genai.Client(api_key=settings.gemini_api_key, http_options=http_options)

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
            raise GeminiDirectAnalysisResponseError(
                "Gemini direct benchmark analysis returned an empty response",
                retryable=True,
                provider_diagnostics=_empty_response_provider_diagnostics(response),
            )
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


def _empty_response_provider_diagnostics(response: Any | None) -> dict[str, Any]:
    candidates = getattr(response, "candidates", None) or []
    first_candidate = candidates[0] if candidates else None
    return {
        "gemini_finish_reason": _finish_reason(response),
        "gemini_prompt_feedback": _prompt_feedback_payload(getattr(response, "prompt_feedback", None)),
        "gemini_safety_ratings": _safety_ratings_payload(
            getattr(first_candidate, "safety_ratings", None) if first_candidate is not None else None
        ),
    }


def _prompt_feedback_payload(feedback: Any | None) -> dict[str, Any]:
    if feedback is None:
        return {}
    return {
        "block_reason": _sdk_enum_name(getattr(feedback, "block_reason", None)),
        "block_reason_message": str(getattr(feedback, "block_reason_message", "") or ""),
        "safety_ratings": _safety_ratings_payload(getattr(feedback, "safety_ratings", None)),
    }


def _safety_ratings_payload(ratings: Any) -> list[dict[str, Any]]:
    if not isinstance(ratings, (list, tuple)):
        return []
    return [
        {
            "category": _sdk_enum_name(getattr(rating, "category", None)),
            "probability": _sdk_enum_name(getattr(rating, "probability", None)),
            "probability_score": getattr(rating, "probability_score", None),
            "severity": _sdk_enum_name(getattr(rating, "severity", None)),
            "severity_score": getattr(rating, "severity_score", None),
            "blocked": getattr(rating, "blocked", None),
        }
        for rating in ratings
    ]


def _sdk_enum_name(value: Any) -> str:
    return str(getattr(value, "name", value) or "")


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
