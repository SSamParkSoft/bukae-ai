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
    attempt_id: str | None = None,
) -> dict[str, Any]:
    payload = _build_result_persistence_payload(
        project_id=project_id,
        result=planning_result,
        planning_session_id=planning_result.get("planningSessionId"),
    )
    resolved_attempt_id = attempt_id or planning_result.get("attemptId") or planning_result.get("planningAttemptId")
    if resolved_attempt_id:
        payload["attemptId"] = str(resolved_attempt_id)
        payload["payload"]["attemptId"] = str(resolved_attempt_id)
    return payload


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


def build_reference_template_preparation_persistence_payload(
    project_id: str,
    preparation_id: str,
    preparation_result: dict[str, Any],
) -> dict[str, Any]:
    return {
        "projectId": project_id,
        "preparationId": preparation_id,
        "payload": preparation_result,
    }


def build_project_failure_persistence_payload(
    *,
    project_id: str,
    signal_name: str,
    operation_name: str,
    failure: dict[str, Any],
    current_step: str,
    benchmark_submission_id: str | None = None,
    planning_session_id: str | None = None,
    attempt_id: str | None = None,
    generation_request_id: str | None = None,
    reference_template_preparation_id: str | None = None,
) -> dict[str, Any]:
    source = _source_from_signal(signal_name, operation_name, current_step)
    normalized_benchmark_submission_id = str(benchmark_submission_id or "").strip()
    if source == "benchmark" and not normalized_benchmark_submission_id:
        raise ValueError("benchmarkSubmissionId is required for benchmark failure persistence")
    payload = {
        "projectId": project_id,
        "payload": {
            "signalName": signal_name,
            "operationName": operation_name,
            "failureStage": current_step,
            "failureCategory": _string_value(failure.get("failureCategory"), "UNKNOWN_FAILURE"),
            "failureSummary": _string_value(failure.get("summary"), "프로젝트 처리 중 오류가 발생했습니다."),
            "retryable": bool(failure.get("retryable", False)),
            "suggestedAction": _suggested_action(failure),
            "source": source,
            "occurredAt": _string_value(failure.get("occurredAt"), ""),
            "errorCode": _string_value(failure.get("failureCategory"), "UNKNOWN_FAILURE"),
            "errorMessage": _string_value(failure.get("summary"), "프로젝트 처리 중 오류가 발생했습니다."),
        },
    }
    if normalized_benchmark_submission_id:
        payload["benchmarkSubmissionId"] = normalized_benchmark_submission_id
        payload["payload"]["benchmarkSubmissionId"] = normalized_benchmark_submission_id
    if planning_session_id:
        payload["planningSessionId"] = planning_session_id
        payload["payload"]["planningSessionId"] = planning_session_id
    if attempt_id:
        payload["attemptId"] = attempt_id
        payload["payload"]["attemptId"] = attempt_id
    if generation_request_id:
        payload["generationRequestId"] = generation_request_id
        payload["payload"]["generationRequestId"] = generation_request_id
    if reference_template_preparation_id:
        payload["referenceTemplatePreparationId"] = reference_template_preparation_id
        payload["payload"]["referenceTemplatePreparationId"] = reference_template_preparation_id
    return payload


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


def _source_from_signal(signal_name: str, operation_name: str, current_step: str) -> str:
    token = " ".join([signal_name, operation_name, current_step]).lower()
    if "reference_template_preparation" in token or "reference template preparation" in token:
        return "reference_template_preparation"
    if "generation" in token or "brief_approval" in token:
        return "generation"
    if (
        "handle_intake_submission" in token
        or "handle_planning_message" in token
        or "handle_brief_revision_request" in token
        or "planning" in token
    ):
        return "planning"
    if "intake" in token:
        return "intake"
    if "reference" in token or "category" in token or "benchmark" in token:
        return "benchmark"
    if "persist" in token:
        return "persistence"
    return "project"


def _suggested_action(failure: dict[str, Any]) -> str:
    category = _string_value(failure.get("failureCategory"), "").upper()
    if category == "BENCHMARK_SOURCE_TOO_LONG":
        return "3분 이하의 레퍼런스 영상 URL로 다시 시도해 주세요."
    if category == "BENCHMARK_SOURCE_AUTH_REQUIRED":
        return "Instagram/TikTok 접근 쿠키 또는 전용 수집 계정 세션을 갱신한 뒤 다시 시도해 주세요."
    if category == "BENCHMARK_SOURCE_PROVIDER_AUTH_FAILED":
        return "Instagram 수집 제공자 API 토큰 설정을 확인한 뒤 다시 시도해 주세요."
    if category == "BENCHMARK_SOURCE_PROVIDER_BILLING_REQUIRED":
        return "Instagram 수집 제공자 결제 또는 사용 한도 설정을 확인한 뒤 다시 시도해 주세요."
    if category == "BENCHMARK_SOURCE_PROVIDER_RESPONSE_INVALID":
        return "Instagram URL 공개 상태와 수집 제공자 응답 상태를 확인한 뒤 다시 시도해 주세요."
    if category == "BENCHMARK_SOURCE_RATE_LIMITED":
        return "플랫폼 요청 제한이 풀린 뒤 다시 시도해 주세요."
    if category == "BENCHMARK_SOURCE_DOWNLOAD_FAILED":
        return "레퍼런스 URL이 공개 상태인지 확인하고, 반복되면 downloader provider 상태를 점검해 주세요."
    if category == "PLANNING_PT1_FAILED":
        return "잠시 후 다시 시도해 주세요. 반복되면 벤치마크 분석부터 다시 진행해 주세요."
    if category.startswith("LLM_") or "CONTRACT" in category:
        return "다시 시도해 주세요. 반복되면 입력 조건이나 프롬프트 계약을 점검해야 합니다."
    if "AUTH" in category or "PERMISSION" in category:
        return "인증 또는 쿠키 설정을 확인한 뒤 다시 시도해 주세요."
    if "JSON" in category or "VALIDATION" in category:
        return "입력 길이를 줄이거나 내용을 정리한 뒤 다시 시도해 주세요."
    if "TIMEOUT" in category:
        return "잠시 후 다시 시도하거나 입력 범위를 줄여 주세요."
    if failure.get("retryable"):
        return "잠시 후 다시 시도해 주세요."
    return "설정과 입력값을 확인한 뒤 다시 시도해 주세요."
