from __future__ import annotations

from typing import Any


def compact_visual_motion_beats(value: Any, *, max_scenes: int = 10) -> list[dict[str, Any]]:
    if not isinstance(value, dict):
        return []
    beats = []
    for scene in list(value.get("scenes") or [])[:max_scenes]:
        if not isinstance(scene, dict):
            continue
        beats.append(
            {
                "scene_number": scene.get("scene_number"),
                "time_range": _format_time_range(scene.get("start_time_sec"), scene.get("end_time_sec")),
                "composition": _text(scene.get("composition"), 80),
                "face_direction": _text(scene.get("face_direction"), 80),
                "body_pose": _text(scene.get("body_pose"), 80),
                "hand_activity": _text(scene.get("hand_activity"), 80),
                "expression_hint": _text(scene.get("expression_hint"), 100),
                "motion_level": _text(scene.get("motion_level"), 60),
            }
        )
    return beats


def _format_time_range(start: Any, end: Any) -> str:
    return f"{round(_float(start, 0.0), 2)}-{round(_float(end, 0.0), 2)}"


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    return text[:limit]
