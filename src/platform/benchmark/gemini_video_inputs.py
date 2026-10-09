from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from google.genai import types

from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.utils.settings import settings


@dataclass(frozen=True)
class GeminiVideoInputCandidate:
    method: str
    file_uri: str = ""
    mime_type: str = ""
    local_path: Path | None = None
    fps: float = 1.0


class GeminiVideoInputCandidateBuilder:
    def build(
        self,
        *,
        source_url: str,
        platform_type: str,
        prepared_source: PreparedBenchmarkSource,
        source_video_asset: Any,
    ) -> list[GeminiVideoInputCandidate]:
        candidates: list[GeminiVideoInputCandidate] = []
        seen: set[tuple[str, str]] = set()

        def add(candidate: GeminiVideoInputCandidate) -> None:
            key = (candidate.method, candidate.file_uri or str(candidate.local_path or ""))
            if key in seen:
                return
            seen.add(key)
            candidates.append(candidate)

        if bool(settings.gemini_youtube_url_input_enabled) and self._is_youtube_source(
            source_url=source_url,
            platform_type=platform_type,
        ):
            add(GeminiVideoInputCandidate(method="youtube_url", file_uri=str(source_url or "").strip()))

        source_asset_local_path = getattr(source_video_asset, "local_path", None)
        inline_local_path = source_asset_local_path if source_asset_local_path is not None else prepared_source.local_path
        inline_mime_type = str(getattr(source_video_asset, "content_type", "") or prepared_source.mime_type)
        if inline_local_path is not None and bool(settings.gemini_inline_video_input_enabled):
            max_inline_bytes = max(0, int(settings.gemini_inline_video_max_bytes or 0))
            if max_inline_bytes > 0 and self._file_size_bytes(inline_local_path) <= max_inline_bytes:
                add(
                    GeminiVideoInputCandidate(
                        method="inline_data",
                        mime_type=inline_mime_type,
                        local_path=inline_local_path,
                    )
                )

        public_url = str(getattr(source_video_asset, "public_url", "") or "").strip()
        if bool(settings.gemini_signed_url_input_enabled) and public_url and prepared_source.local_path is None:
            add(
                GeminiVideoInputCandidate(
                    method="supabase_signed_url",
                    file_uri=public_url,
                    mime_type=str(getattr(source_video_asset, "content_type", "") or prepared_source.mime_type),
                )
            )

        if prepared_source.local_path is None and prepared_source.file_uri:
            add(
                GeminiVideoInputCandidate(
                    method=prepared_source.mode or "direct_url",
                    file_uri=prepared_source.file_uri,
                    mime_type=prepared_source.mime_type,
                )
            )

        if not candidates:
            raise RuntimeError("No Gemini benchmark video input candidates are available")
        return candidates

    @staticmethod
    def _file_size_bytes(path: Path) -> int:
        try:
            return int(Path(path).stat().st_size)
        except OSError:
            return 0

    @staticmethod
    def _is_youtube_source(*, source_url: str, platform_type: str) -> bool:
        platform = str(platform_type or "").strip().upper()
        host = urlparse(str(source_url or "").strip()).netloc.lower()
        return platform == "YOUTUBE" or "youtube.com" in host or "youtu.be" in host


class GeminiVideoPartFactory:
    def build(self, *, video_input: GeminiVideoInputCandidate) -> Any:
        if video_input.method in {"inline_data", "inline_clip_data", "inline_muted_ocr_data"}:
            if video_input.local_path is None:
                raise RuntimeError("Gemini inline input requires local_path")
            return self._inline_video_part(
                local_path=video_input.local_path,
                mime_type=video_input.mime_type,
                fps=video_input.fps,
            )

        if not video_input.file_uri:
            raise RuntimeError(f"Gemini video input candidate has no file_uri: {video_input.method}")
        return self._file_data_video_part(
            file_uri=video_input.file_uri,
            mime_type=video_input.mime_type,
            fps=video_input.fps,
        )

    @staticmethod
    def _file_data_video_part(*, file_uri: str, mime_type: str, fps: float) -> Any:
        file_uri = str(file_uri or "").strip()
        mime_type = str(mime_type or "").strip()
        video_fps = max(0.1, float(fps or 1.0))
        file_data = (
            types.FileData(file_uri=file_uri, mime_type=mime_type)
            if mime_type
            else types.FileData(file_uri=file_uri)
        )
        return types.Part(
            file_data=file_data,
            video_metadata=types.VideoMetadata(fps=video_fps),
        )

    @staticmethod
    def _inline_video_part(*, local_path: Path, mime_type: str, fps: float) -> Any:
        video_fps = max(0.1, float(fps or 1.0))
        return types.Part(
            inline_data=types.Blob(
                data=Path(local_path).read_bytes(),
                mime_type=str(mime_type or "video/mp4"),
            ),
            video_metadata=types.VideoMetadata(fps=video_fps),
        )


def is_retryable_gemini_video_input_error(exc: BaseException) -> bool:
    """Select direct-URI failures eligible for one Files API attempt."""
    status_code = int(getattr(exc, "status_code", 0) or getattr(exc, "code", 0) or 0)
    if status_code in {401, 402, 429}:
        return False
    if status_code == 500:
        return True
    if status_code not in {0, 400, 403, 404, 408, 502, 503, 504}:
        return False
    message = str(getattr(exc, "message", None) or exc).lower()
    return any(
        marker in message
        for marker in (
            "cannot fetch content",
            "failed to fetch video",
            "failed to fetch file",
            "unable to fetch video",
            "unable to fetch file",
            "failed to download video",
            "failed to download file",
            "unable to download video",
            "unable to download file",
            "fetching file uri",
            "invalid or unsupported file uri",
            "file uri timed out",
            "file uri unavailable",
            "file uri not found",
        )
    )
