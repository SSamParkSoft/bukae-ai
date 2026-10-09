from __future__ import annotations

from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from urllib3.exceptions import ReadTimeoutError

from src.platform.benchmark.source_materializer import (
    BenchmarkSourceDownloaderError,
    BenchmarkSourceDownloadTimeoutError,
)

_MP4_VIDEO_BRANDS = {b"isom", b"mp41", b"mp42", b"avc1", b"dash", b"M4V ", b"qt  "} | {
    f"iso{i}".encode() for i in range(2, 10)
}


def _download_error(message: str, *, reason: str, http_status: int | None = None) -> BenchmarkSourceDownloaderError:
    error_type = BenchmarkSourceDownloadTimeoutError if reason == "timeout" else BenchmarkSourceDownloaderError
    error = error_type(message, provider="apify")
    error.reason = reason
    error.http_status = http_status
    return error


def _validate_uri(uri: str) -> None:
    try:
        parsed = urlparse(uri)
        valid = parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
    except ValueError:
        valid = False
    if not valid:
        raise _download_error("trusted video URI is invalid", reason="invalid_uri")


def _has_mp4_video_prefix(prefix: bytes | bytearray, total_bytes: int) -> bool:
    if len(prefix) < 16 or prefix[4:8] != b"ftyp":
        return False
    box_size = int.from_bytes(prefix[:4], "big")
    if box_size < 16 or box_size > total_bytes or box_size % 4:
        return False
    major_brand = bytes(prefix[8:12])
    if major_brand in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"avif", b"avis"):
        return False
    brands = [major_brand, *(bytes(prefix[offset:offset + 4]) for offset in range(16, min(box_size, len(prefix)), 4))]
    return any(brand in _MP4_VIDEO_BRANDS for brand in brands)


def download_trusted_video_uri(*, uri: str, output_dir: Path, timeout_seconds: float, max_bytes: int) -> Path:
    _validate_uri(uri)
    target = output_dir / "source.mp4"
    complete = False
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        for redirect_count in range(6):
            # Validate each redirect before sending another trusted-provider CDN request.
            with requests.get(uri, stream=True, timeout=(10, timeout_seconds), allow_redirects=False) as response:
                status = response.status_code
                if status in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location")
                    if not location or redirect_count == 5:
                        raise _download_error("trusted video redirect failed", reason="download_failed", http_status=status)
                    uri = urljoin(uri, location)
                    _validate_uri(uri)
                    continue
                if status != 200:
                    raise _download_error(f"trusted video download failed: HTTP {status}", reason="http_error", http_status=status)
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if content_type and content_type not in ("video/mp4", "video/quicktime", "application/mp4", "application/octet-stream", "binary/octet-stream"):
                    raise _download_error("trusted video content type is invalid", reason="nonvideo")
                total = 0
                prefix = bytearray()
                with target.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        total += len(chunk)
                        if total > max_bytes:
                            raise _download_error("trusted video exceeds size limit", reason="size_limit")
                        prefix.extend(chunk[: max(0, 32 - len(prefix))])
                        handle.write(chunk)
                if not total:
                    raise _download_error("trusted video download is empty", reason="empty")
                if not _has_mp4_video_prefix(prefix, total):
                    raise _download_error("trusted video content is not MP4", reason="nonvideo")
                complete = True
                return target
    except requests.Timeout:
        raise _download_error("trusted video download timed out", reason="timeout") from None
    except requests.ConnectionError as exc:
        if any(isinstance(cause, ReadTimeoutError) for cause in (*exc.args, exc.__cause__, exc.__context__)):
            raise _download_error("trusted video download timed out", reason="timeout") from None
        raise _download_error("trusted video download failed", reason="download_failed") from None
    except (requests.RequestException, OSError):
        raise _download_error("trusted video download failed", reason="download_failed") from None
    finally:
        if not complete:
            target.unlink(missing_ok=True)
