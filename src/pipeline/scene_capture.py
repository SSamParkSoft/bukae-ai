from __future__ import annotations

import os
import shutil
from typing import Any

from src.pipeline.storage import upload_to_supabase
from src.utils.settings import settings
from src.utils.runtime_logger import logger
from src.utils.storage_paths import build_scene_capture_storage_key


def capture_scene_images(
    *,
    job_id: str,
    video_path: str,
    cuts: list[dict[str, Any]],
    max_count: int,
    frame_bank: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if not cuts:
        return []

    work_dir = os.path.join(settings.temp_dir, "scene_captures", job_id)
    os.makedirs(work_dir, exist_ok=True)
    captures: list[dict[str, Any]] = []

    for index, cut in enumerate(cuts[: max(0, max_count)]):
        scene_number = index + 1
        capture_time_sec = _capture_time_for_cut(cut)
        local_path = os.path.join(work_dir, f"scene_{scene_number:03d}.jpg")
        storage_key = build_scene_capture_storage_key(job_id, scene_number)

        try:
            capture_source = "video_capture"
            frame_bank_frame = _select_frame_bank_frame(
                capture_time_sec=capture_time_sec,
                scene_number=scene_number,
                frame_bank=frame_bank or {},
            )
            if frame_bank_frame:
                shutil.copy2(frame_bank_frame["local_path"], local_path)
                capture_source = "framebank"
            else:
                _extract_frame(video_path, capture_time_sec, local_path)
            public_url = upload_to_supabase(local_path, storage_key)
            captures.append(
                {
                    "status": "published",
                    "scene_number": scene_number,
                    "capture_time_sec": round(capture_time_sec, 3),
                    "storage_key": storage_key,
                    "public_url": public_url,
                    "capture_source": capture_source,
                    "frame_id": str(frame_bank_frame.get("frame_id", "")) if frame_bank_frame else "",
                }
            )
        except Exception as exc:
            logger.warning(f"[{job_id}] scene {scene_number} capture failed; continuing: {exc}")
            captures.append(
                {
                    "status": "failed",
                    "scene_number": scene_number,
                    "capture_time_sec": round(capture_time_sec, 3),
                    "storage_key": storage_key,
                    "public_url": "",
                    "capture_source": "failed",
                    "frame_id": "",
                    "error": str(exc),
                }
            )
        finally:
            try:
                if os.path.exists(local_path):
                    os.remove(local_path)
            except OSError:
                pass

    return captures


def _select_frame_bank_frame(
    *,
    capture_time_sec: float,
    scene_number: int,
    frame_bank: dict[str, Any],
) -> dict[str, Any] | None:
    frames = list(frame_bank.get("frames") or [])
    if not frames:
        return None

    same_scene_frames = [
        frame
        for frame in frames
        if int(frame.get("scene_number", 0) or 0) == scene_number and os.path.exists(str(frame.get("local_path") or ""))
    ]
    candidates = same_scene_frames or [
        frame for frame in frames if os.path.exists(str(frame.get("local_path") or ""))
    ]
    if not candidates:
        return None

    def sort_key(frame: dict[str, Any]) -> tuple[float, float]:
        timestamp_sec = float(frame.get("timestamp_sec", 0.0) or 0.0)
        is_exact_reason = "cut_boundary" in list(frame.get("sampling_reasons") or [])
        return (abs(timestamp_sec - capture_time_sec), 0.0 if is_exact_reason else 1.0)

    return min(candidates, key=sort_key)


def _capture_time_for_cut(cut: dict[str, Any]) -> float:
    start_sec = max(0.0, float(cut.get("start_time_sec", 0.0) or 0.0))
    end_sec = max(start_sec, float(cut.get("end_time_sec", start_sec) or start_sec))
    duration_sec = max(0.0, float(cut.get("duration_sec", end_sec - start_sec) or 0.0))
    if duration_sec <= 0.2:
        return start_sec

    offset = min(max(duration_sec * 0.35, 0.25), max(duration_sec - 0.1, 0.0))
    return start_sec + offset


def _extract_frame(video_path: str, capture_time_sec: float, output_path: str) -> None:
    import cv2

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"video stream could not be opened: {video_path}")

    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, capture_time_sec) * 1000.0)
        ok, frame = cap.read()
        if not ok:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if not ok:
            raise RuntimeError(f"frame could not be read at {capture_time_sec:.3f}s")
        if not cv2.imwrite(output_path, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88]):
            raise RuntimeError(f"frame could not be written: {output_path}")
    finally:
        cap.release()
