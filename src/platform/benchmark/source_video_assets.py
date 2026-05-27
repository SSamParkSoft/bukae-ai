from __future__ import annotations

import mimetypes
import subprocess
from dataclasses import dataclass
from pathlib import Path

from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.utils.runtime_logger import logger
from src.utils.settings import settings
from src.utils.supabase_storage import (
    is_supabase_storage_configured,
    upload_file_to_supabase_storage,
)


@dataclass(frozen=True)
class BenchmarkSourceVideoAsset:
    public_url: str
    storage_key: str
    bucket: str
    content_type: str
    status: str
    source: str = "downloaded_video"
    duration_sec: float | None = None


class BenchmarkSourceVideoAssetTooLargeError(RuntimeError):
    pass


def create_benchmark_source_video_asset(
    *,
    prepared_source: PreparedBenchmarkSource,
    project_id: str,
    user_id: str,
    benchmark_submission_id: str,
) -> BenchmarkSourceVideoAsset | None:
    local_path = prepared_source.local_path
    if local_path is None:
        return None
    if not is_supabase_storage_configured():
        logger.info(
            "[BenchmarkSourceVideo] Supabase Storage 설정이 없어 원본 영상 업로드를 건너뜁니다. "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id}"
        )
        return None
    if not str(user_id or "").strip():
        logger.warning(
            "[BenchmarkSourceVideo] user_id가 없어 프로젝트 스토리지 경로를 만들 수 없습니다. "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id}"
        )
        return None

    upload_path = _prepare_source_video_upload_path(
        local_path=local_path,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
    )
    content_type = _content_type_for_path(
        upload_path,
        prepared_source.mime_type if upload_path == local_path else "",
    )
    storage_key = _source_video_storage_key(
        user_id=user_id,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        extension=upload_path.suffix or ".mp4",
    )
    should_cleanup_proxy = upload_path != local_path and prepared_source.cleanup_dir is None
    source_bytes = _file_size_bytes(local_path)
    upload_bytes = _file_size_bytes(upload_path)
    try:
        uploaded = upload_file_to_supabase_storage(
            local_path=upload_path,
            storage_key=storage_key,
            content_type=content_type,
        )
    finally:
        if should_cleanup_proxy:
            _unlink_quietly(upload_path)
    logger.info(
        "[BenchmarkSourceVideo] 영상 업로드 완료 "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"storage_key={uploaded.storage_key} content_type={uploaded.content_type} "
        f"source_bytes={source_bytes} upload_bytes={upload_bytes}"
    )
    return BenchmarkSourceVideoAsset(
        public_url=uploaded.signed_url,
        storage_key=uploaded.storage_key,
        bucket=uploaded.bucket,
        content_type=uploaded.content_type,
        status="ready",
        duration_sec=prepared_source.duration_sec,
    )


def _prepare_source_video_upload_path(
    *,
    local_path: Path,
    project_id: str,
    benchmark_submission_id: str,
) -> Path:
    max_upload_bytes = int(settings.benchmark_source_video_asset_max_upload_bytes or 0)
    source_bytes = _file_size_bytes(local_path)
    if max_upload_bytes <= 0 or source_bytes <= max_upload_bytes:
        return local_path

    if not bool(settings.benchmark_source_video_asset_proxy_enabled):
        raise BenchmarkSourceVideoAssetTooLargeError(
            "benchmark_source_video_asset_too_large: "
            f"source_bytes={source_bytes} max_upload_bytes={max_upload_bytes}"
        )

    proxy_path = _create_source_video_upload_proxy(
        local_path=local_path,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
    )
    proxy_bytes = _file_size_bytes(proxy_path)
    if proxy_bytes <= 0:
        raise BenchmarkSourceVideoAssetTooLargeError(
            "benchmark_source_video_asset_too_large: proxy file was not created"
        )
    if proxy_bytes > max_upload_bytes:
        raise BenchmarkSourceVideoAssetTooLargeError(
            "benchmark_source_video_asset_too_large: "
            f"source_bytes={source_bytes} proxy_bytes={proxy_bytes} max_upload_bytes={max_upload_bytes}"
        )

    logger.info(
        "[BenchmarkSourceVideo] Supabase 업로드용 proxy 영상 생성 완료 "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"source_bytes={source_bytes} proxy_bytes={proxy_bytes} proxy_path={proxy_path}"
    )
    return proxy_path


def _create_source_video_upload_proxy(
    *,
    local_path: Path,
    project_id: str,
    benchmark_submission_id: str,
) -> Path:
    proxy_path = local_path.with_name(f"{local_path.stem}.supabase-proxy.mp4")
    _unlink_quietly(proxy_path)

    max_dimension = max(240, int(settings.benchmark_source_video_asset_proxy_max_dimension or 720))
    crf = min(40, max(18, int(settings.benchmark_source_video_asset_proxy_crf or 30)))
    timeout_seconds = max(1.0, float(settings.benchmark_source_video_asset_proxy_timeout_seconds or 90.0))
    scale_filter = f"scale={max_dimension}:{max_dimension}:force_original_aspect_ratio=decrease:force_divisible_by=2"
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(local_path),
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-vf",
        scale_filter,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        str(crf),
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
        "-ac",
        "1",
        str(proxy_path),
    ]

    try:
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except FileNotFoundError as exc:
        raise BenchmarkSourceVideoAssetTooLargeError(
            "benchmark_source_video_asset_too_large: ffmpeg is required to create upload proxy"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkSourceVideoAssetTooLargeError(
            "benchmark_source_video_asset_too_large: ffmpeg timed out while creating upload proxy"
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = " ".join(str(exc.stderr or "").split())
        raise BenchmarkSourceVideoAssetTooLargeError(
            f"benchmark_source_video_asset_too_large: ffmpeg failed to create upload proxy: {stderr[:240]}"
        ) from exc

    return proxy_path


def _file_size_bytes(path: Path) -> int:
    try:
        return int(path.stat().st_size)
    except OSError:
        return 0


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def attach_source_video_asset_to_analysis_raw_payload(
    analysis_raw_payload: dict,
    asset: BenchmarkSourceVideoAsset | None,
) -> dict:
    if asset is None:
        return analysis_raw_payload

    result = dict(analysis_raw_payload or {})
    tabs = dict(result.get("normalized_analysis_tabs") or {})
    source = dict(tabs.get("source") or {})
    video = dict(source.get("video") or {})

    video["status"] = asset.status
    video["public_url"] = asset.public_url
    video["storage_key"] = asset.storage_key
    video["storageKey"] = asset.storage_key
    video["content_type"] = asset.content_type
    video["source"] = asset.source
    if asset.duration_sec is not None:
        video["duration_sec"] = asset.duration_sec

    source["video"] = video
    tabs["source"] = source
    result["normalized_analysis_tabs"] = tabs

    result["source_asset"] = {
        "status": asset.status,
        "bucket": asset.bucket,
        "storage_key": asset.storage_key,
        "storageKey": asset.storage_key,
        "public_url": asset.public_url,
        "signed_url_present": bool(asset.public_url),
        "content_type": asset.content_type,
        "source": asset.source,
    }
    result["benchmark_assets"] = {
        **dict(result.get("benchmark_assets") or {}),
        "source_video": {
            "status": asset.status,
            "bucket": asset.bucket,
            "storage_key": asset.storage_key,
            "storageKey": asset.storage_key,
            "public_url": asset.public_url,
            "signed_url_present": bool(asset.public_url),
            "content_type": asset.content_type,
            "source": asset.source,
        },
    }
    return result


def _source_video_storage_key(
    *,
    user_id: str,
    project_id: str,
    benchmark_submission_id: str,
    extension: str,
) -> str:
    normalized_extension = extension if extension.startswith(".") else f".{extension}"
    safe_extension = "".join(ch for ch in normalized_extension.lower() if ch.isalnum() or ch == ".") or ".mp4"
    return (
        f"users/{_safe_path_part(user_id)}/projects/{_safe_path_part(project_id)}"
        f"/benchmark/submissions/{_safe_path_part(benchmark_submission_id)}/source_video{safe_extension}"
    )


def _content_type_for_path(path: Path, fallback: str) -> str:
    if fallback and fallback.startswith("video/") and fallback != "video/*":
        return fallback
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed and guessed.startswith("video/"):
        return guessed
    return "video/mp4"


def _safe_path_part(value: str) -> str:
    sanitized = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(value or "").strip())
    return sanitized[:120] or "unknown"
