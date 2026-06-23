from __future__ import annotations

from time import perf_counter
from typing import Any


def log_stage_event(
    logger: Any,
    *,
    event: str,
    stage: str,
    summary: dict[str, Any] | None = None,
    started_at: float | None = None,
    extra: dict[str, Any] | None = None,
    failure: dict[str, Any] | None = None,
    exception: BaseException | None = None,
) -> None:
    payload: dict[str, Any] = {
        **(summary or {}),
        **(extra or {}),
        "event": event,
        "stage": stage,
        "status": event.removeprefix("stage."),
    }
    if started_at is not None:
        payload["latency_ms"] = round((perf_counter() - started_at) * 1000, 2)
    if failure:
        payload.update(
            {
                "failure_category": failure.get("failureCategory"),
                "retryable": failure.get("retryable"),
                "failure_summary": failure.get("summary"),
            }
        )
    if exception is not None:
        payload["exception_type"] = type(exception).__name__
        payload["exception_message"] = str(exception)

    message = (
        "operational stage event: "
        f"event={payload.get('event')} "
        f"stage={payload.get('stage')} "
        f"status={payload.get('status')} "
        f"project_id={payload.get('project_id')} "
        f"benchmark_submission_id={payload.get('benchmark_submission_id')} "
        f"planning_session_id={payload.get('planning_session_id')} "
        f"generation_request_id={payload.get('generation_request_id')} "
        f"latency_ms={payload.get('latency_ms')} "
        f"failure_category={payload.get('failure_category')} "
        f"retryable={payload.get('retryable')}"
    )

    if event == "stage.failed":
        logger.error(message, extra=payload)
    else:
        logger.info(message, extra=payload)


def benchmark_progress_stage(raw_stage: Any) -> str:
    value = str(raw_stage or "progress").strip().lower().replace(" ", "_")
    if not value:
        value = "progress"
    if value.startswith("benchmark."):
        return value
    return f"benchmark.{value}"
