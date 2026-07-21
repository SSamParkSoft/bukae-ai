from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from src.platform.benchmark.transcript_extraction import (
    BenchmarkTranscriptNormalizationError,
    normalize_benchmark_transcript_payload,
)


SCRIPT_TRACKS_VERSION = "benchmark_script_tracks.v1"
_NARRATION_GROUP_MAX_GAP_SEC = 0.8
_SCREEN_TEXT_GROUP_MAX_GAP_SEC = 1.25
_CONFIDENCE_RANK = {"UNAVAILABLE": 0, "PARTIAL": 1, "OBSERVED": 2}


class BenchmarkScriptTrackValidationError(ValueError):
    """Raised when canonical transcript units cannot be owned exactly once."""


@dataclass(frozen=True)
class ScriptTrackValidationResult:
    passed: bool
    issues: tuple[str, ...] = ()
    missing_unit_ids: tuple[str, ...] = ()
    duplicate_unit_ids: tuple[str, ...] = ()
    unknown_unit_ids: tuple[str, ...] = ()


def build_benchmark_script_tracks(
    transcript_payload: dict[str, Any] | None,
    *,
    source_duration_sec: float | None = None,
) -> dict[str, Any]:
    try:
        transcript = normalize_benchmark_transcript_payload(transcript_payload)
    except BenchmarkTranscriptNormalizationError as exc:
        raise BenchmarkScriptTrackValidationError(str(exc)) from exc
    if source_duration_sec is not None:
        transcript = {**transcript, "source_duration_sec": float(source_duration_sec)}
    coverage_report = dict(transcript.get("coverage_report") or {})
    if coverage_report.get("uncovered_ranges"):
        raise BenchmarkScriptTrackValidationError(
            "benchmark transcript has uncovered ranges; script tracks cannot report partial success"
        )

    units = build_canonical_script_units(transcript.get("segments") or [])
    tracks = {
        "version": SCRIPT_TRACKS_VERSION,
        "transcript_mode": str(transcript.get("pipeline_route") or "subtitle_dominant"),
        "fixed_overlays": _build_fixed_overlays(units),
        "narration_segments": _build_narration_segments(units),
        "screen_text_events": _build_screen_text_events(units),
    }
    validate_benchmark_script_tracks(tracks, transcript)
    return tracks


def validate_benchmark_script_tracks(
    tracks: dict[str, Any],
    transcript_payload: dict[str, Any] | None,
) -> ScriptTrackValidationResult:
    try:
        transcript = normalize_benchmark_transcript_payload(transcript_payload)
    except BenchmarkTranscriptNormalizationError as exc:
        raise BenchmarkScriptTrackValidationError(str(exc)) from exc
    coverage_report = dict(transcript.get("coverage_report") or {})
    units = build_canonical_script_units(transcript.get("segments") or [])
    expected = {unit["unit_id"]: unit for unit in units}
    owners: dict[str, list[str]] = {}
    issues: list[str] = []

    if not isinstance(tracks, dict) or tracks.get("version") != SCRIPT_TRACKS_VERSION:
        issues.append(f"version must be {SCRIPT_TRACKS_VERSION}")
    if coverage_report.get("uncovered_ranges"):
        issues.append("coverage_report.uncovered_ranges must be empty")

    for track_name, items in (
        ("fixed_overlays", tracks.get("fixed_overlays") if isinstance(tracks, dict) else None),
        ("narration_segments", tracks.get("narration_segments") if isinstance(tracks, dict) else None),
        ("screen_text_events", tracks.get("screen_text_events") if isinstance(tracks, dict) else None),
    ):
        if not isinstance(items, list):
            issues.append(f"{track_name} must be a list")
            continue
        for item in items:
            if not isinstance(item, dict):
                issues.append(f"{track_name} items must be objects")
                continue
            source_ids = item.get("source_unit_ids")
            if not isinstance(source_ids, list) or not source_ids:
                issues.append(f"{track_name} items require source_unit_ids")
                continue
            owner_id = str(item.get("id") or track_name)
            text = _text(item.get("text"))
            if not text:
                issues.append(f"{track_name} items require text")
            for source_id_value in source_ids:
                source_id = str(source_id_value)
                owners.setdefault(source_id, []).append(owner_id)
                if source_id not in expected:
                    issues.append(f"unknown source unit id: {source_id}")
                    continue
                if expected[source_id]["type"] == "SPEECH" and track_name != "narration_segments":
                    issues.append(f"speech unit owned by {track_name}: {source_id}")
                if expected[source_id]["type"] == "ON_SCREEN_TEXT" and track_name == "narration_segments":
                    issues.append(f"screen-text unit owned by narration: {source_id}")
                if text and _normalize_compare_text(expected[source_id]["text"]) not in _normalize_compare_text(text):
                    issues.append(f"source text is not traceable: {source_id}")

    duplicate_unit_ids = tuple(sorted(source_id for source_id, owner_ids in owners.items() if len(owner_ids) > 1))
    if duplicate_unit_ids:
        issues.append(f"duplicate source unit ownership: {', '.join(duplicate_unit_ids)}")
    unknown_unit_ids = tuple(sorted(source_id for source_id in owners if source_id not in expected))
    missing_unit_ids = tuple(sorted(source_id for source_id in expected if source_id not in owners))
    if missing_unit_ids:
        issues.append(f"missing source unit ownership: {', '.join(missing_unit_ids)}")

    result = ScriptTrackValidationResult(
        passed=not issues,
        issues=tuple(issues),
        missing_unit_ids=missing_unit_ids,
        duplicate_unit_ids=duplicate_unit_ids,
        unknown_unit_ids=unknown_unit_ids,
    )
    if not result.passed:
        raise BenchmarkScriptTrackValidationError("; ".join(result.issues))
    return result


def build_canonical_script_units(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counters = {"SPEECH": 0, "ON_SCREEN_TEXT": 0}
    units: list[dict[str, Any]] = []
    for segment in segments:
        if not isinstance(segment, dict):
            raise BenchmarkScriptTrackValidationError("canonical transcript segments must be objects")
        segment_type = str(segment.get("type") or "").upper()
        if segment_type not in counters:
            raise BenchmarkScriptTrackValidationError(
                "canonical transcript segment type must be SPEECH or ON_SCREEN_TEXT"
            )
        start = segment.get("start_time_sec")
        end = segment.get("end_time_sec")
        try:
            start_value = float(start)
            end_value = float(end)
        except (TypeError, ValueError) as exc:
            raise BenchmarkScriptTrackValidationError("canonical transcript times must be finite numbers") from exc
        if not math.isfinite(start_value) or not math.isfinite(end_value):
            raise BenchmarkScriptTrackValidationError("canonical transcript times must be finite numbers")
        if end_value <= start_value:
            raise BenchmarkScriptTrackValidationError(
                "canonical transcript end_time_sec must be greater than start_time_sec"
            )
    for segment in sorted(
        (segment for segment in segments if isinstance(segment, dict)),
        key=lambda item: (float(item.get("start_time_sec") or 0.0), float(item.get("end_time_sec") or 0.0), int(item.get("index") or 0)),
    ):
        segment_type = str(segment.get("type") or "").upper()
        if segment_type not in counters or not _text(segment.get("text")):
            continue
        counters[segment_type] += 1
        units.append(
            {
                **dict(segment),
                "unit_id": f"{'s' if segment_type == 'SPEECH' else 'd'}_{counters[segment_type]:03d}",
                "type": segment_type,
                "start_time_sec": float(segment.get("start_time_sec") or 0.0),
                "end_time_sec": float(segment.get("end_time_sec") or 0.0),
                "text": _text(segment.get("text")),
                "confidence": _confidence(segment.get("confidence")),
            }
        )
    return units


def _build_fixed_overlays(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for unit in units:
        if unit["type"] != "ON_SCREEN_TEXT" or unit.get("overlay_scope") != "global_overlay":
            continue
        grouped.setdefault(_normalize_compare_text(unit["text"]), []).append(unit)

    overlays: list[dict[str, Any]] = []
    for index, group in enumerate(grouped.values(), start=1):
        starts = [round(float(unit["start_time_sec"]), 3) for unit in group]
        overlays.append(
            {
                "id": f"overlay_{index:03d}",
                "type": _overlay_type(group[0]),
                "text": group[0]["text"],
                "first_seen_sec": min(starts),
                "appearance_start_secs": starts,
                "source_unit_ids": [unit["unit_id"] for unit in group],
            }
        )
    return overlays


def _build_narration_segments(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    speech_units = [unit for unit in units if unit["type"] == "SPEECH"]
    groups = _group_adjacent_units(speech_units, max_gap_sec=_NARRATION_GROUP_MAX_GAP_SEC)
    return [_track_segment("narration", index, group) for index, group in enumerate(groups, start=1)]


def _build_screen_text_events(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    display_units = [
        unit
        for unit in units
        if unit["type"] == "ON_SCREEN_TEXT" and unit.get("overlay_scope") != "global_overlay"
    ]
    events: list[list[dict[str, Any]]] = []
    for unit in display_units:
        if not events:
            events.append([unit])
            continue
        previous_group = events[-1]
        previous = previous_group[-1]
        gap = float(unit["start_time_sec"]) - float(previous["end_time_sec"])
        previous_text = _text(previous_group[-1]["text"])
        normalized_previous = _normalize_compare_text(previous_text)
        normalized_current = _normalize_compare_text(unit["text"])
        cumulative = (
            gap <= _SCREEN_TEXT_GROUP_MAX_GAP_SEC
            and normalized_current.startswith(normalized_previous)
            and len(normalized_current) >= len(normalized_previous)
        )
        if cumulative or (gap <= _SCREEN_TEXT_GROUP_MAX_GAP_SEC and normalized_current == normalized_previous):
            previous_group.append(unit)
        else:
            events.append([unit])
    return [_track_segment("screen_text", index, group) for index, group in enumerate(events, start=1)]


def _group_adjacent_units(units: list[dict[str, Any]], *, max_gap_sec: float) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    for unit in units:
        if not groups:
            groups.append([unit])
            continue
        previous = groups[-1][-1]
        gap = float(unit["start_time_sec"]) - float(previous["end_time_sec"])
        if gap <= max_gap_sec:
            groups[-1].append(unit)
        else:
            groups.append([unit])
    return groups


def _track_segment(prefix: str, index: int, group: list[dict[str, Any]]) -> dict[str, Any]:
    text = group[-1]["text"] if prefix == "screen_text" else " ".join(unit["text"] for unit in group)
    return {
        "id": f"{prefix}_{index:03d}",
        "start_time_sec": round(min(float(unit["start_time_sec"]) for unit in group), 3),
        "end_time_sec": round(max(float(unit["end_time_sec"]) for unit in group), 3),
        "text": text,
        "source_unit_ids": [unit["unit_id"] for unit in group],
        "confidence": _lowest_confidence(group),
    }


def _lowest_confidence(units: list[dict[str, Any]]) -> str:
    return min((str(unit.get("confidence") or "UNAVAILABLE") for unit in units), key=lambda value: _CONFIDENCE_RANK.get(value, 0))


def _overlay_type(unit: dict[str, Any]) -> str:
    role = str(unit.get("subtitle_role") or "").lower()
    if role == "brand_or_source":
        return "BRAND"
    if role == "persistent_title":
        return "TITLE"
    if role == "cta_or_ui":
        return "CTA"
    value = str(unit.get("overlay_type") or role or "unknown").strip().upper()
    return value if value and value != "NONE" else "UNKNOWN"


def _normalize_compare_text(value: Any) -> str:
    return "".join(str(value or "").lower().split())


def _text(value: Any) -> str:
    return str(value or "").strip()


def _confidence(value: Any) -> str:
    normalized = str(value or "PARTIAL").strip().upper()
    return normalized if normalized in _CONFIDENCE_RANK else "PARTIAL"
