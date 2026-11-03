from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urljoin

import requests
from urllib3.exceptions import ReadTimeoutError

from src.platform.benchmark.trusted_video_download import _download_error, _validate_uri

GEMINI_DIRECT_VIDEO_MAX_BYTES = 15_000_000


@dataclass(frozen=True)
class GeminiVideoRoute:
    method: Literal["direct", "files_api"]
    size_bytes: int | None
    reason: Literal["size_within_limit", "size_exceeds_limit", "size_unknown"]


def _response_size(response: requests.Response) -> int | None:
    # Encoded transfer lengths cannot establish the original video's size.
    if response.headers.get("Content-Encoding", "identity").strip().lower() != "identity":
        return None
    if response.status_code == 206:
        # Content-Length describes only the returned range, never the full video.
        match = re.fullmatch(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)", response.headers.get("Content-Range", "").strip(), re.IGNORECASE)
        if not match:
            return None
        try:
            start, end, total = map(int, match.groups())
        except ValueError:
            return None
        return total if 0 <= start <= end < total else None
    length = response.headers.get("Content-Length", "").strip()
    if not re.fullmatch(r"[0-9]+", length):
        return None
    try:
        size = int(length)
    except ValueError:
        return None
    return size if size > 0 else None


def select_gemini_video_route(*, uri: str, timeout_seconds: float) -> GeminiVideoRoute:
    """Choose direct input only when trusted response headers prove its size.

    Missing size metadata uses Files API; transport/source failures remain typed
    source errors. The streamed response is closed without consuming its body.
    """
    _validate_uri(uri)
    try:
        for redirect_count in range(6):
            with requests.get(
                uri, stream=True, timeout=(min(10, timeout_seconds), timeout_seconds),
                allow_redirects=False,
                headers={"Range": "bytes=0-255", "Accept-Encoding": "identity"},
            ) as response:
                status = response.status_code
                if status in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location")
                    if not location or redirect_count == 5:
                        raise _download_error("trusted video redirect failed", reason="download_failed", http_status=status)
                    try:
                        uri = urljoin(uri, location)
                    except ValueError:
                        raise _download_error("trusted video URI is invalid", reason="invalid_uri") from None
                    # Reuse the downloader's trust boundary before each request.
                    _validate_uri(uri)
                    continue
                if status not in (200, 206):
                    raise _download_error(f"trusted video size probe failed: HTTP {status}", reason="http_error", http_status=status)
                size = _response_size(response)
                if size is None:
                    return GeminiVideoRoute("files_api", None, "size_unknown")
                if size > GEMINI_DIRECT_VIDEO_MAX_BYTES:
                    return GeminiVideoRoute("files_api", size, "size_exceeds_limit")
                return GeminiVideoRoute("direct", size, "size_within_limit")
    except requests.Timeout:
        raise _download_error("trusted video size probe timed out", reason="timeout") from None
    except requests.ConnectionError as exc:
        if any(isinstance(cause, ReadTimeoutError) for cause in (*exc.args, exc.__cause__, exc.__context__)):
            raise _download_error("trusted video size probe timed out", reason="timeout") from None
        raise _download_error("trusted video size probe failed", reason="download_failed") from None
    except requests.RequestException:
        raise _download_error("trusted video size probe failed", reason="download_failed") from None
