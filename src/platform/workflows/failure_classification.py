from __future__ import annotations

from typing import Any


def classify_project_failure(exc: BaseException) -> dict[str, Any]:
    exception_type = type(exc).__name__
    message = str(exc or "").strip()
    lowered = f"{exception_type} {message}".lower()

    if exception_type == "BenchmarkAnalysisQualityError" or _contains_any(
        lowered,
        ("benchmark analysis quality gate failed", "benchmark quality gate failed"),
    ):
        category = "benchmark_quality_failed"
        retryable = False
    elif exception_type in {
        "FastPt1QuestionGenerationError",
        "FastPt1TextClassificationError",
        "SlotReadinessEvaluationError",
    } or _contains_any(
        lowered,
        (
            "pt1 question generation failed",
            "pt1 text classification failed",
            "slot readiness llm evaluation failed",
            "planning llm is not available for pt1",
        ),
    ):
        category = "planning_pt1_failed"
        retryable = False
    elif _contains_any(lowered, ("timeout", "timed out", "deadline exceeded")):
        category = "timeout"
        retryable = True
    elif _contains_any(
        lowered,
        (
            "connection refused",
            "connection reset",
            "broken pipe",
            "service unavailable",
            "temporarily unavailable",
            "network is unreachable",
            "name resolution",
            "dns",
            "socket",
            "econnreset",
        ),
    ):
        category = "connectivity"
        retryable = True
    elif _contains_any(lowered, ("rate limit", "too many requests", "quota exceeded")):
        category = "rate_limited"
        retryable = True
    elif exception_type in {"ValueError", "ValidationError", "ArtifactValidationError"} or _contains_any(
        lowered,
        ("validation", "invalid", "required", "missing field", "must contain"),
    ):
        category = "validation"
        retryable = False
    elif _contains_any(lowered, ("permission", "forbidden", "unauthorized", "authentication", "auth")):
        category = "authorization"
        retryable = False
    else:
        category = "unknown"
        retryable = False

    return {
        "failureCategory": category,
        "retryable": retryable,
        "summary": _build_summary(category, exception_type, message),
        "exceptionType": exception_type,
    }


def _contains_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(needle in text for needle in needles)


def _build_summary(category: str, exception_type: str, message: str) -> str:
    if category == "planning_pt1_failed":
        return "PT1 질문 생성 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
    if category == "benchmark_quality_failed":
        return "분석 생성에 실패했습니다. 다시 시도해 주세요."
    if category == "timeout":
        return "요청 처리 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요."
    if category == "connectivity":
        return "AI 서비스 연결 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
    if category == "rate_limited":
        return "AI 요청 한도에 도달했습니다. 잠시 후 다시 시도해 주세요."
    if category == "validation":
        return "입력값 검증에 실패했습니다. 입력 내용을 확인해 주세요."
    if category == "authorization":
        return "인증 또는 권한 확인이 필요합니다."
    detail = message or "no exception message"
    detail = " ".join(detail.split())
    return f"{category}:{exception_type}:{detail[:180]}"
