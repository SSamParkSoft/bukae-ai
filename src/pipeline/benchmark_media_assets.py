from __future__ import annotations

import os
from typing import Any

import requests

from src.pipeline.storage import upload_to_supabase
from src.utils.settings import settings
from src.utils.status_logger import logger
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
) -> dict[str, Any]:
    storage_key = build_thumbnail_storage_key(job_id)
    work_dir = os.path.join(settings.temp_dir, "benchmark_assets", job_id)
    os.makedirs(work_dir, exist_ok=True)
    local_thumbnail_path = os.path.join(work_dir, "thumbnail.jpg")
    source = "metadata_thumbnail"

    try:
        if thumbnail_url:
            _download_thumbnail(thumbnail_url, local_thumbnail_path)
        else:
            source = "first_frame_fallback"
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
            "error": str(exc),
        }
    finally:
        try:
            if os.path.exists(local_thumbnail_path):
                os.remove(local_thumbnail_path)
        except OSError:
            pass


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
