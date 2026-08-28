from __future__ import annotations

import math
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from temporalio import activity
from temporalio.exceptions import ApplicationError

from src.platform.benchmark.benchmark_runtime import build_benchmark_analysis_async
from src.platform.benchmark.engines.base import duration_sec_to_json_number
from src.platform.benchmark.source_materializer import (
    BenchmarkSourceDurationExceededError,
    BenchmarkSourceMaterializationError,
    cleanup_prepared_benchmark_source,
    prepare_benchmark_source,
    _duration_from_metadata,
    _probe_direct_video_metadata,
)
from src.platform.contracts import (
    REFERENCE_ACTIVITY_ANALYZE_COMMON,
    REFERENCE_ACTIVITY_ANALYZE_INDIVIDUAL,
    REFERENCE_ACTIVITY_DELETE_WORK_FILE,
    REFERENCE_ACTIVITY_FETCH_METADATA,
    REFERENCE_ACTIVITY_GENERATE_PROMPT,
    REFERENCE_COMMON_PAYLOAD_VERSION,
    REFERENCE_INDIVIDUAL_PAYLOAD_VERSION,
    REFERENCE_INTELLIGENCE_TASK_QUEUE,
    REFERENCE_METADATA_PAYLOAD_VERSION,
    REFERENCE_PROMPT_PAYLOAD_VERSION,
    REFERENCE_WORK_FILE_PAYLOAD_VERSION,
    REFERENCE_WORK_FILE_RECEIPT_VERSION,
)
from src.platform.reference_intelligence.contracts import (
    COMMON_REFERENCE_RESULT_VERSION,
    INDIVIDUAL_REFERENCE_RESULT_VERSION,
    PROMPT_REQUEST_VERSION,
    build_reference_analysis_result,
    build_individual_reference_result,
    build_prompt_request,
    build_prompt_response,
    build_reference_metadata,
    generate_reference_prompt_text,
    MAX_REFERENCE_DURATION_SEC,
    ReferenceIntelligenceContractError,
    require_canonical_duration_sec,
    _require_uuid,
    validate_cleanup_receipt,
)
from src.platform.reference_intelligence.common_insights import synthesize_common_reference_insights
from src.platform.reference_intelligence.youtube_data_api import (
    YouTubeDataApiError,
    fetch_youtube_video_duration,
)


PROJECT_LIFECYCLE_TASK_QUEUE = "project-lifecycle"
REFERENCE_ANALYSIS_FAILURE_TYPE = "REFERENCE_ANALYSIS_FAILURE"
REFERENCE_ANALYSIS_ERROR_VERSION = "reference-analysis-error.v1"
_REFERENCE_ANALYSIS_PLATFORMS = frozenset({"YOUTUBE", "TIKTOK", "INSTAGRAM"})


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
    raise ApplicationError(
        message,
        details,
        type=REFERENCE_ANALYSIS_FAILURE_TYPE,
        non_retryable=not retryable,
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
) -> float:
    prepared_source = None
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
        return duration
    finally:
        if prepared_source is not None:
            cleanup_prepared_benchmark_source(prepared_source)


@activity.defn(name=REFERENCE_ACTIVITY_FETCH_METADATA)
async def fetch_reference_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, REFERENCE_METADATA_PAYLOAD_VERSION)
    reference_analysis_id, source_id = _reference_identifiers(value)
    duration = value.get("durationSec")
    if duration is None:
        source = _source_from_payload(value)
        source_url = str(source.get("originalUrl") or "").strip()
        platform = str(source.get("platform") or value.get("platform") or "").strip().upper()
        try:
            if platform in {"INSTAGRAM", "TIKTOK"}:
                duration = _materialize_reference_duration(
                    source_url=source_url,
                    platform_type=platform,
                    reference_analysis_id=reference_analysis_id,
                )
            elif platform == "YOUTUBE":
                video_id = _youtube_video_id(source)
                duration = fetch_youtube_video_duration(video_id=video_id)
                if not str(source.get("platformVideoId") or "").strip():
                    nested_source = value.get("source")
                    if isinstance(nested_source, dict):
                        nested_source["platformVideoId"] = video_id
                    else:
                        value["platformVideoId"] = video_id
            else:
                duration = _duration_from_metadata(_probe_direct_video_metadata(source_url))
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
    return build_reference_metadata(value)


@activity.defn(name=REFERENCE_ACTIVITY_ANALYZE_INDIVIDUAL)
async def analyze_individual_reference(payload: dict[str, Any]) -> dict[str, Any]:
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
        result = build_reference_analysis_result(
            canonical_result,
            reference_analysis_id=reference_analysis_id,
            source_id=source_id,
            duration_sec=duration_sec,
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
                "thumbnailStorageKey": stored_result.get("thumbnailStorageKey"),
            },
        }
    return build_individual_reference_result(
        stored_result,
        reference_analysis_id=reference_analysis_id,
        source_id=source_id,
        source=_source_from_payload(value),
        generated_at=value.get("generatedAt"),
    )


@activity.defn(name=REFERENCE_ACTIVITY_ANALYZE_COMMON)
async def analyze_common_reference(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, REFERENCE_COMMON_PAYLOAD_VERSION)
    required_keys = {
        "schemaVersion", "contractVersion", "commonAnalysisId", "sourceIds", "leaves", "workflowId", "runId",
    }
    allowed_keys = required_keys | {"payloadVersion"}
    if set(value) != required_keys and set(value) != allowed_keys:
        raise ReferenceIntelligenceContractError("Common input must use the closed reference-common-analysis.v4 keys")
    if value.get("schemaVersion") != REFERENCE_COMMON_PAYLOAD_VERSION:
        raise ReferenceIntelligenceContractError("Common input schemaVersion must be reference-common-analysis.v4")
    contract_version = value.get("contractVersion")
    if contract_version != "reference-analysis-common-insights-fixtures.v2":
        raise ReferenceIntelligenceContractError("Common input contractVersion must be reference-analysis-common-insights-fixtures.v2")
    leaves = value.get("leaves")
    if not isinstance(leaves, list) or not 2 <= len(leaves) <= 5:
        raise ReferenceIntelligenceContractError("Common input leaves must contain two to five items")
    completed_results: list[dict[str, Any]] = []
    for index, leaf_value in enumerate(leaves):
        leaf = _payload(leaf_value)
        if set(leaf) != {"referenceAnalysisId", "sourceId", "source", "result"}:
            raise ReferenceIntelligenceContractError("Common input leaves must use the closed V3 leaf keys")
        source = leaf.get("source")
        if not isinstance(source, dict) or set(source) != {"originalUrl", "platform", "durationSec", "platformVideoId"}:
            raise ReferenceIntelligenceContractError("Common input leaf source must use the closed source keys")
        completed_results.append({
            "schemaVersion": "reference-analysis-activity-result.v3",
            "contractVersion": "reference_analysis.v3",
            "referenceAnalysisId": leaf.get("referenceAnalysisId"),
            "sourceId": leaf.get("sourceId"),
            "result": leaf.get("result"),
        })
    source_ids = [item.get("sourceId") for item in completed_results]
    if value.get("sourceIds") != source_ids or len(set(source_ids)) != len(source_ids):
        raise ReferenceIntelligenceContractError("Common input sourceIds must preserve leaf order")
    if not isinstance(value.get("workflowId"), str) or not value["workflowId"].strip() or not isinstance(value.get("runId"), str) or not value["runId"].strip():
        raise ReferenceIntelligenceContractError("Common input workflowId and runId must be nonblank")
    result = await synthesize_common_reference_insights(completed_results)
    return {
        "schemaVersion": "common-reference-analysis-activity-result.v3",
        "contractVersion": contract_version,
        "commonAnalysisId": _require_uuid(value.get("commonAnalysisId"), "commonAnalysisId"),
        "sourceIds": source_ids,
        "workflowId": value.get("workflowId"),
        "runId": value.get("runId"),
        "applicationAttempt": _activity_attempt(),
        "result": result,
    }


@activity.defn(name=REFERENCE_ACTIVITY_GENERATE_PROMPT)
async def generate_reference_prompt(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, REFERENCE_PROMPT_PAYLOAD_VERSION)
    reference_payload = value.get("referenceResult") or value.get("commonResult")
    if not isinstance(reference_payload, dict):
        raise ReferenceIntelligenceContractError("prompt generation requires a saved structured reference result")
    phase = value.get("phase")
    question_number = value.get("questionNumber")
    prompt_text = generate_reference_prompt_text(
        reference_payload,
        phase=phase,
        question_number=question_number,
    )
    common = dict(
        prompt_id=value.get("promptId"),
        source_type=value.get("sourceType") or ("common" if reference_payload.get("schemaVersion") == COMMON_REFERENCE_RESULT_VERSION else "individual"),
        source_id=value.get("sourceId") or reference_payload.get("commonAnalysisId") or reference_payload.get("sourceId"),
        phase=phase,
        question_number=question_number,
        status=value.get("status") or "READY",
        prompt_text=prompt_text,
    )
    build_prompt_request(**common)
    return build_prompt_response(**common, failure=value.get("failure"))


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _activity_attempt() -> int:
    try:
        return max(1, int(activity.info().attempt))
    except Exception:
        return 1


def _cleanup_receipt(
    *,
    source_id: str,
    work_file_id: str,
    cleanup_status: str,
    idempotency_key: str,
    deadline_at: str,
    deleted_at: str | None,
    error: str | None,
) -> dict[str, Any]:
    return {
        "receiptVersion": REFERENCE_WORK_FILE_RECEIPT_VERSION,
        "sourceId": source_id,
        "workFileId": work_file_id,
        "cleanupStatus": cleanup_status,
        "idempotencyKey": idempotency_key,
        "deadlineAt": deadline_at,
        "recordedAt": _timestamp(),
        "attempt": _activity_attempt(),
        "deletedAt": deleted_at,
        "error": error,
    }


@activity.defn(name=REFERENCE_ACTIVITY_DELETE_WORK_FILE)
async def delete_ai_owned_reference_work_file(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, REFERENCE_WORK_FILE_PAYLOAD_VERSION)
    source_id = str(value.get("sourceId") or "").strip()
    work_file_id = str(value.get("workFileId") or "").strip()
    work_file_path = str(value.get("workFilePath") or "").strip()
    trigger = str(value.get("trigger") or "").strip()
    idempotency_key = str(value.get("idempotencyKey") or "").strip()
    deadline_at = str(value.get("expiresAt") or "").strip()
    if not source_id or not work_file_id or not work_file_path or not idempotency_key or not deadline_at:
        raise ReferenceIntelligenceContractError("cleanup input requires sourceId, workFileId, workFilePath, expiresAt, and idempotencyKey")
    if trigger not in {"persistence_ack", "failure_expiry", "durable_expiry"}:
        raise ReferenceIntelligenceContractError("cleanup trigger must be persistence_ack, failure_expiry, or durable_expiry")
    if trigger == "persistence_ack" and not str(value.get("persistenceAckId") or "").strip():
        raise ReferenceIntelligenceContractError("persistence_ack cleanup requires persistenceAckId")

    path = Path(work_file_path)
    try:
        if path.exists():
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        return validate_cleanup_receipt(_cleanup_receipt(
            source_id=source_id,
            work_file_id=work_file_id,
            cleanup_status="DELETED",
            idempotency_key=idempotency_key,
            deadline_at=deadline_at,
            deleted_at=_timestamp(),
            error=None,
        ))
    except Exception as exc:
        return validate_cleanup_receipt(_cleanup_receipt(
            source_id=source_id,
            work_file_id=work_file_id,
            cleanup_status="FAILED_RETRYABLE",
            idempotency_key=idempotency_key,
            deadline_at=deadline_at,
            deleted_at=None,
            error=str(exc),
        ))


__all__ = [
    "fetch_reference_metadata",
    "analyze_individual_reference",
    "analyze_common_reference",
    "generate_reference_prompt",
    "delete_ai_owned_reference_work_file",
    "REFERENCE_INTELLIGENCE_TASK_QUEUE",
    "PROJECT_LIFECYCLE_TASK_QUEUE",
    "REFERENCE_ANALYSIS_FAILURE_TYPE",
    "REFERENCE_ANALYSIS_ERROR_VERSION",
]
