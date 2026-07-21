from __future__ import annotations

import logging
import math
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from src.utils.settings import settings
from src.utils.supabase_storage import upload_file_to_supabase_storage

logger = logging.getLogger(__name__)

CaptureUploader = Callable[[Path, str, str], str]
CaptureExtractor = Callable[[str, float, Path], None]


class ReferenceCaptureError(RuntimeError):
    pass


@dataclass(frozen=True)
class ReferenceCaptureTimestamp:
    timestamp_sec: float
    reason: str | None = None
    source: str = "ai"


FALLBACK_CAPTURE_POSITIONS_BY_COUNT = {
    1: [0.5],
    2: [1 / 3, 2 / 3],
    3: [0.25, 0.5, 0.75],
    4: [0.2, 0.4, 0.6, 0.8],
}


def is_reference_captures_enabled(config: Any = settings) -> bool:
    return bool(getattr(config, "generation_reference_captures_enabled", False))


def max_captures_per_scene(config: Any = settings) -> int:
    return max(1, min(4, int(getattr(config, "generation_reference_capture_max_per_scene", 4) or 4)))


def calculate_reference_capture_limit(duration_sec: float | int | None, *, config: Any = settings) -> int:
    try:
        duration = float(duration_sec or 0)
    except (TypeError, ValueError):
        return 0
    if duration <= 0:
        return 0
    try:
        seconds_per_image = float(getattr(config, "generation_reference_capture_seconds_per_image", 2.5) or 2.5)
    except (TypeError, ValueError):
        seconds_per_image = 2.5
    interval = max(seconds_per_image, 0.1)
    return max(1, min(max_captures_per_scene(config), math.floor(duration / interval) + 1))


def select_capture_timestamps(start_sec: float, end_sec: float, *, max_captures: int = 4) -> list[float]:
    if end_sec <= start_sec:
        return []

    duration = end_sec - start_sec
    count = max(1, min(4, int(max_captures or 4)))
    ratios = FALLBACK_CAPTURE_POSITIONS_BY_COUNT.get(count, FALLBACK_CAPTURE_POSITIONS_BY_COUNT[4])

    return [round(start_sec + duration * ratio, 2) for ratio in ratios]


def select_valid_reference_timestamps(
    scene: dict[str, Any],
    hints: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None = None,
    *,
    config: Any = settings,
) -> list[ReferenceCaptureTimestamp]:
    source_time_range = scene.get("source_time_range") or scene.get("sourceTimeRange")
    start_sec, end_sec = resolve_scene_time_window(
        {**scene, "time_range": source_time_range}
        if source_time_range
        else scene
    )
    duration_sec = max(0.0, end_sec - start_sec)
    max_count = calculate_reference_capture_limit(duration_sec, config=config)
    if max_count <= 0:
        return []

    valid: list[ReferenceCaptureTimestamp] = []
    for hint in hints or _reference_capture_hints_from_scene(scene):
        if not isinstance(hint, dict):
            continue
        timestamp_sec = _number(hint.get("timestamp_sec") or hint.get("timestampSec") or hint.get("time_sec") or hint.get("timeSec"))
        if timestamp_sec < start_sec or timestamp_sec >= end_sec:
            continue
        if any(abs(item.timestamp_sec - timestamp_sec) < 0.25 for item in valid):
            continue
        valid.append(ReferenceCaptureTimestamp(
            timestamp_sec=round(timestamp_sec, 2),
            reason=str(hint.get("reason") or "").strip() or None,
            source="ai",
        ))
        if len(valid) >= max_count:
            return valid

    if valid:
        return valid

    return [
        ReferenceCaptureTimestamp(timestamp_sec=timestamp, source="fallback")
        for timestamp in select_capture_timestamps(start_sec, end_sec, max_captures=max_count)
    ]


def format_capture_label(timestamp_sec: float | None) -> str:
    if timestamp_sec is None:
        return ""
    total_seconds = max(0, round(float(timestamp_sec)))
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes:02d}:{seconds:02d}"


def extract_reference_capture(source: str, timestamp_sec: float, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{timestamp_sec:.2f}",
        "-i",
        source,
        "-frames:v",
        "1",
        "-vf",
        "scale=720:-2",
        "-compression_level",
        "4",
        "-quality",
        "80",
        str(output_path),
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    except FileNotFoundError as exc:
        raise ReferenceCaptureError("ffmpeg is required for reference captures") from exc
    except subprocess.TimeoutExpired as exc:
        raise ReferenceCaptureError("ffmpeg timed out while extracting reference capture") from exc

    if completed.returncode != 0:
        stderr = (completed.stderr or "").strip()
        raise ReferenceCaptureError(f"ffmpeg failed while extracting reference capture: {stderr[:240]}")

    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise ReferenceCaptureError("ffmpeg did not create a reference capture image")


def build_reference_capture_storage_key(
    *,
    project_id: str,
    generation_request_id: str,
    scene_number: int,
    capture_index: int,
) -> str:
    return (
        f"projects/{_safe_path_part(project_id)}/generations/{_safe_path_part(generation_request_id)}"
        f"/reference-captures/scene-{int(scene_number):03d}-{int(capture_index):02d}.webp"
    )


def materialize_scene_reference_captures(
    *,
    source: str | None,
    project_id: str,
    generation_request_id: str,
    scene: dict[str, Any],
    scene_number: int,
    source_scene_ids: list[str] | tuple[str, ...] | None = None,
    config: Any = settings,
    extractor: CaptureExtractor = extract_reference_capture,
    uploader: CaptureUploader | None = None,
) -> list[dict[str, Any]]:
    if not is_reference_captures_enabled(config) or not source:
        return []

    source_time_range = scene.get("source_time_range") or scene.get("sourceTimeRange")
    capture_scene = (
        {**scene, "time_range": source_time_range}
        if source_time_range
        else scene
    )
    start_sec, end_sec = resolve_scene_time_window(capture_scene)
    canonical_source_scene_ids = _text_list(
        source_scene_ids
        or scene.get("source_scene_ids")
        or scene.get("sourceSceneIds")
    )
    if not source_time_range:
        source_time_range = {"start_sec": start_sec, "end_sec": end_sec}
    timestamps = select_valid_reference_timestamps(capture_scene, config=config)
    if not timestamps:
        return []

    upload = uploader or _upload_reference_capture
    captures: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="bukae-reference-captures-") as temp_dir:
        temp_path = Path(temp_dir)
        for index, timestamp in enumerate(timestamps, start=1):
            timestamp_sec = timestamp.timestamp_sec
            output_path = temp_path / f"scene-{int(scene_number):03d}-{index:02d}.webp"
            storage_key = build_reference_capture_storage_key(
                project_id=project_id,
                generation_request_id=generation_request_id,
                scene_number=scene_number,
                capture_index=index,
            )
            try:
                extractor(source, timestamp_sec, output_path)
                image_url = upload(output_path, storage_key, "image/webp")
            except Exception as exc:  # noqa: BLE001 - experimental non-blocking feature
                logger.warning(
                    "reference_capture.failed project_id=%s generation_request_id=%s scene_number=%s index=%s error=%s",
                    project_id,
                    generation_request_id,
                    scene_number,
                    index,
                    exc,
                )
                continue
            captures.append({
                "image_path": storage_key,
                "image_url": image_url,
                "source_scene_ids": canonical_source_scene_ids,
                "source_time_range": source_time_range,
                "timestamp_sec": timestamp_sec,
                "label": format_capture_label(timestamp_sec),
                **({"reason": timestamp.reason} if timestamp.reason else {}),
            })
    return captures


def attach_reference_captures_to_generation_result(
    result: dict[str, Any],
    *,
    context: dict[str, Any],
    config: Any = settings,
    extractor: CaptureExtractor = extract_reference_capture,
    uploader: CaptureUploader | None = None,
) -> dict[str, Any]:
    if not is_reference_captures_enabled(config):
        return result

    source = resolve_reference_capture_source(context)
    if not source:
        logger.info(
            "reference_capture.skipped project_id=%s generation_request_id=%s reason=missing_source",
            context.get("projectId"),
            context.get("generationRequestId"),
        )
        return result

    guide_content = dict(result.get("guideContent") or {})
    filming_guide = dict(guide_content.get("filming_guide") or {})
    scenes = list(filming_guide.get("scenes") or [])
    if not scenes:
        return result

    project_id = str(context.get("projectId") or "")
    generation_request_id = str(context.get("generationRequestId") or "")
    if not project_id or not generation_request_id:
        return result

    updated_scenes: list[Any] = []
    total_capture_count = 0
    for index, raw_scene in enumerate(scenes, start=1):
        if not isinstance(raw_scene, dict):
            updated_scenes.append(raw_scene)
            continue
        scene = dict(raw_scene)
        scene_number = int(_number(scene.get("scene_no") or scene.get("sceneNumber") or index) or index)
        captures = materialize_scene_reference_captures(
            source=source,
            project_id=project_id,
            generation_request_id=generation_request_id,
            scene=scene,
            scene_number=scene_number,
            source_scene_ids=_text_list(scene.get("source_scene_ids") or scene.get("sourceSceneIds")),
            config=config,
            extractor=extractor,
            uploader=uploader,
        )
        if captures:
            scene["reference_captures"] = captures
            total_capture_count += len(captures)
        updated_scenes.append(scene)

    updated_filming_guide = {**filming_guide, "scenes": updated_scenes}
    updated_guide_content = {**guide_content, "filming_guide": updated_filming_guide}
    logger.info(
        "reference_capture.completed project_id=%s generation_request_id=%s scene_count=%s capture_count=%s",
        project_id,
        generation_request_id,
        len(updated_scenes),
        total_capture_count,
    )
    return {**result, "guideContent": updated_guide_content}


def resolve_reference_capture_source(context: dict[str, Any]) -> str:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    candidates: list[Any] = [
        context.get("sourceVideoLocalPath"),
        context.get("sourceVideoUrl"),
        analysis_raw_payload.get("source_video_local_path"),
        analysis_raw_payload.get("source_video_url"),
    ]
    for container_key in ("source_asset", "source_video"):
        container = dict(analysis_raw_payload.get(container_key) or {})
        candidates.extend([
            container.get("local_path"),
            container.get("localPath"),
            container.get("public_url"),
            container.get("publicUrl"),
        ])
        nested = dict(container.get("source_video") or container.get("sourceVideo") or {})
        candidates.extend([
            nested.get("local_path"),
            nested.get("localPath"),
            nested.get("public_url"),
            nested.get("publicUrl"),
        ])
    tabs = dict(analysis_raw_payload.get("tabs") or {})
    source_tab = dict(tabs.get("source") or {})
    video = dict(source_tab.get("video") or {})
    candidates.extend([
        video.get("local_path"),
        video.get("localPath"),
        video.get("public_url"),
        video.get("publicUrl"),
    ])

    for candidate in candidates:
        value = str(candidate or "").strip()
        if value:
            return value
    return ""


def resolve_scene_time_window(scene: dict[str, Any]) -> tuple[float, float]:
    explicit_start = _number(scene.get("start_time_sec") or scene.get("startTimeSec"))
    explicit_end = _number(scene.get("end_time_sec") or scene.get("endTimeSec"))
    if explicit_end > explicit_start:
        return explicit_start, explicit_end

    time_range = _parse_time_range(scene.get("time_range") or scene.get("timeRange") or scene.get("timestamp"))
    if time_range[1] > time_range[0]:
        return time_range

    duration_sec = _number(scene.get("duration_sec") or scene.get("durationSec"))
    if duration_sec > 0:
        return 0.0, duration_sec

    return 0.0, 0.0


def _upload_reference_capture(local_path: Path, storage_key: str, content_type: str) -> str:
    return upload_file_to_supabase_storage(
        local_path=local_path,
        storage_key=storage_key,
        content_type=content_type,
    ).signed_url


def _reference_capture_hints_from_scene(scene: dict[str, Any]) -> list[dict[str, Any]]:
    direct = scene.get("reference_capture_hints") or scene.get("referenceCaptureHints")
    if isinstance(direct, list):
        return [item for item in direct if isinstance(item, dict)]
    nested = scene.get("reference_captures") or scene.get("referenceCaptures")
    if isinstance(nested, list):
        return [item for item in nested if isinstance(item, dict) and ("timestamp_sec" in item or "timestampSec" in item)]
    return []


def _number(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return 0.0


def _text_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    result: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _parse_time_range(value: Any) -> tuple[float, float]:
    if isinstance(value, dict):
        start = _number(value.get("start_sec") or value.get("startSec") or value.get("start_time_sec") or value.get("startTimeSec"))
        end = _number(value.get("end_sec") or value.get("endSec") or value.get("end_time_sec") or value.get("endTimeSec"))
        if end > start:
            return start, end
        duration = _number(value.get("duration_sec") or value.get("durationSec"))
        if duration > 0:
            return start, start + duration
        return 0.0, 0.0

    text = str(value or "").strip()
    if not text:
        return 0.0, 0.0
    for separator in ("−", "–", "~", "-"):
        if separator not in text:
            continue
        left, right = text.split(separator, 1)
        return _parse_time_sec(left), _parse_time_sec(right)
    return 0.0, 0.0


def _parse_time_sec(value: Any) -> float:
    text = str(value or "").strip().lower()
    if not text:
        return 0.0
    text = text.replace("seconds", "").replace("second", "").replace("secs", "").replace("sec", "")
    text = text.replace("s", "").replace("초", "").strip()
    if ":" in text:
        parts = [part.strip() for part in text.split(":")]
        total = 0.0
        for part in parts:
            total = total * 60 + _number(part)
        return total
    return _number(text)


def _safe_path_part(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in str(value or "").strip())
    return safe.strip("-") or "unknown"
