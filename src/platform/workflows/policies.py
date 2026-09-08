from __future__ import annotations

from src.platform.contracts import (
    SIGNAL_REQUEST_GENERATION,
    SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION,
    SIGNAL_SUBMIT_INTAKE,
    SIGNAL_SUBMIT_PLANNING_MESSAGE,
)

_ALLOWED_SIGNAL_STEPS: dict[str, set[str]] = {
    SIGNAL_SUBMIT_INTAKE: {"INTAKE_FORM"},
    SIGNAL_SUBMIT_PLANNING_MESSAGE: {"PLANNING", "BRIEF_REVIEW"},
    SIGNAL_REQUEST_GENERATION: {"BRIEF_REVIEW", "GENERATION", "RESULT"},
    SIGNAL_REQUEST_REFERENCE_TEMPLATE_PREPARATION: {"INTAKE_FORM", "PLANNING", "BRIEF_REVIEW"},
}


def is_signal_allowed(current_step: str, signal_name: str, payload: dict | None = None) -> bool:
    allowed_steps = _ALLOWED_SIGNAL_STEPS.get(signal_name)
    if not allowed_steps:
        return False
    return current_step in allowed_steps


def build_signal_rejection_reason(current_step: str, signal_name: str, payload: dict | None = None) -> str:
    allowed_steps = sorted(_ALLOWED_SIGNAL_STEPS.get(signal_name, set()))
    if not allowed_steps:
        return f"signal '{signal_name}' is not registered"
    return (
        f"signal '{signal_name}' is not allowed while current_step='{current_step}'. "
        f"Allowed steps: {', '.join(allowed_steps)}"
    )
