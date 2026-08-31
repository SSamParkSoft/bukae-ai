from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import requests

from src.platform.benchmark.source_materializer import BenchmarkSourceDownloaderError


def download_trusted_video_uri(*, uri: str, output_dir: Path, timeout_seconds: float, max_bytes: int) -> Path:
    parsed = urlparse(uri)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise BenchmarkSourceDownloaderError("trusted video URI is invalid", provider="apify")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "source.mp4"
    total = 0
    try:
        with requests.get(uri, stream=True, timeout=(10, timeout_seconds)) as response:
            response.raise_for_status()
            with target.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        raise BenchmarkSourceDownloaderError("trusted video exceeds size limit", provider="apify")
                    handle.write(chunk)
    except (requests.RequestException, OSError) as exc:
        target.unlink(missing_ok=True)
        raise BenchmarkSourceDownloaderError("trusted video download failed", provider="apify") from exc
    return target
