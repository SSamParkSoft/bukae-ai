from __future__ import annotations

import asyncio
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
import requests

from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.utils.runtime_logger import logger
from src.utils.settings import settings
from src.utils.supabase_storage import (
    SupabaseStorageError,
    is_supabase_storage_configured,
    upload_file_to_supabase_storage_async,
)


REFERENCE_THUMBNAIL_BUDGET_SECONDS = 2.0


@dataclass(frozen=True)
class BenchmarkThumbnailAsset:
    image_url: str
    storage_key: str
    bucket: str
    content_type: str
    source: str


async def create_benchmark_thumbnail_asset_opportunistic(
    *,
    prepared_source: PreparedBenchmarkSource,
    project_id: str,
    user_id: str,
    benchmark_submission_id: str,
    source_url: str,
    budget_seconds: float = REFERENCE_THUMBNAIL_BUDGET_SECONDS,
) -> BenchmarkThumbnailAsset | None:
    """Capture/upload one private Reference first frame within one deadline.

    This path is intentionally separate from the ordinary Benchmark nested
    asset bridge. It only returns a private storage identity and never falls
    back to a provider URL or deletes provider-owned objects.
    """

    if prepared_source.local_path is None:
        return None
    if not is_supabase_storage_configured() or not str(user_id or "").strip():
        return None
    budget = float(budget_seconds)
    if budget <= 0:
        return None

    work_dir = _thumbnail_work_dir(
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
    )
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    deadline = asyncio.get_running_loop().time() + budget
    try:
        output_path = work_dir / "thumbnail.jpg"
        await _extract_first_frame_async(
            video_path=prepared_source.local_path,
            output_path=output_path,
            timeout_seconds=_remaining_seconds(deadline),
        )
        if not output_path.is_file():
            return None

        storage_key = _thumbnail_storage_key(
            user_id=user_id,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            extension=".jpg",
        )
        uploaded = await upload_file_to_supabase_storage_async(
            local_path=output_path,
            storage_key=storage_key,
            content_type="image/jpeg",
            timeout_seconds=_remaining_seconds(deadline),
        )
        return BenchmarkThumbnailAsset(
            image_url="",
            storage_key=uploaded.storage_key,
            bucket=uploaded.bucket,
            content_type=uploaded.content_type,
            source="video_first_frame",
        )
    except asyncio.CancelledError:
        raise
    except (
        OSError,
        SupabaseStorageError,
        requests.RequestException,
        subprocess.SubprocessError,
        asyncio.TimeoutError,
        ValueError,
    ) as exc:
        logger.warning(
            "[ReferenceThumbnail] first-frame extraction/upload unavailable; analysis continues "
            "project_id=%s benchmark_submission_id=%s source_url=%s error_type=%s",
            project_id,
            benchmark_submission_id,
            source_url,
            type(exc).__name__,
        )
        return None
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


async def _extract_first_frame_async(
    *,
    video_path: Path,
    output_path: Path,
    timeout_seconds: float,
) -> None:
    command = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        "0.5",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(output_path),
    ]
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    communication = asyncio.create_task(process.communicate())
    try:
        stdout, stderr = await asyncio.wait_for(
            asyncio.shield(communication),
            timeout=max(0.001, timeout_seconds),
        )
    except asyncio.CancelledError:
        await _terminate_and_drain_ffmpeg(process, communication)
        raise
    except asyncio.TimeoutError:
        await _terminate_and_drain_ffmpeg(process, communication)
        raise

    if process.returncode != 0:
        raise subprocess.CalledProcessError(
            process.returncode,
            command,
            output=stdout,
            stderr=stderr,
        )


async def _terminate_and_drain_ffmpeg(
    process: asyncio.subprocess.Process,
    communication: asyncio.Task[tuple[bytes, bytes]],
) -> None:
    try:
        if process.returncode is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(process.wait(), timeout=0.25)
            except asyncio.TimeoutError:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()
    finally:
        try:
            await asyncio.shield(communication)
        except asyncio.CancelledError:
            if not communication.done():
                await communication
        except Exception:
            return


def _remaining_seconds(deadline: float) -> float:
    remaining = deadline - asyncio.get_running_loop().time()
    if remaining <= 0:
        raise asyncio.TimeoutError
    return remaining


def _thumbnail_storage_key(
    *,
    user_id: str,
    project_id: str,
    benchmark_submission_id: str,
    extension: str,
) -> str:
    normalized_extension = extension if extension.startswith(".") else f".{extension}"
    if normalized_extension.lower() in {".jpeg", ".jpe"}:
        normalized_extension = ".jpg"
    safe_extension = "".join(ch for ch in normalized_extension.lower() if ch.isalnum() or ch == ".") or ".jpg"
    return (
        f"users/{_safe_path_part(user_id)}/projects/{_safe_path_part(project_id)}"
        f"/benchmark/submissions/{_safe_path_part(benchmark_submission_id)}/thumbnail{safe_extension}"
    )


def _thumbnail_work_dir(*, project_id: str, benchmark_submission_id: str) -> Path:
    return (
        Path(settings.temp_dir)
        / "benchmark_thumbnails"
        / _safe_path_part(project_id or "project")
        / _safe_path_part(benchmark_submission_id or "submission")
    )


def _safe_path_part(value: str) -> str:
    sanitized = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(value or "").strip())
    return sanitized[:120] or "unknown"
