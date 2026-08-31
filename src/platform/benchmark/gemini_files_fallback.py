from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from google.genai import types

from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate
from src.utils.concurrency import thread_concurrency_limit
from src.utils.runtime_logger import logger
from src.utils.settings import settings


@contextmanager
def uploaded_gemini_video_file(*, client: Any, local_path: Path, mime_type: str = "video/mp4") -> Iterator[GeminiVideoInputCandidate]:
    uploaded_file = None
    with thread_concurrency_limit("gemini.files_fallback", settings.gemini_files_fallback_concurrency):
        uploaded_file = client.files.upload(file=local_path, config=types.UploadFileConfig(mime_type=mime_type))
        local_path.unlink(missing_ok=True)
    try:
        yield GeminiVideoInputCandidate(method="gemini_files_api", file_uri=str(uploaded_file.uri), mime_type=mime_type)
    finally:
        try:
            if getattr(uploaded_file, "name", None):
                client.files.delete(name=str(uploaded_file.name))
        except Exception as exc:
            logger.warning("Gemini Files cleanup warning: error_type=%s", type(exc).__name__)
