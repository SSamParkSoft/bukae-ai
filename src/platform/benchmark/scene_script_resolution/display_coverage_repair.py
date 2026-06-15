from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from src.platform.benchmark.scene_script_resolution.evidence import normalized_compare_text

_MIXED_ROUTE = "mixed_narration_subtitle"
_MATCH_RATIO_THRESHOLD = 0.38


def repair_display_coverage(
    *,
    route: str,
    scenes: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
    display_sentence_units: list[dict[str, Any]],
    coverage: dict[str, Any],
) -> list[dict[str, Any]]:
    missing_unit_ids = {
        _text(item.get("unit_id"))
        for item in coverage.get("missing_units") or []
        if _text(item.get("unit_id"))
    }
    duplicate_unit_ids = {
        _text(item.get("unit_id"))
        for item in coverage.get("duplicate_units") or []
        if _text(item.get("unit_id"))
    }
    if not missing_unit_ids and not duplicate_unit_ids:
        return scenes

    result = [dict(scene) for scene in scenes]
    units_by_id = {
        _text(unit.get("unit_id")): unit
        for unit in display_units
        if _text(unit.get("unit_id"))
    }
    raw_order = {
        _text(unit.get("unit_id")): index
        for index, unit in enumerate(display_units)
        if _text(unit.get("unit_id"))
    }
    sentence_by_unit_id = _sentence_by_unit_id(display_sentence_units)
    sentence_by_id = {
        _text(sentence.get("sentence_id")): sentence
        for sentence in display_sentence_units
        if _text(sentence.get("sentence_id"))
    }

    sentence_ids_to_repair = {
        _text(sentence_by_unit_id.get(unit_id, {}).get("sentence_id"))
        for unit_id in missing_unit_ids | duplicate_unit_ids
        if _text(sentence_by_unit_id.get(unit_id, {}).get("sentence_id"))
    }
    if not sentence_ids_to_repair:
        return result

    scene_by_number = {
        _int(scene.get("scene_number")): scene
        for scene in result
        if _int(scene.get("scene_number")) is not None
    }
    scene_unit_ids = {
        scene_number: _unit_ids(scene.get("display_unit_ids"))
        for scene_number, scene in scene_by_number.items()
    }

    for sentence_id in sorted(sentence_ids_to_repair):
        sentence = sentence_by_id.get(sentence_id)
        if not sentence:
            continue
        sentence_unit_ids = _unit_ids(sentence.get("unit_ids"))
        if not sentence_unit_ids:
            continue
        target_scene_number = _target_scene_number(
            route=route,
            sentence=sentence,
            coverage=coverage,
            scenes=result,
        )
        if target_scene_number is None or target_scene_number not in scene_unit_ids:
            continue
        sentence_unit_set = set(sentence_unit_ids)
        for scene_number, unit_ids in scene_unit_ids.items():
            scene_unit_ids[scene_number] = [
                unit_id
                for unit_id in unit_ids
                if unit_id not in sentence_unit_set
            ]
        scene_unit_ids[target_scene_number].extend(sentence_unit_ids)

    for scene_number, scene in scene_by_number.items():
        ordered_ids = _dedupe_sorted_unit_ids(scene_unit_ids.get(scene_number) or [], raw_order)
        scene["display_unit_ids"] = ordered_ids
        scene["on_screen_text"] = [
            _text(units_by_id.get(unit_id, {}).get("text"))
            for unit_id in ordered_ids
            if _text(units_by_id.get(unit_id, {}).get("text"))
        ]
        scene["display_script"] = " ".join(scene["on_screen_text"]).strip()
        scene["display_sentence_ids"] = _sentence_ids_for_unit_ids(
            display_sentence_units,
            ordered_ids,
        )
    return result


def _target_scene_number(
    *,
    route: str,
    sentence: dict[str, Any],
    coverage: dict[str, Any],
    scenes: list[dict[str, Any]],
) -> int | None:
    candidates = _expanded_candidate_numbers(
        sentence=sentence,
        coverage=coverage,
        scenes=scenes,
    )
    if _route(route) == _MIXED_ROUTE:
        spoken_match = _best_spoken_match(sentence, scenes, candidates)
        if spoken_match is not None:
            return spoken_match
    return _best_time_match(sentence, scenes, candidates)


def _expanded_candidate_numbers(
    *,
    sentence: dict[str, Any],
    coverage: dict[str, Any],
    scenes: list[dict[str, Any]],
) -> list[int]:
    candidate_numbers = {
        int(number)
        for number in coverage.get("affected_scene_numbers") or []
        if _number(number) is not None
    }
    start = _number(sentence.get("start_time_sec"))
    end = _number(sentence.get("end_time_sec"))
    scene_numbers = [
        _int(scene.get("scene_number"))
        for scene in scenes
        if _int(scene.get("scene_number")) is not None
    ]
    for index, scene in enumerate(scenes):
        scene_number = _int(scene.get("scene_number"))
        scene_start = _number(scene.get("start_time_sec"))
        scene_end = _number(scene.get("end_time_sec"))
        if scene_number is None or scene_start is None or scene_end is None or start is None or end is None:
            continue
        overlaps = min(end, scene_end) >= max(start, scene_start)
        near = abs(start - scene_end) <= 3.0 or abs(end - scene_start) <= 3.0
        if overlaps or near:
            candidate_numbers.add(scene_number)
            for adjacent in (index - 1, index + 1):
                if 0 <= adjacent < len(scene_numbers) and scene_numbers[adjacent] is not None:
                    candidate_numbers.add(int(scene_numbers[adjacent]))
    return sorted(candidate_numbers or {number for number in scene_numbers if number is not None})


def _best_spoken_match(
    sentence: dict[str, Any],
    scenes: list[dict[str, Any]],
    candidates: list[int],
) -> int | None:
    normalized_sentence = normalized_compare_text(sentence.get("text"))
    if not normalized_sentence:
        return None
    best_scene_number: int | None = None
    best_score = 0.0
    candidate_set = set(candidates)
    for scene in scenes:
        scene_number = _int(scene.get("scene_number"))
        if scene_number is None or scene_number not in candidate_set:
            continue
        normalized_spoken = normalized_compare_text(scene.get("spoken_transcript"))
        if not normalized_spoken:
            continue
        if normalized_sentence in normalized_spoken:
            score = 1.0
        elif normalized_spoken in normalized_sentence:
            score = 0.9
        else:
            score = SequenceMatcher(None, normalized_sentence, normalized_spoken).ratio()
        if score > best_score:
            best_score = score
            best_scene_number = scene_number
    return best_scene_number if best_score >= _MATCH_RATIO_THRESHOLD else None


def _best_time_match(
    sentence: dict[str, Any],
    scenes: list[dict[str, Any]],
    candidates: list[int],
) -> int | None:
    start = _number(sentence.get("start_time_sec"))
    end = _number(sentence.get("end_time_sec"))
    midpoint = None if start is None or end is None else (start + end) / 2
    candidate_set = set(candidates)
    best_scene_number: int | None = None
    best_distance: float | None = None
    for scene in scenes:
        scene_number = _int(scene.get("scene_number"))
        if scene_number is None or scene_number not in candidate_set:
            continue
        scene_start = _number(scene.get("start_time_sec"))
        scene_end = _number(scene.get("end_time_sec"))
        if midpoint is None or scene_start is None or scene_end is None:
            return scene_number
        if scene_start <= midpoint <= scene_end:
            return scene_number
        distance = min(abs(midpoint - scene_start), abs(midpoint - scene_end))
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_scene_number = scene_number
    return best_scene_number


def _sentence_by_unit_id(sentences: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for sentence in sentences:
        if not isinstance(sentence, dict):
            continue
        for unit_id in sentence.get("unit_ids") or []:
            normalized = _text(unit_id)
            if normalized:
                result[normalized] = sentence
    return result


def _sentence_ids_for_unit_ids(sentences: list[dict[str, Any]], unit_ids: list[str]) -> list[str]:
    selected = []
    unit_set = set(unit_ids)
    for sentence in sentences:
        sentence_unit_ids = {_text(unit_id) for unit_id in sentence.get("unit_ids") or [] if _text(unit_id)}
        if sentence_unit_ids and sentence_unit_ids.issubset(unit_set):
            sentence_id = _text(sentence.get("sentence_id"))
            if sentence_id:
                selected.append(sentence_id)
    return selected


def _dedupe_sorted_unit_ids(unit_ids: list[str], raw_order: dict[str, int]) -> list[str]:
    result = []
    seen = set()
    for unit_id in sorted(unit_ids, key=lambda value: raw_order.get(value, 10**9)):
        if unit_id in seen:
            continue
        result.append(unit_id)
        seen.add(unit_id)
    return result


def _unit_ids(value: Any) -> list[str]:
    return [_text(item) for item in value or [] if _text(item)]


def _route(value: str) -> str:
    return str(value or "").strip().lower() or _MIXED_ROUTE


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
