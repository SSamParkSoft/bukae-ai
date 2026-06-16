from __future__ import annotations

import asyncio
import hashlib
import json
import re
from typing import Any

import requests
try:
    from temporalio import activity
except ImportError:  # pragma: no cover - local non-Temporal test environments.
    activity = None

from src.agent.gemini_costing import estimate_gemini_usage_cost
from src.utils.json_safety import make_json_safe
from src.utils.runtime_logger import logger
from src.utils.settings import settings

_PROJECT_WORKFLOW_RE = re.compile(
    r"^project-(?P<project_id>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$"
)


def ai_observability_sink_enabled() -> bool:
    return bool(
        settings.ai_observability_sink_enabled
        and settings.bukae_api_internal_base_url.strip()
        and settings.bukae_api_internal_token.strip()
    )


async def emit_gemini_observability_event(
    *,
    event_name: str,
    model_name: str,
    model_route: str | None,
    prompt_name: str | None,
    prompt_version: str | None = None,
    usage_metadata: Any = None,
    latency_ms: int | None = None,
    finish_reason: str | None = None,
    validation_status: str | None = None,
    failure_category: str | None = None,
    failure_reason: str | None = None,
    payload_summary: dict[str, Any] | None = None,
    event_instance_id: str | None = None,
) -> None:
    if not ai_observability_sink_enabled():
        return

    payload = build_gemini_observability_payload(
        event_name=event_name,
        model_name=model_name,
        model_route=model_route,
        prompt_name=prompt_name,
        prompt_version=prompt_version,
        usage_metadata=usage_metadata,
        latency_ms=latency_ms,
        finish_reason=finish_reason,
        validation_status=validation_status,
        failure_category=failure_category,
        failure_reason=failure_reason,
        payload_summary=payload_summary,
        event_instance_id=event_instance_id,
    )
    try:
        await asyncio.to_thread(_post_ai_event_sync, payload)
    except Exception as exc:
        logger.warning(
            "[AiObservability] 이벤트 전송 실패 무시: event=%s prompt=%s model=%s type=%s detail=%s",
            event_name,
            prompt_name or "unknown",
            model_name,
            type(exc).__name__,
            exc,
        )


def emit_gemini_observability_event_sync(
    *,
    event_name: str,
    model_name: str,
    model_route: str | None,
    prompt_name: str | None,
    prompt_version: str | None = None,
    usage_metadata: Any = None,
    latency_ms: int | None = None,
    finish_reason: str | None = None,
    validation_status: str | None = None,
    failure_category: str | None = None,
    failure_reason: str | None = None,
    payload_summary: dict[str, Any] | None = None,
    event_instance_id: str | None = None,
) -> None:
    if not ai_observability_sink_enabled():
        return

    payload = build_gemini_observability_payload(
        event_name=event_name,
        model_name=model_name,
        model_route=model_route,
        prompt_name=prompt_name,
        prompt_version=prompt_version,
        usage_metadata=usage_metadata,
        latency_ms=latency_ms,
        finish_reason=finish_reason,
        validation_status=validation_status,
        failure_category=failure_category,
        failure_reason=failure_reason,
        payload_summary=payload_summary,
        event_instance_id=event_instance_id,
    )
    try:
        _post_ai_event_sync(payload)
    except Exception as exc:
        logger.warning(
            "[AiObservability] 이벤트 전송 실패 무시: event=%s prompt=%s model=%s type=%s detail=%s",
            event_name,
            prompt_name or "unknown",
            model_name,
            type(exc).__name__,
            exc,
        )


def build_gemini_observability_payload(
    *,
    event_name: str,
    model_name: str,
    model_route: str | None,
    prompt_name: str | None,
    prompt_version: str | None = None,
    usage_metadata: Any = None,
    latency_ms: int | None = None,
    finish_reason: str | None = None,
    validation_status: str | None = None,
    failure_category: str | None = None,
    failure_reason: str | None = None,
    payload_summary: dict[str, Any] | None = None,
    event_instance_id: str | None = None,
) -> dict[str, Any]:
    temporal_context = _temporal_activity_context()
    usage = estimate_gemini_usage_cost(model_name, usage_metadata)
    summary = dict(payload_summary or {})
    if prompt_name:
        summary.setdefault("prompt_name", prompt_name)
    if model_route:
        summary.setdefault("model_route", model_route)
    stable_event_instance_id = _event_instance_id(
        explicit_value=event_instance_id,
        material={
            "event_name": event_name,
            "workflow_id": temporal_context.get("workflow_id"),
            "workflow_run_id": temporal_context.get("workflow_run_id"),
            "activity_name": temporal_context.get("activity_name"),
            "prompt_name": prompt_name,
            "model_name": model_name,
            "model_route": model_route or "default",
            "finish_reason": finish_reason,
            "validation_status": validation_status,
            "failure_category": failure_category,
            "latency_ms": latency_ms,
            "payload_summary": summary,
            "input_tokens": usage.prompt_tokens,
            "output_tokens": usage.output_tokens,
            "cached_tokens": usage.cached_tokens,
        },
    )
    summary.setdefault("event_instance_id", stable_event_instance_id)

    return {
        "idempotencyKey": _idempotency_key(
            event_name=event_name,
            context=temporal_context,
            prompt_name=prompt_name,
            model_name=model_name,
            event_instance_id=stable_event_instance_id,
        ),
        "eventName": event_name,
        "projectId": temporal_context.get("project_id"),
        "workflowId": temporal_context.get("workflow_id"),
        "workflowRunId": temporal_context.get("workflow_run_id"),
        "activityName": temporal_context.get("activity_name"),
        "activityAttempt": temporal_context.get("activity_attempt"),
        "stage": temporal_context.get("stage"),
        "promptName": prompt_name,
        "promptVersion": prompt_version,
        "modelName": model_name,
        "modelRoute": model_route or "default",
        "inputTokens": usage.prompt_tokens,
        "outputTokens": usage.output_tokens,
        "cachedTokens": usage.cached_tokens,
        "thoughtsTokens": usage.thoughts_tokens,
        "totalTokens": usage.total_tokens,
        "billableInputTokens": usage.billable_input_tokens,
        "billableOutputTokens": usage.billable_output_tokens,
        "estimatedCostUsd": usage.estimated_cost_usd,
        "latencyMs": latency_ms,
        "finishReason": finish_reason,
        "validationStatus": validation_status,
        "failureCategory": failure_category,
        "failureReason": _truncate(failure_reason, 1000),
        "payloadSummary": make_json_safe(summary),
    }


def _post_ai_event_sync(payload: dict[str, Any]) -> None:
    base_url = settings.bukae_api_internal_base_url.strip().rstrip("/")
    url = f"{base_url}/api/internal/observability/ai-events"
    last_error: Exception | None = None
    safe_payload = make_json_safe(payload)
    for attempt in range(1, 3):
        try:
            response = requests.post(
                url,
                json=safe_payload,
                headers={"X-Bukae-Internal-Token": settings.bukae_api_internal_token.strip()},
                timeout=float(settings.ai_observability_sink_timeout_seconds),
            )
            response.raise_for_status()
            return
        except requests.RequestException as exc:
            last_error = exc
            if attempt == 2:
                break
            logger.warning(
                "[AiObservability] 이벤트 전송 재시도: event=%s attempt=%s type=%s detail=%s",
                payload.get("eventName"),
                attempt + 1,
                type(exc).__name__,
                exc,
            )
    if last_error is not None:
        raise last_error


def _temporal_activity_context() -> dict[str, Any]:
    if activity is None:
        return {}
    try:
        info = activity.info()
    except Exception:
        return {}

    workflow_id = str(getattr(info, "workflow_id", "") or "")
    return {
        "workflow_id": workflow_id or None,
        "workflow_run_id": str(getattr(info, "workflow_run_id", "") or "") or None,
        "activity_name": str(getattr(info, "activity_type", "") or "") or None,
        "activity_attempt": _positive_int(getattr(info, "attempt", None)),
        "project_id": _project_id_from_workflow_id(workflow_id),
        "stage": _stage_from_activity_name(str(getattr(info, "activity_type", "") or "")),
    }


def _project_id_from_workflow_id(workflow_id: str) -> str | None:
    match = _PROJECT_WORKFLOW_RE.match(str(workflow_id or "").strip())
    if not match:
        return None
    return match.group("project_id")


def _stage_from_activity_name(activity_name: str) -> str | None:
    normalized = str(activity_name or "").strip()
    if "benchmark" in normalized:
        return "benchmark"
    if "generation" in normalized:
        return "generation"
    if "planning" in normalized or "intake" in normalized or "brief" in normalized:
        return "planning"
    return None


def _idempotency_key(
    *,
    event_name: str,
    context: dict[str, Any],
    prompt_name: str | None,
    model_name: str,
    event_instance_id: str,
) -> str:
    prefix = ":".join(
        part
        for part in (
            "ai",
            str(event_name or "event"),
            str(context.get("workflow_id") or "no-workflow"),
            str(context.get("workflow_run_id") or "no-run"),
            str(context.get("activity_name") or "no-activity"),
            str(context.get("activity_attempt") or "0"),
            str(prompt_name or "unknown"),
            str(model_name or "unknown"),
        )
        if part
    )
    fingerprint = hashlib.sha256(event_instance_id.encode("utf-8")).hexdigest()[:24]
    return f"{prefix}:{fingerprint}"[:220]


def _event_instance_id(*, explicit_value: str | None, material: dict[str, Any]) -> str:
    if explicit_value:
        return explicit_value.strip()[:80]
    normalized = json.dumps(make_json_safe(material), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]


def _positive_int(value: Any) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _truncate(value: str | None, max_length: int) -> str | None:
    if value is None:
        return None
    normalized = " ".join(str(value).split())
    if len(normalized) <= max_length:
        return normalized
    return normalized[: max_length - 3] + "..."
