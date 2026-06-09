from __future__ import annotations

import re
from typing import Any

from src.platform.benchmark.scene_script_resolution.evidence import normalized_compare_text

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？…])\s+|\n+")
_SPEECH_PRESENCE_MIN_OVERLAP_CHARS = 4
_SPEECH_PRESENCE_MIN_OVERLAP_RATIO = 0.42
_SPEECH_PRESENCE_MAX_UNSUPPORTED_TAIL_CHARS = 10
_SPEECH_PRESENCE_MIN_UNIT_CHARS = 6
_UNSUPPORTED_TAIL_SCREEN_MARKER_RE = re.compile(r"[0-9]|ㅋ|ㅎ|예고|업로드|예정|기간|할인|가격|₩")


class SceneScriptResolutionValidationError(ValueError):
    """Raised when the script resolver output violates transcript/display contracts."""


def validate_scene_script_resolution(
    *,
    response_payload: dict[str, Any],
    evidence: dict[str, Any],
) -> dict[int, dict[str, Any]]:
    evidence_by_scene = {
        int(scene.get("scene_number") or 0): scene
        for scene in evidence.get("scenes") or []
        if isinstance(scene, dict)
    }
    result: dict[int, dict[str, Any]] = {}
    for value in response_payload.get("scenes") or []:
        scene = dict(value or {}) if isinstance(value, dict) else {}
        scene_number = int(float(scene.get("scene_number") or 0))
        scene_evidence = evidence_by_scene.get(scene_number)
        if not scene_number or scene_evidence is None:
            raise SceneScriptResolutionValidationError(f"unknown scene_number: {scene_number}")

        display_script = _string(scene.get("display_script"))
        spoken_transcript = _string(scene.get("spoken_transcript"))
        if spoken_transcript and not _has_speech_evidence_or_presence(scene_evidence):
            raise SceneScriptResolutionValidationError(f"scene {scene_number} spoken_transcript has no speech evidence")
        if display_script and not _has_subtitle_evidence(scene_evidence):
            raise SceneScriptResolutionValidationError(f"scene {scene_number} display_script has no subtitle evidence")
        if spoken_transcript and not _is_supported_spoken_transcript(spoken_transcript, scene_evidence):
            raise SceneScriptResolutionValidationError(
                f"scene {scene_number} spoken_transcript is not supported by speech evidence"
            )
        if display_script and not _is_supported_by_evidence_text(
            display_script,
            scene_evidence,
            full_text_key="subtitle_full_text",
            candidates_key="subtitle_candidates",
        ):
            raise SceneScriptResolutionValidationError(
                f"scene {scene_number} display_script is not supported by subtitle evidence"
            )
        if _contains_persistent_overlay(display_script, scene_evidence):
            raise SceneScriptResolutionValidationError(f"scene {scene_number} display_script contains persistent overlay")
        if _contains_repeated_sentence(display_script):
            raise SceneScriptResolutionValidationError(f"scene {scene_number} display_script contains repeated sentence")

        result[scene_number] = {
            "spoken_transcript": spoken_transcript,
            "display_script": display_script,
            "reason": _string(scene.get("reason")),
            "confidence": _confidence(scene.get("confidence")),
        }
    return result


def _has_speech_evidence(scene_evidence: dict[str, Any]) -> bool:
    return bool(_string(scene_evidence.get("speech_full_text")) or scene_evidence.get("speech_candidates"))


def _has_speech_evidence_or_presence(scene_evidence: dict[str, Any]) -> bool:
    return _has_speech_evidence(scene_evidence) or _has_speech_presence_signal(scene_evidence)


def _has_speech_presence_signal(scene_evidence: dict[str, Any]) -> bool:
    signal = scene_evidence.get("speech_presence_signal")
    return isinstance(signal, dict) and bool(signal.get("present"))


def _has_subtitle_evidence(scene_evidence: dict[str, Any]) -> bool:
    return bool(_string(scene_evidence.get("subtitle_full_text")) or scene_evidence.get("subtitle_candidates"))


def _is_supported_spoken_transcript(value: str, scene_evidence: dict[str, Any]) -> bool:
    supported_by_speech = _is_supported_by_evidence_text(
        value,
        scene_evidence,
        full_text_key="speech_full_text",
        candidates_key="speech_candidates",
    )
    supported_by_subtitle_with_presence = (
        _has_speech_presence_signal(scene_evidence)
        and _is_supported_by_evidence_text(
            value,
            scene_evidence,
            full_text_key="subtitle_full_text",
            candidates_key="subtitle_candidates",
        )
        and _is_supported_by_speech_presence_text(value, scene_evidence)
    )
    if not supported_by_speech and not supported_by_subtitle_with_presence:
        return False
    if _has_speech_presence_signal(scene_evidence) and _speech_presence_source_text(scene_evidence):
        return _is_compatible_with_speech_presence_flow(value, scene_evidence)
    return True


def _is_supported_by_speech_presence_text(value: str, scene_evidence: dict[str, Any]) -> bool:
    output = normalized_compare_text(value)
    if not output:
        return True
    source = normalized_compare_text(_speech_presence_source_text(scene_evidence))
    if not source:
        return False
    if output in source or source in output:
        return True
    match = _longest_common_substring_match(output, source)
    return _speech_presence_match_is_acceptable(output, match)


def _is_compatible_with_speech_presence_flow(value: str, scene_evidence: dict[str, Any]) -> bool:
    source = normalized_compare_text(_speech_presence_source_text(scene_evidence))
    if not source:
        return True
    for unit in _spoken_validation_units(value):
        if unit in source or source in unit:
            continue
        match = _longest_common_substring_match(unit, source)
        if not _speech_presence_match_is_acceptable(unit, match):
            return False
    return True


def _speech_presence_match_is_acceptable(output: str, match: dict[str, int]) -> bool:
    overlap = int(match.get("length") or 0)
    if overlap < _SPEECH_PRESENCE_MIN_OVERLAP_CHARS:
        return False
    ratio = overlap / max(1, len(output))
    if ratio < _SPEECH_PRESENCE_MIN_OVERLAP_RATIO:
        return False
    tail_start = int(match.get("left_start") or 0) + overlap
    unsupported_tail = output[tail_start:]
    if unsupported_tail and _UNSUPPORTED_TAIL_SCREEN_MARKER_RE.search(unsupported_tail):
        return False
    return len(unsupported_tail) <= _SPEECH_PRESENCE_MAX_UNSUPPORTED_TAIL_CHARS


def _speech_presence_source_text(scene_evidence: dict[str, Any]) -> str:
    signal = scene_evidence.get("speech_presence_signal")
    if not isinstance(signal, dict):
        return ""
    return " ".join(
        _string(candidate.get("text"))
        for candidate in signal.get("candidates") or []
        if isinstance(candidate, dict)
    )


def _spoken_validation_units(value: str) -> list[str]:
    units = [
        normalized_compare_text(unit)
        for unit in _SENTENCE_SPLIT_RE.split(_string(value))
        if len(normalized_compare_text(unit)) >= _SPEECH_PRESENCE_MIN_UNIT_CHARS
    ]
    return units or [normalized_compare_text(value)]


def _longest_common_substring_match(left: str, right: str) -> dict[str, int]:
    if not left or not right:
        return {"length": 0, "left_start": 0}
    previous = [0] * (len(right) + 1)
    best = 0
    best_left_end = 0
    for left_index, left_char in enumerate(left, 1):
        current = [0] * (len(right) + 1)
        for index, right_char in enumerate(right, 1):
            if left_char == right_char:
                current[index] = previous[index - 1] + 1
                if current[index] > best:
                    best = current[index]
                    best_left_end = left_index
        previous = current
    return {"length": best, "left_start": max(0, best_left_end - best)}


def _is_supported_by_evidence_text(
    value: str,
    scene_evidence: dict[str, Any],
    *,
    full_text_key: str,
    candidates_key: str,
) -> bool:
    output = normalized_compare_text(value)
    if not output:
        return True

    evidence_text = _string(scene_evidence.get(full_text_key))
    candidate_text = " ".join(
        _string(candidate.get("text"))
        for candidate in scene_evidence.get(candidates_key) or []
        if isinstance(candidate, dict)
    )
    source = normalized_compare_text(" ".join(part for part in (evidence_text, candidate_text) if part))
    return bool(source and output in source)


def _contains_persistent_overlay(display_script: str, scene_evidence: dict[str, Any]) -> bool:
    display = normalized_compare_text(display_script)
    if not display:
        return False
    for overlay in scene_evidence.get("persistent_overlay_candidates") or []:
        normalized = normalized_compare_text(overlay)
        if normalized and normalized in display:
            return True
    return False


def _contains_repeated_sentence(value: str) -> bool:
    units = [_unit for _unit in (_string(unit) for unit in _SENTENCE_SPLIT_RE.split(_string(value))) if _unit]
    normalized_units = [normalized_compare_text(unit) for unit in units if len(normalized_compare_text(unit)) >= 10]
    return len(normalized_units) != len(set(normalized_units))


def _confidence(value: Any) -> str:
    text = _string(value).upper()
    return text if text in {"OBSERVED", "PARTIAL", "UNAVAILABLE"} else "PARTIAL"


def _string(value: Any) -> str:
    return str(value or "").strip()
