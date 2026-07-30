from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from temporalio import activity

from src.platform.benchmark.benchmark_runtime import build_benchmark_analysis_async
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
    build_common_reference_result,
    build_individual_reference_result,
    build_prompt_request,
    build_prompt_response,
    build_reference_metadata,
    generate_reference_prompt_text,
    ReferenceIntelligenceContractError,
    validate_cleanup_receipt,
)


PROJECT_LIFECYCLE_TASK_QUEUE = "project-lifecycle"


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


@activity.defn(name=REFERENCE_ACTIVITY_FETCH_METADATA)
async def fetch_reference_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, REFERENCE_METADATA_PAYLOAD_VERSION)
    return build_reference_metadata(value)


@activity.defn(name=REFERENCE_ACTIVITY_ANALYZE_INDIVIDUAL)
async def analyze_individual_reference(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, INDIVIDUAL_REFERENCE_PAYLOAD_VERSION)
    stored_result = value.get("storedResult") or value.get("individualResult")
    if not isinstance(stored_result, dict):
        analysis_context = dict(value.get("analysisContext") or value)
        stored_result = await build_benchmark_analysis_async(analysis_context)
    return build_individual_reference_result(
        stored_result,
        reference_analysis_id=value.get("referenceAnalysisId") or value.get("analysisId"),
        source_id=value.get("sourceId"),
        source=_source_from_payload(value),
        generated_at=value.get("generatedAt"),
    )


@activity.defn(name=REFERENCE_ACTIVITY_ANALYZE_COMMON)
async def analyze_common_reference(payload: dict[str, Any]) -> dict[str, Any]:
    value = _payload(payload)
    _payload_version(value, COMMON_REFERENCE_PAYLOAD_VERSION)
    results = value.get("individualResults") or value.get("completedIndividualResults") or []
    if not isinstance(results, list):
        raise ReferenceIntelligenceContractError("individualResults must be an array")
    return build_common_reference_result(
        results,
        common_analysis_id=value.get("commonAnalysisId"),
        plan=value.get("plan"),
        generated_at=value.get("generatedAt"),
    )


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
]
