from __future__ import annotations

from copy import deepcopy
from typing import Any


_SEGMENT_TYPES = {"SPEECH", "ON_SCREEN_TEXT"}
_CONFIDENCE_VALUES = {"OBSERVED", "PARTIAL", "UNAVAILABLE"}
_API_SCENE_MAX_DURATION_SEC = 8.0
_API_SCENE_MIN_DURATION_SEC = 1.0
_API_SCENE_GAP_BREAK_SEC = 0.75
_REPETITION_MARKER = "[반복]"
_REPETITION_MIN_REPEAT_COUNT = 3
_REPETITION_KEEP_COUNT = 2
_REPETITION_MAX_NGRAM_WORDS = 8


def normalize_benchmark_transcript_payload(raw_payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = dict(raw_payload or {})
    segments = [_normalize_segment(segment, index) for index, segment in enumerate(_map_list(payload.get("segments")), 1)]
    segments = [segment for segment in segments if segment["text"]]
    segments.sort(key=lambda item: (item["start_time_sec"], item["end_time_sec"], item["index"]))
    segments = _merge_adjacent_repeated_segments(segments)
    spoken_texts = [segment["text"] for segment in segments if segment["type"] == "SPEECH"]
    screen_texts = [segment["text"] for segment in segments if segment["type"] == "ON_SCREEN_TEXT"]
    full_on_screen_text = _string_list(payload.get("full_on_screen_text")) or screen_texts
    raw_full_spoken = _collapse_repeated_text(_string(payload.get("full_spoken_transcript")))
    derived_full_spoken = _join_texts(spoken_texts, separator=" ")
    return {
        "version": "benchmark_transcript.v2",
        "language": _string(payload.get("language")) or "ko",
        "full_spoken_transcript": derived_full_spoken or raw_full_spoken,
        "full_on_screen_text": _dedupe_texts(full_on_screen_text),
        "segments": segments,
        "repetition_guard": {
            "enabled": True,
            "collapsed": _segments_contain_repetition_marker(segments) or _REPETITION_MARKER in raw_full_spoken,
            "segment_count": len(segments),
            "source": "normalizer",
        },
    }


def apply_transcript_payload_to_normalized_analysis(
    normalized_payload: dict[str, Any],
    transcript_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    transcript = normalize_benchmark_transcript_payload(transcript_payload)
    if not transcript["segments"]:
        return normalized_payload

    payload = deepcopy(normalized_payload or {})
    tabs = dict(payload.get("normalized_analysis_tabs") or {})
    structure = dict(tabs.get("structure") or {})
    scenes = list(structure.get("scenes") or [])
    merged_scenes = [_merge_scene_transcript(scene, transcript["segments"]) for scene in scenes]
    structure["scenes"] = merged_scenes
    tabs["structure"] = structure
    payload["normalized_analysis_tabs"] = tabs
    payload["benchmark_scene_transcripts"] = _build_api_scene_transcripts(merged_scenes, transcript)
    payload["benchmark_transcript"] = transcript
    return payload


def _build_api_scene_transcripts(
    analysis_scenes: list[Any],
    transcript: dict[str, Any],
) -> dict[str, Any]:
    segments = list(transcript.get("segments") or [])
    groups = _group_segments_for_api_scenes(segments, analysis_scenes)
    api_scenes = []
    previous_end: float | None = None
    for index, group in enumerate(groups, 1):
        raw_start = min(float(segment["start_time_sec"]) for segment in group)
        end = max(float(segment["end_time_sec"]) for segment in group)
        start = max(raw_start, previous_end) if previous_end is not None else raw_start
        if end <= start:
            end = start + 0.1
        previous_end = end
        context_scene = _scene_context_for_range(analysis_scenes, start=start, end=end)
        speech = _dedupe_texts(segment["text"] for segment in group if segment["type"] == "SPEECH")
        screen_text = _dedupe_texts(segment["text"] for segment in group if segment["type"] == "ON_SCREEN_TEXT")
        spoken_transcript = _join_texts(speech, separator=" ")
        display_script = spoken_transcript or _join_texts(screen_text, separator=", ")
        api_scenes.append(
            {
                "scene_number": index,
                "scene_role": _string(context_scene.get("scene_role")) if context_scene else "",
                "time_range": _format_time_range(start, end),
                "start_time_sec": round(start, 3),
                "end_time_sec": round(end, 3),
                "duration_sec": round(end - start, 3),
                "visual_summary": _string(context_scene.get("visual_summary")) if context_scene else "",
                "spoken_transcript": spoken_transcript,
                "on_screen_text": screen_text,
                "display_script": display_script,
                "transcript_availability": "PRESENT" if display_script else "NO_SPEECH_OR_TEXT",
                "confidence": _merged_confidence(group),
                "notes": "",
            }
        )
    return {
        "version": "benchmark_scene_transcripts.v2",
        "language": _string(transcript.get("language")) or "ko",
        "source": "gemini_transcript_extraction",
        "scene_count": len(api_scenes),
        "scenes": api_scenes,
    }


def _group_segments_for_api_scenes(
    segments: list[dict[str, Any]],
    analysis_scenes: list[Any],
) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_start: float | None = None
    current_end: float | None = None

    for segment in segments:
        start = _number(segment.get("start_time_sec"))
        end = _number(segment.get("end_time_sec"))
        if start is None or end is None:
            continue
        if end <= start:
            end = start + 0.1

        if not current:
            current = [segment]
            current_start = start
            current_end = end
            continue

        assert current_start is not None and current_end is not None
        gap = start - current_end
        next_end = max(current_end, end)
        next_duration = next_end - current_start
        current_duration = current_end - current_start
        current_context = _scene_context_for_range(analysis_scenes, start=current_start, end=current_end)
        next_context = _scene_context_for_range(analysis_scenes, start=start, end=end)
        context_changed = bool(current_context and next_context and current_context is not next_context)
        should_break = gap > _API_SCENE_GAP_BREAK_SEC or (
            next_duration > _API_SCENE_MAX_DURATION_SEC
            and current_duration >= _API_SCENE_MIN_DURATION_SEC
        ) or (
            context_changed
            and current_duration >= _API_SCENE_MIN_DURATION_SEC
        )
        if should_break:
            groups.append(current)
            current = [segment]
            current_start = start
            current_end = end
        else:
            current.append(segment)
            current_end = next_end

    if current:
        groups.append(current)
    return _merge_tiny_api_scene_groups(groups)


def _merge_tiny_api_scene_groups(groups: list[list[dict[str, Any]]]) -> list[list[dict[str, Any]]]:
    merged: list[list[dict[str, Any]]] = []
    for group in groups:
        if not merged:
            merged.append(group)
            continue
        duration = _group_duration(group)
        previous_duration = _group_duration(merged[-1])
        combined_duration = _group_duration([*merged[-1], *group])
        if duration < _API_SCENE_MIN_DURATION_SEC and combined_duration <= _API_SCENE_MAX_DURATION_SEC:
            merged[-1].extend(group)
        elif previous_duration < _API_SCENE_MIN_DURATION_SEC and combined_duration <= _API_SCENE_MAX_DURATION_SEC:
            merged[-1].extend(group)
        else:
            merged.append(group)
    return merged


def _group_duration(group: list[dict[str, Any]]) -> float:
    starts = [_number(segment.get("start_time_sec")) for segment in group]
    ends = [_number(segment.get("end_time_sec")) for segment in group]
    starts = [value for value in starts if value is not None]
    ends = [value for value in ends if value is not None]
    if not starts or not ends:
        return 0.0
    return max(ends) - min(starts)


def _scene_context_for_range(analysis_scenes: list[Any], *, start: float, end: float) -> dict[str, Any]:
    best_scene: dict[str, Any] = {}
    best_overlap = 0.0
    for scene in analysis_scenes:
        if not isinstance(scene, dict):
            continue
        scene_start = _number(scene.get("start_time_sec"))
        scene_end = _number(scene.get("end_time_sec"))
        if scene_start is None or scene_end is None or scene_end <= scene_start:
            continue
        overlap = max(0.0, min(end, scene_end) - max(start, scene_start))
        if overlap > best_overlap:
            best_overlap = overlap
            best_scene = scene
    return best_scene


def _merge_scene_transcript(scene: Any, segments: list[dict[str, Any]]) -> Any:
    if not isinstance(scene, dict):
        return scene
    result = dict(scene)
    existing = dict(result.get("scene_transcript") or {})
    start = _number(result.get("start_time_sec"))
    end = _number(result.get("end_time_sec"))
    matched = _segments_for_range(segments, start=start, end=end)
    speech = _dedupe_texts(segment["text"] for segment in matched if segment["type"] == "SPEECH")
    screen_text = _dedupe_texts(segment["text"] for segment in matched if segment["type"] == "ON_SCREEN_TEXT")

    if not speech and not screen_text:
        return result

    spoken_transcript = _join_texts(speech, separator=" ")
    on_screen_text = screen_text

    transcript = {
        **existing,
        "spoken_transcript": spoken_transcript,
        "on_screen_text": on_screen_text,
        "display_script": spoken_transcript or _join_texts(on_screen_text, separator=", "),
        "transcript_availability": "PRESENT" if (spoken_transcript or on_screen_text) else "NO_SPEECH_OR_TEXT",
        "confidence": _merged_confidence(matched),
        "notes": _string(existing.get("notes")),
    }
    result["scene_transcript"] = transcript
    if spoken_transcript:
        result["narration_excerpt"] = spoken_transcript
    return result


def _segments_for_range(
    segments: list[dict[str, Any]],
    *,
    start: float | None,
    end: float | None,
) -> list[dict[str, Any]]:
    if start is None or end is None or end <= start:
        return []
    result = []
    for segment in segments:
        segment_start = _number(segment.get("start_time_sec"))
        segment_end = _number(segment.get("end_time_sec"))
        if segment_start is None or segment_end is None:
            continue
        if max(start, segment_start) < min(end, segment_end) or start <= segment_start < end:
            result.append(segment)
    return result


def _normalize_segment(value: Any, fallback_index: int) -> dict[str, Any]:
    source = dict(value or {}) if isinstance(value, dict) else {}
    segment_type = _enum(source.get("type"), _SEGMENT_TYPES, "ON_SCREEN_TEXT")
    confidence = _enum(source.get("confidence"), _CONFIDENCE_VALUES, "PARTIAL")
    start = _number(source.get("start_time_sec"))
    end = _number(source.get("end_time_sec"))
    if start is None:
        start = 0.0
    if end is None or end < start:
        end = start
    raw_text = _string(source.get("text"))
    text = _collapse_repeated_text(raw_text)
    notes = _string(source.get("notes"))
    if text != raw_text and "반복" not in notes:
        notes = _join_note_parts(notes, "반복 발화로 축약")
        if confidence == "OBSERVED":
            confidence = "PARTIAL"
    return {
        "index": int(_number(source.get("index")) or fallback_index),
        "start_time_sec": float(start),
        "end_time_sec": float(end),
        "type": segment_type,
        "text": text,
        "confidence": confidence,
        "notes": notes,
    }


def _merge_adjacent_repeated_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for segment in segments:
        if not merged:
            merged.append(segment)
            continue
        previous = merged[-1]
        gap = float(segment["start_time_sec"]) - float(previous["end_time_sec"])
        if (
            previous["type"] == segment["type"]
            and previous["text"] == segment["text"]
            and 0 <= gap <= 1.5
        ):
            previous["end_time_sec"] = max(float(previous["end_time_sec"]), float(segment["end_time_sec"]))
            previous["confidence"] = _merged_confidence([previous, segment])
            previous["notes"] = _join_note_parts(previous.get("notes"), segment.get("notes"), "반복 segment 병합")
            continue
        merged.append(segment)
    for index, segment in enumerate(merged, 1):
        segment["index"] = index
    return merged


def _collapse_repeated_text(value: str) -> str:
    text = " ".join(_string(value).split())
    if not text or _REPETITION_MARKER in text:
        return text
    words = text.split()
    if len(words) < _REPETITION_MIN_REPEAT_COUNT:
        return text

    output: list[str] = []
    index = 0
    changed = False
    while index < len(words):
        best_ngram_size = 0
        best_repeat_count = 0
        max_ngram_size = min(_REPETITION_MAX_NGRAM_WORDS, (len(words) - index) // _REPETITION_MIN_REPEAT_COUNT)
        for ngram_size in range(1, max_ngram_size + 1):
            phrase_words = words[index : index + ngram_size]
            if len(" ".join(phrase_words)) < 4:
                continue
            repeat_count = 1
            while (
                index + (repeat_count + 1) * ngram_size <= len(words)
                and words[index + repeat_count * ngram_size : index + (repeat_count + 1) * ngram_size]
                == phrase_words
            ):
                repeat_count += 1
            if repeat_count >= _REPETITION_MIN_REPEAT_COUNT and repeat_count * ngram_size > best_repeat_count * best_ngram_size:
                best_ngram_size = ngram_size
                best_repeat_count = repeat_count

        if best_ngram_size:
            phrase_words = words[index : index + best_ngram_size]
            for _ in range(min(_REPETITION_KEEP_COUNT, best_repeat_count)):
                output.extend(phrase_words)
            output.append(_REPETITION_MARKER)
            index += best_ngram_size * best_repeat_count
            changed = True
            continue

        output.append(words[index])
        index += 1

    collapsed = " ".join(output).strip()
    return collapsed if changed else text


def _segments_contain_repetition_marker(segments: list[dict[str, Any]]) -> bool:
    return any(_REPETITION_MARKER in _string(segment.get("text")) for segment in segments)


def _join_note_parts(*values: Any) -> str:
    parts = _dedupe_texts(_string(value) for value in values if _string(value))
    return " / ".join(parts)


def _merged_confidence(segments: list[dict[str, Any]]) -> str:
    values = {segment.get("confidence") for segment in segments}
    if "PARTIAL" in values:
        return "PARTIAL"
    if "OBSERVED" in values:
        return "OBSERVED"
    return "UNAVAILABLE"


def _enum(value: Any, allowed: set[str], default: str) -> str:
    normalized = _string(value).upper().replace("-", "_").replace(" ", "_")
    return normalized if normalized in allowed else default


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _map_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _string(value: Any) -> str:
    return str(value or "").strip()


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [_string(item) for item in value if _string(item)]
    text = _string(value)
    return [text] if text else []


def _dedupe_texts(values: Any) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = _string(value)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def _join_texts(values: Any, *, separator: str) -> str:
    return separator.join(_dedupe_texts(values)).strip()


def _format_time_range(start: float, end: float) -> str:
    return f"{_format_timestamp(start)} - {_format_timestamp(end)}"


def _format_timestamp(value: float) -> str:
    total_seconds = max(0, int(round(value)))
    minutes = total_seconds // 60
    seconds = total_seconds % 60
    return f"{minutes:02d}:{seconds:02d}"
