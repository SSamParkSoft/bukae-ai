from __future__ import annotations

from typing import Any


def build_retry_policy_spec(
    *,
    initial_interval_seconds: int,
    maximum_interval_seconds: int,
    maximum_attempts: int,
    backoff_coefficient: float = 2.0,
) -> dict[str, Any]:
    return {
        "initial_interval_seconds": int(initial_interval_seconds),
        "maximum_interval_seconds": int(maximum_interval_seconds),
        "maximum_attempts": int(maximum_attempts),
        "backoff_coefficient": float(backoff_coefficient),
    }


def build_failure_logging_extra(
    *,
    project_id: str,
    workflow_id: str | None,
    run_id: str | None,
    activity_name: str,
    failure: dict[str, Any],
) -> dict[str, Any]:
    return {
        "project_id": project_id,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "activity_name": activity_name,
        "failure_category": failure["failureCategory"],
        "retryable": failure["retryable"],
        "failure_summary": failure["summary"],
        "exception_type": failure["exceptionType"],
    }
