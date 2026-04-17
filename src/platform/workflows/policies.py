from __future__ import annotations

from src.platform.contracts import (
    SIGNAL_APPROVE_BRIEF,
    SIGNAL_REQUEST_BRIEF_REVISION,
    SIGNAL_REQUEST_GENERATION,
    SIGNAL_SELECT_CATEGORY,
    SIGNAL_SUBMIT_BENCHMARK,
    SIGNAL_SUBMIT_INTAKE,
    SIGNAL_SUBMIT_PLANNING_MESSAGE,
    SIGNAL_SUBMIT_REFERENCE_SELECTION,
)

_ALLOWED_SIGNAL_STEPS: dict[str, set[str]] = {
    SIGNAL_SUBMIT_BENCHMARK: {"PROJECT_CREATED", "BENCHMARK_ANALYSIS"},
    SIGNAL_SUBMIT_REFERENCE_SELECTION: {"REFERENCE_SELECTION"},
    SIGNAL_SELECT_CATEGORY: {"REFERENCE_SELECTION", "CATEGORY_SELECTION"},
    SIGNAL_SUBMIT_INTAKE: {"REFERENCE_SELECTION", "CATEGORY_SELECTION", "INTAKE_FORM"},
    SIGNAL_SUBMIT_PLANNING_MESSAGE: {"PLANNING", "BRIEF_REVIEW"},
    SIGNAL_APPROVE_BRIEF: {"BRIEF_REVIEW"},
    SIGNAL_REQUEST_BRIEF_REVISION: {"BRIEF_REVIEW"},
    SIGNAL_REQUEST_GENERATION: {"GENERATION", "RESULT"},
}


def is_signal_allowed(current_step: str, signal_name: str) -> bool:
    allowed_steps = _ALLOWED_SIGNAL_STEPS.get(signal_name)
    if not allowed_steps:
        return True
    return current_step in allowed_steps


def build_signal_rejection_reason(current_step: str, signal_name: str) -> str:
    allowed_steps = sorted(_ALLOWED_SIGNAL_STEPS.get(signal_name, set()))
    if not allowed_steps:
        return f"signal '{signal_name}' does not have an explicit step guard"
    return (
        f"signal '{signal_name}' is not allowed while current_step='{current_step}'. "
        f"Allowed steps: {', '.join(allowed_steps)}"
    )
