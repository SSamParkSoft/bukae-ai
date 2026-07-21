from __future__ import annotations

import re
import math
from copy import deepcopy
from typing import Any

from src.utils.settings import settings

_SEGMENT_TYPES = {"SPEECH", "ON_SCREEN_TEXT"}
_CONFIDENCE_VALUES = {"OBSERVED", "PARTIAL", "UNAVAILABLE"}
_SUBTITLE_ROLE_VALUES = {
    "speech_caption",
    "content_caption",
    "persistent_title",
    "brand_or_source",
    "reaction_or_decoration",
    "cta_or_ui",
    "unknown",
}
_OVERLAY_TYPE_VALUES = {"none", "persistent", "repeated", "fixed_position", "unknown"}
_API_SCENE_MAX_DURATION_SEC = 8.0
_API_SCENE_MIN_DURATION_SEC = 1.0
_API_SCENE_GAP_BREAK_SEC = 0.75
_REPETITION_MARKER = "..."
_REPETITION_MIN_REPEAT_COUNT = 3
_REPETITION_KEEP_COUNT = 2
_REPETITION_MAX_NGRAM_WORDS = 8
_OVERLAP_DUPLICATE_MIN_RATIO = 0.3
_OVERLAP_DUPLICATE_START_TOLERANCE_SEC = 0.65
_TEXT_SIMILARITY_THRESHOLD = 0.82
_BOUNDARY_JOIN_MAX_GAP_SEC = 0.8
_ADJACENT_TEXT_OVERLAP_MAX_GAP_SEC = 0.65
_ADJACENT_TEXT_OVERLAP_MIN_WORDS = 4
_ADJACENT_TEXT_OVERLAP_MIN_SIMILARITY = 0.72
_SPEECH_CONFIRMATION_MIN_OVERLAP_SEC = 0.2
_SPEECH_CONFIRMATION_MIN_OVERLAP_RATIO = 0.12
_SCENE_TRANSCRIPT_TEXT_LIMIT = 260
_GLOBAL_OVERLAY_MAX_NORMALIZED_CHARS = 60
_GLOBAL_OVERLAY_ROLES = {"persistent_title", "brand_or_source"}
_GLOBAL_OVERLAY_TYPES = {"persistent"}
_OVERLAY_BOUNDARY_OVERLAP_MAX_SEC = 1.25
_OVERLAY_BOUNDARY_OVERLAP_MAX_SCENE_RATIO = 0.25
_BOUNDARY_SUFFIX_FRAGMENT_MAX_SEC = 0.8
_BOUNDARY_SUFFIX_FRAGMENT_MAX_GAP_SEC = 0.5
_WEAK_SPEECH_MAX_CHARS = 6
_WEAK_SPEECH_PATTERNS = (
    "아",
    "어",
    "오",
    "와",
    "야",
    "음",
    "응",
    "헐",
    "뭐야",
    "잠깐",
    "아니",
)
_CONTEXT_SENTENCE_ENDINGS = (".", "?", "!", "。", "！", "？", "…", "다.", "요.", "니다.", "습니다.")
_CONTEXT_SPOKEN_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？…])\s+|\n+")


class BenchmarkTranscriptNormalizationError(ValueError):
    """Raised when a transcript segment cannot be safely canonicalized."""


def normalize_benchmark_transcript_payload(raw_payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = dict(raw_payload or {})
    segments = [
        _normalize_segment(segment, index)
        for index, segment in enumerate(_map_list(payload.get("segments")), 1)
    ]
    segments = [segment for segment in segments if segment["text"]]
    segments.sort(key=lambda item: (item["start_time_sec"], item["end_time_sec"], item["index"]))
    segments = _merge_adjacent_repeated_segments(segments)
    segments = _merge_adjacent_prefix_segments(segments)
    segments = _merge_adjacent_overlapping_text_segments(segments)
    segments = _with_derived_overlay_scope(segments)
    spoken_texts = [segment["text"] for segment in segments if segment["type"] == "SPEECH"]
    screen_texts = [segment["text"] for segment in segments if segment["type"] == "ON_SCREEN_TEXT"]
    full_on_screen_text = _string_list(payload.get("full_on_screen_text")) or screen_texts
    clean_screen_texts = _dedupe_texts(full_on_screen_text)
    raw_full_spoken = _collapse_repeated_text(_string(payload.get("full_spoken_transcript")))
    derived_full_spoken = _join_texts_preserving_repeats(spoken_texts, separator=" ")
    subtitle_script = _join_texts(clean_screen_texts, separator=", ")
    spoken_script = derived_full_spoken or raw_full_spoken
    script = subtitle_script if _is_weak_speech(spoken_script) and subtitle_script else spoken_script or subtitle_script
    result = {
        "version": "benchmark_transcript.v2",
        "language": _string(payload.get("language")) or "ko",
        "full_spoken_transcript": derived_full_spoken or raw_full_spoken,
        "full_on_screen_text": clean_screen_texts,
        "script": script,
        "segments": segments,
        "repetition_guard": {
            "enabled": True,
            "collapsed": _segments_contain_repetition_marker(segments) or _REPETITION_MARKER in raw_full_spoken,
            "segment_count": len(segments),
            "source": "normalizer",
        },
        **(
            {"pipeline_route": _string(payload.get("pipeline_route"))}
            if _string(payload.get("pipeline_route"))
            else {}
        ),
        **(
            {"coverage_report": dict(payload.get("coverage_report") or {})}
            if isinstance(payload.get("coverage_report"), dict)
            else {}
        ),
    }
    speech_confirmation_segments = [
        segment
        for segment in (
            _normalize_segment(segment, index)
            for index, segment in enumerate(_map_list(payload.get("speech_confirmation_segments")), 1)
        )
        if segment["type"] == "SPEECH" and segment["text"]
    ]
    if speech_confirmation_segments:
        result["speech_confirmation_segments"] = speech_confirmation_segments
    return result


def merge_benchmark_transcript_chunks(
    chunks: list[dict[str, Any]],
    *,
    duration_sec: float | None = None,
    failed_chunks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Merge overlapping transcript extraction chunks without asking the LLM to rewrite text."""
    normalized_chunks = [_normalize_chunk(chunk, fallback_index) for fallback_index, chunk in enumerate(chunks, 1)]
    normalized_chunks, replayed_non_owned_segment_count = _filter_non_owned_replayed_chunk_segments(normalized_chunks)
    raw_segments: list[dict[str, Any]] = []
    for chunk in normalized_chunks:
        raw_segments.extend(chunk["segments"])

    raw_segments.sort(
        key=lambda item: (
            float(item["start_time_sec"]),
            float(item["end_time_sec"]),
            int(item.get("parent_chunk_index") or item.get("chunk_index") or 0),
            int(item.get("subchunk_index") or 0),
            int(item.get("chunk_index") or 0),
            int(item.get("index") or 0),
        )
    )
    merged_segments, merge_stats = _merge_chunk_segments(raw_segments)
    for index, segment in enumerate(merged_segments, 1):
        segment["index"] = index

    payload = normalize_benchmark_transcript_payload(
        {
            "version": "benchmark_transcript.v2",
            "language": _first_non_empty([chunk.get("language") for chunk in normalized_chunks]) or "ko",
            "segments": merged_segments,
            "full_on_screen_text": _dedupe_texts(
                text
                for chunk in normalized_chunks
                for text in _string_list(chunk.get("full_on_screen_text"))
            ),
            "coverage_report": _build_coverage_report(
                normalized_chunks=normalized_chunks,
                raw_segment_count=len(raw_segments),
                merged_segment_count=len(merged_segments),
                merge_stats=merge_stats,
                failed_chunks=failed_chunks or [],
                duration_sec=duration_sec,
                replayed_non_owned_segment_count=replayed_non_owned_segment_count,
            ),
        }
    )
    return payload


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
    scenes = list(structure.get("scenes") or tabs.get("scenes") or [])
    transcript_has_speech = bool(
        _string(transcript.get("full_spoken_transcript"))
        or [
            segment
            for segment in transcript["segments"]
            if isinstance(segment, dict) and segment.get("type") == "SPEECH" and _string(segment.get("text"))
        ]
    )
    aligned_scenes = _align_scene_boundaries_to_owned_transcript_units(scenes, transcript["segments"])
    merged_scenes = _merge_analysis_scene_transcripts(
        aligned_scenes,
        transcript["segments"],
        transcript_has_speech=transcript_has_speech,
    )
    if structure.get("scenes") or "structure" in tabs:
        structure["scenes"] = merged_scenes
        tabs["structure"] = structure
    elif tabs.get("scenes"):
        tabs["scenes"] = merged_scenes
    payload["normalized_analysis_tabs"] = tabs
    breakdown = dict(payload.get("benchmark_breakdown") or {})
    breakdown_scenes = list(breakdown.get("scenes") or [])
    if breakdown_scenes:
        aligned_breakdown_scenes = _align_scene_boundaries_to_owned_transcript_units(
            breakdown_scenes,
            transcript["segments"],
        )
        breakdown["scenes"] = _merge_analysis_scene_transcripts(
            aligned_breakdown_scenes,
            transcript["segments"],
            transcript_has_speech=transcript_has_speech,
        )
        payload["benchmark_breakdown"] = breakdown
    payload["benchmark_scene_transcripts"] = _build_api_scene_transcripts(merged_scenes, transcript)
    payload["benchmark_transcript"] = transcript
    return payload


def merge_speech_transcript_with_screen_text(
    *,
    screen_text_payload: dict[str, Any] | None,
    speech_payload: dict[str, Any] | None,
    speech_confirmation_payload: dict[str, Any] | None = None,
    use_speech_payload_segments: bool = False,
    pipeline_route: str | None = None,
) -> dict[str, Any]:
    screen_text_transcript = normalize_benchmark_transcript_payload(screen_text_payload)
    speech_transcript = normalize_benchmark_transcript_payload(speech_payload)
    speech_confirmation_transcript = normalize_benchmark_transcript_payload(
        speech_confirmation_payload if speech_confirmation_payload is not None else speech_payload
    )
    gemini_speech_segments = [
        dict(segment)
        for segment in screen_text_transcript.get("segments", [])
        if segment.get("type") == "SPEECH"
    ]
    screen_text_segments = [
        dict(segment)
        for segment in screen_text_transcript.get("segments", [])
        if segment.get("type") == "ON_SCREEN_TEXT"
    ]
    speech_confirmation_segments = [
        dict(segment)
        for segment in speech_confirmation_transcript.get("segments", [])
        if segment.get("type") == "SPEECH"
    ]
    speech_payload_segments = [
        dict(segment)
        for segment in speech_transcript.get("segments", [])
        if segment.get("type") == "SPEECH"
    ]
    speech_segments = (
        _filter_speech_segments_by_confirmation(
            speech_payload_segments,
            confirmation_segments=speech_confirmation_segments,
        )
        if use_speech_payload_segments
        else gemini_speech_segments
    )
    merged_segments = sorted(
        [*speech_segments, *screen_text_segments],
        key=lambda segment: (
            float(segment.get("start_time_sec") or 0.0),
            0 if segment.get("type") == "SPEECH" else 1,
            float(segment.get("end_time_sec") or 0.0),
        ),
    )
    coverage_report = _merge_transcript_coverage_reports(
        screen_text_transcript.get("coverage_report"),
        speech_transcript.get("coverage_report"),
        speech_confirmation_transcript.get("coverage_report"),
    )
    payload = normalize_benchmark_transcript_payload(
        {
            "version": "benchmark_transcript.v2",
            "language": _string(screen_text_transcript.get("language"))
            or _string(speech_transcript.get("language"))
            or "ko",
            "full_spoken_transcript": None,
            "full_on_screen_text": screen_text_transcript.get("full_on_screen_text"),
            "segments": merged_segments,
            "speech_confirmation_segments": speech_confirmation_segments,
            **({"pipeline_route": pipeline_route} if _string(pipeline_route) else {}),
            **({"coverage_report": coverage_report} if coverage_report else {}),
        }
    )
    return payload


def _merge_transcript_coverage_reports(*reports: Any) -> dict[str, Any]:
    normalized_reports = [dict(report) for report in reports if isinstance(report, dict) and report]
    if not normalized_reports:
        return {}
    merged: dict[str, Any] = {}
    for key in (
        "chunk_count",
        "successful_chunk_count",
        "failed_chunk_count",
        "raw_segment_count",
        "merged_segment_count",
        "deduped_segment_count",
        "boundary_merge_count",
        "replayed_non_owned_segment_count",
        "low_confidence_count",
    ):
        values = [report.get(key) for report in normalized_reports if report.get(key) is not None]
        if values:
            merged[key] = max(int(value or 0) for value in values)
    duration_values = [report.get("duration_sec") for report in normalized_reports if report.get("duration_sec") is not None]
    if duration_values:
        merged["duration_sec"] = max(float(value or 0.0) for value in duration_values)
    uncovered_ranges: list[dict[str, Any]] = []
    seen_ranges: set[tuple[Any, Any, str]] = set()
    for report in normalized_reports:
        for item in list(report.get("uncovered_ranges") or []):
            if not isinstance(item, dict):
                continue
            key = (
                item.get("start_time_sec"),
                item.get("end_time_sec"),
                _string(item.get("reason")),
            )
            if key in seen_ranges:
                continue
            seen_ranges.add(key)
            uncovered_ranges.append(dict(item))
    if uncovered_ranges:
        merged["uncovered_ranges"] = uncovered_ranges
    return merged


def _filter_speech_segments_by_confirmation(
    segments: list[dict[str, Any]],
    *,
    confirmation_segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not segments or not confirmation_segments:
        return []

    confirmed: list[dict[str, Any]] = []
    for segment in segments:
        start = _number(segment.get("start_time_sec"))
        end = _number(segment.get("end_time_sec"))
        if start is None or end is None or end <= start:
            continue
        duration = max(0.001, end - start)
        best_overlap = 0.0
        for confirmation in confirmation_segments:
            confirmation_start = _number(confirmation.get("start_time_sec"))
            confirmation_end = _number(confirmation.get("end_time_sec"))
            if confirmation_start is None or confirmation_end is None or confirmation_end <= confirmation_start:
                continue
            best_overlap = max(best_overlap, min(end, confirmation_end) - max(start, confirmation_start))
        if best_overlap >= _SPEECH_CONFIRMATION_MIN_OVERLAP_SEC or (
            best_overlap > 0 and best_overlap / duration >= _SPEECH_CONFIRMATION_MIN_OVERLAP_RATIO
        ):
            confirmed.append(segment)
    return confirmed


def build_benchmark_transcript_context(
    transcript_payload: dict[str, Any] | None,
    *,
    max_display_sentences: int = 80,
    max_spoken_sentences: int = 80,
) -> dict[str, Any]:
    transcript = normalize_benchmark_transcript_payload(transcript_payload)
    segments = list(transcript.get("segments") or [])
    speech_units = _compact_context_units(segments, segment_type="SPEECH", prefix="s")
    display_units = _compact_context_units(segments, segment_type="ON_SCREEN_TEXT", prefix="d")
    sentence_units = _compact_context_sentence_units(
        speech_units=speech_units,
        display_units=display_units,
    )
    spoken_sentences = [
        _compact_context_sentence(sentence)
        for sentence in sentence_units.get("spoken", [])[: max(0, int(max_spoken_sentences))]
    ]
    display_sentences = [
        _compact_context_sentence(sentence)
        for sentence in sentence_units.get("display", [])[: max(0, int(max_display_sentences))]
    ]
    repeated_overlays = _compact_repeated_overlay_summary(display_units)
    return {
        "version": "benchmark_transcript_context.v1",
        "language": _string(transcript.get("language")) or "ko",
        "pipeline_route": _string(transcript.get("pipeline_route")) or "subtitle_dominant",
        "summary": {
            "segment_count": len(segments),
            "spoken_unit_count": len(speech_units),
            "display_unit_count": len(display_units),
            "spoken_sentence_count": len(sentence_units.get("spoken") or []),
            "display_sentence_count": len(sentence_units.get("display") or []),
            "spoken_sentences_included": len(spoken_sentences),
            "display_sentences_included": len(display_sentences),
            "has_more_spoken_sentences": len(sentence_units.get("spoken") or []) > len(spoken_sentences),
            "has_more_display_sentences": len(sentence_units.get("display") or []) > len(display_sentences),
        },
        "spoken_sentences": spoken_sentences,
        "display_sentences": display_sentences,
        "repeated_overlays": repeated_overlays,
        "low_confidence_segments": _compact_low_confidence_segments([*speech_units, *display_units]),
        "coverage_report": dict(transcript.get("coverage_report") or {}),
    }


def _compact_context_units(
    segments: list[dict[str, Any]],
    *,
    segment_type: str,
    prefix: str,
) -> list[dict[str, Any]]:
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
        unit = {
            "unit_id": f"{prefix}_{counter:03d}",
            "text": _clip_text(text, 180),
            "start_time_sec": round(start, 3),
            "end_time_sec": round(end, 3),
            "type": segment_type,
            "confidence": _string(segment.get("confidence")) or "PARTIAL",
        }
        if segment_type == "ON_SCREEN_TEXT":
            unit["subtitle_role"] = _string(segment.get("subtitle_role")) or "unknown"
            unit["is_overlay"] = bool(segment.get("is_overlay"))
            unit["overlay_type"] = _string(segment.get("overlay_type")) or "none"
            unit["overlay_scope"] = _string(segment.get("overlay_scope")) or (
                "local_overlay" if bool(segment.get("is_overlay")) else "display_caption"
            )
        units.append(unit)
        counter += 1
    return units


def _compact_context_sentence(sentence: dict[str, Any]) -> dict[str, Any]:
    start = _number(sentence.get("start_time_sec"))
    end = _number(sentence.get("end_time_sec"))
    result = {
        "sentence_id": _string(sentence.get("sentence_id")),
        "unit_ids": _string_list(sentence.get("unit_ids")),
        "text": _clip_text(_string(sentence.get("text")), 260),
    }
    if start is not None:
        result["start_time_sec"] = round(start, 3)
    if end is not None:
        result["end_time_sec"] = round(end, 3)
    return result


def _compact_context_sentence_units(
    *,
    speech_units: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    return {
        "spoken": _compact_context_spoken_sentences(speech_units),
        "display": _compact_context_display_sentences(display_units),
    }


def _compact_context_spoken_sentences(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences: list[dict[str, Any]] = []
    for unit in units:
        text = _string(unit.get("text"))
        unit_id = _string(unit.get("unit_id"))
        if not text or not unit_id:
            continue
        parts = _split_context_spoken_sentences(text)
        ranges = _split_context_time_ranges(
            start=_number(unit.get("start_time_sec")),
            end=_number(unit.get("end_time_sec")),
            parts=parts,
        )
        for part, time_range in zip(parts, ranges, strict=False):
            sentences.append(
                {
                    "sentence_id": f"ss_{len(sentences) + 1:03d}",
                    "unit_ids": [unit_id],
                    "text": part,
                    "start_time_sec": time_range[0],
                    "end_time_sec": time_range[1],
                }
            )
    return sentences


def _split_context_spoken_sentences(text: str) -> list[str]:
    parts = [
        part.strip()
        for part in _CONTEXT_SPOKEN_SENTENCE_SPLIT_RE.split(text.strip())
        if part.strip()
    ]
    return parts or [text.strip()]


def _split_context_time_ranges(
    *,
    start: float | None,
    end: float | None,
    parts: list[str],
) -> list[tuple[float | None, float | None]]:
    if not parts:
        return []
    if start is None or end is None or end <= start or len(parts) == 1:
        return [(start, end) for _ in parts]

    total_weight = sum(max(len(part), 1) for part in parts)
    duration = end - start
    cursor = start
    ranges: list[tuple[float | None, float | None]] = []
    for index, part in enumerate(parts):
        if index == len(parts) - 1:
            part_end = end
        else:
            part_end = cursor + duration * (max(len(part), 1) / total_weight)
        ranges.append((round(cursor, 3), round(part_end, 3)))
        cursor = part_end
    return ranges


def _compact_context_display_sentences(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    for unit in units:
        text = _string(unit.get("text"))
        unit_id = _string(unit.get("unit_id"))
        if not text or not unit_id:
            continue
        current.append(unit)
        if _ends_context_sentence(text):
            sentences.append(_compact_context_display_sentence(len(sentences) + 1, current))
            current = []
    if current:
        sentences.append(_compact_context_display_sentence(len(sentences) + 1, current))
    return sentences


def _compact_context_display_sentence(index: int, units: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "sentence_id": f"ds_{index:03d}",
        "unit_ids": [_string(unit.get("unit_id")) for unit in units if _string(unit.get("unit_id"))],
        "text": " ".join(_string(unit.get("text")) for unit in units if _string(unit.get("text"))),
        "start_time_sec": _number(units[0].get("start_time_sec")),
        "end_time_sec": _number(units[-1].get("end_time_sec")),
    }


def _ends_context_sentence(text: str) -> bool:
    stripped = text.strip()
    return any(stripped.endswith(ending) for ending in _CONTEXT_SENTENCE_ENDINGS)


def _compact_repeated_overlay_summary(display_units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for unit in display_units:
        if not bool(unit.get("is_overlay")):
            continue
        text = _string(unit.get("text"))
        if not text:
            continue
        entry = grouped.setdefault(
            text,
            {
                "text": _clip_text(text, 180),
                "unit_ids": [],
                "start_time_sec": _number(unit.get("start_time_sec")),
                "end_time_sec": _number(unit.get("end_time_sec")),
                "subtitle_role": _string(unit.get("subtitle_role")) or "unknown",
                "overlay_type": _string(unit.get("overlay_type")) or "unknown",
                "count": 0,
            },
        )
        entry["unit_ids"].append(_string(unit.get("unit_id")))
        entry["count"] += 1
        start = _number(unit.get("start_time_sec"))
        end = _number(unit.get("end_time_sec"))
        if start is not None:
            current_start = _number(entry.get("start_time_sec"))
            entry["start_time_sec"] = start if current_start is None else min(current_start, start)
        if end is not None:
            current_end = _number(entry.get("end_time_sec"))
            entry["end_time_sec"] = end if current_end is None else max(current_end, end)

    summaries = []
    for entry in grouped.values():
        start = _number(entry.get("start_time_sec"))
        end = _number(entry.get("end_time_sec"))
        summaries.append(
            {
                "text": entry["text"],
                "unit_ids": [unit_id for unit_id in entry["unit_ids"] if unit_id],
                "start_time_sec": round(start, 3) if start is not None else None,
                "end_time_sec": round(end, 3) if end is not None else None,
                "subtitle_role": entry["subtitle_role"],
                "overlay_type": entry["overlay_type"],
                "count": entry["count"],
            }
        )
    return sorted(
        summaries,
        key=lambda item: (
            float(item.get("start_time_sec") or 0.0),
            str(item.get("text") or ""),
        ),
    )


def _compact_low_confidence_segments(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    low_confidence = []
    for unit in units:
        confidence = _string(unit.get("confidence")).upper()
        if confidence not in {"PARTIAL", "UNAVAILABLE"}:
            continue
        start = _number(unit.get("start_time_sec"))
        end = _number(unit.get("end_time_sec"))
        low_confidence.append(
            {
                "unit_id": _string(unit.get("unit_id")),
                "type": _string(unit.get("type")),
                "text": _clip_text(_string(unit.get("text")), 120),
                "confidence": confidence,
                "start_time_sec": round(start, 3) if start is not None else None,
                "end_time_sec": round(end, 3) if end is not None else None,
            }
        )
    return low_confidence[:20]


def _build_api_scene_transcripts(
    analysis_scenes: list[Any],
    transcript: dict[str, Any],
) -> dict[str, Any]:
    segments = list(transcript.get("segments") or [])
    api_scenes = []
    if not _has_timed_analysis_scenes(analysis_scenes):
        groups = _group_segments_for_api_scenes(segments, analysis_scenes)
        previous_end: float | None = None
        for index, group in enumerate(groups, 1):
            raw_start = min(float(segment["start_time_sec"]) for segment in group)
            end = max(float(segment["end_time_sec"]) for segment in group)
            start = max(raw_start, previous_end) if previous_end is not None else raw_start
            if end <= start:
                end = start + 0.1
            previous_end = end
            context_scene = _scene_context_for_range(analysis_scenes, start=start, end=end) or _scene_context_by_index(
                analysis_scenes,
                index=index,
            )
            api_scenes.append(_build_api_scene_transcript(index, start, end, context_scene, group, transcript))
        return {
            "version": "benchmark_scene_transcripts.v2",
            "language": _string(transcript.get("language")) or "ko",
            "source": "gemini_transcript_extraction",
            "scene_count": len(api_scenes),
            "scenes": api_scenes,
        }

    assigned_segments = _assign_segments_to_best_analysis_scene(analysis_scenes, segments)
    for index, context_scene in enumerate(analysis_scenes, 1):
        if not isinstance(context_scene, dict):
            continue
        start = _number(context_scene.get("start_time_sec"))
        end = _number(context_scene.get("end_time_sec"))
        if start is None or end is None or end <= start:
            continue
        group = list(assigned_segments.get(index - 1, []))
        api_scenes.append(_build_api_scene_transcript(index, start, end, context_scene, group, transcript))
    return {
        "version": "benchmark_scene_transcripts.v2",
        "language": _string(transcript.get("language")) or "ko",
        "source": "gemini_transcript_extraction",
        "scene_count": len(api_scenes),
        "scenes": api_scenes,
    }


def _has_timed_analysis_scenes(analysis_scenes: list[Any]) -> bool:
    for scene in analysis_scenes:
        if not isinstance(scene, dict):
            continue
        start = _number(scene.get("start_time_sec"))
        end = _number(scene.get("end_time_sec"))
        if start is not None and end is not None and end > start:
            return True
    return False


def _build_api_scene_transcript(
    index: int,
    start: float,
    end: float,
    context_scene: dict[str, Any],
    group: list[dict[str, Any]],
    transcript: dict[str, Any],
) -> dict[str, Any]:
    ordered_group = _order_segments_for_display(group)
    speech = [segment["text"] for segment in ordered_group if segment["type"] == "SPEECH"]
    overlay_text = _dedupe_texts(
        [
            segment["text"]
            for segment in ordered_group
            if segment["type"] == "ON_SCREEN_TEXT" and bool(segment.get("is_overlay"))
        ]
    )
    screen_text = [segment["text"] for segment in ordered_group if segment["type"] == "ON_SCREEN_TEXT"]
    display_text = _remove_overlay_texts_from_screen_texts(screen_text, overlay_text)
    spoken_transcript = _join_texts_preserving_repeats(speech, separator=" ")
    display_script = _join_texts_preserving_repeats(display_text, separator=", ")
    speech_recognition_transcript = _speech_recognition_transcript_for_range(transcript, start=start, end=end)
    speech_recognition_evidence = _speech_recognition_evidence_for_range(transcript, start=start, end=end)
    script = (
        display_script
        if _is_weak_speech(spoken_transcript) and display_script
        else spoken_transcript or display_script
    )
    return {
        "scene_number": index,
        "scene_id": _string(context_scene.get("scene_id") or context_scene.get("sceneId")),
        "scene_title": _string(context_scene.get("scene_title") or context_scene.get("sceneTitle")),
        "scene_point": _string(context_scene.get("scene_point") or context_scene.get("scenePoint")),
        "scene_role": _string(context_scene.get("scene_role")),
        "time_range": _format_time_range(start, end),
        "start_time_sec": round(start, 3),
        "end_time_sec": round(end, 3),
        "duration_sec": round(end - start, 3),
        "visual_summary": _string(context_scene.get("visual_summary")),
        "spoken_transcript": spoken_transcript,
        "speech_recognition_transcript": speech_recognition_transcript,
        "on_screen_text": screen_text,
        "overlay_text": overlay_text,
        "script": script,
        "display_script": display_script,
        "transcript_availability": "PRESENT" if (spoken_transcript or display_script) else "NO_SPEECH_OR_TEXT",
        "confidence": _merged_confidence(ordered_group),
        "notes": "",
        "speech_recognition_evidence": speech_recognition_evidence,
    }


def _speech_recognition_transcript_for_range(
    transcript: dict[str, Any],
    *,
    start: float,
    end: float,
) -> str:
    matched = _speech_confirmation_segments_for_range(
        list(transcript.get("speech_confirmation_segments") or []),
        start=start,
        end=end,
    )
    matched = _order_segments_for_display(matched)
    speech = [segment["text"] for segment in matched if segment.get("type") == "SPEECH"]
    return _clip_text(_join_texts_preserving_repeats(speech, separator=" "), _SCENE_TRANSCRIPT_TEXT_LIMIT)


def _speech_recognition_evidence_for_range(
    transcript: dict[str, Any],
    *,
    start: float,
    end: float,
) -> list[dict[str, Any]]:
    matched = _speech_confirmation_segments_for_range(
        list(transcript.get("speech_confirmation_segments") or []),
        start=start,
        end=end,
    )
    evidence = []
    for segment in _order_segments_for_display(matched):
        if segment.get("type") != "SPEECH":
            continue
        segment_start = _number(segment.get("start_time_sec"))
        segment_end = _number(segment.get("end_time_sec"))
        text = _clip_text(_string(segment.get("text")), _SCENE_TRANSCRIPT_TEXT_LIMIT)
        if segment_start is None or segment_end is None or not text:
            continue
        evidence.append(
            {
                "start_time_sec": round(segment_start, 3),
                "end_time_sec": round(segment_end, 3),
                "text": text,
                "scope": _speech_recognition_evidence_scope(
                    segment_start=segment_start,
                    segment_end=segment_end,
                    scene_start=start,
                    scene_end=end,
                ),
                "wording_trusted": False,
            }
        )
    return evidence


def _speech_confirmation_segments_for_range(
    segments: list[dict[str, Any]],
    *,
    start: float,
    end: float,
) -> list[dict[str, Any]]:
    matched = []
    for segment in segments:
        segment_start = _number(segment.get("start_time_sec"))
        segment_end = _number(segment.get("end_time_sec"))
        if segment_start is None or segment_end is None or segment_end <= segment_start:
            continue
        if str(segment.get("notes") or "") == "faster-whisper-word":
            midpoint = segment_start + ((segment_end - segment_start) / 2)
            if start <= midpoint < end:
                matched.append(segment)
            continue
        if max(start, segment_start) < min(end, segment_end) or start <= segment_start < end:
            matched.append(segment)
    return matched


def _speech_recognition_evidence_scope(
    *,
    segment_start: float,
    segment_end: float,
    scene_start: float,
    scene_end: float,
) -> str:
    scene_duration = max(0.1, scene_end - scene_start)
    segment_duration = max(0.1, segment_end - segment_start)
    if segment_duration > max(12.0, scene_duration * 1.5):
        return "video_wide"
    return "scene_local"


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


def _scene_context_by_index(analysis_scenes: list[Any], *, index: int) -> dict[str, Any]:
    if index <= 0 or index > len(analysis_scenes):
        return {}
    scene = analysis_scenes[index - 1]
    return scene if isinstance(scene, dict) else {}


def _merge_analysis_scene_transcripts(
    scenes: list[Any],
    segments: list[dict[str, Any]],
    *,
    transcript_has_speech: bool = True,
) -> list[Any]:
    assigned_segments = _assign_segments_to_best_analysis_scene(scenes, segments)
    return [
        _merge_scene_transcript(
            scene,
            assigned_segments.get(index, []),
            transcript_has_speech=transcript_has_speech,
        )
        for index, scene in enumerate(scenes)
    ]


def _align_scene_boundaries_to_owned_transcript_units(
    scenes: list[Any],
    segments: list[dict[str, Any]],
) -> list[Any]:
    if not scenes:
        return scenes
    references = _transcript_reference_maps(segments)
    if not references["ranges_by_id"]:
        return scenes

    aligned: list[Any] = [dict(scene) if isinstance(scene, dict) else scene for scene in scenes]
    for index, scene in enumerate(aligned):
        if not isinstance(scene, dict):
            continue
        start = _number(scene.get("start_time_sec"))
        end = _number(scene.get("end_time_sec"))
        if start is None or end is None or end <= start:
            continue
        owned_range = _owned_transcript_time_range(scene, references["ranges_by_id"])
        if owned_range is None:
            continue
        owned_start, owned_end = owned_range
        previous_end = (
            _number(aligned[index - 1].get("end_time_sec"))
            if index > 0 and isinstance(aligned[index - 1], dict)
            else None
        )
        if owned_start < start and (previous_end is None or owned_start >= previous_end):
            start = owned_start
        if owned_end > end:
            end = owned_end
        _set_scene_time_range(scene, start, end)

    for index in range(1, len(aligned)):
        previous = aligned[index - 1]
        current = aligned[index]
        if not isinstance(previous, dict) or not isinstance(current, dict):
            continue
        previous_end = _number(previous.get("end_time_sec"))
        current_start = _number(current.get("start_time_sec"))
        current_end = _number(current.get("end_time_sec"))
        if previous_end is None or current_start is None or current_end is None:
            continue
        if previous_end > current_start and previous_end < current_end:
            _set_scene_time_range(current, previous_end, current_end)
    return aligned


def _owned_transcript_time_range(
    scene: dict[str, Any],
    ranges_by_id: dict[str, tuple[float, float]],
) -> tuple[float, float] | None:
    transcript = dict(scene.get("scene_transcript") or {})
    ranges = [
        ranges_by_id[item_id]
        for item_id in _scene_owned_transcript_ids(transcript)
        if item_id in ranges_by_id
    ]
    if not ranges:
        return None
    return min(start for start, _ in ranges), max(end for _, end in ranges)


def _scene_owned_transcript_ids(transcript: dict[str, Any]) -> list[str]:
    return _dedupe_texts(
        [
            *_string_list(transcript.get("spoken_sentence_ids")),
            *_string_list(transcript.get("display_sentence_ids")),
            *_string_list(transcript.get("spoken_unit_ids")),
            *_string_list(transcript.get("display_unit_ids")),
        ]
    )


def _set_scene_time_range(scene: dict[str, Any], start: float, end: float) -> None:
    rounded_start = round(start, 3)
    rounded_end = round(end, 3)
    scene["start_time_sec"] = rounded_start
    scene["end_time_sec"] = rounded_end
    scene["duration_sec"] = round(max(0.0, rounded_end - rounded_start), 3)
    scene["time_range"] = _format_time_range(rounded_start, rounded_end)


def _assign_segments_to_best_analysis_scene(
    scenes: list[Any],
    segments: list[dict[str, Any]],
) -> dict[int, list[dict[str, Any]]]:
    timed_scenes: list[tuple[int, float, float]] = []
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        start = _number(scene.get("start_time_sec"))
        end = _number(scene.get("end_time_sec"))
        if start is None or end is None or end <= start:
            continue
        timed_scenes.append((index, start, end))

    assigned: dict[int, list[dict[str, Any]]] = {}
    if not timed_scenes:
        return assigned

    references = _transcript_reference_maps(segments)
    owned_segment_keys: set[tuple[Any, ...]] = set()
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        transcript = dict(scene.get("scene_transcript") or {})
        for item_id in _scene_owned_transcript_ids(transcript):
            for segment in references["segments_by_id"].get(item_id, []):
                if segment.get("overlay_scope") == "global_overlay":
                    continue
                assigned.setdefault(index, [])
                _append_unique_segment(assigned[index], segment)
                owned_segment_keys.add(_segment_identity(segment))

    global_overlays = _global_overlay_representatives(segments)
    for scene_index, scene_start, scene_end in timed_scenes:
        for overlay in global_overlays:
            assigned.setdefault(scene_index, []).append(
                {
                    **overlay,
                    "start_time_sec": scene_start,
                    "end_time_sec": scene_end,
                }
            )

    for segment in segments:
        if _segment_identity(segment) in owned_segment_keys:
            continue
        if segment.get("overlay_scope") == "global_overlay":
            continue
        segment_start = _number(segment.get("start_time_sec"))
        segment_end = _number(segment.get("end_time_sec"))
        if segment_start is None or segment_end is None:
            continue
        if segment_end <= segment_start:
            segment_end = segment_start + 0.1
        if segment.get("type") == "SPEECH":
            scene_index = _first_scene_index_for_segment_start(timed_scenes, segment_start)
            if scene_index is None:
                scene_index = _best_overlap_scene_index(timed_scenes, segment_start, segment_end)
            if scene_index is not None:
                assigned.setdefault(scene_index, []).append(segment)
            continue

        if bool(segment.get("is_overlay")):
            scene_indices = _scene_indices_overlapping_segment(timed_scenes, segment_start, segment_end)
            if not scene_indices:
                fallback_index = _first_scene_index_for_segment_start(timed_scenes, segment_start)
                if fallback_index is None:
                    fallback_index = _best_overlap_scene_index(timed_scenes, segment_start, segment_end)
                scene_indices = [fallback_index] if fallback_index is not None else []
            scene_indices = _filter_overlay_boundary_scene_indices(
                timed_scenes,
                segment_start,
                segment_end,
                scene_indices,
            )
            for scene_index in scene_indices:
                assigned.setdefault(scene_index, []).append(segment)
            continue

        best_index = _best_overlap_scene_index(timed_scenes, segment_start, segment_end)
        if best_index is not None:
            assigned.setdefault(best_index, []).append(segment)
    return assigned


def _append_unique_segment(target: list[dict[str, Any]], segment: dict[str, Any]) -> None:
    identity = _segment_identity(segment)
    if any(_segment_identity(existing) == identity for existing in target):
        return
    target.append(segment)


def _segment_identity(segment: dict[str, Any]) -> tuple[Any, ...]:
    return (
        segment.get("type"),
        _number(segment.get("start_time_sec")),
        _number(segment.get("end_time_sec")),
        _string(segment.get("text")),
        _number(segment.get("index")),
        _number(segment.get("chunk_index")),
    )


def _transcript_reference_maps(segments: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    speech_source_segments = _context_source_segments(segments, segment_type="SPEECH")
    display_source_segments = _context_source_segments(segments, segment_type="ON_SCREEN_TEXT")
    speech_units = _compact_context_units(segments, segment_type="SPEECH", prefix="s")
    display_units = _compact_context_units(segments, segment_type="ON_SCREEN_TEXT", prefix="d")
    sentence_units = _compact_context_sentence_units(
        speech_units=speech_units,
        display_units=display_units,
    )

    unit_segments: dict[str, list[dict[str, Any]]] = {}
    ranges_by_id: dict[str, tuple[float, float]] = {}
    for unit, segment in [
        *zip(speech_units, speech_source_segments, strict=False),
        *zip(display_units, display_source_segments, strict=False),
    ]:
        unit_id = _string(unit.get("unit_id"))
        if not unit_id or _is_global_overlay_unit(unit):
            continue
        unit_segments[unit_id] = [segment]
        unit_range = _range_from_item(unit)
        if unit_range is not None:
            ranges_by_id[unit_id] = unit_range

    segments_by_id: dict[str, list[dict[str, Any]]] = dict(unit_segments)
    for sentence in [*sentence_units.get("spoken", []), *sentence_units.get("display", [])]:
        sentence_id = _string(sentence.get("sentence_id"))
        unit_ids = _string_list(sentence.get("unit_ids"))
        sentence_segments = [
            segment
            for unit_id in unit_ids
            for segment in unit_segments.get(unit_id, [])
        ]
        if sentence_id and sentence_segments:
            segments_by_id[sentence_id] = sentence_segments
        sentence_range = _range_from_item(sentence)
        if sentence_id and sentence_range is not None:
            ranges_by_id[sentence_id] = sentence_range

    return {
        "segments_by_id": segments_by_id,
        "ranges_by_id": ranges_by_id,
    }


def _context_source_segments(segments: list[dict[str, Any]], *, segment_type: str) -> list[dict[str, Any]]:
    result = []
    for segment in segments:
        if not isinstance(segment, dict) or segment.get("type") != segment_type:
            continue
        text = _string(segment.get("text"))
        start = _number(segment.get("start_time_sec"))
        end = _number(segment.get("end_time_sec"))
        if not text or start is None or end is None or end <= start:
            continue
        result.append(segment)
    return result


def _range_from_item(item: dict[str, Any]) -> tuple[float, float] | None:
    start = _number(item.get("start_time_sec"))
    end = _number(item.get("end_time_sec"))
    if start is None or end is None or end <= start:
        return None
    return start, end


def _is_global_overlay_unit(unit: dict[str, Any]) -> bool:
    return bool(unit.get("is_overlay")) and _string(unit.get("overlay_scope")) == "global_overlay"


def _global_overlay_representatives(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    representatives: dict[str, dict[str, Any]] = {}
    for segment in segments:
        if segment.get("overlay_scope") != "global_overlay":
            continue
        normalized = _normalized_compare_text(segment.get("text"))
        if not normalized or normalized in representatives:
            continue
        representatives[normalized] = dict(segment)
    return list(representatives.values())


def _with_derived_overlay_scope(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    global_texts = _global_overlay_normalized_texts(segments)
    result: list[dict[str, Any]] = []
    for segment in segments:
        scoped = dict(segment)
        if scoped.get("type") != "ON_SCREEN_TEXT":
            result.append(scoped)
            continue
        if not bool(scoped.get("is_overlay")):
            scoped["overlay_scope"] = "display_caption"
            result.append(scoped)
            continue
        normalized = _normalized_compare_text(scoped.get("text"))
        scoped["overlay_scope"] = "global_overlay" if normalized in global_texts else "local_overlay"
        result.append(scoped)
    return result


def _global_overlay_normalized_texts(segments: list[dict[str, Any]]) -> set[str]:
    candidates: dict[str, list[dict[str, Any]]] = {}
    chunk_keys: set[tuple[int, int, int]] = set()
    for segment in segments:
        if segment.get("type") != "ON_SCREEN_TEXT":
            continue
        chunk_keys.add(_overlay_chunk_key(segment))
        if not _is_global_overlay_candidate(segment):
            continue
        normalized = _normalized_compare_text(segment.get("text"))
        if not normalized:
            continue
        candidates.setdefault(normalized, []).append(segment)

    if not candidates:
        return set()

    chunk_count = max(1, len(chunk_keys))
    if chunk_count > 1:
        return {
            normalized
            for normalized, grouped in candidates.items()
            if len({_overlay_chunk_key(segment) for segment in grouped}) >= 2
            and any(_string(segment.get("subtitle_role")) == "brand_or_source" for segment in grouped)
        }

    brand_texts = {
        normalized
        for normalized, grouped in candidates.items()
        if any(_string(segment.get("subtitle_role")) == "brand_or_source" for segment in grouped)
    }
    return brand_texts


def _is_global_overlay_candidate(segment: dict[str, Any]) -> bool:
    if segment.get("type") != "ON_SCREEN_TEXT" or not bool(segment.get("is_overlay")):
        return False
    role = _string(segment.get("subtitle_role"))
    overlay_type = _string(segment.get("overlay_type"))
    if role not in _GLOBAL_OVERLAY_ROLES and overlay_type not in _GLOBAL_OVERLAY_TYPES:
        return False
    normalized = _normalized_compare_text(segment.get("text"))
    return bool(normalized) and len(normalized) <= _GLOBAL_OVERLAY_MAX_NORMALIZED_CHARS


def _overlay_chunk_key(segment: dict[str, Any]) -> tuple[int, int, int]:
    parent_chunk = int(_number(segment.get("parent_chunk_index")) or _number(segment.get("chunk_index")) or 0)
    subchunk = int(_number(segment.get("subchunk_index")) or 0)
    chunk = int(_number(segment.get("chunk_index")) or parent_chunk or 0)
    return (parent_chunk, subchunk, chunk)


def _scene_indices_overlapping_segment(
    timed_scenes: list[tuple[int, float, float]],
    segment_start: float,
    segment_end: float,
) -> list[int]:
    result: list[int] = []
    for scene_index, scene_start, scene_end in timed_scenes:
        if max(segment_start, scene_start) < min(segment_end, scene_end):
            result.append(scene_index)
    return result


def _filter_overlay_boundary_scene_indices(
    timed_scenes: list[tuple[int, float, float]],
    segment_start: float,
    segment_end: float,
    scene_indices: list[int],
) -> list[int]:
    if len(scene_indices) <= 1:
        return scene_indices
    best_index = _best_overlap_scene_index(timed_scenes, segment_start, segment_end)
    filtered: list[int] = []
    for scene_index, scene_start, scene_end in timed_scenes:
        if scene_index not in scene_indices:
            continue
        overlap = max(0.0, min(segment_end, scene_end) - max(segment_start, scene_start))
        scene_duration = max(0.1, scene_end - scene_start)
        is_boundary_bleed = (
            scene_index != best_index
            and overlap <= _OVERLAY_BOUNDARY_OVERLAP_MAX_SEC
            and overlap / scene_duration <= _OVERLAY_BOUNDARY_OVERLAP_MAX_SCENE_RATIO
        )
        if not is_boundary_bleed:
            filtered.append(scene_index)
    return filtered or scene_indices


def _first_scene_index_for_segment_start(
    timed_scenes: list[tuple[int, float, float]],
    segment_start: float,
) -> int | None:
    for scene_index, scene_start, scene_end in timed_scenes:
        if scene_start <= segment_start < scene_end:
            return scene_index
    return None


def _best_overlap_scene_index(
    timed_scenes: list[tuple[int, float, float]],
    segment_start: float,
    segment_end: float,
) -> int | None:
    segment_duration = max(0.1, segment_end - segment_start)
    segment_center = (segment_start + segment_end) / 2
    best_index: int | None = None
    best_score: tuple[float, int, float, float, int] | None = None
    for scene_index, scene_start, scene_end in timed_scenes:
        overlap = max(0.0, min(segment_end, scene_end) - max(segment_start, scene_start))
        center_in_scene = scene_start <= segment_center < scene_end
        if overlap <= 0 and not center_in_scene:
            continue
        scene_center = (scene_start + scene_end) / 2
        score = (
            overlap / segment_duration,
            1 if center_in_scene else 0,
            overlap,
            -abs(segment_center - scene_center),
            -scene_index,
        )
        if best_score is None or score > best_score:
            best_score = score
            best_index = scene_index
    return best_index


def _merge_scene_transcript(
    scene: Any,
    segments: list[dict[str, Any]],
    *,
    transcript_has_speech: bool = True,
) -> Any:
    if not isinstance(scene, dict):
        return scene
    result = dict(scene)
    existing = dict(result.get("scene_transcript") or {})
    start = _number(result.get("start_time_sec"))
    end = _number(result.get("end_time_sec"))
    matched = list(segments) if start is not None and end is not None and end > start else []
    matched = _order_segments_for_display(matched)
    speech = [segment["text"] for segment in matched if segment["type"] == "SPEECH"]
    overlay_text = _dedupe_texts(
        [
            segment["text"]
            for segment in matched
            if segment["type"] == "ON_SCREEN_TEXT" and bool(segment.get("is_overlay"))
        ]
    )
    screen_text = [segment["text"] for segment in matched if segment["type"] == "ON_SCREEN_TEXT"]
    display_text = _remove_overlay_texts_from_screen_texts(screen_text, overlay_text)

    if not speech and not screen_text and not overlay_text:
        if existing:
            if not transcript_has_speech:
                existing["spoken_transcript"] = ""
                existing["spoken_transcript_inference"] = False
                existing["spoken_transcript_inference_reason"] = ""
                existing["spoken_transcript_inaccurate"] = False
                existing["spoken_transcript_inaccurate_reason"] = ""
                result.pop("narration_excerpt", None)
            display_script = _join_texts_preserving_repeats(
                _string_list(existing.get("on_screen_text")),
                separator=", ",
            )
            existing["display_script"] = display_script
            existing.pop("display_script_source", None)
            existing.pop("script_source", None)
            existing.pop("script_source_reason", None)
            result["scene_transcript"] = existing
        return result

    spoken_transcript = _clip_text(_join_texts_preserving_repeats(speech, separator=" "), _SCENE_TRANSCRIPT_TEXT_LIMIT)
    on_screen_text = [_clip_text(text, _SCENE_TRANSCRIPT_TEXT_LIMIT) for text in screen_text]
    overlay_text = [_clip_text(text, _SCENE_TRANSCRIPT_TEXT_LIMIT) for text in overlay_text]
    display_script = _join_texts_preserving_repeats(
        [_clip_text(text, _SCENE_TRANSCRIPT_TEXT_LIMIT) for text in display_text],
        separator=", ",
    )

    transcript = {
        **existing,
        "spoken_transcript": spoken_transcript,
        "on_screen_text": on_screen_text,
        "overlay_text": overlay_text,
        "display_script": display_script,
        "transcript_availability": "PRESENT" if (spoken_transcript or on_screen_text) else "NO_SPEECH_OR_TEXT",
        "confidence": _merged_confidence(matched),
        "notes": _string(existing.get("notes")),
    }
    transcript.pop("display_script_source", None)
    transcript.pop("script_source", None)
    transcript.pop("script_source_reason", None)
    result["scene_transcript"] = transcript
    if spoken_transcript:
        result["narration_excerpt"] = spoken_transcript
    return result


def _remove_overlay_texts_from_screen_texts(screen_texts: list[str], overlay_texts: list[str]) -> list[str]:
    overlays = [_string(text) for text in overlay_texts if _string(text)]
    if not overlays:
        return screen_texts

    result: list[str] = []
    overlay_norms = {_normalized_compare_text(text) for text in overlays if _normalized_compare_text(text)}
    for text in screen_texts:
        cleaned = _string(text)
        for overlay in overlays:
            cleaned = _remove_overlay_text_from_screen_text(cleaned, overlay)
        cleaned_norm = _normalized_compare_text(cleaned)
        if not cleaned or cleaned_norm in overlay_norms:
            continue
        result.append(cleaned)
    return result


def _remove_overlay_text_from_screen_text(text: str, overlay: str) -> str:
    if not text or not overlay:
        return text
    normalized_text = _normalized_compare_text(text)
    normalized_overlay = _normalized_compare_text(overlay)
    if not normalized_overlay or normalized_text == normalized_overlay:
        return ""
    if normalized_overlay not in normalized_text:
        return text

    cleaned = text
    escaped = re.escape(overlay.strip())
    cleaned = re.sub(rf"{escaped}", " ", cleaned).strip()
    if cleaned == text:
        cleaned = cleaned.replace(overlay, " ").strip()
    return _clean_removed_overlay_spacing(cleaned)


def _clean_removed_overlay_spacing(value: str) -> str:
    text = re.sub(r"\s+", " ", _string(value)).strip()
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    text = re.sub(r"([(\[{])\s+", r"\1", text)
    text = re.sub(r"\s+([)\]}])", r"\1", text)
    text = re.sub(r"^[,./!?·:;~\s]+", "", text)
    text = re.sub(r"[,/·:;~\s]+$", "", text)
    return text.strip()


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


def _order_segments_for_display(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        segments,
        key=lambda segment: (
            float(_number(segment.get("start_time_sec")) or 0.0),
            float(_number(segment.get("end_time_sec")) or 0.0),
            int(_number(segment.get("parent_chunk_index")) or _number(segment.get("chunk_index")) or 0),
            int(_number(segment.get("subchunk_index")) or 0),
            int(_number(segment.get("chunk_index")) or 0),
            int(_number(segment.get("index")) or 0),
        ),
    )


def _is_weak_speech(value: Any) -> bool:
    text = _string(value)
    if not text:
        return False
    normalized = re.sub(r"[\s!?.,~…ㅋㅎㅠㅜ]+", "", text)
    if not normalized:
        return True
    if len(normalized) >= _WEAK_SPEECH_MAX_CHARS:
        return False
    return any(normalized == pattern or normalized.startswith(pattern) for pattern in _WEAK_SPEECH_PATTERNS)


def _normalize_segment(value: Any, fallback_index: int) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise BenchmarkTranscriptNormalizationError("transcript segments must be objects")
    source = dict(value)
    raw_type = _string(source.get("type"))
    segment_type = _enum(raw_type, _SEGMENT_TYPES, "")
    if not raw_type or segment_type not in _SEGMENT_TYPES:
        raise BenchmarkTranscriptNormalizationError("transcript segment type must be SPEECH or ON_SCREEN_TEXT")
    confidence = _enum(source.get("confidence"), _CONFIDENCE_VALUES, "PARTIAL")
    start = _number(source.get("start_time_sec"))
    end = _number(source.get("end_time_sec"))
    if start is None or end is None or not math.isfinite(start) or not math.isfinite(end):
        raise BenchmarkTranscriptNormalizationError("transcript segment times must be finite numbers")
    if end <= start:
        raise BenchmarkTranscriptNormalizationError("transcript segment end_time_sec must be greater than start_time_sec")
    raw_text = _string(source.get("text"))
    text = _collapse_repeated_text(raw_text)
    text = _dedupe_repeated_sentence_units(text)
    notes = _string(source.get("notes"))
    if text != raw_text and "반복" not in notes:
        notes = _join_note_parts(notes, "반복 발화로 축약")
        if confidence == "OBSERVED":
            confidence = "PARTIAL"
    result = {
        "index": int(_number(source.get("index")) or fallback_index),
        "start_time_sec": float(start),
        "end_time_sec": float(end),
        "type": segment_type,
        "text": text,
        "confidence": confidence,
        "notes": notes,
    }
    for key in (
        "chunk_index",
        "chunk_start_sec",
        "chunk_end_sec",
        "parent_chunk_index",
        "subchunk_index",
        "retry_depth",
        "parent_start_time_sec",
        "parent_end_time_sec",
    ):
        number = _number(source.get(key))
        if number is not None:
            result[key] = (
                int(number)
                if key in {"chunk_index", "parent_chunk_index", "subchunk_index", "retry_depth"}
                else float(number)
            )
    subtitle_role = _lower_enum(source.get("subtitle_role") or source.get("role"), _SUBTITLE_ROLE_VALUES, "unknown")
    if segment_type == "ON_SCREEN_TEXT" or subtitle_role != "unknown":
        result["subtitle_role"] = subtitle_role
        result["is_overlay"] = _bool(source.get("is_overlay"), default=False)
        result["overlay_type"] = _lower_enum(source.get("overlay_type"), _OVERLAY_TYPE_VALUES, "none")
    return result


def _normalize_chunk(chunk: dict[str, Any], fallback_index: int) -> dict[str, Any]:
    source = dict(chunk or {})
    raw_payload = source.get("payload") if isinstance(source.get("payload"), dict) else source
    chunk_index = int(_first_number(source.get("chunk_index"), raw_payload.get("chunk_index")) or fallback_index)
    parent_chunk_index = _first_number(source.get("parent_chunk_index"), raw_payload.get("parent_chunk_index"))
    subchunk_index = _first_number(source.get("subchunk_index"), raw_payload.get("subchunk_index"))
    retry_depth = _first_number(source.get("retry_depth"), raw_payload.get("retry_depth"))
    parent_start = _first_number(source.get("parent_start_time_sec"), raw_payload.get("parent_start_time_sec"))
    parent_end = _first_number(source.get("parent_end_time_sec"), raw_payload.get("parent_end_time_sec"))
    chunk_start = _first_number(
        source.get("start_time_sec"),
        source.get("chunk_start_sec"),
        raw_payload.get("chunk_start_sec"),
    )
    chunk_end = _first_number(source.get("end_time_sec"), source.get("chunk_end_sec"), raw_payload.get("chunk_end_sec"))
    clipped = bool(source.get("clipped") or raw_payload.get("clipped"))
    payload = normalize_benchmark_transcript_payload(raw_payload)
    segments = []
    for segment in payload["segments"]:
        normalized_segment = dict(segment)
        if chunk_start is not None and chunk_end is not None:
            normalized_segment = _offset_local_chunk_segment_if_needed(
                normalized_segment,
                chunk_start=chunk_start,
                chunk_end=chunk_end,
                all_segments=payload["segments"],
                clipped=clipped,
            )
            normalized_segment["chunk_start_sec"] = float(chunk_start)
            normalized_segment["chunk_end_sec"] = float(chunk_end)
        normalized_segment["clipped"] = clipped
        normalized_segment["chunk_index"] = chunk_index
        if parent_chunk_index is not None:
            normalized_segment["parent_chunk_index"] = int(parent_chunk_index)
        if subchunk_index is not None:
            normalized_segment["subchunk_index"] = int(subchunk_index)
        if retry_depth is not None:
            normalized_segment["retry_depth"] = int(retry_depth)
        if parent_start is not None:
            normalized_segment["parent_start_time_sec"] = float(parent_start)
        if parent_end is not None:
            normalized_segment["parent_end_time_sec"] = float(parent_end)
        segments.append(normalized_segment)
    return {
        "chunk_index": chunk_index,
        **({"parent_chunk_index": int(parent_chunk_index)} if parent_chunk_index is not None else {}),
        **({"subchunk_index": int(subchunk_index)} if subchunk_index is not None else {}),
        **({"retry_depth": int(retry_depth)} if retry_depth is not None else {}),
        "chunk_start_sec": chunk_start,
        "chunk_end_sec": chunk_end,
        **({"parent_start_time_sec": float(parent_start)} if parent_start is not None else {}),
        **({"parent_end_time_sec": float(parent_end)} if parent_end is not None else {}),
        "language": payload.get("language"),
        "full_on_screen_text": payload.get("full_on_screen_text") or [],
        "segments": segments,
    }


def _filter_non_owned_replayed_chunk_segments(
    chunks: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    ordered_chunks = sorted(chunks, key=_chunk_sort_key)
    filtered_chunks: list[dict[str, Any]] = []
    previous_covered_end: float | None = None
    dropped_count = 0

    for chunk in ordered_chunks:
        chunk_end = _number(chunk.get("chunk_end_sec"))
        kept_segments = []
        for segment in chunk.get("segments") or []:
            if _is_non_owned_replayed_chunk_segment(segment, previous_covered_end=previous_covered_end):
                dropped_count += 1
                continue
            kept_segments.append(segment)
        filtered_chunk = dict(chunk)
        filtered_chunk["segments"] = kept_segments
        filtered_chunks.append(filtered_chunk)
        if chunk_end is not None:
            previous_covered_end = (
                max(previous_covered_end, chunk_end)
                if previous_covered_end is not None
                else chunk_end
            )

    return filtered_chunks, dropped_count


def _is_non_owned_replayed_chunk_segment(
    segment: dict[str, Any],
    *,
    previous_covered_end: float | None,
) -> bool:
    if not bool(segment.get("clipped")):
        return False
    if previous_covered_end is None:
        return False
    segment_end = _number(segment.get("end_time_sec"))
    if segment_end is None:
        return False
    return segment_end <= previous_covered_end + 0.05


def _chunk_sort_key(chunk: dict[str, Any]) -> tuple[float, int, int, int]:
    chunk_start = _number(chunk.get("chunk_start_sec"))
    chunk_index = int(_number(chunk.get("chunk_index")) or 0)
    parent_chunk_index = int(_number(chunk.get("parent_chunk_index")) or chunk_index)
    subchunk_index = int(_number(chunk.get("subchunk_index")) or 0)
    return (
        float(chunk_start if chunk_start is not None else chunk_index),
        parent_chunk_index,
        subchunk_index,
        chunk_index,
    )


def _offset_local_chunk_segment_if_needed(
    segment: dict[str, Any],
    *,
    chunk_start: float,
    chunk_end: float,
    all_segments: list[dict[str, Any]],
    clipped: bool = False,
) -> dict[str, Any]:
    if chunk_start <= 0:
        return segment
    duration = max(0.0, chunk_end - chunk_start)
    if clipped:
        segment_end = _number(segment.get("end_time_sec")) or 0.0
        if duration > 0 and segment_end > duration + 1.0:
            return segment
        return _offset_chunk_segment(segment, chunk_start)

    max_end = max((_number(item.get("end_time_sec")) or 0.0 for item in all_segments), default=0.0)
    has_global_time = any((_number(item.get("start_time_sec")) or 0.0) >= chunk_start - 0.5 for item in all_segments)
    if has_global_time or max_end > duration + 1.0:
        return segment
    return _offset_chunk_segment(segment, chunk_start)


def _offset_chunk_segment(segment: dict[str, Any], chunk_start: float) -> dict[str, Any]:
    result = dict(segment)
    result["start_time_sec"] = round(float(result["start_time_sec"]) + chunk_start, 3)
    result["end_time_sec"] = round(float(result["end_time_sec"]) + chunk_start, 3)
    return result


def _merge_chunk_segments(segments: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    merged: list[dict[str, Any]] = []
    stats = {"deduped_segment_count": 0, "boundary_merge_count": 0}
    for segment in segments:
        duplicate_index = _find_duplicate_segment_index(merged, segment)
        if duplicate_index is not None:
            merged[duplicate_index] = _merge_duplicate_segments(merged[duplicate_index], segment)
            stats["deduped_segment_count"] += 1
            continue
        if merged and _is_boundary_suffix_replay_fragment(merged[-1], segment):
            stats["deduped_segment_count"] += 1
            continue
        if merged and _is_adjacent_suffix_fragment(merged[-1], segment):
            merged[-1] = _join_adjacent_suffix_fragment(merged[-1], segment)
            stats["boundary_merge_count"] += 1
            continue
        if merged and _should_join_boundary_fragments(merged[-1], segment):
            merged[-1] = _join_boundary_fragments(merged[-1], segment)
            stats["boundary_merge_count"] += 1
            continue
        merged.append(dict(segment))
    return merged, stats


def _find_duplicate_segment_index(segments: list[dict[str, Any]], candidate: dict[str, Any]) -> int | None:
    candidate_start = float(candidate["start_time_sec"])
    for index in range(len(segments) - 1, -1, -1):
        segment = segments[index]
        if candidate_start - float(segment["end_time_sec"]) > _OVERLAP_DUPLICATE_START_TOLERANCE_SEC:
            break
        if _is_duplicate_segment(segment, candidate):
            return index
    return None


def _is_duplicate_segment(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left.get("type") != right.get("type"):
        return False
    if not _time_ranges_are_duplicate_candidates(left, right):
        return False
    left_text = _normalized_compare_text(left.get("text"))
    right_text = _normalized_compare_text(right.get("text"))
    if not left_text or not right_text:
        return False
    return (
        left_text == right_text
        or left_text in right_text
        or right_text in left_text
        or _text_similarity(left_text, right_text) >= _TEXT_SIMILARITY_THRESHOLD
    )


def _time_ranges_are_duplicate_candidates(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_start = float(left["start_time_sec"])
    left_end = float(left["end_time_sec"])
    right_start = float(right["start_time_sec"])
    right_end = float(right["end_time_sec"])
    overlap = max(0.0, min(left_end, right_end) - max(left_start, right_start))
    shortest = max(0.1, min(left_end - left_start, right_end - right_start))
    return (
        overlap / shortest >= _OVERLAP_DUPLICATE_MIN_RATIO
        or abs(left_start - right_start) <= _OVERLAP_DUPLICATE_START_TOLERANCE_SEC
    )


def _merge_duplicate_segments(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    preferred = _preferred_duplicate_segment(left, right)
    result = dict(preferred)
    result["start_time_sec"] = round(min(float(left["start_time_sec"]), float(right["start_time_sec"])), 3)
    result["end_time_sec"] = round(max(float(left["end_time_sec"]), float(right["end_time_sec"])), 3)
    result["confidence"] = _merged_confidence([left, right])
    result["notes"] = _join_note_parts(left.get("notes"), right.get("notes"), "overlap segment 병합")
    return result


def _is_boundary_suffix_replay_fragment(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left.get("type") != "SPEECH" or right.get("type") != "SPEECH":
        return False
    right_duration = float(right["end_time_sec"]) - float(right["start_time_sec"])
    if right_duration <= 0 or right_duration > _BOUNDARY_SUFFIX_FRAGMENT_MAX_SEC:
        return False
    gap = float(right["start_time_sec"]) - float(left["end_time_sec"])
    if gap < -0.1 or gap > _BOUNDARY_SUFFIX_FRAGMENT_MAX_GAP_SEC:
        return False
    left_text = _normalized_compare_text(left.get("text"))
    right_text = _normalized_compare_text(right.get("text"))
    if not left_text or not right_text or len(right_text) > len(left_text):
        return False
    return left_text.endswith(right_text)


def _preferred_duplicate_segment(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    return max(
        [left, right],
        key=lambda item: (
            len(_string(item.get("text"))),
            _confidence_rank(item.get("confidence")),
            _chunk_center_score(item),
            float(item["end_time_sec"]) - float(item["start_time_sec"]),
        ),
    )


def _should_join_boundary_fragments(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left.get("type") != right.get("type"):
        return False
    gap = float(right["start_time_sec"]) - float(left["end_time_sec"])
    if gap < 0 or gap > _BOUNDARY_JOIN_MAX_GAP_SEC:
        return False
    if _is_duplicate_segment(left, right):
        return False
    if _ends_context_sentence(_string(left.get("text"))):
        return False
    if not (_near_chunk_end(left) and _near_chunk_start(right)):
        return False
    combined = f"{_string(left.get('text'))} {_string(right.get('text'))}".strip()
    return 0 < len(combined) <= 220


def _join_boundary_fragments(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    result = dict(left)
    result["end_time_sec"] = round(max(float(left["end_time_sec"]), float(right["end_time_sec"])), 3)
    result["text"] = f"{_string(left.get('text'))} {_string(right.get('text'))}".strip()
    result["confidence"] = "PARTIAL"
    result["notes"] = _join_note_parts(left.get("notes"), right.get("notes"), "merged_boundary_fragment")
    return result


def _join_adjacent_suffix_fragment(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    result = dict(left)
    result["end_time_sec"] = round(max(float(left["end_time_sec"]), float(right["end_time_sec"])), 3)
    result["text"] = f"{_string(left.get('text')).rstrip()}{_string(right.get('text')).lstrip()}".strip()
    result["confidence"] = _merged_confidence([left, right])
    result["notes"] = _join_note_parts(left.get("notes"), right.get("notes"), "청크 경계 어미 조각 병합")
    return result


def _build_coverage_report(
    *,
    normalized_chunks: list[dict[str, Any]],
    raw_segment_count: int,
    merged_segment_count: int,
    merge_stats: dict[str, int],
    failed_chunks: list[dict[str, Any]],
    duration_sec: float | None,
    replayed_non_owned_segment_count: int = 0,
) -> dict[str, Any]:
    return {
        "chunk_count": len(normalized_chunks) + len(failed_chunks),
        "successful_chunk_count": len(normalized_chunks),
        "failed_chunk_count": len(failed_chunks),
        "raw_segment_count": raw_segment_count,
        "merged_segment_count": merged_segment_count,
        "deduped_segment_count": int(merge_stats.get("deduped_segment_count") or 0),
        "boundary_merge_count": int(merge_stats.get("boundary_merge_count") or 0),
        "replayed_non_owned_segment_count": replayed_non_owned_segment_count,
        "low_confidence_count": sum(
            1
            for chunk in normalized_chunks
            for segment in chunk["segments"]
            if segment.get("confidence") != "OBSERVED"
        ),
        "duration_sec": duration_sec,
        "uncovered_ranges": [
            {
                "start_time_sec": item.get("start_time_sec"),
                "end_time_sec": item.get("end_time_sec"),
                "reason": item.get("status") or "failed",
            }
            for item in failed_chunks
        ],
    }


def _near_chunk_start(segment: dict[str, Any]) -> bool:
    chunk_start = _number(segment.get("chunk_start_sec"))
    if chunk_start is None:
        return False
    return float(segment["start_time_sec"]) - chunk_start <= _boundary_near_edge_sec()


def _near_chunk_end(segment: dict[str, Any]) -> bool:
    chunk_end = _number(segment.get("chunk_end_sec"))
    if chunk_end is None:
        return False
    return chunk_end - float(segment["end_time_sec"]) <= _boundary_near_edge_sec()


def _boundary_near_edge_sec() -> float:
    overlap = float(settings.benchmark_transcript_extraction_chunk_overlap_seconds or 0.0)
    return min(1.0, max(0.5, overlap + 0.25))


def _chunk_center_score(segment: dict[str, Any]) -> float:
    chunk_start = _number(segment.get("chunk_start_sec"))
    chunk_end = _number(segment.get("chunk_end_sec"))
    if chunk_start is None or chunk_end is None or chunk_end <= chunk_start:
        return 0.0
    return min(float(segment["start_time_sec"]) - chunk_start, chunk_end - float(segment["end_time_sec"]))


def _confidence_rank(value: Any) -> int:
    return {"UNAVAILABLE": 0, "PARTIAL": 1, "OBSERVED": 2}.get(_enum(value, _CONFIDENCE_VALUES, "UNAVAILABLE"), 0)


def _normalized_compare_text(value: Any) -> str:
    text = _string(value).lower()
    text = text.replace("천만원", "1000만원").replace("천만 원", "1000만 원").replace("천만", "1000만")
    return re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)


def _text_similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if len(left) < 3 or len(right) < 3:
        return 1.0 if left == right else 0.0
    left_grams = _ngrams(left, 3)
    right_grams = _ngrams(right, 3)
    if not left_grams or not right_grams:
        return 0.0
    return len(left_grams & right_grams) / len(left_grams | right_grams)


def _ngrams(value: str, size: int) -> set[str]:
    return {value[index : index + size] for index in range(0, max(0, len(value) - size + 1))}


def _first_non_empty(values: Any) -> str:
    for value in values:
        text = _string(value)
        if text:
            return text
    return ""


def _first_number(*values: Any) -> float | None:
    for value in values:
        number = _number(value)
        if number is not None:
            return number
    return None


def _clip_text(value: Any, limit: int) -> str:
    text = _string(value)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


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
            and 0 <= gap <= 0.25
        ):
            previous["end_time_sec"] = max(float(previous["end_time_sec"]), float(segment["end_time_sec"]))
            previous["confidence"] = _merged_confidence([previous, segment])
            previous["notes"] = _join_note_parts(previous.get("notes"), segment.get("notes"), "반복 segment 병합")
            continue
        merged.append(segment)
    for index, segment in enumerate(merged, 1):
        segment["index"] = index
    return merged


def _merge_adjacent_prefix_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for segment in segments:
        if not merged:
            merged.append(segment)
            continue
        previous = merged[-1]
        if _is_adjacent_prefix_segment(previous, segment):
            preferred = _preferred_duplicate_segment(previous, segment)
            result = dict(preferred)
            result["start_time_sec"] = round(
                min(float(previous["start_time_sec"]), float(segment["start_time_sec"])),
                3,
            )
            result["end_time_sec"] = round(
                max(float(previous["end_time_sec"]), float(segment["end_time_sec"])),
                3,
            )
            result["confidence"] = _merged_confidence([previous, segment])
            result["notes"] = _join_note_parts(previous.get("notes"), segment.get("notes"), "앞부분 segment 병합")
            merged[-1] = result
            continue
        merged.append(segment)
    for index, segment in enumerate(merged, 1):
        segment["index"] = index
    return merged


def _is_adjacent_prefix_segment(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left.get("type") != right.get("type"):
        return False
    gap = float(right["start_time_sec"]) - float(left["end_time_sec"])
    if gap < -0.1 or gap > _API_SCENE_GAP_BREAK_SEC:
        return False
    left_text = _normalized_compare_text(left.get("text"))
    right_text = _normalized_compare_text(right.get("text"))
    if len(left_text) < 8 or len(right_text) < 8 or left_text == right_text:
        return False
    shorter, longer = (
        (left_text, right_text)
        if len(left_text) <= len(right_text)
        else (right_text, left_text)
    )
    return longer.startswith(shorter) and len(shorter) / max(len(longer), 1) <= 0.85


def _merge_adjacent_overlapping_text_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for segment in segments:
        if not merged:
            merged.append(segment)
            continue
        previous = merged[-1]
        if _is_adjacent_suffix_fragment(previous, segment):
            merged[-1] = _join_adjacent_suffix_fragment(previous, segment)
            continue
        overlap_words = _adjacent_overlap_word_count(previous, segment)
        if overlap_words > 0:
            result = dict(previous)
            right_tail = " ".join(_string(segment.get("text")).split()[overlap_words:]).strip()
            if right_tail:
                result["text"] = f"{_string(previous.get('text'))} {right_tail}".strip()
            result["end_time_sec"] = round(max(float(previous["end_time_sec"]), float(segment["end_time_sec"])), 3)
            result["confidence"] = _merged_confidence([previous, segment])
            result["notes"] = _join_note_parts(previous.get("notes"), segment.get("notes"), "겹친 문장 구간 병합")
            merged[-1] = result
            continue
        contained_overlap_words = _contained_prefix_overlap_word_count(previous, segment)
        if contained_overlap_words > 0:
            result = dict(previous)
            previous_text = _string(previous.get("text"))
            right_words = _string(segment.get("text")).split()
            right_tail = " ".join(right_words[contained_overlap_words:]).strip()
            if right_tail and _normalized_compare_text(right_tail) not in _normalized_compare_text(previous_text):
                result["text"] = f"{previous_text} {right_tail}".strip()
            result["end_time_sec"] = round(max(float(previous["end_time_sec"]), float(segment["end_time_sec"])), 3)
            result["confidence"] = _merged_confidence([previous, segment])
            result["notes"] = _join_note_parts(previous.get("notes"), segment.get("notes"), "포함된 문장 구간 병합")
            merged[-1] = result
            continue
        if _right_contains_previous_text(previous, segment):
            result = dict(segment)
            result["start_time_sec"] = round(
                min(float(previous["start_time_sec"]), float(segment["start_time_sec"])),
                3,
            )
            result["end_time_sec"] = round(max(float(previous["end_time_sec"]), float(segment["end_time_sec"])), 3)
            result["confidence"] = _merged_confidence([previous, segment])
            result["notes"] = _join_note_parts(previous.get("notes"), segment.get("notes"), "포함된 이전 문장 병합")
            merged[-1] = result
            continue
        merged.append(segment)
    for index, segment in enumerate(merged, 1):
        segment["index"] = index
    return merged


def _is_adjacent_suffix_fragment(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left.get("type") != right.get("type") or left.get("type") != "SPEECH":
        return False
    gap = float(right["start_time_sec"]) - float(left["end_time_sec"])
    if gap < -0.05 or gap > 0.35:
        return False
    left_text = _string(left.get("text")).strip()
    right_text = _string(right.get("text")).strip()
    if not left_text or not right_text or " " in right_text:
        return False
    if _ends_context_sentence(left_text):
        return False
    if len(right_text) > 8:
        return False
    return right_text.startswith(("습니다", "니다", "세요", "어요", "아요", "요", "다", "죠"))


def _adjacent_overlap_word_count(left: dict[str, Any], right: dict[str, Any]) -> int:
    if left.get("type") != right.get("type"):
        return 0
    gap = float(right["start_time_sec"]) - float(left["end_time_sec"])
    if gap < -0.1 or gap > _ADJACENT_TEXT_OVERLAP_MAX_GAP_SEC:
        return 0
    left_words = _string(left.get("text")).split()
    right_words = _string(right.get("text")).split()
    max_words = min(len(left_words), len(right_words))
    for word_count in range(max_words, _ADJACENT_TEXT_OVERLAP_MIN_WORDS - 1, -1):
        left_suffix = _normalized_compare_text(" ".join(left_words[-word_count:]))
        right_prefix = _normalized_compare_text(" ".join(right_words[:word_count]))
        if not left_suffix or not right_prefix:
            continue
        if left_suffix == right_prefix:
            return word_count
        if _text_similarity(left_suffix, right_prefix) >= _ADJACENT_TEXT_OVERLAP_MIN_SIMILARITY:
            return word_count
    return 0


def _contained_prefix_overlap_word_count(left: dict[str, Any], right: dict[str, Any]) -> int:
    if left.get("type") != right.get("type"):
        return 0
    gap = float(right["start_time_sec"]) - float(left["end_time_sec"])
    if gap < -0.1 or gap > _ADJACENT_TEXT_OVERLAP_MAX_GAP_SEC:
        return 0
    left_text = _normalized_compare_text(left.get("text"))
    right_words = _string(right.get("text")).split()
    for word_count in range(len(right_words), _ADJACENT_TEXT_OVERLAP_MIN_WORDS - 1, -1):
        right_prefix = _normalized_compare_text(" ".join(right_words[:word_count]))
        if right_prefix and right_prefix in left_text:
            return word_count
    return 0


def _right_contains_previous_text(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left.get("type") != right.get("type"):
        return False
    gap = float(right["start_time_sec"]) - float(left["end_time_sec"])
    if gap < -0.1 or gap > _ADJACENT_TEXT_OVERLAP_MAX_GAP_SEC:
        return False
    left_words = _string(left.get("text")).split()
    if len(left_words) < _ADJACENT_TEXT_OVERLAP_MIN_WORDS:
        return False
    left_text = _normalized_compare_text(left.get("text"))
    right_text = _normalized_compare_text(right.get("text"))
    if not left_text or not right_text or left_text == right_text:
        return False
    return left_text in right_text


def _collapse_repeated_text(value: str) -> str:
    text = _collapse_character_repetition(" ".join(_string(value).split()))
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
            if (
                repeat_count >= _REPETITION_MIN_REPEAT_COUNT
                and repeat_count * ngram_size > best_repeat_count * best_ngram_size
            ):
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


def _dedupe_repeated_sentence_units(value: str) -> str:
    text = _string(value)
    if not text:
        return ""
    parts = [part.strip() for part in re.split(r"(?<=[.!?。！？])\s+", text) if part.strip()]
    if len(parts) < 2:
        return text

    result: list[str] = []
    seen: list[str] = []
    changed = False
    for part in parts:
        normalized = _normalized_compare_text(part)
        if normalized and any(
            normalized == previous or _text_similarity(normalized, previous) >= 0.9
            for previous in seen
        ):
            changed = True
            continue
        result.append(part)
        if normalized:
            seen.append(normalized)
    return " ".join(result).strip() if changed else text


def _collapse_character_repetition(value: str) -> str:
    text = _string(value)
    if not text:
        return ""

    def replace(match: re.Match[str]) -> str:
        repeated = match.group(0)
        return repeated[:5] + "..."

    return re.sub(r"([가-힣ㅋㅎㅠㅜA-Za-z0-9])\1{5,}", replace, text)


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


def _lower_enum(value: Any, allowed: set[str], default: str) -> str:
    normalized = _string(value).lower().replace("-", "_").replace(" ", "_")
    return normalized if normalized in allowed else default


def _bool(value: Any, *, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    normalized = _string(value).lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n"}:
        return False
    return default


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


def _join_texts_preserving_repeats(values: Any, *, separator: str) -> str:
    return separator.join(_string(value) for value in values if _string(value)).strip()


def _format_time_range(start: float, end: float) -> str:
    return f"{_format_timestamp(start)} - {_format_timestamp(end)}"


def _format_timestamp(value: float) -> str:
    total_seconds = max(0, int(round(value)))
    minutes = total_seconds // 60
    seconds = total_seconds % 60
    return f"{minutes:02d}:{seconds:02d}"
