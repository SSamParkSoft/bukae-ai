from __future__ import annotations

from collections import Counter
import math
import re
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
    scene_evidence = [
        _build_scene_evidence(
            scene=scene,
            segments=_segments_for_scene(scene, transcript["segments"]),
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
        **({"pipeline_route": _string(transcript.get("pipeline_route"))} if _string(transcript.get("pipeline_route")) else {}),
        "script_evidence_mode": _script_evidence_mode(transcript),
        "full_spoken_transcript": _string(transcript.get("full_spoken_transcript")),
        "full_on_screen_text": full_on_screen_text,
        "speech_confirmation_segments": speech_confirmation_segments,
        "subtitle_segments": [
            _candidate(segment)
            for segment in transcript.get("segments") or []
            if isinstance(segment, dict) and segment.get("type") == "ON_SCREEN_TEXT"
        ],
        "scenes": scene_evidence,
    }


def _script_evidence_mode(transcript: dict[str, Any]) -> str:
    pipeline_route = _string(transcript.get("pipeline_route")).lower()
    if pipeline_route == "mixed_narration_subtitle":
        return "MIXED"
    if pipeline_route == "subtitle_dominant":
        return "SUBTITLE_DOMINANT"
    segments = [segment for segment in transcript.get("segments") or [] if isinstance(segment, dict)]
    speech_segments = [
        segment
        for segment in segments
        if segment.get("type") == "SPEECH" and _string(segment.get("text"))
    ]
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
    has_confirmed_speech = len(speech_confirmation_segments) > _SUBTITLE_DOMINANT_MAX_SPARSE_SPEECH_CONFIRMATION_SEGMENTS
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
    segments: list[dict[str, Any]],
    speech_confirmation_segments: list[dict[str, Any]],
    has_word_timing_confirmation: bool,
) -> dict[str, Any]:
    ordered_segments = sorted(
        segments,
        key=lambda segment: (
            float(segment.get("start_time_sec") or 0.0),
            0 if segment.get("type") == "SPEECH" else 1,
            float(segment.get("end_time_sec") or 0.0),
            int(segment.get("index") or 0),
        ),
    )
    speech_candidates = [
        _candidate(segment)
        for segment in ordered_segments
        if segment.get("type") == "SPEECH"
    ][: _MAX_CANDIDATES_PER_KIND]
    subtitle_candidates = [
        _candidate(segment)
        for segment in ordered_segments
        if segment.get("type") == "ON_SCREEN_TEXT"
    ][: _MAX_CANDIDATES_PER_KIND]
    speech_full_text = _joined_segment_text(ordered_segments, segment_type="SPEECH")
    subtitle_full_text = _joined_segment_text(ordered_segments, segment_type="ON_SCREEN_TEXT")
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
        "subtitle_full_text": subtitle_full_text,
        "subtitle_full_text_normalized": _normalize_for_compare(subtitle_full_text),
        "subtitle_candidates": subtitle_candidates,
        "speech_presence_signal": _speech_presence_signal(scene=scene, segments=speech_confirmation_segments),
        "speech_confirmation_has_word_timing": has_word_timing_confirmation,
        "persistent_overlay_candidates": [],
    }


def _candidate(segment: dict[str, Any]) -> dict[str, Any]:
    text = _clip_text(_string(segment.get("text")), _MAX_TEXT_LENGTH)
    return {
        "start_time_sec": _number(segment.get("start_time_sec")),
        "end_time_sec": _number(segment.get("end_time_sec")),
        "text": text,
        "normalized_text": _normalize_for_compare(text),
        "confidence": _string(segment.get("confidence")) or "PARTIAL",
    }


def _segments_for_scene(scene: dict[str, Any], segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    start = _number(scene.get("start_time_sec"))
    end = _number(scene.get("end_time_sec"))
    if start is None or end is None or end <= start:
        return []
    matched = []
    for segment in segments:
        segment_start = _number(segment.get("start_time_sec"))
        segment_end = _number(segment.get("end_time_sec"))
        if segment_start is None or segment_end is None:
            continue
        if max(start, segment_start) < min(end, segment_end) or start <= segment_start < end:
            matched.append(segment)
    return matched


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
    candidates = [_speech_confirmation_candidate(segment, scene_start=scene_start, scene_end=scene_end) for segment in segments]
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
