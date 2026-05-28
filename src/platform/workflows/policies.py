from __future__ import annotations

from src.platform.contracts import (
    SIGNAL_APPROVE_BRIEF,
    SIGNAL_REQUEST_BRIEF_REVISION,
    SIGNAL_REQUEST_GENERATION,
    SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION,
    SIGNAL_SUBMIT_BENCHMARK,
    SIGNAL_SUBMIT_INTAKE,
    SIGNAL_SUBMIT_PLANNING_MESSAGE,
)

_ALLOWED_SIGNAL_STEPS: dict[str, set[str]] = {
    SIGNAL_SUBMIT_BENCHMARK: {"PROJECT_CREATED", "BENCHMARK_ANALYSIS"},
    SIGNAL_SUBMIT_INTAKE: {"INTAKE_FORM"},
    SIGNAL_SUBMIT_PLANNING_MESSAGE: {"PLANNING", "BRIEF_REVIEW"},
    SIGNAL_APPROVE_BRIEF: {"BRIEF_REVIEW"},
    SIGNAL_REQUEST_BRIEF_REVISION: {"BRIEF_REVIEW"},
    SIGNAL_REQUEST_GENERATION: {"BRIEF_REVIEW", "GENERATION", "RESULT"},
    SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION: {"INTAKE_FORM", "PLANNING", "BRIEF_REVIEW"},
}


def is_signal_allowed(current_step: str, signal_name: str, payload: dict | None = None) -> bool:
    if signal_name == SIGNAL_SUBMIT_INTAKE and current_step == "PLANNING":
        return _is_planning_retry_intake_payload(payload)
    allowed_steps = _ALLOWED_SIGNAL_STEPS.get(signal_name)
    if not allowed_steps:
        return True
    return current_step in allowed_steps


def build_signal_rejection_reason(current_step: str, signal_name: str, payload: dict | None = None) -> str:
    if signal_name == SIGNAL_SUBMIT_INTAKE and current_step == "PLANNING":
        return (
            "signal 'submitIntake' is only allowed in PLANNING when normalizedPayload "
            "contains __retryReason='planning_retry' and attemptId/planningAttemptId/__retryAttemptId"
        )
    allowed_steps = sorted(_ALLOWED_SIGNAL_STEPS.get(signal_name, set()))
    if not allowed_steps:
        return f"signal '{signal_name}' does not have an explicit step guard"
    return (
        f"signal '{signal_name}' is not allowed while current_step='{current_step}'. "
        f"Allowed steps: {', '.join(allowed_steps)}"
    )


def _is_planning_retry_intake_payload(payload: dict | None) -> bool:
    if not isinstance(payload, dict):
        return False
    normalized_payload = payload.get("normalizedPayload") or payload.get("normalized_payload") or {}
    if not isinstance(normalized_payload, dict):
        return False
    retry_reason = str(normalized_payload.get("__retryReason") or "").strip()
    retry_attempt_id = str(
        normalized_payload.get("attemptId")
        or normalized_payload.get("planningAttemptId")
        or normalized_payload.get("__retryAttemptId")
        or ""
    ).strip()
    return retry_reason == "planning_retry" and bool(retry_attempt_id)
