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
    GeminiVideoInputCandidate,
    GeminiVideoInputCandidateBuilder,
    GeminiVideoPartFactory,
    is_retryable_gemini_video_input_error,
)
from src.platform.benchmark.gemini_files_fallback import uploaded_gemini_video_file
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
from src.platform.benchmark.prompts.reference_analysis_prompt import (
    REFERENCE_ANALYSIS_RESPONSE_SCHEMA,
    build_reference_analysis_prompt,
    build_framework_stage_repair_transcript_context,
    build_reference_analysis_repair_prompt,
    build_reference_analysis_repair_schema,
)
from src.platform.reference_intelligence.contracts import (
    ReferenceIntelligenceContractError,
    build_reference_analysis_result,
    reference_validation_is_semantic,
    reference_validation_repair_family,
)
from src.platform.benchmark.scene_timeline_builder import (
    BenchmarkSceneTimelineError,
    finalize_benchmark_scene_timeline,
)
from src.platform.benchmark.scene_transcript_sanitizer import sanitize_scene_transcript_repetition
from src.platform.benchmark.source_materializer import (
    BenchmarkSourceMaterializationError,
    BenchmarkSourceDurationExceededError,
    PreparedBenchmarkSource,
    cleanup_prepared_benchmark_source,
    normalize_duration_sec,
    prepare_benchmark_source,
)
from src.platform.benchmark.apify_social_video_uri import cleanup_tiktok_kvs_record
from src.platform.benchmark.source_video_assets import (
    attach_source_video_asset_to_analysis_raw_payload,
    create_benchmark_source_video_asset,
)
from src.platform.benchmark.trusted_video_download import download_trusted_video_uri
from src.platform.benchmark.thumbnail_assets import (
    attach_thumbnail_asset_to_analysis_raw_payload,
    create_benchmark_thumbnail_asset,
    create_benchmark_thumbnail_asset_opportunistic,
)
from src.platform.benchmark.visual_motion_analysis import build_visual_motion_analysis
from src.platform.benchmark.workflow_logging import log_benchmark_workflow
from src.platform.observability.ai_events import emit_gemini_observability_event_sync
from src.utils.concurrency import thread_concurrency_limit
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


class _ExternalUriGenerationFailure(RuntimeError):
    def __init__(self, cause: BaseException, *, retryable: bool) -> None:
        super().__init__(str(cause))
        self.cause = cause
        self.retryable = retryable


_BENCHMARK_ANALYSIS_REPAIR_MAX_ATTEMPTS = 1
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
        if context.reference_mode == "REFERENCE_V1":
            return await self._analyze_reference_single_call(
                context=context,
                model_name=model_name,
            )
        else:
            raw_payload, token_probe = await asyncio.to_thread(
                self._analyze_sync_with_limiter,
                context=context,
                model_name=model_name,
            )
        normalized_payload = normalize_gemini_frontend_analysis(
            raw_payload,
            source_url=context.source_url,
            source_duration_sec=_optional_float(token_probe.get("source_duration_sec")),
        )
        finalizer_duration_sec = _optional_float(token_probe.get("source_duration_sec"))
        if finalizer_duration_sec is not None and finalizer_duration_sec > 0:
            normalized_payload = finalize_benchmark_scene_timeline(
                payload=normalized_payload,
                source_duration_sec=finalizer_duration_sec,
            )
        self._emit_progress(
            context,
            stage="analysis_normalization",
            stage_label="분석 결과를 바로 활용할 수 있는 형태로 준비하고 있습니다.",
            stage_index=15,
            percent=96,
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
        log_benchmark_workflow(
            logger,
            message="분석 raw payload 생성 실행",
            step="analysis_raw_payload_build",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
        )
        analysis_raw_payload = attach_source_video_asset_to_analysis_raw_payload(
            analysis_raw_payload,
            token_probe.get("source_video_asset"),
        )
        if context.reference_mode != "REFERENCE_V1":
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
            reference_thumbnail_storage_key=(
                getattr(token_probe.get("thumbnail_asset"), "storage_key", None)
                if context.reference_mode == "REFERENCE_V1"
                else None
            ),
            is_reference_result=context.reference_mode == "REFERENCE_V1",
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
                analysis_version="reference_analysis.v3",
                video_type_guess="",
                hook_summary=canonical["videoSummary"]["content"],
                edit_pace="",
                subtitle_style_summary="",
                narration_style_summary="",
                persuasion_structure_summary=canonical["videoSummary"]["flow"],
                target_audience_guess="",
                analysis_raw_payload={},
                reference_thumbnail_storage_key=getattr(thumbnail_asset, "storage_key", None),
                reference_analysis_result=canonical,
                reference_application_attempt=application_attempt,
                is_reference_result=True,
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
                        payload,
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
                                payload,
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

    def _run_benchmark_input_attempt(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
        client: Any,
        video_input: GeminiVideoInputCandidate,
        config: Any,
        stage_timings: list[dict[str, Any]],
        wrap_generation_failure: bool = False,
    ) -> tuple[Any, Any, Any, str, Any]:
        video_part = GeminiVideoPartFactory().build(video_input=video_input)
        contents = _build_benchmark_analysis_contents(video_part=video_part)
        log_benchmark_workflow(
            logger,
            message="메인 벤치마크 분석 입력 구성",
            step="gemini_analysis_context_apply",
            project_id=context.project_id,
            benchmark_submission_id=context.benchmark_submission_id,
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
        )
        try:
            response = self._generate_benchmark_response_with_retry(
                client=client,
                model_name=model_name,
                contents=contents,
                config=config,
                context=context,
                video_input=video_input,
            )
        except Exception as exc:
            if not wrap_generation_failure:
                raise
            raise _ExternalUriGenerationFailure(
                exc,
                retryable=self._raw_reference_error_is_retryable(exc),
            ) from exc
        self._emit_progress(
            context,
            stage="gemini_response_received",
            stage_label="Gemini 영상 분석 응답을 수신해 후처리하고 있습니다.",
            stage_index=11,
            percent=74,
        )
        return response, token_result, generation_started_at, video_input.method, video_part

    def _run_refreshed_external_uri_benchmark_attempt(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
        client: Any,
        config: Any,
        stage_timings: list[dict[str, Any]],
    ) -> tuple[Any, Any, Any, str, Any]:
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
            try:
                return self._run_benchmark_input_attempt(
                    context=context,
                    model_name=model_name,
                    client=client,
                    video_input=refreshed_candidates[0],
                    config=config,
                    stage_timings=stage_timings,
                    wrap_generation_failure=True,
                )
            except _ExternalUriGenerationFailure as exc:
                if not exc.retryable:
                    raise exc.cause
        finally:
            self._cleanup_reference_external_source(refreshed_source)

        with tempfile.TemporaryDirectory(prefix="benchmark-trusted-video-") as fallback_dir:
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
                try:
                    return self._run_benchmark_input_attempt(
                        context=context,
                        model_name=model_name,
                        client=client,
                        video_input=fallback_input,
                        config=config,
                        stage_timings=stage_timings,
                        wrap_generation_failure=True,
                    )
                except _ExternalUriGenerationFailure as exc:
                    raise exc.cause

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

    async def _analyze_reference_with_thumbnail(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        source_task = asyncio.create_task(
            asyncio.to_thread(
                prepare_benchmark_source,
                source_url=context.source_url,
                platform_type=context.platform_type,
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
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
                self._analyze_sync_with_limiter,
                context=context,
                model_name=model_name,
                prepared_source=prepared_source,
                cleanup_source=False,
            )
        )
        try:
            raw_payload, token_probe = await asyncio.shield(analysis_task)
            try:
                thumbnail_asset = await thumbnail_task
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Reference opportunistic thumbnail task failed; analysis continues: "
                    "error_type=%s project_id=%s benchmark_submission_id=%s",
                    type(exc).__name__,
                    context.project_id,
                    context.benchmark_submission_id,
                )
                thumbnail_asset = None
            token_probe["thumbnail_asset"] = thumbnail_asset
            return raw_payload, token_probe
        except asyncio.CancelledError:
            thumbnail_task.cancel()
            try:
                await thumbnail_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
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
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.warning(
                    "Reference opportunistic thumbnail task join failed: error_type=%s "
                    "project_id=%s benchmark_submission_id=%s",
                    type(exc).__name__,
                    context.project_id,
                    context.benchmark_submission_id,
                )
            try:
                await asyncio.to_thread(cleanup_prepared_benchmark_source, prepared_source)
            except Exception as exc:
                logger.warning(
                    "Reference prepared source cleanup failed: error_type=%s "
                    "project_id=%s benchmark_submission_id=%s",
                    type(exc).__name__,
                    context.project_id,
                    context.benchmark_submission_id,
                )

    def _analyze_sync_with_limiter(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
        prepared_source: PreparedBenchmarkSource | None = None,
        cleanup_source: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        with thread_concurrency_limit(
            "gemini.benchmark",
            settings.gemini_benchmark_concurrency,
            logger=logger,
        ):
            return self._analyze_sync(
                context=context,
                model_name=model_name,
                prepared_source=prepared_source,
                cleanup_source=cleanup_source,
            )

    def _analyze_sync(
        self,
        *,
        context: BenchmarkAnalysisEngineContext,
        model_name: str,
        prepared_source: PreparedBenchmarkSource | None = None,
        cleanup_source: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not settings.gemini_api_key and not settings.vertex_ai_enabled:
            raise RuntimeError("Gemini API key is not configured")
        client = self._create_client()
        thumbnail_asset = None
        source_video_asset = None
        stage_timings: list[dict[str, Any]] = []
        initial_external_cleanup_done = False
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
            if prepared_source is None:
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
            if context.reference_mode == "REFERENCE_V1":
                logger.info(
                    "Reference V1 persistent source and thumbnail asset builders skipped: "
                    "project_id=%s benchmark_submission_id=%s",
                    context.project_id,
                    context.benchmark_submission_id,
                )
            else:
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
            selected_input_method = ""
            selected_video_part: Any | None = None
            parsed_payload: dict[str, Any] | None = None

            if prepared_source.mode == "apify_external_uri":
                initial_attempt_succeeded = False
                try:
                    try:
                        (
                            response,
                            token_result,
                            generation_started_at,
                            selected_input_method,
                            selected_video_part,
                        ) = self._run_benchmark_input_attempt(
                            context=context,
                            model_name=model_name,
                            client=client,
                            video_input=input_candidates[0],
                            config=config,
                            stage_timings=stage_timings,
                            wrap_generation_failure=True,
                        )
                        initial_attempt_succeeded = True
                    except _ExternalUriGenerationFailure as exc:
                        if not exc.retryable:
                            raise exc.cause
                finally:
                    initial_external_cleanup_done = True
                    self._cleanup_reference_external_source(prepared_source)

                if not initial_attempt_succeeded:
                    (
                        response,
                        token_result,
                        generation_started_at,
                        selected_input_method,
                        selected_video_part,
                    ) = self._run_refreshed_external_uri_benchmark_attempt(
                        context=context,
                        model_name=model_name,
                        client=client,
                        config=config,
                        stage_timings=stage_timings,
                    )
            else:
                for input_index, video_input in enumerate(input_candidates):
                    is_last_input = input_index >= len(input_candidates) - 1
                    try:
                        (
                            response,
                            token_result,
                            generation_started_at,
                            selected_input_method,
                            selected_video_part,
                        ) = self._run_benchmark_input_attempt(
                            context=context,
                            model_name=model_name,
                            client=client,
                            video_input=video_input,
                            config=config,
                            stage_timings=stage_timings,
                        )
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
            if (
                prepared_source is not None
                and prepared_source.mode == "apify_external_uri"
                and not initial_external_cleanup_done
            ):
                self._cleanup_reference_external_source(prepared_source)
            if cleanup_source and prepared_source is not None:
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
        try:
            repaired_payload = finalize_benchmark_scene_timeline(
                payload=parsed_payload,
                source_duration_sec=float(source_duration_sec or 0.0),
            )
        except BenchmarkSceneTimelineError as exc:
            logger.warning(
                "[GeminiDirectBenchmarkAnalysisEngine] 초기 scene timeline finalization 실패; repair loop 진입 "
                f"project_id={context.project_id} benchmark_submission_id={context.benchmark_submission_id} detail={exc}"
            )
            repaired_payload = parsed_payload

        validation = validate_gemini_frontend_analysis_scene_contract(
            repaired_payload,
            source_url=context.source_url,
            source_duration_sec=source_duration_sec,
        )
        if validation.passed and not validation.quality_issues:
            log_benchmark_workflow(
                logger,
                message="장면 구조 검증 통과",
                step="analysis_scene_validation_passed",
                project_id=context.project_id,
                benchmark_submission_id=context.benchmark_submission_id,
                scene_count=len(_analysis_scenes(repaired_payload)),
            )
            return repaired_payload

        for attempt in range(1, _BENCHMARK_ANALYSIS_REPAIR_MAX_ATTEMPTS + 1):
            repair_started_at = time.perf_counter()
            repair_prompt = _build_benchmark_analysis_repair_prompt(
                payload=repaired_payload,
                validation=validation,
                source_duration_sec=source_duration_sec,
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
            candidate_payload = finalize_benchmark_scene_timeline(
                payload=candidate_payload,
                source_duration_sec=float(source_duration_sec or 0.0),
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


def _build_benchmark_analysis_contents(
    *,
    video_part: Any,
) -> types.Content:
    parts = [
        video_part,
        types.Part(text=GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT),
    ]
    return types.Content(parts=parts)


def _benchmark_analysis_max_output_tokens() -> int:
    return max(1024, int(settings.benchmark_analysis_max_output_tokens or 16000))


def _build_benchmark_analysis_repair_prompt(
    *,
    payload: dict[str, Any],
    validation: BenchmarkSceneValidationResult,
    source_duration_sec: float | None,
) -> str:
    scenes = _analysis_scenes(payload)
    issue_lines = [
        f"- kind={issue.kind}, scene_number={issue.scene_number}, "
        f"start={issue.start_time_sec}, end={issue.end_time_sec}, "
        f"expected={issue.expected_time_sec}, fragments={issue.fragment_count}: {issue.message}"
        for issue in (*validation.issues, *validation.quality_issues)
    ]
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
        "- scene_duration 또는 dense_scene은 품질 개선 신호입니다. 실제 의미 경계를 우선하고, 가능하면 10초 안팎(권장 7~13초)으로 조정하세요.\n"
        "- scene count와 scene duration만으로 타임라인을 실패 처리하지 마세요.\n"
        "- dense_scene이 있으면 해당 scene 안에 몰린 자막/나레이션/행동 단계를 시간 순서대로 여러 scene으로 분리하세요.\n"
        "- 빠진 transcript sentence가 있으면 해당 sentence를 정확히 한 scene에는 배정하세요. 같은 sentence를 여러 scene에 중복 배정하지 마세요.\n"
        "- 한 scene에 여러 transcript sentence가 들어갈 수 있습니다.\n"
        "- 가능한 각 scene은 10초 안팎을 목표로 하되, 의미 경계와 전체 coverage를 우선하세요.\n"
        "- 문장 중간에서 scene을 끊지 마세요.\n"
        "- display와 narration은 동일 scene timing에 맞춰 정렬하되, subtitle_dominant route에서는 display timing을 우선하세요.\n"
        "- scene_role은 hook, problem_setup, proof_or_demo, payoff, cta, resolution 중 하나만 쓰세요. context, intro, setup 같은 임의 라벨은 쓰지 마세요.\n"
        "- 앞에 이미 나온 문장을 이유 없이 뒤로 회귀시키지 마세요. 단, 영상 뒤에서 실제로 다시 나온 문장은 해당 뒤 구간에 유지하세요.\n"
        "- scene start_time_sec/end_time_sec는 0초부터 원본 영상 마지막 초까지 2초 이내 오차로 이어져야 합니다.\n"
        "- 모든 scene의 시간 범위는 유한해야 하며, 앞뒤 순서·coverage·gap·overlap을 깨지 마세요.\n"
        "- 길이와 scene 수만으로 최종 실패 처리하지 않습니다. 전체 coverage/order/gap/overlap/finite 검증을 우선합니다.\n"
        "- 관찰하지 않은 장면, 자막, 나레이션을 만들지 마세요.\n\n"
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


def _validation_issue_summary(validation: BenchmarkSceneValidationResult) -> list[dict[str, Any]]:
    fatal = [
        {
            "severity": "fatal",
            "kind": issue.kind,
            "scene_number": issue.scene_number,
            "start_time_sec": issue.start_time_sec,
            "end_time_sec": issue.end_time_sec,
            "expected_time_sec": issue.expected_time_sec,
            "fragment_count": issue.fragment_count,
        }
        for issue in validation.issues
    ]
    quality = [
        {
            "severity": "quality",
            "kind": issue.kind,
            "scene_number": issue.scene_number,
            "start_time_sec": issue.start_time_sec,
            "end_time_sec": issue.end_time_sec,
            "expected_time_sec": issue.expected_time_sec,
            "fragment_count": issue.fragment_count,
        }
        for issue in validation.quality_issues
    ]
    return [*fatal, *quality]


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _benchmark_analysis_thinking_config(model_name: str) -> tuple[types.ThinkingConfig | None, dict[str, Any]]:
    level = _benchmark_analysis_thinking_level() or "low"
    return types.ThinkingConfig(thinking_level=level), {"thinking_level": level}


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
