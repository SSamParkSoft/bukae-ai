from __future__ import annotations

import mimetypes
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from src.utils.settings import settings


class BenchmarkSourceMaterializationError(RuntimeError):
    pass


@dataclass(frozen=True)
class PreparedBenchmarkSource:
    mode: str
    file_uri: str
    mime_type: str
    local_path: Path | None = None
    cleanup_dir: Path | None = None


def prepare_benchmark_source(
    *,
    source_url: str,
    platform_type: str,
    project_id: str,
    benchmark_submission_id: str,
) -> PreparedBenchmarkSource:
    normalized_url = str(source_url or "").strip()
    if not normalized_url:
        raise BenchmarkSourceMaterializationError("benchmark source_url is empty")

    if not requires_local_video_upload(source_url=normalized_url, platform_type=platform_type):
        return PreparedBenchmarkSource(
            mode="direct-url",
            file_uri=normalized_url,
            mime_type="video/*",
        )

    work_dir = _source_work_dir(project_id=project_id, benchmark_submission_id=benchmark_submission_id)
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    command = build_gallery_dl_command(
        source_url=normalized_url,
        platform_type=platform_type,
        output_dir=work_dir,
    )
    try:
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=180,
        )
    except FileNotFoundError as exc:
        raise BenchmarkSourceMaterializationError(
            "gallery-dl is required to analyze Instagram/TikTok benchmark URLs"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkSourceMaterializationError(
            f"gallery-dl timed out while downloading benchmark source: {normalized_url}"
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = " ".join(str(exc.stderr or "").split())
        raise BenchmarkSourceMaterializationError(
            f"gallery-dl failed to download benchmark source: {stderr or exc.returncode}"
        ) from exc

    local_path = _find_downloaded_video(work_dir)
    if local_path is None:
        raise BenchmarkSourceMaterializationError("gallery-dl completed but no video file was produced")

    return PreparedBenchmarkSource(
        mode="downloaded-video",
        file_uri=str(local_path),
        mime_type=_guess_video_mime_type(local_path),
        local_path=local_path,
        cleanup_dir=work_dir,
    )


def cleanup_prepared_benchmark_source(source: PreparedBenchmarkSource) -> None:
    if source.cleanup_dir is not None:
        shutil.rmtree(source.cleanup_dir, ignore_errors=True)


def requires_local_video_upload(*, source_url: str, platform_type: str) -> bool:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    return (
        platform in {"INSTAGRAM", "TIKTOK"}
        or "instagram.com" in host
        or "tiktok.com" in host
    )


def build_gallery_dl_command(*, source_url: str, platform_type: str, output_dir: Path) -> list[str]:
    command = [
        "gallery-dl",
        "--dest",
        str(output_dir),
        "--filename",
        "source.{extension}",
    ]
    cookies_file = _cookies_file_for_platform(platform_type=platform_type, source_url=source_url)
    if cookies_file:
        command.extend(["--cookies", cookies_file])
    command.append(source_url)
    return command


def _cookies_file_for_platform(*, platform_type: str, source_url: str) -> str:
    platform = str(platform_type or "").strip().upper()
    host = urlparse(str(source_url or "").strip()).netloc.lower()
    if platform == "INSTAGRAM" or "instagram.com" in host:
        return str(settings.instagram_cookies_file or "").strip()
    if platform == "TIKTOK" or "tiktok.com" in host:
        return str(settings.tiktok_cookies_file or "").strip()
    return ""


def _source_work_dir(*, project_id: str, benchmark_submission_id: str) -> Path:
    safe_project_id = _safe_path_part(project_id or "project")
    safe_submission_id = _safe_path_part(benchmark_submission_id or "submission")
    return Path(settings.temp_dir) / "benchmark_sources" / safe_project_id / safe_submission_id


def _safe_path_part(value: str) -> str:
    sanitized = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(value or "").strip())
    return sanitized[:80] or "unknown"


def _find_downloaded_video(work_dir: Path) -> Path | None:
    candidates: list[Path] = []
    for extension in ("*.mp4", "*.mov", "*.m4v", "*.webm", "*.mkv"):
        candidates.extend(path for path in work_dir.rglob(extension) if path.is_file())
    if not candidates:
        return None
    candidates.sort(key=lambda path: path.stat().st_size, reverse=True)
    return candidates[0]


def _guess_video_mime_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed and guessed.startswith("video/"):
        return guessed
    return "video/mp4"
