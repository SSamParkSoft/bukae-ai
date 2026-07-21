from __future__ import annotations

from typing import Any

REFERENCE_USAGE_STRUCTURE_TRANSFER = "structure_transfer"
REFERENCE_USAGE_INSPIRATION_ONLY = "inspiration_only"
REFERENCE_USAGE_MODES = {
    REFERENCE_USAGE_STRUCTURE_TRANSFER,
    REFERENCE_USAGE_INSPIRATION_ONLY,
}

SILENT_GAP_THRESHOLD_SEC = 1.5
BENCHMARK_SCRIPT_TRACKS_VERSION = "benchmark_script_tracks.v1"


class ReferenceTransferContractError(ValueError):
    """Raised when a reference transfer cannot honor the canonical script-track contract."""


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
                "scene_id": _string_value(
                    raw_scene.get("scene_id") or raw_scene.get("sceneId"),
                    f"reference_scene_{scene_number}",
                ),
                "scene_title": _string_value(
                    raw_scene.get("scene_title")
                    or raw_scene.get("sceneTitle")
                    or raw_scene.get("title"),
                    "",
                ),
                "scene_point": _string_value(
                    raw_scene.get("scene_point")
                    or raw_scene.get("scenePoint")
                    or raw_scene.get("point"),
                    "",
                ),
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
        _attach_script_track_text(timeline[-1], analysis_raw_payload)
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
                "scene_id": scene.get("scene_id"),
                "scene_number": scene.get("scene_number"),
                "scene_title": _clip(scene.get("scene_title"), 120),
                "scene_point": _clip(scene.get("scene_point"), 220),
                "role": scene.get("role"),
                "time_range": scene.get("time_range"),
                "duration_sec": scene.get("duration_sec"),
                "spoken_transcript": _clip(scene.get("spoken_transcript"), 220),
                "on_screen_text": _clip(scene.get("on_screen_text"), 180),
                "display_script": _clip(scene.get("display_script"), 180),
                "visual_summary": _clip(scene.get("visual_summary"), 260),
                "scene_function": _clip(scene.get("scene_function"), 180),
            }
            for scene in timeline
        ],
        "silent_gap_beats": gap_beats,
    }


def _attach_script_track_text(scene: dict[str, Any], analysis_raw_payload: dict[str, Any]) -> None:
    """Project independent benchmark script tracks onto source scene time ranges."""
    tracks = dict(analysis_raw_payload.get("benchmark_script_tracks") or {})
    if not tracks:
        scene["script_tracks_available"] = False
        return
    if tracks.get("version") != BENCHMARK_SCRIPT_TRACKS_VERSION:
        raise ReferenceTransferContractError(
            f"benchmark_script_tracks.version must be {BENCHMARK_SCRIPT_TRACKS_VERSION}"
        )
    scene["script_tracks_available"] = True
    start = float(scene.get("start_sec") or 0.0)
    end = float(scene.get("end_sec") or 0.0)
    if end <= start:
        return

    def overlapping(track_name: str) -> list[str]:
        texts: list[str] = []
        for item in list(tracks.get(track_name) or []):
            if not isinstance(item, dict):
                continue
            item_start = _positive_float(
                _first_non_empty_value(item.get("start_time_sec"), item.get("startSec")),
                default=None,
            )
            item_end = _positive_float(
                _first_non_empty_value(item.get("end_time_sec"), item.get("endSec")),
                default=None,
            )
            if item_start is None:
                item_start = _positive_float(
                    _first_non_empty_value(item.get("first_seen_sec"), item.get("firstSeenSec")),
                    default=None,
                )
            if item_end is None and item_start is not None:
                item_end = item_start + 0.01
            if item_start is None or item_end is None or item_end <= start or item_start >= end:
                continue
            text = _string_value(item.get("text"), "")
            if text:
                texts.append(text)
        return texts

    narration = overlapping("narration_segments")
    subtitles = overlapping("screen_text_events")
    overlays = overlapping("fixed_overlays")
    if narration:
        scene["track_spoken_transcript"] = " ".join(narration)
    if subtitles:
        scene["track_on_screen_text"] = " ".join(subtitles)
    if overlays:
        scene["track_overlay_text"] = overlays
        scene["overlay_text"] = _unique_strings(
            list(scene.get("overlay_text") or []) + overlays
        )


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


def _unique_strings(values: list[Any]) -> list[str]:
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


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
