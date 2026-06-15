from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from src.platform.benchmark.scene_script_resolution.evidence import normalized_compare_text

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？…])\s+|\n+")
_WORD_RE = re.compile(r"[0-9A-Za-z가-힣]+")
_MIN_UNIT_MATCHED_TERMS = 2
_MIN_UNIT_MATCH_RATIO = 0.35
_OWNERSHIP_STRONG_OVERLAP_RATIO = 0.6
_OWNERSHIP_CLOSE_RATIO_DELTA = 0.1
_MAX_MATCHED_WORD_GAP_SEC = 2.0
_SCENE_MATCH_WINDOW_PADDING_SEC = 1.0
_MIN_FW_HOLE_WORDS = 4
_MIN_FW_HOLE_DURATION_SEC = 1.0


def build_full_timeline_resolutions(
    *,
    evidence: dict[str, Any],
    resolutions: dict[int, dict[str, Any]],
) -> dict[int, dict[str, Any]]:
    scenes = _scene_buckets(evidence)
    if not scenes:
        return {}

    subtitle_dominant = _is_subtitle_dominant(evidence)
    fw_words = _timed_words(evidence.get("speech_confirmation_segments"))
    narration_units: list[dict[str, Any]] = []
    if not subtitle_dominant:
        full_units = _align_narration_units(str(evidence.get("full_spoken_transcript") or "").strip(), fw_words)
        resolution_units = _align_resolution_narration_units(resolutions, fw_words, scenes)
        narration_units = _merge_narration_candidates(
            resolution_units=resolution_units,
            full_units=full_units,
        )
        if not narration_units:
            narration_units = full_units
        narration_units = _restore_fw_coverage_holes(narration_units, fw_words)
    subtitle_units = _subtitle_units(evidence.get("subtitle_segments"))
    if not subtitle_units and subtitle_dominant:
        subtitle_units = _full_screen_text_units(evidence, scenes)

    grouped: dict[int, dict[str, Any]] = {
        int(scene["scene_number"]): {"spoken_units": [], "on_screen_text": []}
        for scene in scenes
    }
    scenes_by_number = {int(scene["scene_number"]): scene for scene in scenes}
    for unit in narration_units:
        owner = _assign_unit_scene(unit, scenes)
        if owner:
            grouped.setdefault(owner, {"spoken_units": [], "on_screen_text": []})["spoken_units"].append(unit)
    for unit in subtitle_units:
        owner = _assign_unit_scene(unit, scenes)
        if owner:
            if _is_persistent_overlay_unit(unit, scenes_by_number.get(owner) or {}):
                continue
            grouped.setdefault(owner, {"spoken_units": [], "on_screen_text": []})["on_screen_text"].append(
                unit
            )

    timeline_resolutions: dict[int, dict[str, Any]] = {}
    for scene_number, values in grouped.items():
        spoken_units = sorted(
            values.get("spoken_units") or [],
            key=lambda unit: (unit["start"], unit["end"], unit["text"]),
        )
        spoken_parts = _dedupe_contained_texts(
            [str(unit.get("text") or "").strip() for unit in spoken_units if str(unit.get("text") or "").strip()]
        )
        prefix = _missing_fw_prefix_for_scene(
            scene=scenes_by_number.get(scene_number) or {},
            spoken_units=spoken_units,
            spoken_text=_join_text(spoken_parts),
            fw_words=fw_words,
        )
        spoken = _join_text([prefix, *spoken_parts] if prefix else spoken_parts)
        display_units = sorted(
            values.get("on_screen_text") or [],
            key=lambda unit: (unit.get("start") or 0.0, unit.get("end") or 0.0, unit.get("text") or ""),
        )
        on_screen_text = _dedupe_texts(str(unit.get("text") or "").strip() for unit in display_units)
        display_script = _join_text(on_screen_text)
        spoken_unit_ids = _unit_ids(spoken_units)
        display_unit_ids = _unit_ids(display_units)
        if spoken or on_screen_text:
            timeline_resolutions[scene_number] = {
                **({"spoken_transcript": spoken} if spoken else {}),
                **({"spoken_unit_ids": spoken_unit_ids} if spoken_unit_ids else {}),
                **(
                    {
                        "on_screen_text": on_screen_text,
                        "display_script": display_script,
                        **({"display_unit_ids": display_unit_ids} if display_unit_ids else {}),
                    }
                    if on_screen_text
                    else {}
                ),
            }
    _remove_adjacent_spoken_overlaps(timeline_resolutions, scenes)
    return timeline_resolutions


def _is_subtitle_dominant(evidence: dict[str, Any]) -> bool:
    mode = str(evidence.get("script_evidence_mode") or "").strip().upper()
    if mode:
        return mode == "SUBTITLE_DOMINANT"
    return bool(evidence.get("full_on_screen_text")) and not evidence.get("subtitle_segments") and not evidence.get(
        "speech_confirmation_segments"
    ) and not str(evidence.get("full_spoken_transcript") or "").strip()


def _is_persistent_overlay_unit(unit: dict[str, Any], scene: dict[str, Any]) -> bool:
    text = normalized_compare_text(str(unit.get("text") or "").strip())
    if not text:
        return False
    return text in {
        normalized_compare_text(str(candidate or "").strip())
        for candidate in scene.get("persistent_overlay_candidates") or []
        if str(candidate or "").strip()
    }


def _full_screen_text_units(evidence: dict[str, Any], scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    texts = _dedupe_texts(
        str(text).strip()
        for text in evidence.get("full_on_screen_text") or []
        if str(text).strip()
    )
    if not texts or not scenes:
        return []
    units: list[dict[str, Any]] = []
    text_count = len(texts)
    scene_count = len(scenes)
    for scene_index, scene in enumerate(scenes):
        start_index = (scene_index * text_count) // scene_count
        end_index = ((scene_index + 1) * text_count) // scene_count
        scene_texts = texts[start_index:end_index]
        if not scene_texts:
            continue
        scene_start = _number(scene.get("start")) or 0.0
        scene_end = _number(scene.get("end")) or scene_start
        scene_duration = max(0.001, scene_end - scene_start)
        item_count = len(scene_texts)
        for item_index, text in enumerate(scene_texts):
            item_start = scene_start + (scene_duration * item_index / item_count)
            item_end = scene_start + (scene_duration * (item_index + 1) / item_count)
            units.append(
                {
                    "text": text,
                    "start": round(item_start, 3),
                    "end": round(item_end, 3),
                    "preferred_scene_number": int(scene["scene_number"]),
                }
            )
    return units


def _missing_fw_prefix_for_scene(
    *,
    scene: dict[str, Any],
    spoken_units: list[dict[str, Any]],
    spoken_text: str,
    fw_words: list[dict[str, Any]],
) -> str:
    if not scene or not spoken_units or not spoken_text:
        return ""
    first_start = min((_number(unit.get("start")) or 0.0) for unit in spoken_units)
    scene_start = _number(scene.get("start"))
    scene_end = _number(scene.get("end"))
    if scene_start is None or scene_end is None:
        return ""
    if first_start - scene_start > 1.0:
        return ""
    prefix_candidates = []
    normalized_spoken = normalized_compare_text(spoken_text)
    for word in fw_words:
        word_start = _number(word.get("start"))
        word_end = _number(word.get("end"))
        text = str(word.get("text") or "").strip()
        normalized = str(word.get("normalized") or "")
        if word_start is None or word_end is None or not text or not normalized:
            continue
        midpoint = word_start + ((word_end - word_start) / 2)
        if not (scene_start <= midpoint < scene_end):
            continue
        if word_end > first_start:
            continue
        if normalized in normalized_spoken:
            continue
        prefix_candidates.append({"text": text, "start": word_start, "end": word_end})

    prefix_words_reversed = []
    boundary = first_start
    for word in sorted(prefix_candidates, key=lambda item: (item["start"], item["end"]), reverse=True):
        if boundary - word["end"] > 0.4:
            break
        prefix_words_reversed.append(word["text"])
        boundary = word["start"]
    return _join_text(list(reversed(prefix_words_reversed)))


def _remove_adjacent_spoken_overlaps(
    timeline_resolutions: dict[int, dict[str, Any]],
    scenes: list[dict[str, Any]],
) -> None:
    previous_scene_number = 0
    for scene in scenes:
        scene_number = int(scene["scene_number"])
        if not previous_scene_number:
            previous_scene_number = scene_number
            continue
        previous_text = str(timeline_resolutions.get(previous_scene_number, {}).get("spoken_transcript") or "").strip()
        current_text = str(timeline_resolutions.get(scene_number, {}).get("spoken_transcript") or "").strip()
        overlap = _adjacent_overlap_word_count(previous_text, current_text)
        if overlap > 0:
            if _is_incomplete_spoken_tail(previous_text):
                trimmed_previous = _remove_suffix_words(previous_text, overlap)
                if previous_scene_number in timeline_resolutions:
                    timeline_resolutions[previous_scene_number]["spoken_transcript"] = trimmed_previous
            elif _should_trim_previous_duplicate_tail(previous_text, current_text):
                trimmed_previous = _remove_last_sentence(previous_text)
                if previous_scene_number in timeline_resolutions:
                    timeline_resolutions[previous_scene_number]["spoken_transcript"] = trimmed_previous
            else:
                trimmed_current = _remove_prefix_words(current_text, overlap)
                if scene_number in timeline_resolutions:
                    timeline_resolutions[scene_number]["spoken_transcript"] = trimmed_current
        elif _has_adjacent_duplicate_sentence(previous_text, current_text):
            if _should_trim_previous_duplicate_tail(previous_text, current_text):
                trimmed_previous = _remove_last_sentence(previous_text)
                if previous_scene_number in timeline_resolutions:
                    timeline_resolutions[previous_scene_number]["spoken_transcript"] = trimmed_previous
            else:
                trimmed_current = _remove_first_sentence(current_text)
                if scene_number in timeline_resolutions:
                    timeline_resolutions[scene_number]["spoken_transcript"] = trimmed_current
        previous_scene_number = scene_number


def _should_trim_previous_duplicate_tail(previous_text: str, current_text: str) -> bool:
    previous_sentences = _sentences(previous_text)
    if len(previous_sentences) <= 1:
        return False
    return _sentences_match(previous_sentences[-1], _first_sentence(current_text))


def _has_adjacent_duplicate_sentence(previous_text: str, current_text: str) -> bool:
    return _sentences_match(_last_sentence(previous_text), _first_sentence(current_text))


def _sentences_match(left: str, right: str) -> bool:
    if not left or not right:
        return False
    left_normalized = normalized_compare_text(left)
    right_normalized = normalized_compare_text(right)
    if len(left_normalized) < 8 or len(right_normalized) < 8:
        return False
    shorter, longer = sorted([left_normalized, right_normalized], key=len)
    if shorter in longer and len(shorter) / max(1, len(longer)) >= 0.55:
        return True
    return SequenceMatcher(None, left_normalized, right_normalized).ratio() >= 0.82


def _adjacent_overlap_word_count(previous_text: str, current_text: str) -> int:
    current_words = current_text.split()
    previous_words = previous_text.split()
    max_overlap = min(10, len(current_words), len(previous_words))
    for overlap in range(max_overlap, 0, -1):
        if _normalized_words(previous_words[-overlap:]) == _normalized_words(current_words[:overlap]):
            return overlap
    previous_normalized = normalized_compare_text(previous_text)
    for overlap in range(min(10, len(current_words)), 0, -1):
        prefix_normalized = normalized_compare_text(" ".join(current_words[:overlap]))
        if len(prefix_normalized) >= 4 and previous_normalized.endswith(prefix_normalized):
            return overlap
    return 0


def _is_incomplete_spoken_tail(value: str) -> bool:
    return not bool(re.search(r"[.!?。！？…]\s*$", str(value or "").strip()))


def _remove_suffix_words(value: str, count: int) -> str:
    words = value.split()
    if count <= 0:
        return value
    return " ".join(words[:-count]).strip()


def _remove_prefix_words(value: str, count: int) -> str:
    words = value.split()
    if count <= 0:
        return value
    return " ".join(words[count:]).strip()


def _first_sentence(value: str) -> str:
    sentences = _sentences(value)
    return sentences[0] if sentences else ""


def _last_sentence(value: str) -> str:
    sentences = _sentences(value)
    return sentences[-1] if sentences else ""


def _remove_first_sentence(value: str) -> str:
    sentences = _sentences(value)
    if len(sentences) <= 1:
        return ""
    return _join_text(sentences[1:])


def _remove_last_sentence(value: str) -> str:
    sentences = _sentences(value)
    if len(sentences) <= 1:
        return ""
    return _join_text(sentences[:-1])


def _normalized_words(words: list[str]) -> list[str]:
    return [normalized_compare_text(word) for word in words if normalized_compare_text(word)]


def _scene_buckets(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    scenes = []
    for scene in evidence.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        scene_number = _int(scene.get("scene_number"))
        start = _number(scene.get("start_time_sec"))
        end = _number(scene.get("end_time_sec"))
        if not scene_number or start is None or end is None or end <= start:
            continue
        scenes.append(
            {
                "scene_number": scene_number,
                "start": start,
                "end": end,
                "persistent_overlay_candidates": [
                    str(candidate).strip()
                    for candidate in scene.get("persistent_overlay_candidates") or []
                    if str(candidate).strip()
                ],
            }
        )
    return sorted(scenes, key=lambda scene: (scene["start"], scene["end"], scene["scene_number"]))


def _timed_words(raw_segments: Any) -> list[dict[str, Any]]:
    words = []
    for segment in raw_segments or []:
        if not isinstance(segment, dict):
            continue
        if str(segment.get("notes") or "").strip() != "faster-whisper-word":
            continue
        text = str(segment.get("text") or "").strip()
        start = _number(segment.get("start_time_sec"))
        end = _number(segment.get("end_time_sec"))
        if not text or start is None or end is None or end <= start:
            continue
        words.append({"text": text, "normalized": normalized_compare_text(text), "start": start, "end": end})
    sorted_words = sorted(words, key=lambda word: (word["start"], word["end"]))
    for index, word in enumerate(sorted_words):
        word["fw_index"] = index
    return sorted_words


def _align_resolution_narration_units(
    resolutions: dict[int, dict[str, Any]],
    fw_words: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not resolutions or not fw_words:
        return []

    units: list[dict[str, Any]] = []
    scenes_by_number = {int(scene["scene_number"]): scene for scene in scenes}
    for scene_number, resolution in sorted(resolutions.items()):
        text = str(resolution.get("spoken_transcript") or "").strip()
        if not text:
            continue
        scene = scenes_by_number.get(int(scene_number))
        scene_fw_words = _scene_window_words(fw_words, scene)
        scene_units, _ = _align_narration_units_with_cursor(text, scene_fw_words, 0)
        for unit in scene_units:
            unit["preferred_scene_number"] = int(scene_number)
        units.extend(scene_units)
    return units


def _scene_window_words(fw_words: list[dict[str, Any]], scene: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not scene:
        return fw_words
    scene_start = _number(scene.get("start"))
    scene_end = _number(scene.get("end"))
    if scene_start is None or scene_end is None:
        return fw_words
    window_start = scene_start - _SCENE_MATCH_WINDOW_PADDING_SEC
    window_end = scene_end + _SCENE_MATCH_WINDOW_PADDING_SEC
    return [
        word
        for word in fw_words
        if (_number(word.get("start")) or 0.0) < window_end and (_number(word.get("end")) or 0.0) > window_start
    ]


def _align_narration_units(candidate_full: str, fw_words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    units, _ = _align_narration_units_with_cursor(candidate_full, fw_words, 0)
    return units


def _restore_fw_coverage_holes(
    narration_units: list[dict[str, Any]],
    fw_words: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not narration_units or not fw_words:
        return narration_units
    repaired_units = [_restore_internal_fw_hole(unit, fw_words) for unit in narration_units]
    covered_indices = _covered_fw_indices(repaired_units)
    hole_units = [
        _fw_hole_unit(run, fw_words)
        for run in _uncovered_fw_runs(fw_words, covered_indices)
        if _is_meaningful_fw_hole(run, fw_words)
    ]
    return sorted(
        [*repaired_units, *hole_units],
        key=lambda unit: (
            _number(unit.get("start")) or 0.0,
            _number(unit.get("end")) or 0.0,
            str(unit.get("text") or ""),
        ),
    )


def _merge_narration_candidates(
    *,
    resolution_units: list[dict[str, Any]],
    full_units: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not resolution_units:
        return full_units
    if not full_units:
        return resolution_units

    merged_units: list[dict[str, Any]] = []
    consumed_resolution_indices: set[int] = set()
    for full_unit in full_units:
        if not _is_reliable_wording_candidate(full_unit):
            continue
        overlaps = [
            (index, resolution_unit)
            for index, resolution_unit in enumerate(resolution_units)
            if index not in consumed_resolution_indices and _fw_overlap_count(full_unit, resolution_unit) >= 2
        ]
        if not overlaps:
            continue
        if len(overlaps) == 1 and not _is_textual_completion(full_unit, overlaps[0][1]):
            continue
        preferred_scene_number = _int(overlaps[-1][1].get("preferred_scene_number"))
        merged_unit = dict(full_unit)
        if preferred_scene_number:
            merged_unit["preferred_scene_number"] = preferred_scene_number
        merged_units.append(merged_unit)
        consumed_resolution_indices.update(index for index, _unit in overlaps)

    for index, resolution_unit in enumerate(resolution_units):
        if index in consumed_resolution_indices:
            continue
        merged_units.append(resolution_unit)

    return sorted(
        merged_units,
        key=lambda unit: (
            _number(unit.get("start")) or 0.0,
            _number(unit.get("end")) or 0.0,
            str(unit.get("text") or ""),
        ),
    )


def _is_reliable_wording_candidate(unit: dict[str, Any]) -> bool:
    matched_count = len(unit.get("matched_fw_indices") or [])
    term_count = _int(unit.get("term_count"))
    match_ratio = _number(unit.get("match_ratio")) or 0.0
    return term_count >= 4 and matched_count >= 3 and match_ratio >= _MIN_UNIT_MATCH_RATIO


def _fw_overlap_count(left: dict[str, Any], right: dict[str, Any]) -> int:
    left_indices = {_int(index) for index in left.get("matched_fw_indices") or []}
    right_indices = {_int(index) for index in right.get("matched_fw_indices") or []}
    return len({index for index in left_indices.intersection(right_indices) if index >= 0})


def _is_textual_completion(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_text = normalized_compare_text(str(left.get("text") or ""))
    right_text = normalized_compare_text(str(right.get("text") or ""))
    if not left_text or not right_text:
        return False
    return right_text in left_text or left_text in right_text


def _restore_internal_fw_hole(unit: dict[str, Any], fw_words: list[dict[str, Any]]) -> dict[str, Any]:
    matched_indices = sorted(
        {
            _int(index)
            for index in unit.get("matched_fw_indices") or []
            if 0 <= _int(index) < len(fw_words)
        }
    )
    if len(matched_indices) < 2:
        return unit
    for previous_index, next_index in zip(matched_indices, matched_indices[1:], strict=False):
        run = list(range(previous_index + 1, next_index))
        if _is_meaningful_fw_hole(run, fw_words):
            start_index = matched_indices[0]
            end_index = matched_indices[-1]
            repaired = dict(unit)
            repaired["text"] = _fw_text(fw_words[start_index : end_index + 1])
            repaired["start"] = fw_words[start_index]["start"]
            repaired["end"] = fw_words[end_index]["end"]
            repaired["covered_fw_indices"] = list(range(start_index, end_index + 1))
            return repaired
    return unit


def _covered_fw_indices(units: list[dict[str, Any]]) -> set[int]:
    covered: set[int] = set()
    for unit in units:
        covered_indices = unit.get("covered_fw_indices")
        if covered_indices:
            covered.update(_int(index) for index in covered_indices)
            continue
        covered.update(_int(index) for index in unit.get("matched_fw_indices") or [])
    return {index for index in covered if index >= 0}


def _uncovered_fw_runs(fw_words: list[dict[str, Any]], covered_indices: set[int]) -> list[list[int]]:
    runs: list[list[int]] = []
    current: list[int] = []
    for index in range(len(fw_words)):
        if index in covered_indices:
            if current:
                runs.append(current)
                current = []
            continue
        current.append(index)
    if current:
        runs.append(current)
    return runs


def _is_meaningful_fw_hole(run: list[int], fw_words: list[dict[str, Any]]) -> bool:
    if len(run) < _MIN_FW_HOLE_WORDS:
        return False
    start = _number(fw_words[run[0]].get("start"))
    end = _number(fw_words[run[-1]].get("end"))
    if start is None or end is None or end - start < _MIN_FW_HOLE_DURATION_SEC:
        return False
    text = _fw_text([fw_words[index] for index in run])
    return len(_terms(text)) >= _MIN_FW_HOLE_WORDS


def _fw_hole_unit(run: list[int], fw_words: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "text": _fw_text([fw_words[index] for index in run]),
        "start": fw_words[run[0]]["start"],
        "end": fw_words[run[-1]]["end"],
        "covered_fw_indices": run,
    }


def _fw_text(words: list[dict[str, Any]]) -> str:
    return _join_text([str(word.get("text") or "").strip() for word in words])


def _align_narration_units_with_cursor(
    candidate_full: str,
    fw_words: list[dict[str, Any]],
    cursor: int,
) -> tuple[list[dict[str, Any]], int]:
    sentences = _sentences(candidate_full)
    if not sentences or not fw_words:
        return [], cursor

    units = []
    for sentence in sentences:
        match = _match_sentence_to_fw_words(sentence, fw_words, cursor)
        if match is None:
            continue
        start_index, end_index, _first_term_index, _last_term_index, matched_word_indices = match
        cursor = end_index + 1
        units.append(
            {
                "text": sentence,
                "start": fw_words[start_index]["start"],
                "end": fw_words[end_index]["end"],
                "matched_fw_indices": [_int(fw_words[index].get("fw_index")) for index in matched_word_indices],
                "term_count": len(_terms(sentence)),
                "match_ratio": len(matched_word_indices) / max(1, len(_terms(sentence))),
            }
        )
    return units, cursor


def _match_sentence_to_fw_words(
    sentence: str,
    fw_words: list[dict[str, Any]],
    cursor: int,
) -> tuple[int, int, int, int, list[int]] | None:
    terms = _terms(sentence)
    if not terms:
        return None
    matches: list[tuple[int, int]] = []
    search_from = cursor
    for term_index, term in enumerate(terms):
        matched_index = _find_next_word_index(term, fw_words, search_from)
        if matched_index is None:
            continue
        matches.append((term_index, matched_index))
        search_from = matched_index + 1

    if not matches:
        return None
    matches = _trim_matches_after_large_time_gap(matches, fw_words)
    if not matches:
        return None
    matched_ratio = len(matches) / max(1, len(terms))
    if len(terms) <= 3:
        if len(matches) >= 2:
            return matches[0][1], matches[-1][1], matches[0][0], matches[-1][0], [match[1] for match in matches]
        return None
    if len(matches) < _MIN_UNIT_MATCHED_TERMS and matched_ratio < _MIN_UNIT_MATCH_RATIO:
        return None
    if matched_ratio < _MIN_UNIT_MATCH_RATIO:
        return None
    return matches[0][1], matches[-1][1], matches[0][0], matches[-1][0], [match[1] for match in matches]


def _trim_matches_after_large_time_gap(
    matches: list[tuple[int, int]],
    fw_words: list[dict[str, Any]],
) -> list[tuple[int, int]]:
    if len(matches) <= 1:
        return matches
    kept = [matches[0]]
    for match in matches[1:]:
        previous_word = fw_words[kept[-1][1]]
        current_word = fw_words[match[1]]
        previous_end = _number(previous_word.get("end"))
        current_start = _number(current_word.get("start"))
        if (
            previous_end is not None
            and current_start is not None
            and current_start - previous_end > _MAX_MATCHED_WORD_GAP_SEC
        ):
            break
        kept.append(match)
    return kept


def _find_next_word_index(term: str, fw_words: list[dict[str, Any]], search_from: int) -> int | None:
    normalized_term = normalized_compare_text(term)
    variants = _term_variants(normalized_term)
    if not variants:
        return None
    for index in range(max(0, search_from), len(fw_words)):
        normalized_word = str(fw_words[index].get("normalized") or "")
        if not normalized_word:
            continue
        if any(_term_matches_word(variant, normalized_word) for variant in variants):
            return index
    return None


def _term_matches_word(term: str, word: str) -> bool:
    if not term or not word:
        return False
    if term == word:
        return True
    if min(len(term), len(word)) >= 2 and (term in word or word in term):
        return True
    if len(term) >= 3 and len(word) >= 3 and (term[:3] == word[:3] or term[-3:] == word[-3:]):
        return True
    return False


def _term_variants(term: str) -> set[str]:
    variants = {term}
    digit_to_korean = {
        "1": "첫",
        "2": "두",
        "3": "세",
        "10": "십",
    }
    if term in digit_to_korean:
        variants.add(digit_to_korean[term])
    return {variant for variant in variants if variant}


def _subtitle_units(raw_segments: Any) -> list[dict[str, Any]]:
    units = []
    for segment in raw_segments or []:
        if not isinstance(segment, dict):
            continue
        text = str(segment.get("text") or "").strip()
        start = _number(segment.get("start_time_sec"))
        end = _number(segment.get("end_time_sec"))
        if not text or start is None or end is None or end <= start:
            continue
        unit = {"text": text, "start": start, "end": end}
        unit_id = str(segment.get("unit_id") or "").strip()
        if unit_id:
            unit["unit_id"] = unit_id
        preferred_scene_number = _int(segment.get("preferred_scene_number"))
        if preferred_scene_number:
            unit["preferred_scene_number"] = preferred_scene_number
        units.append(unit)
    return sorted(units, key=lambda unit: (unit["start"], unit["end"], unit["text"]))


def _unit_ids(units: list[dict[str, Any]]) -> list[str]:
    ids = []
    seen = set()
    for unit in units:
        unit_id = str(unit.get("unit_id") or "").strip()
        if not unit_id or unit_id in seen:
            continue
        ids.append(unit_id)
        seen.add(unit_id)
    return ids


def _assign_unit_scene(unit: dict[str, Any], scenes: list[dict[str, Any]]) -> int:
    start = _number(unit.get("start"))
    end = _number(unit.get("end"))
    if start is None or end is None or end <= start:
        return 0
    duration = max(0.001, end - start)
    overlaps = [
        (scene, max(0.0, min(end, scene["end"]) - max(start, scene["start"])))
        for scene in scenes
    ]
    overlaps = [(scene, overlap) for scene, overlap in overlaps if overlap > 0]
    if not overlaps:
        midpoint = start + (duration / 2)
        return _scene_containing_time(scenes, midpoint) or _nearest_scene(scenes, midpoint)

    overlaps.sort(key=lambda item: (-item[1], item[0]["start"], item[0]["scene_number"]))
    best_scene, best_overlap = overlaps[0]
    best_ratio = best_overlap / duration
    preferred_scene_number = _int(unit.get("preferred_scene_number"))
    if preferred_scene_number:
        for scene, overlap in overlaps:
            if int(scene["scene_number"]) != preferred_scene_number:
                continue
            preferred_ratio = overlap / duration
            if preferred_ratio >= 0.35 or best_ratio - preferred_ratio <= _OWNERSHIP_CLOSE_RATIO_DELTA:
                return preferred_scene_number
            break
    if best_ratio >= _OWNERSHIP_STRONG_OVERLAP_RATIO:
        return int(best_scene["scene_number"])

    start_scene = _scene_containing_time(scenes, start)
    if start_scene:
        if len(overlaps) == 1:
            return start_scene
        second_ratio = overlaps[1][1] / duration
        if abs(best_ratio - second_ratio) <= _OWNERSHIP_CLOSE_RATIO_DELTA:
            return start_scene
    return int(best_scene["scene_number"])


def _scene_containing_time(scenes: list[dict[str, Any]], time_sec: float) -> int:
    for scene in scenes:
        if scene["start"] <= time_sec < scene["end"]:
            return int(scene["scene_number"])
    return 0


def _nearest_scene(scenes: list[dict[str, Any]], time_sec: float) -> int:
    if not scenes:
        return 0
    nearest = min(
        scenes,
        key=lambda scene: min(abs(time_sec - scene["start"]), abs(time_sec - scene["end"])),
    )
    return int(nearest["scene_number"])


def _sentences(value: str) -> list[str]:
    return [sentence.strip() for sentence in _SENTENCE_SPLIT_RE.split(str(value or "").strip()) if sentence.strip()]


def _terms(value: str) -> list[str]:
    return [
        normalized_compare_text(match.group(0))
        for match in _WORD_RE.finditer(str(value or ""))
        if normalized_compare_text(match.group(0))
    ]


def _join_text(values: list[str]) -> str:
    return " ".join(value.strip() for value in values if value.strip()).strip()


def _dedupe_texts(values: list[str]) -> list[str]:
    result = []
    seen = set()
    for value in values:
        text = str(value or "").strip()
        normalized = normalized_compare_text(text)
        if not text or not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(text)
    return result


def _dedupe_contained_texts(values: list[str]) -> list[str]:
    result: list[str] = []
    normalized_result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        normalized = normalized_compare_text(text)
        if not text or not normalized:
            continue
        if any(normalized in existing for existing in normalized_result):
            continue
        replaced = False
        for index, existing in enumerate(normalized_result):
            if existing in normalized:
                result[index] = text
                normalized_result[index] = normalized
                replaced = True
                break
        if not replaced:
            result.append(text)
            normalized_result.append(normalized)
    return result


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0
