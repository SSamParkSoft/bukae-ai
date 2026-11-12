from __future__ import annotations

import asyncio
import json
import math
from typing import Any
from urllib.parse import parse_qs, urlparse

from temporalio import activity
from temporalio.exceptions import ApplicationError

from src.platform.benchmark.benchmark_runtime import build_benchmark_analysis_async
from src.platform.benchmark.engines.base import duration_sec_to_json_number
from src.platform.benchmark.source_materializer import (
    BenchmarkSourceAccessRestrictedError,
    BenchmarkSourceDurationExceededError,
    BenchmarkSourceMaterializationError,
    cleanup_prepared_benchmark_source,
    cleanup_prepared_source_external_uri,
    prepared_source_to_payload,
    prepared_source_from_payload,
    PREPARED_REFERENCE_SOURCE_VERSION,
    normalize_duration_sec,
    prepare_benchmark_source,
    _duration_from_metadata,
    _probe_direct_video_metadata,
)
from src.platform.contracts import (
    REFERENCE_ACTIVITY_ANALYZE_INDIVIDUAL,
    REFERENCE_ACTIVITY_FETCH_METADATA,
    REFERENCE_ACTIVITY_CLEANUP_PREPARED_SOURCE,
    REFERENCE_INDIVIDUAL_PAYLOAD_VERSION,
    REFERENCE_INTELLIGENCE_TASK_QUEUE,
    REFERENCE_METADATA_PAYLOAD_VERSION,
)
from src.platform.reference_intelligence.contracts import (
    build_reference_analysis_result,
    build_individual_reference_result,
    build_reference_metadata,
    MAX_REFERENCE_DURATION_SEC,
    REFERENCE_RESULT_MAX_BYTES,
    ReferenceIntelligenceContractError,
    require_canonical_duration_sec,
    _require_uuid,
)
from src.platform.reference_intelligence.youtube_data_api import (
    YouTubeDataApiError,
    fetch_youtube_video_metadata,
)


from src.platform.reference_intelligence.source_metadata import bound_source_metadata


REFERENCE_ANALYSIS_FAILURE_TYPE = "REFERENCE_ANALYSIS_FAILURE"
REFERENCE_ANALYSIS_ERROR_VERSION = "reference-analysis-error.v1"
_REFERENCE_ANALYSIS_PLATFORMS = frozenset({"YOUTUBE", "TIKTOK", "INSTAGRAM"})
_REFERENCE_ACTIVITY_HEARTBEAT_INTERVAL = 5.0


async def _run_reference_activity_with_heartbeat(operation: Any, payload: dict[str, Any]) -> dict[str, Any]:
    if not activity.in_activity():
        return await operation(payload)
    activity.heartbeat()

    async def heartbeat_loop() -> None:
        while True:
            await asyncio.sleep(_REFERENCE_ACTIVITY_HEARTBEAT_INTERVAL)
            activity.heartbeat()

    heartbeat_task = asyncio.create_task(heartbeat_loop())
    try:
        return await operation(payload)
    finally:
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass


def _payload(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReferenceIntelligenceContractError("reference activity payload must be an object")
    return dict(value)


def _payload_version(payload: dict[str, Any], expected: str) -> None:
    actual = payload.get("payloadVersion") or payload.get("schemaVersion")
    if actual not in {expected, ""}:
        raise ReferenceIntelligenceContractError(f"expected payload version {expected}, got {actual}")


def _source_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    source = payload.get("source")
    if isinstance(source, dict):
        return dict(source)
    return {
        "originalUrl": payload.get("originalUrl") or payload.get("sourceUrl"),
        "platform": payload.get("platform"),
        "platformVideoId": payload.get("platformVideoId"),
        "durationSec": payload.get("durationSec"),
    }


def _reference_identifiers(payload: dict[str, Any]) -> tuple[str, str]:
    reference_analysis_id = _require_uuid(
        payload.get("referenceAnalysisId") or payload.get("analysisId"),
        "referenceAnalysisId",
    )
    source_id = _require_uuid(payload.get("sourceId"), "sourceId")
    return reference_analysis_id, source_id


def _canonical_reference_platform(*values: Any) -> str:
    for value in values:
        platform = str(value or "").strip().upper()
        if platform in _REFERENCE_ANALYSIS_PLATFORMS:
            return platform
    return ""


def _reference_runtime_context(payload: dict[str, Any]) -> dict[str, Any]:
    context_value = payload.get("analysisContext")
    context = dict(context_value) if isinstance(context_value, dict) else dict(payload)
    context["sourceId"] = _require_uuid(payload.get("sourceId"), "sourceId")
    source = _source_from_payload(payload)
    platform = _canonical_reference_platform(
        context.get("platformType"),
        source.get("platform"),
        payload.get("platform"),
    )
    if not platform:
        raise ReferenceIntelligenceContractError("reference analysis requires a supported platformType")
    source_url = str(source.get("originalUrl") or payload.get("sourceUrl") or "").strip()
    if source_url:
        context.setdefault("sourceUrl", source_url)
        context.setdefault("normalizedSourceUrl", source_url)
    context.setdefault("source", source)
    if source.get("durationSec") is not None:
        context.setdefault("durationSec", source.get("durationSec"))
    context["platformType"] = platform
    if "preparedSource" in payload:
        context["preparedSource"] = payload["preparedSource"]
    return context


def _youtube_video_id(source: dict[str, Any]) -> str:
    explicit = str(source.get("platformVideoId") or "").strip()
    if explicit:
        return explicit
    parsed = urlparse(str(source.get("originalUrl") or "").strip())
    host = parsed.netloc.lower()
    segments = [segment for segment in parsed.path.split("/") if segment]
    if host == "youtu.be" or host.endswith(".youtu.be"):
        return segments[0] if segments else ""
    if host == "youtube.com" or host.endswith(".youtube.com"):
        if segments and segments[0].lower() in {"shorts", "embed", "live", "v"} and len(segments) >= 2:
            return segments[1]
        if segments and segments[0].lower() == "watch":
            return str(parse_qs(parsed.query).get("v", [""])[0]).strip()
    return ""


def _reference_failure(
    *,
    code: str,
    retryable: bool,
    reference_analysis_id: str,
    source_id: str,
    duration_sec: float | None,
    max_duration_sec: float | None,
    message: str,
    application_attempt: int = 1,
    stage: str | None = None,
) -> None:
    details = {
        "schemaVersion": REFERENCE_ANALYSIS_ERROR_VERSION,
        "code": code,
        "retryable": retryable,
        "referenceAnalysisId": reference_analysis_id,
        "sourceId": source_id,
        "durationSec": duration_sec,
        "maxDurationSec": max_duration_sec,
        "applicationAttempt": max(1, min(2, int(application_attempt or 1))),
    }
    if stage is not None:
        # New generation failures use the closed identity/stage envelope; retain
        # the legacy duration shape for existing metadata/source failures.
        details.pop("durationSec")
        details.pop("maxDurationSec")
        details["stage"] = stage if stage in {"VALIDATION", "GEMINI", "MATERIALIZATION", "INTERNAL"} else "INTERNAL"
    raise ApplicationError(
        message,
        details,
        type=REFERENCE_ANALYSIS_FAILURE_TYPE,
        non_retryable=not retryable,
    )


def _reference_source_restriction_failure(
    exc: BenchmarkSourceAccessRestrictedError, *, value: dict[str, Any],
    reference_analysis_id: str, source_id: str,
) -> None:
    raise ApplicationError(
        exc.code,
        {
            "schemaVersion": REFERENCE_ANALYSIS_ERROR_VERSION,
            "code": exc.code,
            "retryable": False,
            "referenceAnalysisId": reference_analysis_id,
            "sourceId": source_id,
            "applicationAttempt": max(1, min(2, int(
                getattr(exc, "application_attempt", None) or value.get("applicationAttempt") or 1
            ))),
            "stage": "MATERIALIZATION",
        },
        type=REFERENCE_ANALYSIS_FAILURE_TYPE,
        non_retryable=True,
    )


def _duration_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _materialize_reference_duration(
    *,
    source_url: str,
    platform_type: str,
    reference_analysis_id: str,
    source_id: str,
    include_prepared_source: bool = False,
    authoritative_duration: object | None = None,
) -> tuple[float, dict[str, Any] | None, str | None, dict | None]:
    prepared_source = None
    handed_off = False
    try:
        reference_namespace = f"reference-{reference_analysis_id}"
        prepared_source = prepare_benchmark_source(
            source_url=source_url,
            platform_type=platform_type,
            project_id=reference_namespace,
            benchmark_submission_id=reference_namespace,
        )
        duration = _duration_number(prepared_source.duration_sec)
        if duration is None:
            raise BenchmarkSourceMaterializationError(
                "reference source materialization did not provide a duration"
            )
        if duration > MAX_REFERENCE_DURATION_SEC:
            raise BenchmarkSourceDurationExceededError(duration_sec=duration, max_duration_sec=MAX_REFERENCE_DURATION_SEC)
        if authoritative_duration is not None and normalize_duration_sec(authoritative_duration) != normalize_duration_sec(duration):
            raise BenchmarkSourceMaterializationError("provider duration differs from authoritative duration")
        artifact = None
        if include_prepared_source and getattr(prepared_source, "mode", "") == "apify_external_uri":
            artifact = prepared_source_to_payload(prepared_source, reference_analysis_id=reference_analysis_id,
                source_id=source_id, source_url=source_url)
            handed_off = True
        return duration, artifact, getattr(prepared_source, "source_text", None), getattr(prepared_source, "source_metadata", None)
    finally:
        if prepared_source is not None:
            if not handed_off and getattr(prepared_source, "mode", "") == "apify_external_uri":
                cleanup_prepared_source_external_uri(prepared_source)
            cleanup_prepared_benchmark_source(prepared_source)


@activity.defn(name=REFERENCE_ACTIVITY_FETCH_METADATA)
async def fetch_reference_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    if isinstance(payload, dict) and payload.get("includePreparedSource") is True:
        return await _run_reference_activity_with_heartbeat(_fetch_reference_metadata, payload)
    return await _fetch_reference_metadata(payload)


async def _fetch_reference_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, REFERENCE_METADATA_PAYLOAD_VERSION)
    reference_analysis_id, source_id = _reference_identifiers(value)
    duration = value.get("durationSec")
    prepared_source_payload = None
    include_source_text = value.get("includeSourceText") is True
    source = _source_from_payload(value)
    source_text_resolved = "sourceText" in value or "sourceText" in source
    if include_source_text:
        raw_text = value.get("sourceText", source.get("sourceText"))
        value["sourceText"] = raw_text if isinstance(raw_text, str) else None
    if duration is None or (include_source_text and not source_text_resolved):
        source_url = str(source.get("originalUrl") or "").strip()
        platform = str(source.get("platform") or value.get("platform") or "").strip().upper()
        try:
            if platform in {"INSTAGRAM", "TIKTOK"}:
                fetched_duration, prepared_source_payload, source_text, source_metadata = await _materialize_reference_duration_async(
                    source_url=source_url,
                    platform_type=platform,
                    reference_analysis_id=reference_analysis_id,
                    source_id=source_id,
                    include_prepared_source=value.get("includePreparedSource") is True,
                    authoritative_duration=duration,
                )
                value["sourceMetadata"] = source_metadata
                if duration is None:
                    duration = fetched_duration
                if include_source_text and not source_text_resolved:
                    value["sourceText"] = source_text
            elif platform == "YOUTUBE":
                video_id = _youtube_video_id(source)
                if include_source_text and not source_text_resolved:
                    metadata = fetch_youtube_video_metadata(video_id=video_id, reference_analysis_id=reference_analysis_id)
                    if duration is None:
                        duration = metadata.duration_sec
                    value["sourceText"] = metadata.source_text
                else:
                    metadata = fetch_youtube_video_metadata(video_id=video_id, reference_analysis_id=reference_analysis_id, include_source_text=False)
                    duration = metadata.duration_sec
                value["sourceMetadata"] = getattr(metadata, "source_metadata", None)
                if not str(source.get("platformVideoId") or "").strip():
                    nested_source = value.get("source")
                    if isinstance(nested_source, dict):
                        nested_source["platformVideoId"] = video_id
                    else:
                        value["platformVideoId"] = video_id
            else:
                if duration is None:
                    duration = _duration_from_metadata(_probe_direct_video_metadata(source_url))
        except BenchmarkSourceAccessRestrictedError as exc:
            _reference_source_restriction_failure(
                exc, value=value, reference_analysis_id=reference_analysis_id, source_id=source_id,
            )
        except BenchmarkSourceDurationExceededError as exc:
            _reference_failure(
                code="DURATION_EXCEEDED",
                retryable=False,
                reference_analysis_id=reference_analysis_id,
                source_id=source_id,
                duration_sec=exc.duration_sec,
                max_duration_sec=exc.max_duration_sec,
                message="reference source duration exceeds the 180 second limit",
            )
        except YouTubeDataApiError as exc:
            _reference_failure(
                code="METADATA_UNAVAILABLE",
                retryable=exc.retryable,
                reference_analysis_id=reference_analysis_id,
                source_id=source_id,
                duration_sec=None,
                max_duration_sec=None,
                message=f"reference metadata duration lookup failed: {exc.category}",
            )
        except Exception as exc:
            _reference_failure(
                code="METADATA_UNAVAILABLE",
                retryable=False,
                reference_analysis_id=reference_analysis_id,
                source_id=source_id,
                duration_sec=None,
                max_duration_sec=None,
                message=f"reference metadata duration probe failed: {type(exc).__name__}",
            )
        value["durationSec"] = duration

    try:
        duration_number = _duration_number(duration)
        if duration_number is not None and duration_number > MAX_REFERENCE_DURATION_SEC:
            _reference_failure(
                code="DURATION_EXCEEDED",
                retryable=False,
                reference_analysis_id=reference_analysis_id,
                source_id=source_id,
                duration_sec=duration_number,
                max_duration_sec=MAX_REFERENCE_DURATION_SEC,
                message="reference source duration exceeds the 180 second limit",
            )
        value["durationSec"] = duration_sec_to_json_number(normalize_duration_sec(duration))
        result = build_reference_metadata(value)
    except Exception:
        if prepared_source_payload is not None:
            await cleanup_reference_prepared_source({
                "schemaVersion": PREPARED_REFERENCE_SOURCE_VERSION,
                "referenceAnalysisId": reference_analysis_id, "sourceId": source_id,
                "originalUrl": source.get("originalUrl"), "platform": source.get("platform"),
                "preparedSource": prepared_source_payload,
            })
        raise
    if prepared_source_payload is not None:
        result["preparedSource"] = prepared_source_payload
    snapshot = result.pop("sourceMetadata", None)
    if snapshot is not None:
        # Include the unchanged prepared artifact before allocating optional bytes.
        # A valid legacy response must remain valid when a snapshot is available.
        base_bytes = len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        snapshot = bound_source_metadata(snapshot, REFERENCE_RESULT_MAX_BYTES - base_bytes - len(',"sourceMetadata":'))
        if snapshot is not None:
            result["sourceMetadata"] = snapshot
    return result


async def _materialize_reference_duration_async(**kwargs: Any) -> tuple[float, dict[str, Any] | None, str | None, dict | None]:
    task = asyncio.create_task(asyncio.to_thread(_materialize_reference_duration, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        try:
            _, artifact, _, _ = await asyncio.shield(task)
        except Exception:
            artifact = None
        if artifact is not None:
            await cleanup_reference_prepared_source({
                "schemaVersion": PREPARED_REFERENCE_SOURCE_VERSION,
                "referenceAnalysisId": kwargs["reference_analysis_id"], "sourceId": kwargs["source_id"],
                "originalUrl": kwargs["source_url"], "platform": kwargs["platform_type"],
                "preparedSource": artifact,
            })
        raise


@activity.defn(name=REFERENCE_ACTIVITY_CLEANUP_PREPARED_SOURCE)
async def cleanup_reference_prepared_source(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, PREPARED_REFERENCE_SOURCE_VERSION)
    reference_analysis_id, source_id = _reference_identifiers(value)
    source = prepared_source_from_payload(value.get("preparedSource"), reference_analysis_id=reference_analysis_id,
        source_id=source_id, source_url=str(value.get("originalUrl") or ""), platform_type=str(value.get("platform") or ""))
    await asyncio.to_thread(cleanup_prepared_source_external_uri, source)
    return {"cleanupAttempted": True}


@activity.defn(name=REFERENCE_ACTIVITY_ANALYZE_INDIVIDUAL)
async def analyze_individual_reference(payload: dict[str, Any]) -> dict[str, Any]:
    if isinstance(payload, dict) and payload.get("preparedSource") is not None:
        return await _run_reference_activity_with_heartbeat(_analyze_individual_reference, payload)
    return await _analyze_individual_reference(payload)


async def _analyze_individual_reference(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, REFERENCE_INDIVIDUAL_PAYLOAD_VERSION)
    reference_mode = ""
    stored_result = value.get("storedResult") or value.get("individualResult")
    if not isinstance(stored_result, dict):
        analysis_context = dict(value.get("analysisContext") or value)
        if isinstance(value.get("source"), dict):
            analysis_context.setdefault("source", dict(value["source"]))
        if value.get("durationSec") is not None:
            analysis_context.setdefault("durationSec", value.get("durationSec"))
        reference_mode = str(
            analysis_context.get("referenceMode") or value.get("referenceMode") or ""
        ).strip()
        if reference_mode == "REFERENCE_V1":
            reference_analysis_id = _require_uuid(
                value.get("referenceAnalysisId") or value.get("analysisId"),
                "referenceAnalysisId",
            )
            namespace = f"reference-{reference_analysis_id}"
        try:
            if reference_mode == "REFERENCE_V1":
                analysis_context = _reference_runtime_context(value)
                analysis_context["referenceAnalysisId"] = reference_analysis_id
                analysis_context["referenceMode"] = reference_mode
                analysis_context["projectId"] = namespace
                analysis_context["benchmarkSubmissionId"] = namespace
            stored_result = await build_benchmark_analysis_async(analysis_context)
        except BenchmarkSourceAccessRestrictedError as exc:
            if reference_mode != "REFERENCE_V1":
                raise
            reference_analysis_id, source_id = _reference_identifiers(value)
            _reference_source_restriction_failure(
                exc, value=value, reference_analysis_id=reference_analysis_id, source_id=source_id,
            )
        except BenchmarkSourceDurationExceededError as exc:
            if reference_mode != "REFERENCE_V1":
                raise
            reference_analysis_id, source_id = _reference_identifiers(value)
            _reference_failure(
                code="DURATION_EXCEEDED",
                retryable=False,
                reference_analysis_id=reference_analysis_id,
                source_id=source_id,
                duration_sec=exc.duration_sec,
                max_duration_sec=exc.max_duration_sec,
                message="reference source duration exceeds the 180 second limit",
            )
        except BenchmarkSourceMaterializationError as exc:
            if reference_mode != "REFERENCE_V1":
                raise
            reference_analysis_id, source_id = _reference_identifiers(value)
            source_duration = _duration_number(_source_from_payload(value).get("durationSec"))
            _reference_failure(
                code="SOURCE_UNAVAILABLE",
                retryable=False,
                reference_analysis_id=reference_analysis_id,
                source_id=source_id,
                duration_sec=source_duration,
                max_duration_sec=None,
                message=f"reference source materialization failed: {type(exc).__name__}",
                application_attempt=int(getattr(exc, "application_attempt", None) or value.get("applicationAttempt") or 1),
            )
        except Exception as exc:
            if reference_mode != "REFERENCE_V1":
                raise
            reference_analysis_id, source_id = _reference_identifiers(value)
            _reference_failure(
                code=str(getattr(exc, "code", "INTERNAL") or "INTERNAL"),
                stage=str(getattr(exc, "stage", "INTERNAL")),
                retryable=bool(getattr(exc, "retryable", False)),
                reference_analysis_id=reference_analysis_id,
                source_id=source_id,
                duration_sec=_duration_number(_source_from_payload(value).get("durationSec")),
                max_duration_sec=None,
                message=f"reference analysis failed: {type(exc).__name__}",
                application_attempt=int(
                    getattr(exc, "application_attempt", None)
                    or value.get("applicationAttempt")
                    or 1
                ),
            )
    reference_analysis_id, source_id = _reference_identifiers(value)
    canonical_result = stored_result.get("referenceAnalysis") if isinstance(stored_result, dict) else None
    if isinstance(canonical_result, dict):
        duration_sec = require_canonical_duration_sec(stored_result.get("durationSec"))
        try:
            result = build_reference_analysis_result(
                canonical_result,
                reference_analysis_id=reference_analysis_id,
                source_id=source_id,
                duration_sec=duration_sec,
            )
        except ReferenceIntelligenceContractError as exc:
            # The final persistence boundary must not turn invalid model output
            # into a success even when a runtime adapter bypasses validation.
            _reference_failure(
                code="KOREAN_NARRATIVE_REQUIRED" if exc.rule == "KOREAN_NARRATIVE_REQUIRED" else "MODEL_OUTPUT_INVALID",
                retryable=False, reference_analysis_id=reference_analysis_id,
                source_id=source_id, duration_sec=None, max_duration_sec=None,
                message="reference analysis result validation failed", stage="VALIDATION",
                application_attempt=int(stored_result.get("applicationAttempt") or value.get("applicationAttempt") or 1),
            )
        return {
            "schemaVersion": "reference-analysis-activity-result.v3",
            "contractVersion": value.get("contractVersion"),
            "referenceAnalysisId": reference_analysis_id,
            "sourceId": source_id,
            "workflowId": value.get("workflowId"),
            "runId": value.get("runId"),
            "applicationAttempt": int(stored_result.get("applicationAttempt") or value.get("applicationAttempt") or 1),
            "durationSec": duration_sec_to_json_number(duration_sec),
            "result": result,
            "privateThumbnail": {
                "schemaVersion": "reference-analysis-thumbnail.v1",
                "thumbnailStorageKey": None,
            },
        }
    return build_individual_reference_result(
        stored_result,
        reference_analysis_id=reference_analysis_id,
        source_id=source_id,
        source=_source_from_payload(value),
        generated_at=value.get("generatedAt"),
    )



def _activity_attempt() -> int:
    try:
        return max(1, int(activity.info().attempt))
    except Exception:
        return 1


__all__ = [
    "fetch_reference_metadata",
    "analyze_individual_reference",
    "REFERENCE_INTELLIGENCE_TASK_QUEUE",
    "REFERENCE_ANALYSIS_FAILURE_TYPE",
    "REFERENCE_ANALYSIS_ERROR_VERSION",
]
