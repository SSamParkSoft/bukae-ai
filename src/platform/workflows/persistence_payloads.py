from __future__ import annotations

from typing import Any


def build_benchmark_analysis_persistence_payload(
    project_id: str,
    benchmark_result: dict[str, Any],
) -> dict[str, Any]:
    return _build_result_persistence_payload(
        project_id=project_id,
        result=benchmark_result,
        benchmark_submission_id=benchmark_result.get("benchmarkSubmissionId"),
    )


def build_planning_result_persistence_payload(
    project_id: str,
    planning_result: dict[str, Any],
) -> dict[str, Any]:
    return _build_result_persistence_payload(
        project_id=project_id,
        result=planning_result,
        planning_session_id=planning_result.get("planningSessionId"),
    )


def build_generation_result_persistence_payload(
    project_id: str,
    generation_request_id: str,
    generation_result: dict[str, Any],
) -> dict[str, Any]:
    return _build_result_persistence_payload(
        project_id=project_id,
        result=generation_result,
        generation_request_id=generation_request_id,
    )


def _build_result_persistence_payload(
    *,
    project_id: str,
    result: dict[str, Any],
    benchmark_submission_id: str | None = None,
    planning_session_id: str | None = None,
    generation_request_id: str | None = None,
) -> dict[str, Any]:
    evaluation_trace = dict(result.get("evaluationTrace") or {})
    payload = {
        "projectId": project_id,
        "payload": result,
        "evaluationTrace": evaluation_trace,
        "persistenceTrace": {
            "stage": _string_value(evaluation_trace.get("stage"), "unknown"),
            "traceVersion": _string_value(evaluation_trace.get("traceVersion"), ""),
            "payloadEvaluationTracePath": "payload.evaluationTrace",
            "rootEvaluationTracePath": "evaluationTrace",
        },
    }
    if benchmark_submission_id:
        payload["benchmarkSubmissionId"] = benchmark_submission_id
    if planning_session_id:
        payload["planningSessionId"] = planning_session_id
    if generation_request_id:
        payload["generationRequestId"] = generation_request_id
    return payload


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback
