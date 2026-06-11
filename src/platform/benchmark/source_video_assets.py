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
    local_path: Path | None = None
    muted_ocr_public_url: str = ""
    muted_ocr_storage_key: str = ""
    muted_ocr_content_type: str = ""
    muted_ocr_local_path: Path | None = None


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

    upload_paths = _prepare_source_video_upload_paths(
        local_path=local_path,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
    )
    source_upload_path = upload_paths["source"]
    muted_upload_path = upload_paths["muted_ocr"]
    content_type = _content_type_for_path(source_upload_path, "")
    muted_content_type = _content_type_for_path(muted_upload_path, "")
    storage_key = _source_video_storage_key(
        user_id=user_id,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        filename="source.webm",
    )
    muted_storage_key = _source_video_storage_key(
        user_id=user_id,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        filename="muted_ocr.webm",
    )
    source_bytes = _file_size_bytes(local_path)
    upload_bytes = _file_size_bytes(source_upload_path)
    muted_upload_bytes = _file_size_bytes(muted_upload_path)
    uploaded = upload_file_to_supabase_storage(
        local_path=source_upload_path,
        storage_key=storage_key,
        content_type=content_type,
    )
    muted_uploaded = upload_file_to_supabase_storage(
        local_path=muted_upload_path,
        storage_key=muted_storage_key,
        content_type=muted_content_type,
    )
    logger.info(
        "[BenchmarkSourceVideo] 영상 업로드 완료 "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"storage_key={uploaded.storage_key} content_type={uploaded.content_type} "
        f"muted_ocr_storage_key={muted_uploaded.storage_key} "
        f"source_bytes={source_bytes} upload_bytes={upload_bytes} "
        f"muted_upload_bytes={muted_upload_bytes}"
    )
    return BenchmarkSourceVideoAsset(
        public_url=uploaded.signed_url,
        storage_key=uploaded.storage_key,
        bucket=uploaded.bucket,
        content_type=uploaded.content_type,
        status="ready",
        source="source_webm",
        duration_sec=prepared_source.duration_sec,
        local_path=source_upload_path,
        muted_ocr_public_url=muted_uploaded.signed_url,
        muted_ocr_storage_key=muted_uploaded.storage_key,
        muted_ocr_content_type=muted_uploaded.content_type,
        muted_ocr_local_path=muted_upload_path,
    )


def _prepare_source_video_upload_paths(
    *,
    local_path: Path,
    project_id: str,
    benchmark_submission_id: str,
) -> dict[str, Path]:
    source_webm_path = _create_source_webm_asset(
        local_path=local_path,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
    )
    muted_webm_path = _create_muted_webm_asset(
        source_webm_path=source_webm_path,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
    )
    max_upload_bytes = int(settings.benchmark_source_video_asset_max_upload_bytes or 0)
    for label, path in {"source": source_webm_path, "muted_ocr": muted_webm_path}.items():
        upload_bytes = _file_size_bytes(path)
        if upload_bytes <= 0:
            raise BenchmarkSourceVideoAssetTooLargeError(
                f"benchmark_source_video_asset_too_large: {label} webm file was not created"
            )
        if max_upload_bytes > 0 and upload_bytes > max_upload_bytes:
            raise BenchmarkSourceVideoAssetTooLargeError(
                "benchmark_source_video_asset_too_large: "
                f"asset={label} upload_bytes={upload_bytes} max_upload_bytes={max_upload_bytes}"
            )
    return {"source": source_webm_path, "muted_ocr": muted_webm_path}


def _create_source_webm_asset(
    *,
    local_path: Path,
    project_id: str,
    benchmark_submission_id: str,
) -> Path:
    output_path = local_path.with_name("source.webm")
    if output_path == local_path:
        output_path = local_path.with_name("source_prepared.webm")
    _unlink_quietly(output_path)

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
        "-vf",
        scale_filter,
        "-c:v",
        "libvpx",
        "-deadline",
        "realtime",
        "-cpu-used",
        "8",
        "-crf",
        str(crf),
        "-b:v",
        "1000k",
        "-threads",
        "0",
        "-map",
        "0:a?",
        "-c:a",
        "libopus",
        "-b:a",
        "64k",
        "-ac",
        "1",
    ]
    command.append(str(output_path))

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
            "benchmark_source_video_asset_too_large: ffmpeg is required to create webm source assets"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkSourceVideoAssetTooLargeError(
            "benchmark_source_video_asset_too_large: ffmpeg timed out while creating webm source assets"
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = " ".join(str(exc.stderr or "").split())
        raise BenchmarkSourceVideoAssetTooLargeError(
            f"benchmark_source_video_asset_too_large: ffmpeg failed to create webm source assets: {stderr[:240]}"
        ) from exc

    logger.info(
        "[BenchmarkSourceVideo] webm 영상 생성 완료 "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"output_path={output_path} bytes={_file_size_bytes(output_path)}"
    )
    return output_path


def _create_muted_webm_asset(
    *,
    source_webm_path: Path,
    project_id: str,
    benchmark_submission_id: str,
) -> Path:
    output_path = source_webm_path.with_name("muted_ocr.webm")
    _unlink_quietly(output_path)
    timeout_seconds = max(1.0, float(settings.benchmark_source_video_asset_proxy_timeout_seconds or 90.0))
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(source_webm_path),
        "-map",
        "0:v:0",
        "-c:v",
        "copy",
        "-an",
        str(output_path),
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
            "benchmark_source_video_asset_too_large: ffmpeg is required to create muted webm source assets"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise BenchmarkSourceVideoAssetTooLargeError(
            "benchmark_source_video_asset_too_large: ffmpeg timed out while creating muted webm source assets"
        ) from exc
    except subprocess.CalledProcessError as exc:
        stderr = " ".join(str(exc.stderr or "").split())
        raise BenchmarkSourceVideoAssetTooLargeError(
            f"benchmark_source_video_asset_too_large: ffmpeg failed to create muted webm source assets: {stderr[:240]}"
        ) from exc

    logger.info(
        "[BenchmarkSourceVideo] muted webm 영상 생성 완료 "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"output_path={output_path} bytes={_file_size_bytes(output_path)}"
    )
    return output_path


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
    video["muted_ocr_public_url"] = asset.muted_ocr_public_url
    video["mutedOcrPublicUrl"] = asset.muted_ocr_public_url
    video["muted_ocr_storage_key"] = asset.muted_ocr_storage_key
    video["mutedOcrStorageKey"] = asset.muted_ocr_storage_key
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
        "muted_ocr_storage_key": asset.muted_ocr_storage_key,
        "muted_ocr_public_url": asset.muted_ocr_public_url,
        "muted_ocr_content_type": asset.muted_ocr_content_type,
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
        "muted_ocr_video": {
            "status": asset.status if asset.muted_ocr_storage_key else "unavailable",
            "bucket": asset.bucket,
            "storage_key": asset.muted_ocr_storage_key,
            "storageKey": asset.muted_ocr_storage_key,
            "public_url": asset.muted_ocr_public_url,
            "signed_url_present": bool(asset.muted_ocr_public_url),
            "content_type": asset.muted_ocr_content_type,
            "source": "muted_ocr_webm",
        },
    }
    return result


def _source_video_storage_key(
    *,
    user_id: str,
    project_id: str,
    benchmark_submission_id: str,
    filename: str,
) -> str:
    safe_filename = "".join(
        ch if ch.isalnum() or ch in {"-", "_", "."} else "_"
        for ch in str(filename or "").strip().lower()
    ) or "source.webm"
    return (
        f"users/{_safe_path_part(user_id)}/projects/{_safe_path_part(project_id)}"
        f"/benchmark/submissions/{_safe_path_part(benchmark_submission_id)}/video/{safe_filename}"
    )


def _content_type_for_path(path: Path, fallback: str) -> str:
    if fallback and fallback.startswith("video/") and fallback != "video/*":
        return fallback
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed and guessed.startswith("video/"):
        return guessed
    return "video/webm" if path.suffix.lower() == ".webm" else "video/mp4"


def _safe_path_part(value: str) -> str:
    sanitized = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(value or "").strip())
    return sanitized[:120] or "unknown"
