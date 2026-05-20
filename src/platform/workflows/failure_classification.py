from __future__ import annotations

from typing import Any


def classify_project_failure(exc: BaseException) -> dict[str, Any]:
    exception_type = type(exc).__name__
    message = str(exc or "").strip()
    chain_text = _exception_chain_text(exc)
    lowered = chain_text.lower()

    if _chain_contains_type(exc, "BenchmarkSourceDurationExceededError") or _contains_any(
        lowered,
        (
            "benchmark_source_too_long",
            "benchmarksourcedurationexceedederror",
            "영상이 너무 깁니다",
            "1분 30초 이하 영상만 분석할 수 있습니다",
        ),
    ):
        category = "benchmark_source_too_long"
        retryable = False
    elif _chain_contains_type(exc, "BenchmarkSourceUnsupportedUrlError") or _contains_any(
        lowered,
        (
            "benchmark_source_invalid_url_type",
            "benchmarksourceunsupportedurlerror",
            "expected a single youtube video url",
            "expected a single instagram post or reel url",
            "expected a single tiktok video url",
        ),
    ):
        category = "benchmark_source_invalid_url_type"
        retryable = False
    elif _chain_contains_type(exc, "BenchmarkSourceAuthenticationError") or _contains_any(
        lowered,
        (
            "benchmarksourceauthenticationerror",
            "accounts/login",
            "login page",
            "login_required",
            "challenge_required",
            "checkpoint_required",
            "platform session is not valid",
            "cookies file does not contain sessionid",
            "cookies file is stale",
        ),
    ):
        category = "benchmark_source_auth_required"
        retryable = False
    elif _contains_any(lowered, ("gemini", "llm", "model", "generatecontent")) and _contains_any(
        lowered,
        ("rate limit", "too many requests", "quota exceeded"),
    ):
        category = "llm_rate_limited"
        retryable = True
    elif _chain_contains_type(exc, "BenchmarkSourceRateLimitedError") or _contains_any(
        lowered,
        ("benchmarksourceratelimitederror", "http error 429", "too many requests"),
    ):
        category = "benchmark_source_rate_limited"
        retryable = True
    elif _chain_contains_type(exc, "BenchmarkSourceDownloaderError") or _contains_any(
        lowered,
        (
            "benchmarksourcedownloadererror",
            "all benchmark source downloaders failed",
            "failed to download benchmark source",
            "source downloader completed but no video file was produced",
        ),
    ):
        category = "benchmark_source_download_failed"
        retryable = True
    elif _chain_contains_type(exc, "BenchmarkAnalysisQualityError") or _contains_any(
        lowered,
        ("benchmark analysis quality gate failed", "benchmark quality gate failed"),
    ):
        category = "benchmark_quality_failed"
        retryable = False
    elif _contains_any(lowered, ("no prompt registered", "prompt registered for category_variant")):
        category = "llm_contract_failed"
        retryable = False
    elif _chain_contains_type(exc, "GenerationGuideLLMError") or _contains_any(
        lowered,
        (
            "generationguidellmerror",
            "llm scene durations exceed max duration",
            "llm duration_check",
            "llm response must include duration_check",
            "coverage_complete must be true",
        ),
    ):
        category = "generation_guide_contract_failed"
        retryable = True
    elif _chain_contains_any_type(
        exc,
        {
            "FastPt1QuestionGenerationError",
            "FastPt1TextClassificationError",
            "SlotReadinessEvaluationError",
        },
    ) or _contains_any(
        lowered,
        (
            "pt1 question generation failed",
            "pt1 text classification failed",
            "slot readiness llm evaluation failed",
            "planning llm is not available for pt1",
            "omitted target slots after retry",
        ),
    ):
        category = "planning_pt1_failed"
        retryable = True
    elif _chain_contains_type(exc, "PlanningPersistenceResultError") or _contains_any(
        lowered,
        (
            "planning persistence response",
            "planningpersistenceresulterror",
        ),
    ):
        category = "planning_persistence_contract_failed"
        retryable = True
    elif _contains_any(lowered, ("timeout", "timed out", "deadline exceeded")):
        category = "llm_timeout" if _contains_any(lowered, ("gemini", "llm", "model", "generatecontent")) else "timeout"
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
    elif _chain_contains_any_type(
        exc,
        {
            "JSONDecodeError",
            "GeminiDirectAnalysisResponseError",
            "GeminiFrontendAnalysisNormalizationError",
        },
    ) or _contains_any(
        lowered,
        (
            "json decode",
            "jsondecodeerror",
            "gemini direct benchmark analysis",
            "geminifrontendanalysisnormalizationerror",
            "structured output",
            "response_mime_type",
            "response_json_schema",
            "repair_prompt",
            "schema validation failed",
        ),
    ):
        category = "llm_structured_output_failed"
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


def _exception_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        chain.append(current)
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return chain


def _exception_chain_text(exc: BaseException) -> str:
    parts: list[str] = []
    for item in _exception_chain(exc):
        item_type = type(item).__name__
        temporal_type = str(getattr(item, "type", "") or getattr(item, "failure_type", "") or "").strip()
        message = str(item or "").strip()
        parts.append(" ".join(part for part in (item_type, temporal_type, message) if part))
    return " ".join(parts)


def _chain_contains_type(exc: BaseException, expected_type: str) -> bool:
    return any(type(item).__name__ == expected_type for item in _exception_chain(exc))


def _chain_contains_any_type(exc: BaseException, expected_types: set[str]) -> bool:
    return any(type(item).__name__ in expected_types for item in _exception_chain(exc))


def _build_summary(category: str, exception_type: str, message: str) -> str:
    if category == "benchmark_source_too_long":
        return "영상이 너무 깁니다. 1분 30초 이하 영상만 분석할 수 있습니다."
    if category == "benchmark_source_invalid_url_type":
        return "채널이나 프로필 URL이 아니라 분석할 개별 영상 URL을 입력해 주세요."
    if category == "benchmark_source_auth_required":
        return "Instagram/TikTok 영상 접근 세션이 유효하지 않아 원본 영상을 가져오지 못했습니다."
    if category == "benchmark_source_rate_limited":
        return "플랫폼 요청 제한으로 레퍼런스 영상을 가져오지 못했습니다. 잠시 후 다시 시도해 주세요."
    if category == "benchmark_source_download_failed":
        return "레퍼런스 영상 원본을 가져오지 못했습니다. URL 공개 상태와 플랫폼 접근 상태를 확인해 주세요."
    if category == "planning_pt1_failed":
        return "PT1 질문 생성 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
    if category == "planning_persistence_contract_failed":
        return "기획 결과 저장 확인 중 오류가 발생했습니다. 다시 시도해 주세요."
    if category == "generation_guide_contract_failed":
        return "촬영가이드 생성 중 시간 배분이 맞지 않았습니다. 다시 시도해 주세요."
    if category == "llm_contract_failed":
        return "AI 프롬프트 계약 처리 중 오류가 발생했습니다. 설정을 점검한 뒤 다시 시도해야 합니다."
    if category == "llm_timeout":
        return "AI 모델 응답이 지연되어 처리하지 못했습니다. 다시 시도해 주세요."
    if category == "llm_rate_limited":
        return "AI 모델 요청 제한으로 처리하지 못했습니다. 잠시 후 다시 시도해 주세요."
    if category == "llm_structured_output_failed":
        return "AI 응답 구조를 검증하지 못했습니다. 다시 시도해 주세요."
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
