from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

import requests

from src.utils.settings import settings


_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
_VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,128}$")
_DURATION_PATTERN = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$"
)
_TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}
_ATTEMPTS = 3
_ATTEMPT_TIMEOUT_SECONDS = 5.0
_BACKOFF_SECONDS = (0.5, 1.0)


@dataclass(frozen=True)
class YouTubeDataApiError(RuntimeError):
    category: str
    retryable: bool = False

    def __str__(self) -> str:
        return f"YouTube Data API lookup failed: {self.category}"


def fetch_youtube_video_duration(*, video_id: str, api_key: str | None = None) -> float:
    normalized_video_id = str(video_id or "").strip()
    if not _VIDEO_ID_PATTERN.fullmatch(normalized_video_id):
        raise YouTubeDataApiError("INVALID_VIDEO_ID")
    resolved_key = str(api_key or settings.youtube_data_api_key or settings.gemini_api_key or "").strip()
    if not resolved_key:
        raise YouTubeDataApiError("MISSING_CREDENTIAL")

    for attempt in range(_ATTEMPTS):
        try:
            response = requests.get(
                _VIDEOS_URL,
                params={
                    "part": "snippet,contentDetails",
                    "id": normalized_video_id,
                    "key": resolved_key,
                },
                timeout=_ATTEMPT_TIMEOUT_SECONDS,
            )
        except requests.RequestException:
            if attempt + 1 < _ATTEMPTS:
                time.sleep(_BACKOFF_SECONDS[attempt])
                continue
            raise YouTubeDataApiError("TRANSIENT", retryable=True) from None

        if response.status_code in _TRANSIENT_STATUS_CODES:
            if attempt + 1 < _ATTEMPTS:
                time.sleep(_BACKOFF_SECONDS[attempt])
                continue
            raise YouTubeDataApiError("TRANSIENT", retryable=True)
        if response.status_code == 404:
            raise YouTubeDataApiError("NOT_FOUND")
        if response.status_code in {401, 403}:
            raise YouTubeDataApiError("FORBIDDEN")
        if response.status_code >= 400:
            raise YouTubeDataApiError("INVALID_REQUEST")
        try:
            payload = response.json()
        except ValueError:
            raise YouTubeDataApiError("INVALID_RESPONSE") from None
        return _duration_from_response(payload)

    raise YouTubeDataApiError("TRANSIENT", retryable=True)


def _duration_from_response(payload: Any) -> float:
    if not isinstance(payload, dict):
        raise YouTubeDataApiError("INVALID_RESPONSE")
    items = payload.get("items")
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise YouTubeDataApiError("NOT_FOUND")
    content_details = items[0].get("contentDetails")
    duration = content_details.get("duration") if isinstance(content_details, dict) else None
    if not isinstance(duration, str):
        raise YouTubeDataApiError("INVALID_DURATION")
    match = _DURATION_PATTERN.fullmatch(duration.strip())
    if match is None:
        raise YouTubeDataApiError("INVALID_DURATION")
    values = {name: float(value or 0) for name, value in match.groupdict().items()}
    seconds = values["days"] * 86400 + values["hours"] * 3600 + values["minutes"] * 60 + values["seconds"]
    if seconds <= 0:
        raise YouTubeDataApiError("INVALID_DURATION")
    return seconds
