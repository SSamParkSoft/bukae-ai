from __future__ import annotations

import mimetypes
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import requests

from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.utils.runtime_logger import logger
from src.utils.settings import settings
from src.utils.supabase_storage import (
    SupabaseStorageError,
    is_supabase_storage_configured,
    upload_file_to_supabase_storage,
)


@dataclass(frozen=True)
class BenchmarkThumbnailAsset:
    image_url: str
    storage_key: str
    bucket: str
    content_type: str
    source: str


def create_benchmark_thumbnail_asset(
    *,
    prepared_source: PreparedBenchmarkSource,
    project_id: str,
    user_id: str,
    benchmark_submission_id: str,
    source_url: str,
) -> BenchmarkThumbnailAsset | None:
    if not is_supabase_storage_configured():
        logger.info(
            "[BenchmarkThumbnail] Supabase Storage 설정이 없어 썸네일 업로드를 건너뜁니다. "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id}"
        )
        return _external_thumbnail_asset(prepared_source)

    if not str(user_id or "").strip():
        logger.warning(
            "[BenchmarkThumbnail] user_id가 없어 프로젝트 스토리지 경로를 만들 수 없습니다. "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id}"
        )
        return _external_thumbnail_asset(prepared_source)

    work_dir = _thumbnail_work_dir(project_id=project_id, benchmark_submission_id=benchmark_submission_id)
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        local_thumbnail, content_type, source = _materialize_thumbnail(
            prepared_source=prepared_source,
            output_dir=work_dir,
        )
        if local_thumbnail is None:
            return None

        storage_key = _thumbnail_storage_key(
            user_id=user_id,
            project_id=project_id,
            benchmark_submission_id=benchmark_submission_id,
            extension=local_thumbnail.suffix or ".jpg",
        )
        uploaded = upload_file_to_supabase_storage(
            local_path=local_thumbnail,
            storage_key=storage_key,
            content_type=content_type,
        )
        logger.info(
            "[BenchmarkThumbnail] 썸네일 업로드 완료 "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} "
            f"storage_key={uploaded.storage_key} source={source}"
        )
        return BenchmarkThumbnailAsset(
            image_url=uploaded.signed_url,
            storage_key=uploaded.storage_key,
            bucket=uploaded.bucket,
            content_type=uploaded.content_type,
            source=source,
        )
    except (OSError, SupabaseStorageError, requests.RequestException, subprocess.SubprocessError) as exc:
        logger.warning(
            "[BenchmarkThumbnail] 썸네일 생성/업로드 실패. 분석은 계속 진행합니다. "
            f"project_id={project_id} benchmark_submission_id={benchmark_submission_id} error={exc}"
        )
        return _external_thumbnail_asset(prepared_source)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def attach_thumbnail_asset_to_analysis_raw_payload(
    analysis_raw_payload: dict,
    asset: BenchmarkThumbnailAsset | None,
) -> dict:
    if asset is None:
        return analysis_raw_payload

    result = dict(analysis_raw_payload or {})
    tabs = dict(result.get("normalized_analysis_tabs") or {})
    thumbnail = dict(tabs.get("thumbnail") or {})
    source = dict(tabs.get("source") or {})
    metadata = dict(source.get("metadata") or {})

    if asset.image_url:
        thumbnail["imageUrl"] = asset.image_url
        metadata["thumbnail_url"] = asset.image_url
    if asset.storage_key:
        thumbnail["storageKey"] = asset.storage_key
        metadata["thumbnail_storage_key"] = asset.storage_key
    if asset.source:
        thumbnail["source"] = asset.source

    source["metadata"] = metadata
    tabs["source"] = source
    tabs["thumbnail"] = thumbnail
    result["normalized_analysis_tabs"] = tabs
    result["benchmark_assets"] = {
        **dict(result.get("benchmark_assets") or {}),
        "thumbnail": {
            "bucket": asset.bucket,
            "storage_key": asset.storage_key,
            "signed_url_present": bool(asset.image_url),
            "content_type": asset.content_type,
            "source": asset.source,
        },
    }
    return result


def _materialize_thumbnail(
    *,
    prepared_source: PreparedBenchmarkSource,
    output_dir: Path,
) -> tuple[Path | None, str, str]:
    if prepared_source.local_path is not None:
        output_path = output_dir / "thumbnail.jpg"
        _extract_first_frame(prepared_source.local_path, output_path)
        if output_path.is_file():
            return output_path, "image/jpeg", "video_first_frame"

    thumbnail_url = str(prepared_source.thumbnail_url or "").strip()
    if thumbnail_url:
        downloaded_path, content_type = _download_external_thumbnail(thumbnail_url, output_dir)
        return downloaded_path, content_type, "platform_thumbnail"

    return None, "", ""


def _extract_first_frame(video_path: Path, output_path: Path) -> None:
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
    subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        timeout=float(settings.benchmark_thumbnail_extract_timeout_seconds or 30.0),
    )


def _download_external_thumbnail(thumbnail_url: str, output_dir: Path) -> tuple[Path, str]:
    response = requests.get(thumbnail_url, timeout=20)
    response.raise_for_status()
    content_type = _response_content_type(response)
    extension = _extension_for_content_type(content_type) or _extension_from_url(thumbnail_url) or ".jpg"
    output_path = output_dir / f"thumbnail{extension}"
    output_path.write_bytes(response.content)
    return output_path, content_type


def _external_thumbnail_asset(prepared_source: PreparedBenchmarkSource) -> BenchmarkThumbnailAsset | None:
    thumbnail_url = str(prepared_source.thumbnail_url or "").strip()
    if not thumbnail_url:
        return None
    return BenchmarkThumbnailAsset(
        image_url=thumbnail_url,
        storage_key="",
        bucket="",
        content_type=_content_type_for_url(thumbnail_url),
        source="platform_thumbnail",
    )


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


def _content_type_for_url(url: str) -> str:
    guessed, _ = mimetypes.guess_type(urlparse(url).path)
    if guessed and guessed.startswith("image/"):
        return guessed
    return "image/jpeg"


def _response_content_type(response: requests.Response) -> str:
    content_type = str(response.headers.get("content-type") or "").split(";")[0].strip().lower()
    return content_type if content_type.startswith("image/") else "image/jpeg"


def _extension_for_content_type(content_type: str) -> str:
    if content_type == "image/jpeg":
        return ".jpg"
    guessed = mimetypes.guess_extension(content_type)
    return guessed or ""


def _extension_from_url(url: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    return suffix if suffix in {".jpg", ".jpeg", ".png", ".webp"} else ""


def _safe_path_part(value: str) -> str:
    sanitized = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(value or "").strip())
    return sanitized[:120] or "unknown"
