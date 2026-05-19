from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from pathlib import Path

from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.utils.runtime_logger import logger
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

    content_type = _content_type_for_path(local_path, prepared_source.mime_type)
    storage_key = _source_video_storage_key(
        user_id=user_id,
        project_id=project_id,
        benchmark_submission_id=benchmark_submission_id,
        extension=local_path.suffix or ".mp4",
    )
    uploaded = upload_file_to_supabase_storage(
        local_path=local_path,
        storage_key=storage_key,
        content_type=content_type,
    )
    logger.info(
        "[BenchmarkSourceVideo] 원본 영상 업로드 완료 "
        f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
        f"storage_key={uploaded.storage_key} content_type={uploaded.content_type}"
    )
    return BenchmarkSourceVideoAsset(
        public_url=uploaded.signed_url,
        storage_key=uploaded.storage_key,
        bucket=uploaded.bucket,
        content_type=uploaded.content_type,
        status="ready",
        duration_sec=prepared_source.duration_sec,
    )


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
