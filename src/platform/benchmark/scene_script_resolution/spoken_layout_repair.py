from __future__ import annotations

from copy import deepcopy
from typing import Any

_MIXED_ROUTE = "mixed_narration_subtitle"
_SHORT_SENTENCE_MAX_SEC = 3.0
_SHORT_SENTENCE_MAX_CHARS = 28
_MAX_MERGED_DURATION_SEC = 10.0


def repair_spoken_scene_layout(
    *,
    route: str,
    scenes: list[dict[str, Any]],
    sentence_units: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if _route(route) != _MIXED_ROUTE:
        return scenes, {"changed": False, "reason": "route_not_mixed"}

    sentence_by_id = {
        _text(sentence.get("sentence_id")): sentence
        for sentence in sentence_units
        if _text(sentence.get("sentence_id"))
    }
    if not sentence_by_id:
        return scenes, {"changed": False, "reason": "spoken_sentence_units_missing"}

    trigger_index = _first_repair_index(scenes=scenes, sentence_by_id=sentence_by_id)
    if trigger_index is None:
        return scenes, {"changed": False, "reason": "layout_already_acceptable"}

    result = deepcopy(scenes)
    window = result[trigger_index:]
    ordered_sentence_ids = _ordered_spoken_sentence_ids(window, sentence_by_id)
    if len(ordered_sentence_ids) <= 1:
        return scenes, {"changed": False, "reason": "insufficient_sentences"}

    groups = _pack_sentence_ids(
        sentence_ids=ordered_sentence_ids,
        scene_count=len(window),
        sentence_by_id=sentence_by_id,
    )
    changed = False
    for scene, sentence_ids in zip(window, groups, strict=False):
        original_ids = _ids(scene.get("spoken_sentence_ids"))
        if original_ids != sentence_ids:
            changed = True
        _apply_spoken_sentence_ids(scene=scene, sentence_ids=sentence_ids, sentence_by_id=sentence_by_id)

    return result, {
        "changed": changed,
        "reason": "repacked_after_empty_scene" if changed else "layout_already_acceptable",
        "start_scene_number": _int(result[trigger_index].get("scene_number")),
        "sentence_ids": ordered_sentence_ids,
    }


def _first_repair_index(
    *,
    scenes: list[dict[str, Any]],
    sentence_by_id: dict[str, dict[str, Any]],
) -> int | None:
    for index, scene in enumerate(scenes[:-1]):
        sentence_ids = _ids(scene.get("spoken_sentence_ids"))
        if len(sentence_ids) <= 1:
            continue
        if _can_merge_sentences(sentence_ids, sentence_by_id):
            continue
        next_scene_ids = _ids(scenes[index + 1].get("spoken_sentence_ids"))
        if not next_scene_ids:
            return index
    return None


def _ordered_spoken_sentence_ids(
    scenes: list[dict[str, Any]],
    sentence_by_id: dict[str, dict[str, Any]],
) -> list[str]:
    selected = []
    seen = set()
    for scene in scenes:
        for sentence_id in _ids(scene.get("spoken_sentence_ids")):
            if sentence_id not in sentence_by_id or sentence_id in seen:
                continue
            selected.append(sentence_id)
            seen.add(sentence_id)
    return selected


def _pack_sentence_ids(
    *,
    sentence_ids: list[str],
    scene_count: int,
    sentence_by_id: dict[str, dict[str, Any]],
) -> list[list[str]]:
    groups: list[list[str]] = []
    cursor = 0
    for scene_index in range(scene_count):
        remaining_slots = scene_count - scene_index
        remaining_sentences = len(sentence_ids) - cursor
        if remaining_sentences <= 0:
            groups.append([])
            continue

        group = [sentence_ids[cursor]]
        cursor += 1
        while cursor < len(sentence_ids):
            remaining_after_current_scene = len(sentence_ids) - cursor
            must_merge = remaining_after_current_scene >= remaining_slots
            candidate = [*group, sentence_ids[cursor]]
            if not must_merge and not _can_merge_sentences(candidate, sentence_by_id):
                break
            if must_merge or _can_merge_sentences(candidate, sentence_by_id):
                group.append(sentence_ids[cursor])
                cursor += 1
                continue
            break
        groups.append(group)
    if cursor < len(sentence_ids) and groups:
        groups[-1].extend(sentence_ids[cursor:])
    return groups


def _can_merge_sentences(
    sentence_ids: list[str],
    sentence_by_id: dict[str, dict[str, Any]],
) -> bool:
    if len(sentence_ids) <= 1:
        return True
    sentences = [sentence_by_id.get(sentence_id) for sentence_id in sentence_ids]
    if any(not sentence for sentence in sentences):
        return False
    start = _number(sentences[0].get("start_time_sec"))
    end = _number(sentences[-1].get("end_time_sec"))
    merged_duration = None if start is None or end is None else end - start
    if merged_duration is not None and merged_duration > _MAX_MERGED_DURATION_SEC:
        return False
    return all(_is_short_sentence(sentence) for sentence in sentences if sentence)


def _is_short_sentence(sentence: dict[str, Any]) -> bool:
    start = _number(sentence.get("start_time_sec"))
    end = _number(sentence.get("end_time_sec"))
    if start is not None and end is not None and end > start:
        return end - start <= _SHORT_SENTENCE_MAX_SEC
    return len(_text(sentence.get("text"))) <= _SHORT_SENTENCE_MAX_CHARS


def _apply_spoken_sentence_ids(
    *,
    scene: dict[str, Any],
    sentence_ids: list[str],
    sentence_by_id: dict[str, dict[str, Any]],
) -> None:
    selected = [sentence_by_id[sentence_id] for sentence_id in sentence_ids if sentence_id in sentence_by_id]
    scene["spoken_sentence_ids"] = sentence_ids
    scene["spoken_unit_ids"] = _dedupe(
        [
            _text(unit_id)
            for sentence in selected
            for unit_id in sentence.get("unit_ids") or []
            if _text(unit_id)
        ]
    )
    scene["spoken_transcript"] = " ".join(
        _text(sentence.get("text"))
        for sentence in selected
        if _text(sentence.get("text"))
    )


def _dedupe(values: list[str]) -> list[str]:
    result = []
    seen = set()
    for value in values:
        if not value or value in seen:
            continue
        result.append(value)
        seen.add(value)
    return result


def _ids(value: Any) -> list[str]:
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
