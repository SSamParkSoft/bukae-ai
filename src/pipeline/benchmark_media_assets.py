from __future__ import annotations

import os
import shutil
from typing import Any

import requests

from src.pipeline.storage import upload_to_supabase
from src.pipeline.thumbnail_resolver import ThumbnailCandidate, thumbnail_candidates_from_dicts
from src.utils.settings import settings
from src.utils.runtime_logger import logger
from src.utils.storage_paths import (
    build_source_video_storage_key,
    build_thumbnail_storage_key,
)


def publish_source_video_asset(job_id: str, local_video_path: str) -> dict[str, Any]:
    storage_key = build_source_video_storage_key(job_id)
    if not os.path.exists(local_video_path):
        return {
            "status": "failed",
            "storage_key": storage_key,
            "public_url": "",
            "error": f"source video not found: {local_video_path}",
        }

    try:
        public_url = upload_to_supabase(local_video_path, storage_key)
        return {
            "status": "published",
            "storage_key": storage_key,
            "public_url": public_url,
            "content_type": "video/mp4",
            "size_bytes": os.path.getsize(local_video_path),
        }
    except Exception as exc:
        logger.warning(f"[{job_id}] source video publication failed; continuing: {exc}")
        return {
            "status": "failed",
            "storage_key": storage_key,
            "public_url": "",
            "error": str(exc),
        }


def publish_thumbnail_asset(
    *,
    job_id: str,
    local_video_path: str,
    thumbnail_url: str,
    thumbnail_candidates: list[dict[str, Any]] | None = None,
    preserve_local_copy: bool = False,
) -> dict[str, Any]:
    storage_key = build_thumbnail_storage_key(job_id)
    work_dir = os.path.join(settings.temp_dir, "benchmark_assets", job_id)
    os.makedirs(work_dir, exist_ok=True)
    local_thumbnail_path = os.path.join(work_dir, "thumbnail.jpg")
    candidates = thumbnail_candidates_from_dicts(thumbnail_candidates)
    if thumbnail_url and not candidates:
        candidates = thumbnail_candidates_from_dicts([
            {
                "source": "source_thumbnail_url",
                "url": thumbnail_url,
                "priority": 5,
                "origin": "SourceDownloadResult.thumbnail_url",
            },
            *[candidate.to_dict() for candidate in candidates],
        ])
    source = candidates[0].source if candidates else "first_frame_fallback"
    attempted_sources: list[str] = []
    fallback_used = False

    try:
        for candidate in candidates:
            attempted_sources.append(candidate.source)
            source = candidate.source
            if _try_materialize_candidate(candidate, local_thumbnail_path):
                break
        else:
            source = "first_frame_fallback"
            attempted_sources.append(source)
            fallback_used = True
            _extract_first_frame(local_video_path, local_thumbnail_path)

        dominant_colors = _extract_dominant_colors(local_thumbnail_path)
        public_url = upload_to_supabase(local_thumbnail_path, storage_key)
        return {
            "status": "published",
            "source": source,
            "storage_key": storage_key,
            "public_url": public_url,
            "original_url": thumbnail_url,
            "content_type": "image/jpeg",
            "dominant_colors": dominant_colors,
            "size_bytes": os.path.getsize(local_thumbnail_path),
            "local_path": local_thumbnail_path if preserve_local_copy else "",
            "attempted_sources": _dedupe_strings(attempted_sources),
            "fallback_used": fallback_used,
        }
    except Exception as exc:
        logger.warning(f"[{job_id}] thumbnail publication failed; continuing: {exc}")
        return {
            "status": "failed",
            "source": source,
            "storage_key": storage_key,
            "public_url": "",
            "original_url": thumbnail_url,
            "dominant_colors": [],
            "local_path": local_thumbnail_path if preserve_local_copy and os.path.exists(local_thumbnail_path) else "",
            "attempted_sources": _dedupe_strings(attempted_sources),
            "fallback_used": fallback_used,
            "error": str(exc),
        }
    finally:
        try:
            if not preserve_local_copy and os.path.exists(local_thumbnail_path):
                os.remove(local_thumbnail_path)
            _cleanup_candidate_local_files(candidates, keep_path=local_thumbnail_path if preserve_local_copy else "")
        except OSError:
            pass


def _try_materialize_candidate(candidate: ThumbnailCandidate, output_path: str) -> bool:
    try:
        if candidate.local_path:
            if not os.path.exists(candidate.local_path):
                return False
            shutil.copyfile(candidate.local_path, output_path)
            _normalize_image(output_path)
            return True
        if candidate.url:
            _download_thumbnail(candidate.url, output_path)
            return True
    except Exception as exc:
        logger.warning(f"thumbnail candidate failed ({candidate.source}): {exc}")
        try:
            if os.path.exists(output_path):
                os.remove(output_path)
        except OSError:
            pass
    return False


def _download_thumbnail(url: str, output_path: str) -> None:
    response = requests.get(
        url,
        timeout=20,
        headers={"User-Agent": "Mozilla/5.0"},
    )
    response.raise_for_status()
    with open(output_path, "wb") as file:
        file.write(response.content)
    _normalize_image(output_path)


def _extract_first_frame(video_path: str, output_path: str) -> None:
    import cv2

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"video stream could not be opened: {video_path}")
    try:
        ok, frame = cap.read()
        if not ok:
            raise RuntimeError("first frame could not be read")
        if not cv2.imwrite(output_path, frame):
            raise RuntimeError(f"first frame could not be written: {output_path}")
    finally:
        cap.release()
    _normalize_image(output_path)


def _normalize_image(path: str) -> None:
    from PIL import Image

    image = Image.open(path).convert("RGB")
    image.thumbnail((1080, 1920), Image.LANCZOS)
    image.save(path, format="JPEG", quality=88, optimize=True)


def _extract_dominant_colors(path: str, *, count: int = 5) -> list[str]:
    from PIL import Image

    image = Image.open(path).convert("RGB")
    image.thumbnail((96, 96), Image.LANCZOS)
    palette = image.convert("P", palette=Image.ADAPTIVE, colors=max(count, 1))
    colors = palette.getcolors(maxcolors=96 * 96) or []
    sorted_colors = sorted(colors, key=lambda item: item[0], reverse=True)

    hex_colors: list[str] = []
    for _, palette_index in sorted_colors[:count]:
        rgb = palette.getpalette()[palette_index * 3: palette_index * 3 + 3]
        if len(rgb) == 3:
            hex_colors.append(f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}")
    return hex_colors


def _dedupe_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = str(value or "").strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def _cleanup_candidate_local_files(candidates: list[ThumbnailCandidate], *, keep_path: str = "") -> None:
    temp_root = os.path.abspath(settings.temp_dir)
    keep = os.path.abspath(keep_path) if keep_path else ""
    for candidate in candidates:
        path = str(candidate.local_path or "").strip()
        if not path:
            continue
        absolute = os.path.abspath(path)
        if absolute == keep or not absolute.startswith(temp_root):
            continue
        try:
            if os.path.exists(absolute):
                os.remove(absolute)
        except OSError:
            pass
