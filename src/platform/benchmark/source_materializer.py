from __future__ import annotations

import json
import mimetypes
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from src.utils.concurrency import thread_concurrency_limit
from src.utils.settings import settings


BENCHMARK_SOURCE_TOO_LONG_MESSAGE = "영상이 너무 깁니다. 1분 30초 이하 영상만 분석할 수 있습니다."


class BenchmarkSourceMaterializationError(RuntimeError):
    pass


class BenchmarkSourceDurationExceededError(BenchmarkSourceMaterializationError):
    def __init__(self, *, duration_sec: float, max_duration_sec: float) -> None:
        super().__init__(BENCHMARK_SOURCE_TOO_LONG_MESSAGE)
        self.duration_sec = duration_sec
        self.max_duration_sec = max_duration_sec


@dataclass(frozen=True)
class PreparedBenchmarkSource:
    mode: str
    file_uri: str
    mime_type: str
    local_path: Path | None = None
    cleanup_dir: Path | None = None
    duration_sec: float | None = None


def prepare_benchmark_source(
    *,
    source_url: str,
    platform_type: str,
    project_id: str,
    benchmark_submission_id: str,
) -> PreparedBenchmarkSource:
    with thread_concurrency_limit("source_materialization", settings.source_materialization_concurrency):
        return _prepare_benchmark_source_unlimited(
            source_url=source_url,
            platform_type=platform_type,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
        )


def _prepare_benchmark_source_unlimited(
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
        duration_sec = _probe_direct_video_duration_sec(normalized_url)
        _validate_video_duration(duration_sec)
        return PreparedBenchmarkSource(
            mode="direct-url",
            file_uri=normalized_url,
            mime_type="video/*",
            duration_sec=duration_sec,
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

    try:
        duration_sec = _probe_local_video_duration_sec(local_path)
        _validate_video_duration(duration_sec)
        return PreparedBenchmarkSource(
            mode="downloaded-video",
            file_uri=str(local_path),
            mime_type=_guess_video_mime_type(local_path),
            local_path=local_path,
            cleanup_dir=work_dir,
            duration_sec=duration_sec,
        )
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise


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


def _probe_direct_video_duration_sec(source_url: str) -> float:
    command = [
        "yt-dlp",
        "--dump-single-json",
        "--no-playlist",
        "--skip-download",
        source_url,
    ]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=float(settings.benchmark_source_duration_probe_timeout_seconds),
        )
    except FileNotFoundError as exc:
        raise BenchmarkSourceMaterializationError("yt-dlp is required to verify benchmark video duration") from exc
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkSourceMaterializationError("yt-dlp timed out while verifying benchmark video duration") from exc
    except subprocess.CalledProcessError as exc:
        stderr = " ".join(str(exc.stderr or "").split())
        raise BenchmarkSourceMaterializationError(
            f"yt-dlp failed to verify benchmark video duration: {stderr or exc.returncode}"
        ) from exc
    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise BenchmarkSourceMaterializationError("yt-dlp returned invalid video metadata JSON") from exc
    duration_sec = _positive_float(payload.get("duration"))
    if duration_sec is None:
        raise BenchmarkSourceMaterializationError("benchmark video duration could not be verified")
    return duration_sec


def _probe_local_video_duration_sec(path: Path) -> float:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=float(settings.benchmark_source_duration_probe_timeout_seconds),
        )
    except FileNotFoundError as exc:
        raise BenchmarkSourceMaterializationError("ffprobe is required to verify benchmark video duration") from exc
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkSourceMaterializationError("ffprobe timed out while verifying benchmark video duration") from exc
    except subprocess.CalledProcessError as exc:
        stderr = " ".join(str(exc.stderr or "").split())
        raise BenchmarkSourceMaterializationError(
            f"ffprobe failed to verify benchmark video duration: {stderr or exc.returncode}"
        ) from exc
    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise BenchmarkSourceMaterializationError("ffprobe returned invalid video metadata JSON") from exc
    duration_sec = _positive_float((payload.get("format") or {}).get("duration"))
    if duration_sec is None:
        raise BenchmarkSourceMaterializationError("benchmark video duration could not be verified")
    return duration_sec


def _validate_video_duration(duration_sec: float) -> None:
    max_duration_sec = float(settings.benchmark_source_max_duration_seconds or 90.0)
    if max_duration_sec <= 0:
        return
    if float(duration_sec) > max_duration_sec:
        raise BenchmarkSourceDurationExceededError(
            duration_sec=float(duration_sec),
            max_duration_sec=max_duration_sec,
        )


def _positive_float(value: object) -> float | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return numeric if numeric > 0 else None


def _guess_video_mime_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed and guessed.startswith("video/"):
        return guessed
    return "video/mp4"
