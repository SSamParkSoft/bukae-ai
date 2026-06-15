from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from src.platform.benchmark.transcript_extraction import normalize_benchmark_transcript_payload

_COMPARE_RE = re.compile(r"[^0-9A-Za-z가-힣]+")
_PERSISTENT_OVERLAY_SCENE_RATIO = 0.7
_PERSISTENT_OVERLAY_MIN_NORMALIZED_LENGTH = 10
_MAX_CANDIDATES_PER_KIND = 8
_MAX_SPEECH_PRESENCE_CANDIDATES = 40
_MAX_TEXT_LENGTH = 180
_MAX_FULL_TEXT_LENGTH = 1200
_SPEECH_CONFIRMATION_BROAD_SEGMENT_MIN_DURATION_SEC = 12.0
_SPEECH_CONFIRMATION_SCENE_MAX_SEGMENT_SEC = 12.0
_SPEECH_CONFIRMATION_SCENE_MAX_DURATION_RATIO = 1.5
_SPEECH_CONFIRMATION_TRAILING_BOUNDARY_TOLERANCE_SEC = 0.35
_SPEECH_CONFIRMATION_CROSS_BOUNDARY_START_TOLERANCE_SEC = 0.1
_SPEECH_CONFIRMATION_LEADING_BOUNDARY_TOLERANCE_SEC = 0.55
_SPEECH_CONFIRMATION_LEADING_CROSS_START_TOLERANCE_SEC = 0.15
_SUBTITLE_DOMINANT_MIN_SCREEN_TEXT_ITEMS = 6
_SUBTITLE_DOMINANT_MAX_SPARSE_SPEECH_CONFIRMATION_SEGMENTS = 5
_UNIT_PAIR_MAX_START_DELTA_SEC = 0.8
_UNIT_PAIR_MAX_END_DELTA_SEC = 1.0
_UNIT_PAIR_MIN_OVERLAP_RATIO = 0.45


def build_scene_script_resolution_evidence(
    *,
    normalized_payload: dict[str, Any],
    transcript_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    transcript = normalize_benchmark_transcript_payload(transcript_payload)
    scenes = _analysis_scenes(normalized_payload)
    full_on_screen_text = _string_list(transcript.get("full_on_screen_text"))
    speech_confirmation_segments = transcript.get("speech_confirmation_segments") or []
    if not scenes or (
        not transcript.get("segments")
        and not full_on_screen_text
        and not _string(transcript.get("full_spoken_transcript"))
        and not speech_confirmation_segments
    ):
        return {"version": "scene_script_resolution_evidence.v1", "language": "ko", "scenes": []}

    has_word_timing_confirmation = any(
        isinstance(segment, dict) and _is_faster_whisper_word_segment(segment)
        for segment in speech_confirmation_segments
    )
    speech_units = _segment_units(transcript.get("segments") or [], segment_type="SPEECH", prefix="s")
    display_units = _segment_units(transcript.get("segments") or [], segment_type="ON_SCREEN_TEXT", prefix="d")
    fw_word_units = _segment_units(
        [
            segment
            for segment in speech_confirmation_segments
            if isinstance(segment, dict) and _is_faster_whisper_word_segment(segment)
        ],
        segment_type="SPEECH",
        prefix="w",
    )
    _align_spoken_display_unit_scene_preferences(
        speech_units=speech_units,
        display_units=display_units,
        scenes=scenes,
    )
    scene_evidence = [
        _build_scene_evidence(
            scene=scene,
            speech_units=_units_for_scene(scene, speech_units),
            display_units=_units_for_scene(scene, display_units),
            speech_confirmation_segments=_speech_confirmation_segments_for_scene(
                scene,
                speech_confirmation_segments,
            ),
            has_word_timing_confirmation=has_word_timing_confirmation,
        )
        for scene in scenes
        if isinstance(scene, dict)
    ]
    persistent_overlays = _persistent_overlay_texts(scene_evidence)
    if persistent_overlays:
        normalized_overlays = {_normalize_for_compare(text): text for text in persistent_overlays}
        for scene in scene_evidence:
            scene["persistent_overlay_candidates"] = [
                text
                for normalized, text in normalized_overlays.items()
                if normalized in {_normalize_for_compare(item["text"]) for item in scene["subtitle_candidates"]}
            ]
    return {
        "version": "scene_script_resolution_evidence.v1",
        "language": _string(transcript.get("language")) or "ko",
        **(
            {"pipeline_route": _string(transcript.get("pipeline_route"))}
            if _string(transcript.get("pipeline_route"))
            else {}
        ),
        "script_evidence_mode": _script_evidence_mode(transcript),
        "full_spoken_transcript": _string(transcript.get("full_spoken_transcript")),
        "full_on_screen_text": full_on_screen_text,
        "speech_units": speech_units,
        "display_units": display_units,
        "fw_word_units": fw_word_units,
        "speech_confirmation_segments": speech_confirmation_segments,
        "subtitle_segments": [_candidate(unit) for unit in display_units],
        "scenes": scene_evidence,
    }


def _script_evidence_mode(transcript: dict[str, Any]) -> str:
    pipeline_route = _string(transcript.get("pipeline_route")).lower()
    if pipeline_route == "mixed_narration_subtitle":
        return "MIXED"
    if pipeline_route == "subtitle_dominant":
        return "SUBTITLE_DOMINANT"
    segments = [segment for segment in transcript.get("segments") or [] if isinstance(segment, dict)]
    screen_texts = _string_list(transcript.get("full_on_screen_text"))
    speech_confirmation_segments = [
        segment
        for segment in transcript.get("speech_confirmation_segments") or []
        if isinstance(segment, dict) and _string(segment.get("text"))
    ]
    has_subtitle = bool(screen_texts) or any(
        segment.get("type") == "ON_SCREEN_TEXT" and _string(segment.get("text"))
        for segment in segments
    )
    has_confirmed_speech = (
        len(speech_confirmation_segments) > _SUBTITLE_DOMINANT_MAX_SPARSE_SPEECH_CONFIRMATION_SEGMENTS
    )
    if (
        has_subtitle
        and len(screen_texts) >= _SUBTITLE_DOMINANT_MIN_SCREEN_TEXT_ITEMS
        and len(speech_confirmation_segments) <= _SUBTITLE_DOMINANT_MAX_SPARSE_SPEECH_CONFIRMATION_SEGMENTS
    ):
        return "SUBTITLE_DOMINANT"
    has_speech = bool(_string(transcript.get("full_spoken_transcript"))) or has_confirmed_speech
    if has_speech and has_subtitle:
        return "MIXED"
    if has_speech:
        return "NARRATION_DOMINANT"
    if has_subtitle:
        return "SUBTITLE_DOMINANT"
    return "VISUAL_ONLY"


def normalized_compare_text(value: Any) -> str:
    return _normalize_for_compare(value)


def _analysis_scenes(payload: dict[str, Any]) -> list[Any]:
    tabs = dict(payload.get("normalized_analysis_tabs") or {})
    structure = dict(tabs.get("structure") or {})
    scenes = structure.get("scenes") or tabs.get("scenes") or []
    return list(scenes) if isinstance(scenes, list) else []


def _build_scene_evidence(
    *,
    scene: dict[str, Any],
    speech_units: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
    speech_confirmation_segments: list[dict[str, Any]],
    has_word_timing_confirmation: bool,
) -> dict[str, Any]:
    ordered_speech_units = _sort_units(speech_units)
    ordered_display_units = _sort_units(display_units)
    speech_candidates = [_candidate(unit) for unit in ordered_speech_units][: _MAX_CANDIDATES_PER_KIND]
    subtitle_candidates = [_candidate(unit) for unit in ordered_display_units][: _MAX_CANDIDATES_PER_KIND]
    speech_full_text = _joined_segment_text(ordered_speech_units, segment_type="SPEECH")
    subtitle_full_text = _joined_segment_text(ordered_display_units, segment_type="ON_SCREEN_TEXT")
    return {
        "scene_number": int(_number(scene.get("scene_number")) or 0),
        "scene_role": _string(scene.get("scene_role")),
        "time_range": _string(scene.get("time_range")),
        "start_time_sec": _number(scene.get("start_time_sec")),
        "end_time_sec": _number(scene.get("end_time_sec")),
        "visual_summary": _string(scene.get("visual_summary")),
        "speech_full_text": speech_full_text,
        "speech_full_text_normalized": _normalize_for_compare(speech_full_text),
        "speech_candidates": speech_candidates,
        "spoken_unit_candidates": [_candidate(unit) for unit in ordered_speech_units],
        "subtitle_full_text": subtitle_full_text,
        "subtitle_full_text_normalized": _normalize_for_compare(subtitle_full_text),
        "subtitle_candidates": subtitle_candidates,
        "display_unit_candidates": [_candidate(unit) for unit in ordered_display_units],
        "speech_presence_signal": _speech_presence_signal(scene=scene, segments=speech_confirmation_segments),
        "speech_confirmation_has_word_timing": has_word_timing_confirmation,
        "persistent_overlay_candidates": [],
    }


def _candidate(segment: dict[str, Any]) -> dict[str, Any]:
    text = _clip_text(_string(segment.get("text")), _MAX_TEXT_LENGTH)
    candidate = {
        "start_time_sec": _number(segment.get("start_time_sec")),
        "end_time_sec": _number(segment.get("end_time_sec")),
        "text": text,
        "normalized_text": _normalize_for_compare(text),
        "confidence": _string(segment.get("confidence")) or "PARTIAL",
    }
    if _string(segment.get("unit_id")):
        candidate["unit_id"] = _string(segment.get("unit_id"))
    preferred_scene_number = _number(segment.get("preferred_scene_number"))
    if preferred_scene_number is not None:
        candidate["preferred_scene_number"] = int(preferred_scene_number)
    return candidate


def _segment_units(segments: list[Any], *, segment_type: str, prefix: str) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    counter = 1
    for segment in segments:
        if not isinstance(segment, dict) or segment.get("type") != segment_type:
            continue
        text = _string(segment.get("text"))
        start = _number(segment.get("start_time_sec"))
        end = _number(segment.get("end_time_sec"))
        if not text or start is None or end is None or end <= start:
            continue
        unit = dict(segment)
        unit["unit_id"] = f"{prefix}_{counter:03d}"
        units.append(unit)
        counter += 1
    return units


def _sort_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        units,
        key=lambda unit: (
            float(unit.get("start_time_sec") or 0.0),
            0 if unit.get("type") == "SPEECH" else 1,
            float(unit.get("end_time_sec") or 0.0),
            int(unit.get("index") or 0),
        ),
    )


def _units_for_scene(scene: dict[str, Any], units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    start = _number(scene.get("start_time_sec"))
    end = _number(scene.get("end_time_sec"))
    scene_number = int(_number(scene.get("scene_number")) or 0)
    if start is None or end is None or end <= start:
        return []
    matched = []
    seen_ids: set[str] = set()
    for unit in units:
        unit_id = _string(unit.get("unit_id"))
        preferred_scene_number = int(_number(unit.get("preferred_scene_number")) or 0)
        if preferred_scene_number:
            if preferred_scene_number == scene_number and unit_id not in seen_ids:
                matched.append(unit)
                seen_ids.add(unit_id)
            continue
        unit_start = _number(unit.get("start_time_sec"))
        unit_end = _number(unit.get("end_time_sec"))
        if unit_start is None or unit_end is None:
            continue
        if max(start, unit_start) < min(end, unit_end) or start <= unit_start < end:
            if unit_id not in seen_ids:
                matched.append(unit)
                seen_ids.add(unit_id)
    return matched


def _align_spoken_display_unit_scene_preferences(
    *,
    speech_units: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
    scenes: list[Any],
) -> None:
    scene_buckets = _scene_time_buckets(scenes)
    if not scene_buckets:
        return
    used_display_ids: set[str] = set()
    for spoken in speech_units:
        match = _nearest_display_unit_for_spoken(spoken, display_units, used_display_ids)
        if match is None:
            continue
        preferred = _preferred_scene_for_unit_pair(spoken, match, scene_buckets)
        if not preferred:
            continue
        spoken["preferred_scene_number"] = preferred
        match["preferred_scene_number"] = preferred
        used_display_ids.add(_string(match.get("unit_id")))


def _nearest_display_unit_for_spoken(
    spoken: dict[str, Any],
    display_units: list[dict[str, Any]],
    used_display_ids: set[str],
) -> dict[str, Any] | None:
    matches = []
    spoken_start = _number(spoken.get("start_time_sec"))
    spoken_end = _number(spoken.get("end_time_sec"))
    if spoken_start is None or spoken_end is None:
        return None
    spoken_midpoint = spoken_start + ((spoken_end - spoken_start) / 2)
    for display in display_units:
        display_id = _string(display.get("unit_id"))
        if (
            bool(display.get("is_overlay"))
            or display_id in used_display_ids
            or not _units_are_near_time(spoken, display)
        ):
            continue
        display_start = _number(display.get("start_time_sec"))
        display_end = _number(display.get("end_time_sec"))
        if display_start is None or display_end is None:
            continue
        display_midpoint = display_start + ((display_end - display_start) / 2)
        overlap = max(0.0, min(spoken_end, display_end) - max(spoken_start, display_start))
        matches.append((-overlap, abs(spoken_midpoint - display_midpoint), display_start, display))
    if not matches:
        return None
    matches.sort(key=lambda item: (item[0], item[1], item[2]))
    return matches[0][3]


def _units_are_near_time(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_start = _number(left.get("start_time_sec"))
    left_end = _number(left.get("end_time_sec"))
    right_start = _number(right.get("start_time_sec"))
    right_end = _number(right.get("end_time_sec"))
    if left_start is None or left_end is None or right_start is None or right_end is None:
        return False
    overlap = max(0.0, min(left_end, right_end) - max(left_start, right_start))
    shorter = max(0.001, min(left_end - left_start, right_end - right_start))
    if overlap / shorter >= _UNIT_PAIR_MIN_OVERLAP_RATIO:
        return True
    return (
        abs(left_start - right_start) <= _UNIT_PAIR_MAX_START_DELTA_SEC
        and abs(left_end - right_end) <= _UNIT_PAIR_MAX_END_DELTA_SEC
    )


def _preferred_scene_for_unit_pair(
    spoken: dict[str, Any],
    display: dict[str, Any],
    scene_buckets: list[dict[str, Any]],
) -> int:
    starts = [_number(spoken.get("start_time_sec")), _number(display.get("start_time_sec"))]
    ends = [_number(spoken.get("end_time_sec")), _number(display.get("end_time_sec"))]
    if any(value is None for value in starts + ends):
        return 0
    pair_start = min(float(value) for value in starts if value is not None)
    pair_end = max(float(value) for value in ends if value is not None)
    pair_midpoint = pair_start + ((pair_end - pair_start) / 2)
    for scene in scene_buckets:
        if scene["start"] <= pair_midpoint < scene["end"]:
            return int(scene["scene_number"])
    best_scene = 0
    best_overlap = 0.0
    for scene in scene_buckets:
        overlap = max(0.0, min(pair_end, scene["end"]) - max(pair_start, scene["start"]))
        if overlap > best_overlap:
            best_overlap = overlap
            best_scene = int(scene["scene_number"])
    return best_scene


def _scene_time_buckets(scenes: list[Any]) -> list[dict[str, Any]]:
    buckets = []
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        scene_number = int(_number(scene.get("scene_number")) or 0)
        start = _number(scene.get("start_time_sec"))
        end = _number(scene.get("end_time_sec"))
        if not scene_number or start is None or end is None or end <= start:
            continue
        buckets.append({"scene_number": scene_number, "start": start, "end": end})
    return sorted(buckets, key=lambda scene: (scene["start"], scene["end"], scene["scene_number"]))


def _speech_confirmation_segments_for_scene(
    scene: dict[str, Any],
    speech_confirmation_segments: list[Any],
) -> list[dict[str, Any]]:
    start = _number(scene.get("start_time_sec"))
    end = _number(scene.get("end_time_sec"))
    if start is None or end is None or end <= start:
        return []
    matched = []
    for segment in speech_confirmation_segments:
        if not isinstance(segment, dict):
            continue
        if _is_faster_whisper_word_segment(segment):
            if _speech_confirmation_word_belongs_to_scene(
                segment,
                scene_start=start,
                scene_end=end,
            ) or _speech_confirmation_word_is_trailing_boundary(
                segment,
                scene_end=end,
            ) or _speech_confirmation_word_is_leading_boundary(
                segment,
                scene_start=start,
            ):
                matched.append(segment)
            continue
        if _speech_confirmation_overlaps_scene(segment, scene_start=start, scene_end=end):
            matched.append(segment)
    return matched


def _speech_presence_signal(*, scene: dict[str, Any], segments: list[dict[str, Any]]) -> dict[str, Any]:
    if not segments:
        return {
            "present": False,
            "source": "",
            "scope": "none",
            "wording_trusted": False,
            "candidates": [],
        }
    scene_start = _number(scene.get("start_time_sec")) or 0.0
    scene_end = _number(scene.get("end_time_sec")) or scene_start
    candidates = [
        _speech_confirmation_candidate(segment, scene_start=scene_start, scene_end=scene_end)
        for segment in segments
    ]
    has_scene_local = any(candidate["scope"] == "scene_local" for candidate in candidates)
    return {
        "present": True,
        "source": "faster_whisper",
        "scope": "scene_local" if has_scene_local else "video_wide",
        "wording_trusted": False,
        "candidates": candidates[: _MAX_SPEECH_PRESENCE_CANDIDATES],
    }


def _speech_confirmation_candidate(
    segment: dict[str, Any],
    *,
    scene_start: float,
    scene_end: float,
) -> dict[str, Any]:
    text = _clip_text(_string(segment.get("text")), _MAX_TEXT_LENGTH)
    start = _number(segment.get("start_time_sec"))
    end = _number(segment.get("end_time_sec"))
    return {
        "start_time_sec": start,
        "end_time_sec": end,
        "text": text,
        "normalized_text": _normalize_for_compare(text),
        "scope": "scene_local" if _is_scene_local_confirmation_segment(
            segment,
            scene_start=scene_start,
            scene_end=scene_end,
        ) else "video_wide",
        "wording_trusted": False,
    }


def _speech_confirmation_overlaps_scene(
    segment: dict[str, Any],
    *,
    scene_start: float,
    scene_end: float,
) -> bool:
    segment_start = _number(segment.get("start_time_sec"))
    segment_end = _number(segment.get("end_time_sec"))
    if segment_start is None or segment_end is None or segment_end <= segment_start:
        return False
    return max(scene_start, segment_start) < min(scene_end, segment_end) or scene_start <= segment_start < scene_end


def _speech_confirmation_word_belongs_to_scene(
    segment: dict[str, Any],
    *,
    scene_start: float,
    scene_end: float,
) -> bool:
    segment_start = _number(segment.get("start_time_sec"))
    segment_end = _number(segment.get("end_time_sec"))
    if segment_start is None or segment_end is None or segment_end <= segment_start:
        return False
    midpoint = segment_start + ((segment_end - segment_start) / 2)
    return scene_start <= midpoint < scene_end


def _speech_confirmation_word_is_trailing_boundary(
    segment: dict[str, Any],
    *,
    scene_end: float,
) -> bool:
    segment_start = _number(segment.get("start_time_sec"))
    segment_end = _number(segment.get("end_time_sec"))
    if segment_start is None or segment_end is None or segment_end <= segment_start:
        return False
    if segment_start < scene_end < segment_end:
        return scene_end - segment_start <= _SPEECH_CONFIRMATION_CROSS_BOUNDARY_START_TOLERANCE_SEC
    return scene_end <= segment_start <= scene_end + _SPEECH_CONFIRMATION_TRAILING_BOUNDARY_TOLERANCE_SEC


def _speech_confirmation_word_is_leading_boundary(
    segment: dict[str, Any],
    *,
    scene_start: float,
) -> bool:
    segment_start = _number(segment.get("start_time_sec"))
    segment_end = _number(segment.get("end_time_sec"))
    if segment_start is None or segment_end is None or segment_end <= segment_start:
        return False
    if segment_start < scene_start < segment_end:
        return scene_start - segment_start <= _SPEECH_CONFIRMATION_LEADING_CROSS_START_TOLERANCE_SEC
    return scene_start - _SPEECH_CONFIRMATION_LEADING_BOUNDARY_TOLERANCE_SEC <= segment_end < scene_start


def _is_faster_whisper_word_segment(segment: dict[str, Any]) -> bool:
    return _string(segment.get("notes")) == "faster-whisper-word"


def _is_scene_local_confirmation_segment(
    segment: dict[str, Any],
    *,
    scene_start: float,
    scene_end: float,
) -> bool:
    segment_start = _number(segment.get("start_time_sec"))
    segment_end = _number(segment.get("end_time_sec"))
    if segment_start is None or segment_end is None or segment_end <= segment_start:
        return False
    scene_duration = max(0.1, scene_end - scene_start)
    segment_duration = max(0.1, segment_end - segment_start)
    max_duration = max(
        _SPEECH_CONFIRMATION_SCENE_MAX_SEGMENT_SEC,
        scene_duration * _SPEECH_CONFIRMATION_SCENE_MAX_DURATION_RATIO,
    )
    return (
        segment_duration < _SPEECH_CONFIRMATION_BROAD_SEGMENT_MIN_DURATION_SEC
        and segment_duration <= max_duration
    )


def _joined_segment_text(segments: list[dict[str, Any]], *, segment_type: str) -> str:
    text = " ".join(
        _string(segment.get("text"))
        for segment in segments
        if segment.get("type") == segment_type and _string(segment.get("text"))
    )
    return _clip_text(text, _MAX_FULL_TEXT_LENGTH)


def _persistent_overlay_texts(scenes: list[dict[str, Any]]) -> list[str]:
    if len(scenes) < 2:
        return []
    counts: Counter[str] = Counter()
    representatives: dict[str, str] = {}
    for scene in scenes:
        scene_texts = set()
        for candidate in scene.get("subtitle_candidates") or []:
            text = _string(candidate.get("text"))
            normalized = _normalize_for_compare(text)
            if len(normalized) < _PERSISTENT_OVERLAY_MIN_NORMALIZED_LENGTH:
                continue
            scene_texts.add(normalized)
            representatives.setdefault(normalized, text)
        counts.update(scene_texts)

    required = max(2, math.ceil(len(scenes) * _PERSISTENT_OVERLAY_SCENE_RATIO))
    return [representatives[normalized] for normalized, count in counts.items() if count >= required]


def _normalize_for_compare(value: Any) -> str:
    return _COMPARE_RE.sub("", _string(value)).lower()


def _clip_text(value: str, limit: int) -> str:
    text = _string(value)
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _string(value: Any) -> str:
    return str(value or "").strip()


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [text for text in (_string(item) for item in value) if text]


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
