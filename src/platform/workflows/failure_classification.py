from __future__ import annotations

from typing import Any


def classify_project_failure(exc: BaseException) -> dict[str, Any]:
    exception_type = type(exc).__name__
    message = str(exc or "").strip()
    lowered = f"{exception_type} {message}".lower()

    if _contains_any(lowered, ("timeout", "timed out", "deadline exceeded")):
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
    detail = message or "no exception message"
    detail = " ".join(detail.split())
    return f"{category}:{exception_type}:{detail[:180]}"
