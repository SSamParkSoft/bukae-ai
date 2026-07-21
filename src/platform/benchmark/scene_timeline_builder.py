from __future__ import annotations

import math
from copy import deepcopy
from typing import Any


class BenchmarkSceneTimelineError(ValueError):
    """Raised when a benchmark scene timeline cannot be finalized safely."""


def finalize_benchmark_scene_timeline(
    *,
    payload: dict[str, Any],
    source_duration_sec: float,
) -> dict[str, Any]:
    """Close scene ranges over the source while preserving scene content."""
    result = deepcopy(payload)
    scenes = _structure_scenes(result)
    duration = _finite_positive(source_duration_sec, "source_duration_sec")
    if len(scenes) < 2:
        raise BenchmarkSceneTimelineError("at least two scenes are required")

    starts = [0.0]
    for index, scene in enumerate(scenes[1:], 2):
        proposed = _finite_number(scene.get("start_time_sec"), f"scene {index} start")
        if proposed <= starts[-1] or proposed >= duration:
            raise BenchmarkSceneTimelineError(f"scene {index} start is not strictly ordered")
        starts.append(round(proposed, 3))
    boundaries = [*starts, round(duration, 3)]

    for index, scene in enumerate(scenes):
        start = boundaries[index]
        end = boundaries[index + 1]
        scene["scene_number"] = index + 1
        scene["start_time_sec"] = start
        scene["end_time_sec"] = end
        scene["duration_sec"] = round(end - start, 3)
        scene["time_range"] = _format_time_range(start, end)

    return result


def _structure_scenes(payload: dict[str, Any]) -> list[dict[str, Any]]:
    tabs = payload.get("normalized_analysis_tabs")
    structure = tabs.get("structure") if isinstance(tabs, dict) else None
    scenes = structure.get("scenes") if isinstance(structure, dict) else None
    if not isinstance(scenes, list) or not all(isinstance(scene, dict) for scene in scenes):
        raise BenchmarkSceneTimelineError("normalized scene list is required")
    return scenes


def _finite_number(value: Any, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise BenchmarkSceneTimelineError(f"{field} must be finite") from exc
    if not math.isfinite(number):
        raise BenchmarkSceneTimelineError(f"{field} must be finite")
    return number


def _finite_positive(value: Any, field: str) -> float:
    number = _finite_number(value, field)
    if number <= 0:
        raise BenchmarkSceneTimelineError(f"{field} must be positive")
    return number


def _format_time_range(start: float, end: float) -> str:
    return f"{start:.3f}-{end:.3f}"
