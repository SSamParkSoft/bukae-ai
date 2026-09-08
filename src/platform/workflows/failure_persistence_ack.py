from __future__ import annotations

from typing import Any


class FailurePersistenceAckError(RuntimeError):
    """Raised when Backend did not confirm the requested failure projection."""


def validate_failure_persistence_ack(
    *,
    response: Any,
    project_id: str,
) -> dict[str, Any]:
    ack = dict(response or {}) if isinstance(response, dict) else {}
    if ack.get("projectId") != project_id:
        raise FailurePersistenceAckError("project failure ack projectId mismatch")
    if ack.get("status") == "APPLIED":
        if ack.get("projectStatus") != "FAILED":
            raise FailurePersistenceAckError("project failure ack is not terminal")
        return ack
    if ack.get("status") in {"NOOP_DUPLICATE", "NOOP_TERMINAL", "APPLIED_PREPARATION"}:
        return ack
    raise FailurePersistenceAckError("project failure ack status is invalid")
