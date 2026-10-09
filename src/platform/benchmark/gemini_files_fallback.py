from __future__ import annotations

import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from google.genai import types

from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate
from src.utils.concurrency import thread_concurrency_limit
from src.utils.runtime_logger import logger
from src.utils.settings import settings


def _remove_local_file(local_path: Path) -> None:
    try:
        local_path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Gemini Files local cleanup warning: error_type=%s", type(exc).__name__)


@contextmanager
def uploaded_gemini_video_file(
    *,
    client: Any,
    local_path: Path,
    mime_type: str = "video/mp4",
    processing_timeout_seconds: float = 180,
    poll_interval_seconds: float = 2,
) -> Iterator[GeminiVideoInputCandidate]:
    uploaded_name = None
    try:
        try:
            with thread_concurrency_limit("gemini.files_fallback", settings.gemini_files_fallback_concurrency):
                uploaded_file = client.files.upload(file=local_path, config=types.UploadFileConfig(mime_type=mime_type))
                uploaded_name = getattr(uploaded_file, "name", None)
                if not isinstance(uploaded_name, str) or not uploaded_name.strip():
                    uploaded_name = None
                    raise RuntimeError("Gemini Files name is missing")
            _remove_local_file(local_path)
            deadline = time.monotonic() + processing_timeout_seconds
            while True:
                state = getattr(uploaded_file, "state", None)
                state = getattr(state, "value", state)
                if state == "ACTIVE":
                    break
                if state != "PROCESSING":
                    raise RuntimeError("Gemini Files processing state is not ACTIVE or PROCESSING")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError("Gemini Files processing timed out")
                time.sleep(min(max(poll_interval_seconds, 0.01), remaining))
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError("Gemini Files processing timed out")
                uploaded_file = client.files.get(
                    name=str(uploaded_name),
                    config=types.GetFileConfig(http_options=types.HttpOptions(timeout=max(1, int(remaining * 1000)))),
                )
                if time.monotonic() >= deadline:
                    raise RuntimeError("Gemini Files processing timed out")
            file_uri = getattr(uploaded_file, "uri", None)
            if not isinstance(file_uri, str) or not file_uri.strip():
                raise RuntimeError("Gemini Files URI is missing")
        except Exception as exc:
            if isinstance(exc, RuntimeError) and str(exc).startswith("Gemini Files "):
                raise
            raise RuntimeError(f"Gemini Files preparation failed: error_type={type(exc).__name__}") from None
        yield GeminiVideoInputCandidate(method="gemini_files_api", file_uri=file_uri, mime_type=mime_type)
    finally:
        _remove_local_file(local_path)
        try:
            if uploaded_name:
                client.files.delete(name=str(uploaded_name))
        except Exception as exc:
            logger.warning("Gemini Files cleanup warning: error_type=%s", type(exc).__name__)
