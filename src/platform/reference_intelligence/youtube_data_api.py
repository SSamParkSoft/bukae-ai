from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

import requests

from src.platform.benchmark.workflow_logging import log_benchmark_workflow
from src.platform.reference_intelligence.source_metadata import collect_source_metadata
from src.utils.runtime_logger import logger
from src.utils.settings import settings


_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
_VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,128}$")
_DESCRIPTION_MAX_CHARS = 4000
_DURATION_PATTERN = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$"
)


@dataclass(frozen=True)
class YouTubeDataApiError(RuntimeError):
    category: str
    retryable: bool = False

    def __str__(self) -> str:
        return f"YouTube Data API lookup failed: {self.category}"


@dataclass(frozen=True)
class YouTubeVideoMetadata:
    duration_sec: Decimal
    source_text: str | None = field(default=None, repr=False)
    source_metadata: dict | None = field(default=None, repr=False)


def fetch_youtube_video_duration(*, video_id: str, api_key: str | None = None, reference_analysis_id: str = "", project_id: str = "", benchmark_submission_id: str = "") -> Decimal:
    return fetch_youtube_video_metadata(
        video_id=video_id, api_key=api_key, reference_analysis_id=reference_analysis_id,
        project_id=project_id, benchmark_submission_id=benchmark_submission_id,
        include_source_text=False,
    ).duration_sec


def fetch_youtube_video_metadata(*, video_id: str, api_key: str | None = None, reference_analysis_id: str = "", project_id: str = "", benchmark_submission_id: str = "", include_source_text: bool = True) -> YouTubeVideoMetadata:
    normalized_video_id = str(video_id or "").strip()
    if not _VIDEO_ID_PATTERN.fullmatch(normalized_video_id):
        raise YouTubeDataApiError("INVALID_VIDEO_ID")

    resolved_key = api_key if api_key is not None else settings.youtube_data_api_key
    if not str(resolved_key or "").strip():
        raise YouTubeDataApiError("MISSING_CREDENTIAL")

    started = time.monotonic()
    error_type = None
    status_code = None
    try:
        try:
            response = requests.get(
                _VIDEOS_URL,
                params={
                    "part": "contentDetails,snippet,statistics" if include_source_text else "contentDetails,statistics",
                    "id": normalized_video_id,
                    "key": str(resolved_key).strip(),
                },
                timeout=float(settings.benchmark_source_duration_probe_timeout_seconds),
            )
        except Exception as exc:
            error_type = type(exc).__name__
            raise
        finally:
            elapsed_ms = (time.monotonic() - started) * 1000
            if error_type is None:
                status_code = int(response.status_code or 0)
            log_benchmark_workflow(
                logger,
                message="레퍼런스 외부 API 호출 시간",
                step="reference_provider_call",
                reference_analysis_id=reference_analysis_id or None,
                project_id=project_id,
                benchmark_submission_id=benchmark_submission_id,
                platform="YOUTUBE",
                provider="youtube",
                operation="videos.list",
                elapsed_ms=elapsed_ms,
                outcome="error" if error_type or (status_code is not None and status_code >= 400) else "success",
                error_type=error_type,
                http_status=status_code,
            )
    except requests.RequestException:
        raise YouTubeDataApiError("REQUEST_FAILED", retryable=True) from None

    if status_code in {401, 403}:
        raise YouTubeDataApiError("FORBIDDEN")
    if status_code == 404:
        raise YouTubeDataApiError("VIDEO_UNAVAILABLE")
    if status_code >= 400:
        raise YouTubeDataApiError("REQUEST_FAILED", retryable=status_code in {408, 429} or status_code >= 500)

    try:
        payload = response.json()
    except (TypeError, ValueError):
        raise YouTubeDataApiError("INVALID_RESPONSE") from None
    duration = _duration_from_response(payload)
    snippet = payload["items"][0].get("snippet")
    title = snippet.get("title") if isinstance(snippet, dict) else None
    source_text = title if include_source_text and isinstance(title, str) else None
    description = snippet.get("description") if isinstance(snippet, dict) else None
    # Backend uses the first nonblank sourceText line as a missing project title.
    # Preserve the exact title prefix and never let a description supply that title.
    if source_text and source_text.strip() and isinstance(description, str) and description.strip():
        partial = " (partial; first 4000 characters)" if len(description) > _DESCRIPTION_MAX_CHARS else ""
        source_text += f"\n\nBEGIN_YOUTUBE_DESCRIPTION{partial}\n{description[:_DESCRIPTION_MAX_CHARS]}\nEND_YOUTUBE_DESCRIPTION"
    return YouTubeVideoMetadata(duration, source_text,
                                collect_source_metadata("YOUTUBE", payload["items"][0]))


def _duration_from_response(payload: Any) -> Decimal:
    if not isinstance(payload, dict):
        raise YouTubeDataApiError("INVALID_RESPONSE")
    items = payload.get("items")
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise YouTubeDataApiError("VIDEO_UNAVAILABLE")
    content_details = items[0].get("contentDetails")
    duration = content_details.get("duration") if isinstance(content_details, dict) else None
    if not isinstance(duration, str):
        raise YouTubeDataApiError("INVALID_DURATION")
    match = _DURATION_PATTERN.fullmatch(duration.strip())
    if match is None:
        raise YouTubeDataApiError("INVALID_DURATION")
    try:
        values = {
            name: Decimal(value or "0")
            for name, value in match.groupdict().items()
        }
    except InvalidOperation:
        raise YouTubeDataApiError("INVALID_DURATION") from None
    seconds = (
        values["days"] * Decimal("86400")
        + values["hours"] * Decimal("3600")
        + values["minutes"] * Decimal("60")
        + values["seconds"]
    )
    if not seconds.is_finite() or seconds <= 0:
        raise YouTubeDataApiError("INVALID_DURATION")
    return seconds
