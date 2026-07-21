from __future__ import annotations

from typing import Any


class FailurePersistenceAckError(RuntimeError):
    """Raised when Backend did not confirm the requested failure projection."""


def validate_failure_persistence_ack(
    *,
    response: Any,
    project_id: str,
    benchmark_submission_id: str | None,
) -> dict[str, Any]:
    ack = dict(response or {}) if isinstance(response, dict) else {}
    if ack.get("projectId") != project_id:
        raise FailurePersistenceAckError("project failure ack projectId mismatch")
    if benchmark_submission_id and ack.get("benchmarkSubmissionId") != benchmark_submission_id:
        raise FailurePersistenceAckError("project failure ack benchmarkSubmissionId mismatch")
    if ack.get("status") == "APPLIED":
        if ack.get("projectStatus") != "FAILED":
            raise FailurePersistenceAckError("project failure ack is not terminal")
        if benchmark_submission_id:
            if ack.get("submissionStatus") != "FAILED":
                raise FailurePersistenceAckError("project failure ack submission is not terminal")
            if ack.get("creditStatus") not in {"RELEASED", "ABSENT", "ALREADY_SETTLED"}:
                raise FailurePersistenceAckError("project failure ack credit status is invalid")
        return ack
    if ack.get("status") in {"NOOP_DUPLICATE", "NOOP_TERMINAL", "APPLIED_PREPARATION"}:
        return ack
    raise FailurePersistenceAckError("project failure ack status is invalid")
