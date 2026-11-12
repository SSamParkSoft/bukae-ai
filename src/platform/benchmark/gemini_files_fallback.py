from __future__ import annotations

import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from google.genai import types

from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate
from src.utils.runtime_logger import logger
from src.platform.reference_intelligence.failures import provider_failure_code


class GeminiFilesPreparationError(RuntimeError):
    """Safe Files error that preserves structured provider classification."""

    def __init__(self, exc: BaseException, *, provider: bool = False) -> None:
        super().__init__("Gemini Files processing timed out" if isinstance(exc, TimeoutError) and provider else f"Gemini Files preparation failed: error_type={type(exc).__name__}")
        self.failure_code = provider_failure_code(exc) if provider else "INTERNAL"


def _remove_local_file(local_path: Path, reference_analysis_id: str | None) -> None:
    try:
        local_path.unlink(missing_ok=True)
        logger.info("Gemini Files local cleanup succeeded: reference_analysis_id=%s", reference_analysis_id)
    except OSError as exc:
        logger.warning("Gemini Files local cleanup failed: reference_analysis_id=%s error_type=%s", reference_analysis_id, type(exc).__name__)


@contextmanager
def uploaded_gemini_video_file(
    *,
    client: Any,
    local_path: Path,
    mime_type: str = "video/mp4",
    processing_timeout_seconds: float = 180,
    poll_interval_seconds: float = 2,
    release_local: Callable[[], None] | None = None,
    reference_analysis_id: str | None = None,
) -> Iterator[GeminiVideoInputCandidate]:
    """Yield an ACTIVE remote input, deleting it when generation finishes.

    ``release_local`` owns local cleanup when supplied. It runs once after the
    upload attempt and before polling; callers must not reuse the old path after
    it returns. A cleanup failure stops preparation but still deletes the remote.
    """
    uploaded_name = None
    try:
        try:
            try:
                try:
                    uploaded_file = client.files.upload(file=local_path, config=types.UploadFileConfig(mime_type=mime_type))
                except Exception as exc:
                    raise GeminiFilesPreparationError(exc, provider=True) from None
                uploaded_name = getattr(uploaded_file, "name", None)
                if not isinstance(uploaded_name, str) or not uploaded_name.strip():
                    uploaded_name = None
                    raise RuntimeError("Gemini Files name is missing")
            finally:
                # The lease may immediately belong to another job after release.
                # Never access its old path again, including during remote cleanup.
                if release_local is not None:
                    release_local()
                else:
                    _remove_local_file(local_path, reference_analysis_id)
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
                    raise GeminiFilesPreparationError(TimeoutError(), provider=True)
                time.sleep(min(max(poll_interval_seconds, 0.01), remaining))
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise GeminiFilesPreparationError(TimeoutError(), provider=True)
                try:
                    uploaded_file = client.files.get(
                        name=str(uploaded_name),
                        config=types.GetFileConfig(http_options=types.HttpOptions(timeout=max(1, int(remaining * 1000)))),
                    )
                except Exception as exc:
                    raise GeminiFilesPreparationError(exc, provider=True) from None
                if time.monotonic() >= deadline:
                    raise GeminiFilesPreparationError(TimeoutError(), provider=True)
            file_uri = getattr(uploaded_file, "uri", None)
            if not isinstance(file_uri, str) or not file_uri.strip():
                raise RuntimeError("Gemini Files URI is missing")
        except Exception as exc:
            if isinstance(exc, RuntimeError) and str(exc).startswith("Gemini Files "):
                raise
            raise GeminiFilesPreparationError(exc) from None
        yield GeminiVideoInputCandidate(method="gemini_files_api", file_uri=file_uri, mime_type=mime_type)
    finally:
        try:
            if uploaded_name:
                client.files.delete(name=str(uploaded_name))
                logger.info("Gemini Files provider cleanup succeeded: reference_analysis_id=%s", reference_analysis_id)
        except Exception as exc:
            logger.warning("Gemini Files provider cleanup failed: reference_analysis_id=%s error_type=%s", reference_analysis_id, type(exc).__name__)
