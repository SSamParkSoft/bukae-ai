from __future__ import annotations

from copy import deepcopy
import math
import re
from typing import Any

_CHAR_REPETITION_RE = re.compile(r"([가-힣ㅋㅎㅠㅜA-Za-z0-9])\1{5,}")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？…])\s+|\n+")
_WORD_PUNCT_RE = re.compile(r"^[^\w가-힣]+|[^\w가-힣]+$")
_COMPARE_RE = re.compile(r"[^0-9A-Za-z가-힣]+")
_TRAILING_NOTE = "인접 scene 중복 문구 정리"
_INTERNAL_NOTE = "scene 내부 반복 문구 정리"
_PERSISTENT_OVERLAY_NOTE = "고정 화면 텍스트 제외"
_PERSISTENT_OVERLAY_SCENE_RATIO = 0.7
_PERSISTENT_OVERLAY_MIN_NORMALIZED_LENGTH = 10


def sanitize_scene_transcript_repetition(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove deterministic duplicate transcript noise from final benchmark scenes.

    This is a contract cleanup pass, not semantic interpretation. It only handles
    adjacent scene tail leakage and direct phrase repetition inside one scene.
    """

    result = deepcopy(payload or {})
    scenes = _structure_scenes(result)
    if scenes:
        sanitized_scenes = _sanitize_scenes(scenes)
        _set_structure_scenes(result, sanitized_scenes)

    api_scenes = _api_transcript_scenes(result)
    if api_scenes:
        _set_api_transcript_scenes(result, _sanitize_scenes(api_scenes))

    return result


def _sanitize_scenes(scenes: list[Any]) -> list[Any]:
    sanitized = [_sanitize_intra_scene(scene) for scene in scenes]
    persistent_overlay_candidates = _persistent_overlay_candidates(sanitized)
    if persistent_overlay_candidates:
        sanitized = [
            _remove_persistent_overlay_from_scene(scene, persistent_overlay_candidates) for scene in sanitized
        ]
    return _sanitize_inter_scene_tail_duplication(sanitized)


def _sanitize_inter_scene_tail_duplication(scenes: list[Any]) -> list[Any]:
    ordered_indexes = sorted(
        range(len(scenes)),
        key=lambda index: (
            _float_value(_dict(scenes[index]).get("start_time_sec")),
            _float_value(_dict(scenes[index]).get("scene_number")),
        ),
    )
    sanitized = list(scenes)
    for left_index, right_index in zip(ordered_indexes, ordered_indexes[1:]):
        previous_scene = _dict(sanitized[left_index])
        current_scene = _dict(sanitized[right_index])
        if not previous_scene or not current_scene:
            continue
        if not _is_adjacent_scene_pair(previous_scene, current_scene):
            continue
        candidates = _tail_candidates(previous_scene)
        if not candidates:
            continue
        updated_scene, changed = _remove_candidates_from_scene(current_scene, candidates)
        if changed:
            sanitized[right_index] = updated_scene
    return sanitized


def _sanitize_intra_scene(scene: Any) -> Any:
    if not isinstance(scene, dict):
        return scene
    result = dict(scene)
    transcript = _transcript_dict(result)
    changed = False

    for key in ("spoken_transcript", "display_script"):
        original = _string(transcript.get(key))
        cleaned = _sanitize_text_repetition(original)
        if cleaned != original:
            transcript[key] = cleaned
            changed = True

    on_screen_text = transcript.get("on_screen_text")
    if isinstance(on_screen_text, list):
        cleaned_items: list[Any] = []
        for item in on_screen_text:
            if isinstance(item, str):
                cleaned_items.append(_sanitize_text_repetition(item))
            else:
                cleaned_items.append(item)
        if cleaned_items != on_screen_text:
            transcript["on_screen_text"] = cleaned_items
            changed = True

    if changed:
        transcript["notes"] = _append_note(transcript.get("notes"), _INTERNAL_NOTE)
        result = _with_transcript(result, transcript)
        if _string(transcript.get("spoken_transcript")):
            result["narration_excerpt"] = _string(transcript.get("spoken_transcript"))
    return result


def _remove_candidates_from_scene(scene: dict[str, Any], candidates: list[str]) -> tuple[dict[str, Any], bool]:
    result = dict(scene)
    transcript = _transcript_dict(result)
    changed = False

    for key in ("spoken_transcript", "display_script", "script"):
        original = _string(transcript.get(key))
        cleaned = original
        for candidate in candidates:
            cleaned = _remove_duplicate_phrase(cleaned, candidate)
        if cleaned != original:
            transcript[key] = cleaned
            changed = True

    if changed:
        transcript["notes"] = _append_note(transcript.get("notes"), _TRAILING_NOTE)
        _refresh_display_source_after_script_cleanup(transcript)
        result = _with_transcript(result, transcript)
        if _string(transcript.get("spoken_transcript")):
            result["narration_excerpt"] = _string(transcript.get("spoken_transcript"))
    return result, changed


def _persistent_overlay_candidates(scenes: list[Any]) -> list[str]:
    dict_scenes = [_dict(scene) for scene in scenes if _dict(scene)]
    if len(dict_scenes) < 2:
        return []

    counts: dict[str, int] = {}
    representatives: dict[str, str] = {}
    for scene in dict_scenes:
        transcript = _transcript_dict(scene)
        scene_candidates: set[str] = set()
        for item in _string_list(transcript.get("on_screen_text")):
            normalized = _normalized_compare_text(item)
            if len(normalized) < _PERSISTENT_OVERLAY_MIN_NORMALIZED_LENGTH:
                continue
            scene_candidates.add(normalized)
            representatives.setdefault(normalized, item)
        for normalized in scene_candidates:
            counts[normalized] = counts.get(normalized, 0) + 1

    required_scene_count = max(2, math.ceil(len(dict_scenes) * _PERSISTENT_OVERLAY_SCENE_RATIO))
    return [
        representatives[normalized]
        for normalized, count in counts.items()
        if count >= required_scene_count
    ]


def _remove_persistent_overlay_from_scene(scene: Any, candidates: list[str]) -> Any:
    if not isinstance(scene, dict):
        return scene

    result = dict(scene)
    transcript = _transcript_dict(result)
    changed = False

    for key in ("spoken_transcript", "display_script", "script"):
        original = _string(transcript.get(key))
        cleaned = original
        for candidate in candidates:
            cleaned = _remove_overlay_phrase(cleaned, candidate)
        if cleaned != original:
            transcript[key] = cleaned
            changed = True

    original_excerpt = _string(result.get("narration_excerpt"))
    cleaned_excerpt = original_excerpt
    for candidate in candidates:
        cleaned_excerpt = _remove_overlay_phrase(cleaned_excerpt, candidate)
    if cleaned_excerpt != original_excerpt:
        result["narration_excerpt"] = cleaned_excerpt
        changed = True

    if not changed:
        return result

    transcript["notes"] = _append_note(transcript.get("notes"), _PERSISTENT_OVERLAY_NOTE)
    _refresh_display_source_after_script_cleanup(transcript)
    result = _with_transcript(result, transcript)
    if _string(transcript.get("spoken_transcript")):
        result["narration_excerpt"] = _string(transcript.get("spoken_transcript"))
    return result


def _remove_overlay_phrase(text: str, candidate: str) -> str:
    if not text or not candidate:
        return text

    normalized_text = _normalized_compare_text(text)
    normalized_candidate = _normalized_compare_text(candidate)
    if len(normalized_candidate) < _PERSISTENT_OVERLAY_MIN_NORMALIZED_LENGTH:
        return text
    if normalized_text == normalized_candidate:
        return ""
    if normalized_candidate not in normalized_text:
        return text

    cleaned = _remove_duplicate_phrase(text, candidate)
    if cleaned != text:
        return cleaned

    escaped = re.escape(candidate.strip())
    cleaned = re.sub(rf"{escaped}", " ", text, count=1).strip()
    return _clean_spacing(cleaned)


def _refresh_display_source_after_script_cleanup(transcript: dict[str, Any]) -> None:
    spoken = _string(transcript.get("spoken_transcript"))
    display = _string(transcript.get("display_script"))
    if display:
        if not spoken and transcript.get("display_script_source") in {"narration", "mixed"}:
            transcript["display_script_source"] = "subtitle"
        return
    if spoken:
        transcript["display_script"] = spoken
        transcript["display_script_source"] = "narration"
        return
    transcript["display_script"] = ""
    transcript["display_script_source"] = "none"


def _sanitize_text_repetition(value: str) -> str:
    text = _collapse_character_repetition(" ".join(_string(value).split()))
    text = _collapse_adjacent_phrase_repetition(text)
    return _clean_spacing(text)


def _collapse_character_repetition(value: str) -> str:
    return _CHAR_REPETITION_RE.sub(lambda match: match.group(0)[:5] + "...", _string(value))


def _collapse_adjacent_phrase_repetition(value: str) -> str:
    words = _string(value).split()
    if len(words) < 4:
        return _string(value)

    output: list[str] = []
    index = 0
    changed = False
    max_ngram_words = min(10, max(1, len(words) // 2))
    while index < len(words):
        best_ngram_size = 0
        best_repeat_count = 1
        for ngram_size in range(max_ngram_words, 1, -1):
            if index + ngram_size * 2 > len(words):
                continue
            phrase = words[index : index + ngram_size]
            if not _is_safe_repetition_phrase(phrase):
                continue
            repeat_count = 1
            while index + (repeat_count + 1) * ngram_size <= len(words):
                next_phrase = words[
                    index + repeat_count * ngram_size : index + (repeat_count + 1) * ngram_size
                ]
                if _normalized_words(next_phrase) != _normalized_words(phrase):
                    break
                repeat_count += 1
            if repeat_count > 1:
                best_ngram_size = ngram_size
                best_repeat_count = repeat_count
                break

        if best_ngram_size:
            output.extend(words[index : index + best_ngram_size])
            index += best_ngram_size * best_repeat_count
            changed = True
            continue

        output.append(words[index])
        index += 1

    return " ".join(output).strip() if changed else _string(value)


def _remove_duplicate_phrase(text: str, candidate: str) -> str:
    normalized_text = _normalized_compare_text(text)
    normalized_candidate = _normalized_compare_text(candidate)
    if (
        not text
        or not candidate
        or len(normalized_candidate) < 10
        or normalized_text == normalized_candidate
        or normalized_candidate not in normalized_text
    ):
        return text

    escaped = re.escape(candidate.strip())
    cleaned = re.sub(rf"(?<!\S){escaped}(?!\S)", " ", text, count=1).strip()
    if cleaned == text:
        cleaned = text.replace(candidate, " ", 1).strip()
    return _clean_spacing(cleaned) if cleaned and _normalized_compare_text(cleaned) != normalized_text else text


def _tail_candidates(scene: dict[str, Any]) -> list[str]:
    transcript = _transcript_dict(scene)
    values: list[str] = [
        _string(transcript.get("spoken_transcript")),
        _string(transcript.get("display_script")),
    ]
    candidates: list[str] = []
    for value in values:
        units = _sentence_units(value)
        for unit in units[-3:]:
            normalized = _normalized_compare_text(unit)
            if len(normalized) >= 10 and unit not in candidates:
                candidates.append(unit)
    return candidates


def _transcript_dict(scene: dict[str, Any]) -> dict[str, Any]:
    nested = scene.get("scene_transcript")
    if isinstance(nested, dict):
        return dict(nested)
    return {
        key: scene.get(key)
        for key in (
            "spoken_transcript",
            "on_screen_text",
            "display_script",
            "script",
            "display_script_source",
            "transcript_availability",
            "confidence",
            "notes",
        )
        if key in scene
    }


def _with_transcript(scene: dict[str, Any], transcript: dict[str, Any]) -> dict[str, Any]:
    result = dict(scene)
    if isinstance(result.get("scene_transcript"), dict):
        result["scene_transcript"] = transcript
        return result
    for key, value in transcript.items():
        result[key] = value
    return result


def _sentence_units(value: str) -> list[str]:
    text = _string(value)
    if not text:
        return []
    parts = [part.strip() for part in _SENTENCE_SPLIT_RE.split(text) if part.strip()]
    return parts or [text]


def _is_safe_repetition_phrase(words: list[str]) -> bool:
    normalized = _normalized_words(words)
    if len(normalized) < 2:
        return False
    phrase_text = "".join(normalized)
    return len(words) >= 3 or len(phrase_text) >= 12


def _normalized_words(words: list[str]) -> list[str]:
    return [
        _WORD_PUNCT_RE.sub("", _string(word)).lower()
        for word in words
        if _WORD_PUNCT_RE.sub("", _string(word)).strip()
    ]


def _is_adjacent_scene_pair(previous_scene: dict[str, Any], current_scene: dict[str, Any]) -> bool:
    previous_end = _float_value(previous_scene.get("end_time_sec"))
    current_start = _float_value(current_scene.get("start_time_sec"))
    gap = current_start - previous_end
    return -0.5 <= gap <= 3.0


def _structure_scenes(payload: dict[str, Any]) -> list[Any]:
    tabs = dict(payload.get("normalized_analysis_tabs") or {})
    structure = dict(tabs.get("structure") or {})
    value = structure.get("scenes")
    return list(value) if isinstance(value, list) else []


def _set_structure_scenes(payload: dict[str, Any], scenes: list[Any]) -> None:
    tabs = dict(payload.get("normalized_analysis_tabs") or {})
    structure = dict(tabs.get("structure") or {})
    structure["scenes"] = scenes
    tabs["structure"] = structure
    payload["normalized_analysis_tabs"] = tabs


def _api_transcript_scenes(payload: dict[str, Any]) -> list[Any]:
    value = payload.get("benchmark_scene_transcripts")
    if not isinstance(value, dict):
        return []
    scenes = value.get("scenes")
    return list(scenes) if isinstance(scenes, list) else []


def _set_api_transcript_scenes(payload: dict[str, Any], scenes: list[Any]) -> None:
    transcript = dict(payload.get("benchmark_scene_transcripts") or {})
    transcript["scenes"] = scenes
    transcript["scene_count"] = len(scenes)
    payload["benchmark_scene_transcripts"] = transcript


def _append_note(value: Any, note: str) -> str:
    existing = _string(value)
    if not existing:
        return note
    if note in existing:
        return existing
    return f"{existing}; {note}"


def _clean_spacing(value: str) -> str:
    text = " ".join(_string(value).split())
    text = re.sub(r"\s+([,.!?。！？…])", r"\1", text)
    text = re.sub(r"([,.!?。！？…]){2,}", r"\1", text)
    return text.strip(" ,")


def _normalized_compare_text(value: Any) -> str:
    return _COMPARE_RE.sub("", _string(value)).lower()


def _string(value: Any) -> str:
    return str(value or "").strip()


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_string(item) for item in value if _string(item)]


def _float_value(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
