from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any

from src.utils.settings import settings
from src.utils.runtime_logger import logger


@dataclass(frozen=True)
class FrameBankConfig:
    enabled: bool
    profile: str
    hook_fps: float
    transition_fps: float
    body_fps: float
    cta_fps: float
    max_frames: int
    cut_boundary_max_per_cut: int
    jpeg_quality: int
    max_width: int

    @classmethod
    def from_settings(cls) -> "FrameBankConfig":
        profile = _normalize_framebank_profile(settings.framebank_profile)
        hook_fps, transition_fps, body_fps, cta_fps, max_frames, cut_boundary_max_per_cut = (
            _apply_framebank_profile(
                profile=profile,
                hook_fps=max(0.1, float(settings.framebank_hook_fps)),
                transition_fps=max(0.1, float(settings.framebank_transition_fps)),
                body_fps=max(0.1, float(settings.framebank_body_fps)),
                cta_fps=max(0.1, float(settings.framebank_cta_fps)),
                max_frames=max(1, int(settings.framebank_max_frames)),
                cut_boundary_max_per_cut=max(0, int(settings.framebank_cut_boundary_max_per_cut)),
            )
        )
        return cls(
            enabled=bool(settings.framebank_enabled),
            profile=profile,
            hook_fps=hook_fps,
            transition_fps=transition_fps,
            body_fps=body_fps,
            cta_fps=cta_fps,
            max_frames=max_frames,
            cut_boundary_max_per_cut=cut_boundary_max_per_cut,
            jpeg_quality=max(1, min(100, int(settings.framebank_jpeg_quality))),
            max_width=max(120, int(settings.framebank_max_width)),
        )


def build_frame_bank(
    *,
    job_id: str,
    video_path: str,
    cuts: list[dict[str, Any]] | None = None,
    config: FrameBankConfig | None = None,
) -> dict[str, Any]:
    """Extract a shared frame evidence bank for downstream visual analyzers.

    The first implementation intentionally returns a compact summary plus local
    frame paths. Downstream YOLO/OCR/CLIP lanes can opt in later without changing
    the benchmark payload shape again.
    """

    cfg = config or FrameBankConfig.from_settings()
    if not cfg.enabled:
        return _disabled_summary(cfg)

    if not os.path.exists(video_path):
        return _failed_summary(cfg, reason=f"video file not found: {video_path}")

    start_time = time.perf_counter()
    try:
        import cv2

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return _failed_summary(cfg, reason=f"video stream could not be opened: {video_path}")

        try:
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            duration_sec = frame_count / fps if frame_count > 0 and fps > 0 else 0.0
            sample_points = build_sample_points(
                duration_sec=duration_sec,
                cuts=cuts or [],
                config=cfg,
            )

            work_dir = os.path.join(settings.temp_dir, "framebank", job_id)
            os.makedirs(work_dir, exist_ok=True)
            frames: list[dict[str, Any]] = []

            for index, point in enumerate(sample_points):
                timestamp_sec = float(point["timestamp_sec"])
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, timestamp_sec) * 1000.0)
                ok, frame = cap.read()
                if not ok:
                    continue

                frame = _resize_frame(frame, cfg.max_width)
                quality_metrics = _compute_frame_quality_metrics(frame)
                local_path = os.path.join(work_dir, f"frame_{index + 1:06d}.jpg")
                if not cv2.imwrite(local_path, frame, [int(cv2.IMWRITE_JPEG_QUALITY), cfg.jpeg_quality]):
                    continue

                frames.append(
                    {
                        "frame_id": f"frame_{index + 1:06d}",
                        "timestamp_sec": round(timestamp_sec, 3),
                        "scene_number": _scene_number_for_timestamp(timestamp_sec, cuts or []),
                        "sampling_reasons": list(point["sampling_reasons"]),
                        "quality_score": quality_metrics["quality_score"],
                        "quality_grade": quality_metrics["quality_grade"],
                        "quality_metrics": quality_metrics["metrics"],
                        "local_path": local_path,
                    }
                )

            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            summary = {
                "status": "ready",
                "enabled": True,
                "frame_count": len(frames),
                "requested_frame_count": len(sample_points),
                "duration_sec": round(duration_sec, 3),
                "source_fps": round(fps, 3),
                "source_width": width,
                "source_height": height,
                "work_dir": work_dir,
                "decode_ms": elapsed_ms,
                "sampling": {
                    "profile": cfg.profile,
                    "hook_fps": cfg.hook_fps,
                    "transition_fps": cfg.transition_fps,
                    "body_fps": cfg.body_fps,
                    "cta_fps": cfg.cta_fps,
                    "max_frames": cfg.max_frames,
                    "cut_boundary_max_per_cut": cfg.cut_boundary_max_per_cut,
                },
                "frames": frames,
            }
            logger.info(
                f"[{job_id}] FrameBank built "
                f"(frames={len(frames)}/{len(sample_points)}, duration={duration_sec:.2f}s, decode_ms={elapsed_ms})"
            )
            return summary
        finally:
            cap.release()
    except Exception as exc:
        logger.warning(f"[{job_id}] FrameBank build failed; continuing without dense frame bank: {exc}")
        return _failed_summary(cfg, reason=str(exc))


def cleanup_frame_bank(frame_bank: dict[str, Any]) -> None:
    work_dir = str(frame_bank.get("work_dir") or "").strip()
    if not work_dir:
        return

    try:
        import shutil

        shutil.rmtree(work_dir, ignore_errors=True)
    except Exception as exc:
        logger.warning(f"[FrameBank] cleanup failed for {work_dir}: {exc}")


def build_sample_points(
    *,
    duration_sec: float,
    cuts: list[dict[str, Any]],
    config: FrameBankConfig,
) -> list[dict[str, Any]]:
    if duration_sec <= 0:
        return []

    raw_points: list[tuple[float, str]] = []
    raw_points.extend(_range_points(0.0, min(3.0, duration_sec), config.hook_fps, "hook_dense"))
    if duration_sec > 3.0:
        raw_points.extend(_range_points(3.0, min(5.0, duration_sec), config.transition_fps, "transition_dense"))
    if duration_sec > 5.0:
        raw_points.extend(_range_points(5.0, duration_sec, config.body_fps, "body_regular"))

    cta_start = max(0.0, duration_sec - min(4.0, max(1.0, duration_sec * 0.2)))
    raw_points.extend(_range_points(cta_start, duration_sec, config.cta_fps, "cta_candidate"))

    for cut in cuts:
        start_sec = _float_value(cut.get("start_time_sec"), 0.0)
        end_sec = _float_value(cut.get("end_time_sec"), start_sec)
        for timestamp_sec in _cut_boundary_sample_points(
            start_sec=start_sec,
            end_sec=end_sec,
            max_per_cut=config.cut_boundary_max_per_cut,
        ):
            if 0.0 <= timestamp_sec <= duration_sec:
                raw_points.append((timestamp_sec, "cut_boundary"))

    merged: dict[float, set[str]] = {}
    for timestamp_sec, reason in raw_points:
        normalized = round(max(0.0, min(duration_sec, timestamp_sec)), 3)
        # 40ms bucket keeps near-identical points together without erasing fast hook beats.
        bucket = round(round(normalized / 0.04) * 0.04, 3)
        merged.setdefault(bucket, set()).add(reason)

    ordered = sorted(merged.items(), key=lambda item: item[0])
    if len(ordered) > config.max_frames:
        ordered = _downsample_points(ordered, config.max_frames)

    return [
        {
            "timestamp_sec": timestamp_sec,
            "sampling_reasons": sorted(reasons),
        }
        for timestamp_sec, reasons in ordered
    ]


def summarize_frame_bank_for_payload(frame_bank: dict[str, Any]) -> dict[str, Any]:
    frames = list(frame_bank.get("frames") or [])
    quality_scores = [
        float(frame.get("quality_score", 0.0) or 0.0)
        for frame in frames
    ]
    return {
        "status": frame_bank.get("status", "disabled"),
        "enabled": bool(frame_bank.get("enabled", False)),
        "frame_count": int(frame_bank.get("frame_count", 0) or 0),
        "requested_frame_count": int(frame_bank.get("requested_frame_count", 0) or 0),
        "duration_sec": frame_bank.get("duration_sec", 0.0),
        "source_fps": frame_bank.get("source_fps", 0.0),
        "source_width": frame_bank.get("source_width", 0),
        "source_height": frame_bank.get("source_height", 0),
        "decode_ms": int(frame_bank.get("decode_ms", 0) or 0),
        "quality_summary": {
            "avg_quality_score": round(sum(quality_scores) / max(len(quality_scores), 1), 4),
            "max_quality_score": round(max(quality_scores, default=0.0), 4),
            "min_quality_score": round(min(quality_scores, default=0.0), 4),
            "high_quality_frame_count": sum(1 for score in quality_scores if score >= 0.7),
        },
        "sampling": dict(frame_bank.get("sampling") or {}),
        "sample_frames": [
            {
                "frame_id": frame.get("frame_id", ""),
                "timestamp_sec": frame.get("timestamp_sec", 0.0),
                "scene_number": frame.get("scene_number", 0),
                "sampling_reasons": list(frame.get("sampling_reasons") or []),
                "quality_score": round(float(frame.get("quality_score", 0.0) or 0.0), 4),
                "quality_grade": str(frame.get("quality_grade", "") or "").strip(),
            }
            for frame in frames[:12]
        ],
        "error": frame_bank.get("error", ""),
    }


def _range_points(start_sec: float, end_sec: float, fps: float, reason: str) -> list[tuple[float, str]]:
    if end_sec <= start_sec:
        return []
    step = 1.0 / max(0.1, fps)
    points: list[tuple[float, str]] = []
    cursor = start_sec
    while cursor < end_sec:
        points.append((cursor, reason))
        cursor += step
    return points


def _normalize_framebank_profile(raw_profile: str) -> str:
    profile = str(raw_profile or "balanced").strip().lower().replace("_", "-")
    aliases = {
        "fast": "latency",
        "lite": "latency",
        "default": "balanced",
        "high-quality": "quality",
        "high_quality": "quality",
    }
    profile = aliases.get(profile, profile)
    if profile not in {"latency", "balanced", "quality", "dense"}:
        logger.warning(f"[FrameBank] unknown profile={raw_profile}; falling back to balanced")
        return "balanced"
    return profile


def _apply_framebank_profile(
    *,
    profile: str,
    hook_fps: float,
    transition_fps: float,
    body_fps: float,
    cta_fps: float,
    max_frames: int,
    cut_boundary_max_per_cut: int,
) -> tuple[float, float, float, float, int, int]:
    normalized = _normalize_framebank_profile(profile)
    if normalized == "latency":
        return (
            round(max(0.5, hook_fps * 0.65), 3),
            round(max(0.5, transition_fps * 0.65), 3),
            round(max(0.5, body_fps * 0.5), 3),
            round(max(0.5, cta_fps * 0.65), 3),
            min(max_frames, 96),
            min(cut_boundary_max_per_cut, 2),
        )
    if normalized == "quality":
        return (
            hook_fps,
            transition_fps,
            body_fps,
            cta_fps,
            max_frames,
            max(2, cut_boundary_max_per_cut),
        )
    if normalized == "dense":
        return (
            round(hook_fps * 1.25, 3),
            round(transition_fps * 1.2, 3),
            round(body_fps * 1.25, 3),
            round(cta_fps * 1.2, 3),
            max(max_frames, 240),
            max(3, cut_boundary_max_per_cut),
        )
    return (
        hook_fps,
        transition_fps,
        body_fps,
        cta_fps,
        max_frames,
        cut_boundary_max_per_cut,
    )


def _cut_boundary_sample_points(*, start_sec: float, end_sec: float, max_per_cut: int) -> list[float]:
    if max_per_cut <= 0:
        return []
    candidates = [
        start_sec + 0.15,
        max(start_sec, end_sec - 0.2),
        start_sec + 0.35,
    ]
    ordered_unique: list[float] = []
    for timestamp_sec in candidates:
        rounded = round(float(timestamp_sec), 3)
        if rounded not in ordered_unique:
            ordered_unique.append(rounded)
    return ordered_unique[:max_per_cut]


def _downsample_points(
    ordered: list[tuple[float, set[str]]],
    max_frames: int,
) -> list[tuple[float, set[str]]]:
    priority = {"hook_dense", "transition_dense", "cut_boundary", "cta_candidate"}
    protected = [item for item in ordered if item[1] & priority]
    regular = [item for item in ordered if not item[1] & priority]
    if len(protected) >= max_frames:
        return _evenly_pick(protected, max_frames)
    remaining = max_frames - len(protected)
    return sorted(protected + _evenly_pick(regular, remaining), key=lambda item: item[0])


def _evenly_pick(items: list[tuple[float, set[str]]], count: int) -> list[tuple[float, set[str]]]:
    if count <= 0 or not items:
        return []
    if len(items) <= count:
        return items
    if count == 1:
        return [items[0]]
    indexes = [round(index * (len(items) - 1) / (count - 1)) for index in range(count)]
    return [items[index] for index in sorted(set(indexes))]


def _scene_number_for_timestamp(timestamp_sec: float, cuts: list[dict[str, Any]]) -> int:
    for index, cut in enumerate(cuts):
        start_sec = _float_value(cut.get("start_time_sec"), 0.0)
        end_sec = _float_value(cut.get("end_time_sec"), start_sec)
        if start_sec <= timestamp_sec <= end_sec:
            return index + 1
    return 0


def _resize_frame(frame: Any, max_width: int) -> Any:
    height, width = frame.shape[:2]
    if width <= max_width:
        return frame

    import cv2

    scale = max_width / float(width)
    target_height = max(1, int(height * scale))
    return cv2.resize(frame, (max_width, target_height), interpolation=cv2.INTER_AREA)


def _compute_frame_quality_metrics(frame: Any) -> dict[str, Any]:
    import cv2

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    brightness_mean = float(gray.mean())
    contrast_stddev = float(gray.std())
    sharpness_variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    exposure_score = max(0.0, 1.0 - (abs(brightness_mean - 127.5) / 127.5))
    contrast_score = min(1.0, contrast_stddev / 64.0)
    sharpness_score = min(1.0, sharpness_variance / 450.0)
    quality_score = round(
        (sharpness_score * 0.5) + (contrast_score * 0.3) + (exposure_score * 0.2),
        4,
    )

    if quality_score >= 0.8:
        quality_grade = "high"
    elif quality_score >= 0.6:
        quality_grade = "medium"
    else:
        quality_grade = "low"

    return {
        "quality_score": quality_score,
        "quality_grade": quality_grade,
        "metrics": {
            "brightness_mean": round(brightness_mean, 3),
            "contrast_stddev": round(contrast_stddev, 3),
            "sharpness_variance": round(sharpness_variance, 3),
            "exposure_score": round(exposure_score, 4),
            "contrast_score": round(contrast_score, 4),
            "sharpness_score": round(sharpness_score, 4),
        },
    }


def _float_value(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _disabled_summary(config: FrameBankConfig) -> dict[str, Any]:
    return {
        "status": "disabled",
        "enabled": False,
        "frame_count": 0,
        "requested_frame_count": 0,
        "sampling": {
            "profile": config.profile,
            "hook_fps": config.hook_fps,
            "transition_fps": config.transition_fps,
            "body_fps": config.body_fps,
            "cta_fps": config.cta_fps,
            "max_frames": config.max_frames,
            "cut_boundary_max_per_cut": config.cut_boundary_max_per_cut,
        },
        "frames": [],
    }


def _failed_summary(config: FrameBankConfig, *, reason: str) -> dict[str, Any]:
    summary = _disabled_summary(config)
    summary.update(
        {
            "status": "failed",
            "enabled": True,
            "error": reason,
        }
    )
    return summary
