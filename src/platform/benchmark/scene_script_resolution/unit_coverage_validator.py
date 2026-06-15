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


def build_display_unit_assignment_retry_input(
    *,
    route: str,
    scenes: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
    display_sentence_units: list[dict[str, Any]],
    coverage: dict[str, Any],
) -> dict[str, Any]:
    affected_numbers = sorted(
        {
            int(number)
            for item in list(coverage.get("missing_units") or []) + list(coverage.get("duplicate_units") or [])
            for number in list(item.get("candidate_scene_numbers") or []) + list(item.get("scene_numbers") or [])
            if _number(number) is not None
        }
    )
    if not affected_numbers:
        affected_numbers = _fallback_scene_numbers(scenes)
    unit_by_id = {
        _text(unit.get("unit_id")): unit
        for unit in display_units
        if _text(unit.get("unit_id"))
    }
    sentence_by_unit_id = _display_sentence_by_unit_id(display_sentence_units)
    candidate_scenes = []
    for scene in scenes:
        scene_number = _int(scene.get("scene_number"))
        if scene_number is None or scene_number not in affected_numbers:
            continue
        current_unit_ids = [_text(unit_id) for unit_id in scene.get("display_unit_ids") or [] if _text(unit_id)]
        candidate_scenes.append(
            {
                "scene_number": scene_number,
                "time_range": scene.get("time_range"),
                "start_time_sec": scene.get("start_time_sec"),
                "end_time_sec": scene.get("end_time_sec"),
                "spoken_transcript": _text(scene.get("spoken_transcript")),
                "current_display_script": _text(scene.get("display_script")),
                "current_display_unit_ids": current_unit_ids,
                "current_display_units": [
                    _compact_display_unit(unit_by_id.get(unit_id) or {"unit_id": unit_id})
                    for unit_id in current_unit_ids
                ],
            }
        )
    relevant_unit_ids = _dedupe(
        [
            _text(item.get("unit_id"))
            for item in list(coverage.get("missing_units") or []) + list(coverage.get("duplicate_units") or [])
            if _text(item.get("unit_id"))
        ]
        + [
            unit_id
            for scene in candidate_scenes
            for unit_id in scene.get("current_display_unit_ids") or []
        ]
    )
    return {
        "route": _route(route),
        "primary_field": "display",
        "candidate_scenes": candidate_scenes,
        "missing_units": list(coverage.get("missing_units") or []),
        "duplicate_units": list(coverage.get("duplicate_units") or []),
        "display_units": [
            {
                **_compact_display_unit(unit_by_id.get(unit_id) or {"unit_id": unit_id}),
                "sentence_id": _text(sentence_by_unit_id.get(unit_id, {}).get("sentence_id")),
                "sentence_text": _text(sentence_by_unit_id.get(unit_id, {}).get("text")),
            }
            for unit_id in relevant_unit_ids
        ],
        "rules": [
            "Assign display_unit_ids by scene. The LLM decides scene assignment; server only validates ids.",
            "Use only provided d_### unit ids. Do not invent text or ids.",
            "Each non-overlay display_unit_id must appear in exactly one returned scene.",
            "A scene may contain many display units and many display sentences.",
            "Use spoken_transcript, current_display_units, unit timing, and candidate scene ranges as references.",
            "Do not move a long unrelated display sequence into the first short scene just to satisfy coverage.",
            "Return display_unit_ids for every changed candidate scene.",
        ],
    }


def validate_display_unit_coverage(
    *,
    route: str,
    scenes: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
    display_sentence_units: list[dict[str, Any]],
) -> dict[str, Any]:
    expected_units = [
        unit
        for unit in display_units
        if _text(unit.get("unit_id")) and _text(unit.get("text")) and not bool(unit.get("is_overlay"))
    ]
    assigned = [
        {
            "unit_id": _text(unit_id),
            "scene_number": _int(scene.get("scene_number")),
        }
        for scene in scenes
        for unit_id in (scene.get("display_unit_ids") or [])
        if _text(unit_id)
    ]
    counts = Counter(item["unit_id"] for item in assigned)
    sentence_by_unit_id = _display_sentence_by_unit_id(display_sentence_units)

    missing_units = []
    for unit in expected_units:
        unit_id = _text(unit.get("unit_id"))
        if counts.get(unit_id, 0) > 0:
            continue
        sentence = sentence_by_unit_id.get(unit_id) or {}
        candidates = _candidate_scene_numbers(sentence or unit, scenes)
        missing_units.append(
            {
                "field": "display",
                "unit_id": unit_id,
                "text": _text(unit.get("text")),
                "start_time_sec": unit.get("start_time_sec"),
                "end_time_sec": unit.get("end_time_sec"),
                "sentence_id": _text(sentence.get("sentence_id")),
                "sentence_text": _text(sentence.get("text")),
                "sentence_unit_ids": list(sentence.get("unit_ids") or []),
                "candidate_scene_numbers": candidates,
                "reason": "missing_display_unit_assignment",
            }
        )

    duplicates = []
    for unit_id, count in counts.items():
        if count <= 1:
            continue
        duplicates.append(
            {
                "field": "display",
                "unit_id": unit_id,
                "reason": "duplicate_display_unit_assignment",
                "use_count": count,
                "scene_numbers": [
                    item["scene_number"]
                    for item in assigned
                    if item["unit_id"] == unit_id and item["scene_number"] is not None
                ],
            }
        )

    affected_scene_numbers = sorted(
        {
            int(number)
            for item in missing_units
            for number in item.get("candidate_scene_numbers", [])
            if _number(number) is not None
        }
        | {
            int(number)
            for item in duplicates
            for number in item.get("scene_numbers", [])
            if _number(number) is not None
        }
    )
    return {
        "route": _route(route),
        "primary_field": "display",
        "missing_units": missing_units,
        "duplicate_units": duplicates,
        "affected_scene_numbers": affected_scene_numbers,
        "has_failures": bool(missing_units or duplicates),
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


def _display_sentence_by_unit_id(sentences: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for sentence in sentences:
        if not isinstance(sentence, dict):
            continue
        for unit_id in sentence.get("unit_ids") or []:
            normalized = _text(unit_id)
            if normalized:
                result[normalized] = sentence
    return result


def _compact_display_unit(unit: dict[str, Any]) -> dict[str, Any]:
    return {
        "unit_id": _text(unit.get("unit_id")),
        "text": _text(unit.get("text")),
        "start_time_sec": unit.get("start_time_sec"),
        "end_time_sec": unit.get("end_time_sec"),
        "is_overlay": bool(unit.get("is_overlay")),
    }


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = _text(value)
        if not normalized or normalized in seen:
            continue
        result.append(normalized)
        seen.add(normalized)
    return result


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


def _text(value: Any) -> str:
    return str(value or "").strip()
