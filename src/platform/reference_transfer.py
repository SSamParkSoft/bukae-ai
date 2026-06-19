from __future__ import annotations

from typing import Any

REFERENCE_USAGE_STRUCTURE_TRANSFER = "structure_transfer"
REFERENCE_USAGE_INSPIRATION_ONLY = "inspiration_only"
REFERENCE_USAGE_MODES = {
    REFERENCE_USAGE_STRUCTURE_TRANSFER,
    REFERENCE_USAGE_INSPIRATION_ONLY,
}

SILENT_GAP_THRESHOLD_SEC = 1.5


def normalize_reference_transfer_request(context: dict[str, Any]) -> dict[str, Any]:
    mode = _string_value(
        context.get("reference_usage_mode")
        or context.get("referenceUsageMode")
        or dict(context.get("intakeContext") or {}).get("reference_usage_mode")
        or dict(context.get("intakeContext") or {}).get("referenceUsageMode"),
        "",
    )
    if mode not in REFERENCE_USAGE_MODES:
        mode = REFERENCE_USAGE_INSPIRATION_ONLY
    focus_point = _string_value(
        context.get("reference_focus_point")
        or context.get("referenceFocusPoint")
        or dict(context.get("intakeContext") or {}).get("reference_focus_point")
        or dict(context.get("intakeContext") or {}).get("referenceFocusPoint"),
        "",
    )
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    timeline = build_reference_timeline(analysis_raw_payload)
    silent_gap_beats = build_silent_gap_beats(timeline)
    return {
        "reference_usage_mode": mode,
        "reference_focus_point": focus_point,
        "reference_timeline": timeline,
        "silent_gap_beats": silent_gap_beats,
        "has_meaningful_silent_gaps": bool(silent_gap_beats),
    }


def build_reference_timeline(analysis_raw_payload: dict[str, Any]) -> list[dict[str, Any]]:
    transcript_payload = dict(analysis_raw_payload.get("benchmark_scene_transcripts") or {})
    raw_scenes = transcript_payload.get("scenes") or []
    timeline: list[dict[str, Any]] = []
    for index, raw_scene in enumerate(raw_scenes, start=1):
        if not isinstance(raw_scene, dict):
            continue
        start_sec, end_sec = _scene_bounds(raw_scene)
        duration_sec = _positive_float(
            raw_scene.get("duration_sec") or raw_scene.get("durationSec") or raw_scene.get("duration"),
            default=round(max(0.0, end_sec - start_sec), 2) if end_sec > start_sec else None,
        )
        scene_number = _positive_int(
            raw_scene.get("scene_number") or raw_scene.get("sceneNumber") or raw_scene.get("scene_no"),
            default=index,
        )
        timeline.append(
            {
                "scene_number": scene_number,
                "role": _string_value(
                    raw_scene.get("role") or raw_scene.get("scene_role") or raw_scene.get("sceneRole"),
                    "",
                ),
                "time_range": _string_value(
                    raw_scene.get("time_range") or raw_scene.get("timeRange") or raw_scene.get("timestamp"),
                    _format_time_range(start_sec, end_sec) if end_sec > start_sec else "",
                ),
                "start_sec": start_sec,
                "end_sec": end_sec,
                "duration_sec": duration_sec,
                "spoken_transcript": _string_value(
                    raw_scene.get("spoken_transcript")
                    or raw_scene.get("spokenTranscript")
                    or raw_scene.get("transcript")
                    or raw_scene.get("speech"),
                    "",
                ),
                "on_screen_text": _string_value(
                    raw_scene.get("on_screen_text")
                    or raw_scene.get("onScreenText")
                    or raw_scene.get("screen_text")
                    or raw_scene.get("subtitle"),
                    "",
                ),
                "display_script": _string_value(
                    raw_scene.get("display_script") or raw_scene.get("displayScript") or raw_scene.get("script"),
                    "",
                ),
                "overlay_text": _string_list(
                    raw_scene.get("overlay_text")
                    or raw_scene.get("overlayText")
                    or raw_scene.get("global_overlay_text")
                    or raw_scene.get("globalOverlayText")
                ),
                "visual_summary": _string_value(
                    raw_scene.get("visual_summary") or raw_scene.get("visualSummary") or raw_scene.get("summary"),
                    "",
                ),
                "scene_function": _string_value(
                    raw_scene.get("scene_function") or raw_scene.get("sceneFunction") or raw_scene.get("function"),
                    "",
                ),
            }
        )
    return timeline


def build_silent_gap_beats(
    reference_timeline: list[dict[str, Any]],
    *,
    threshold_sec: float = SILENT_GAP_THRESHOLD_SEC,
) -> list[dict[str, Any]]:
    sortable = [
        scene
        for scene in reference_timeline
        if _positive_float(scene.get("start_sec"), default=None) is not None
        and _positive_float(scene.get("end_sec"), default=None) is not None
    ]
    scenes = sorted(sortable, key=lambda scene: float(scene.get("start_sec") or 0.0))
    gap_beats: list[dict[str, Any]] = []
    for current, next_scene in zip(scenes, scenes[1:]):
        current_end = float(current.get("end_sec") or 0.0)
        next_start = float(next_scene.get("start_sec") or 0.0)
        gap_duration = round(next_start - current_end, 2)
        if gap_duration < threshold_sec:
            continue
        gap_beats.append(
            {
                "beat_id": f"silent_gap_after_scene_{int(current.get('scene_number') or len(gap_beats) + 1)}",
                "from_scene_number": current.get("scene_number"),
                "to_scene_number": next_scene.get("scene_number"),
                "from": _format_seconds(current_end),
                "to": _format_seconds(next_start),
                "duration_sec": gap_duration,
                "generation_rule": {
                    "type": "silent_gap",
                    "strict": True,
                    "instruction": (
                        "Preserve this as a purposeful no-dialogue beat. Do not fill it with narration "
                        "unless the user's silent_gap_strategy explicitly asks for voiceover."
                    ),
                },
            }
        )
    return gap_beats


def compact_reference_transfer_context(reference_transfer: dict[str, Any]) -> dict[str, Any]:
    timeline = list(reference_transfer.get("reference_timeline") or [])
    gap_beats = list(reference_transfer.get("silent_gap_beats") or [])
    return {
        "reference_usage_mode": _string_value(
            reference_transfer.get("reference_usage_mode"),
            REFERENCE_USAGE_INSPIRATION_ONLY,
        ),
        "reference_focus_point": _string_value(reference_transfer.get("reference_focus_point"), ""),
        "reference_scene_count": len(timeline),
        "has_meaningful_silent_gaps": bool(gap_beats),
        "reference_timeline": [
            {
                "scene_number": scene.get("scene_number"),
                "role": scene.get("role"),
                "time_range": scene.get("time_range"),
                "duration_sec": scene.get("duration_sec"),
                "spoken_transcript": _clip(scene.get("spoken_transcript"), 220),
                "on_screen_text": _clip(scene.get("on_screen_text"), 180),
                "display_script": _clip(scene.get("display_script"), 180),
                "visual_summary": _clip(scene.get("visual_summary"), 260),
                "scene_function": _clip(scene.get("scene_function"), 180),
            }
            for scene in timeline[:16]
        ],
        "silent_gap_beats": gap_beats[:8],
    }


def _scene_bounds(scene: dict[str, Any]) -> tuple[float, float]:
    start = _positive_float(
        _first_non_empty_value(
            scene.get("start_sec"),
            scene.get("startSec"),
            scene.get("start"),
            scene.get("start_time"),
            scene.get("startTime"),
        ),
        default=None,
    )
    end = _positive_float(
        _first_non_empty_value(
            scene.get("end_sec"),
            scene.get("endSec"),
            scene.get("end"),
            scene.get("end_time"),
            scene.get("endTime"),
        ),
        default=None,
    )
    if start is not None and end is not None:
        return start, end
    time_range = _string_value(scene.get("time_range") or scene.get("timeRange") or scene.get("timestamp"), "")
    parsed = _parse_time_range(time_range)
    if parsed:
        return parsed
    return 0.0, 0.0


def _first_non_empty_value(*values: Any) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item or "").strip()]


def _parse_time_range(value: str) -> tuple[float, float] | None:
    text = str(value or "").strip()
    if not text:
        return None
    separators = ["~", "-", "–", "—", "to"]
    for separator in separators:
        if separator not in text:
            continue
        left, right = text.split(separator, 1)
        start = _parse_time_token(left)
        end = _parse_time_token(right)
        if start is not None and end is not None:
            return start, end
    return None


def _parse_time_token(value: str) -> float | None:
    token = str(value or "").strip().lower().replace("초", "").replace("s", "")
    if not token:
        return None
    if ":" in token:
        parts = [part.strip() for part in token.split(":") if part.strip()]
        try:
            numbers = [float(part) for part in parts]
        except ValueError:
            return None
        if len(numbers) == 2:
            return round(numbers[0] * 60 + numbers[1], 2)
        if len(numbers) == 3:
            return round(numbers[0] * 3600 + numbers[1] * 60 + numbers[2], 2)
        return None
    try:
        return round(float(token), 2)
    except ValueError:
        return None


def _positive_float(value: Any, *, default: float | None) -> float | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return default
    return round(numeric, 2) if numeric >= 0 else default


def _positive_int(value: Any, *, default: int) -> int:
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        return default
    return numeric if numeric > 0 else default


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _clip(value: Any, limit: int) -> str:
    text = _string_value(value, "")
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3].rstrip()}..."


def _format_time_range(start_sec: float, end_sec: float) -> str:
    return f"{_format_seconds(start_sec)}-{_format_seconds(end_sec)}"


def _format_seconds(value: float) -> str:
    return f"{float(value):.1f}s"
