from __future__ import annotations

from collections import Counter
from typing import Any


def validate_unit_coverage(
    *,
    route: str,
    scenes: list[dict[str, Any]],
    sentence_units: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    normalized_route = _route(route)
    primary_field = "display" if normalized_route == "subtitle_dominant" else "spoken"
    sentence_key = f"{primary_field}_sentence_ids"
    expected = list(sentence_units.get(primary_field) or [])
    assigned_ids = [
        str(sentence_id)
        for scene in scenes
        for sentence_id in (scene.get(sentence_key) or [])
        if str(sentence_id).strip()
    ]
    counts = Counter(assigned_ids)
    unassigned = [
        _unassigned_sentence(primary_field, sentence, scenes)
        for sentence in expected
        if counts.get(str(sentence.get("sentence_id")), 0) == 0
        and not _is_ignorable_sentence(sentence, field=primary_field)
    ]
    duplicates = [
        {
            "field": primary_field,
            "sentence_id": sentence_id,
            "reason": "duplicate_sentence_assignment",
            "use_count": count,
        }
        for sentence_id, count in counts.items()
        if count > 1
    ]
    return {
        "route": normalized_route,
        "primary_field": primary_field,
        "unassigned_sentences": unassigned,
        "duplicate_sentences": duplicates,
        "has_failures": bool(unassigned or duplicates),
    }


def build_sentence_assignment_retry_input(
    *,
    route: str,
    primary_field: str,
    scenes: list[dict[str, Any]],
    sentence_units: dict[str, list[dict[str, Any]]],
    unassigned_sentences: list[dict[str, Any]],
) -> dict[str, Any]:
    candidate_numbers = sorted(
        {
            int(number)
            for item in unassigned_sentences
            for number in item.get("candidate_scene_numbers", [])
            if _number(number) is not None
        }
    )
    sentence_key = f"{primary_field}_sentence_ids"
    sentence_by_id = {
        str(sentence.get("sentence_id")): sentence
        for sentence in sentence_units.get(primary_field, [])
    }
    candidate_scenes = []
    for scene in scenes:
        scene_number = _int(scene.get("scene_number"))
        if scene_number is None or scene_number not in candidate_numbers:
            continue
        candidate_scenes.append(
            {
                "scene_number": scene_number,
                "time_range": scene.get("time_range"),
                "start_time_sec": scene.get("start_time_sec"),
                "end_time_sec": scene.get("end_time_sec"),
                "current_sentences": [
                    {
                        "sentence_id": str(sentence_id),
                        "text": str(sentence_by_id.get(str(sentence_id), {}).get("text") or ""),
                    }
                    for sentence_id in scene.get(sentence_key, [])
                ],
            }
        )
    return {
        "route": _route(route),
        "primary_field": primary_field,
        "candidate_scenes": candidate_scenes,
        "unassigned_sentences": list(unassigned_sentences),
        "rules": [
            "Use every provided current and unassigned sentence or phrase unless it is explicitly marked ignored.",
            "A scene may contain multiple sentences or phrases.",
            "Each sentence_id must appear at most once in the returned assignment.",
            "Prefer scene boundaries at sentence boundaries.",
            "Keep each scene around 10 seconds unless the original scene range already differs.",
        ],
    }


def _unassigned_sentence(
    field: str,
    sentence: dict[str, Any],
    scenes: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "field": field,
        "sentence_id": str(sentence.get("sentence_id") or ""),
        "unit_ids": list(sentence.get("unit_ids") or []),
        "text": str(sentence.get("text") or ""),
        "start_time_sec": sentence.get("start_time_sec"),
        "end_time_sec": sentence.get("end_time_sec"),
        "candidate_scene_numbers": _candidate_scene_numbers(sentence, scenes),
        "primary_scene_number": None,
    }


def _candidate_scene_numbers(sentence: dict[str, Any], scenes: list[dict[str, Any]]) -> list[int]:
    start = _number(sentence.get("start_time_sec"))
    end = _number(sentence.get("end_time_sec"))
    if start is None or end is None:
        return _fallback_scene_numbers(scenes)
    candidates: list[int] = []
    for scene in scenes:
        scene_number = _int(scene.get("scene_number"))
        scene_start = _number(scene.get("start_time_sec"))
        scene_end = _number(scene.get("end_time_sec"))
        if scene_number is None or scene_start is None or scene_end is None:
            continue
        overlaps = min(end, scene_end) >= max(start, scene_start)
        near = abs(start - scene_end) <= 3.0 or abs(end - scene_start) <= 3.0
        if overlaps or near:
            candidates.append(scene_number)
    return candidates or _fallback_scene_numbers(scenes)


def _fallback_scene_numbers(scenes: list[dict[str, Any]]) -> list[int]:
    return [
        scene_number
        for scene in scenes
        if (scene_number := _int(scene.get("scene_number"))) is not None
    ][:3]


def _is_ignorable_sentence(sentence: dict[str, Any], *, field: str) -> bool:
    if field != "display":
        return False
    units = sentence.get("units") or []
    return bool(units) and all(bool(unit.get("is_overlay")) for unit in units)


def _route(value: str) -> str:
    route = str(value or "").strip().lower()
    return route or "mixed_narration_subtitle"


def _int(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
