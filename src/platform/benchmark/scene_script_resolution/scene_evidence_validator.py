from __future__ import annotations

import re
from typing import Any

from src.platform.benchmark.scene_script_resolution.evidence import normalized_compare_text

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？…])\s+|\n+")
_SPEECH_PRESENCE_MIN_OVERLAP_CHARS = 4
_SPEECH_PRESENCE_MIN_OVERLAP_RATIO = 0.42
_SPEECH_PRESENCE_MAX_UNSUPPORTED_TAIL_CHARS = 10
_SPEECH_PRESENCE_MIN_UNIT_CHARS = 6
_SPEECH_PRESENCE_SNAPSHOT_CANDIDATE_LIMIT = 40
_UNSUPPORTED_TAIL_SCREEN_MARKER_RE = re.compile(r"[0-9]|ㅋ|ㅎ|예고|업로드|예정|기간|할인|가격|₩")
_SELECTED_UNIT_MAX_UNSUPPORTED_TAIL_CHARS = 3


class SceneScriptResolutionValidationError(ValueError):
    """Raised when the script resolver output violates transcript/display contracts."""

    def __init__(self, message: str, *, snapshot: dict[str, Any] | None = None, field: str = "scene"):
        super().__init__(message)
        self.snapshot = snapshot or {}
        self.field = field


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
    unit_catalog = _unit_catalog(evidence)
    result: dict[int, dict[str, Any]] = {}
    for value in response_payload.get("scenes") or []:
        scene = dict(value or {}) if isinstance(value, dict) else {}
        scene_number, resolution = _validate_scene_payload(scene, evidence_by_scene, unit_catalog)
        result[scene_number] = resolution
    _validate_unique_unit_ownership(result)
    return result


def collect_scene_script_resolution_validation_errors(
    *,
    response_payload: dict[str, Any],
    evidence: dict[str, Any],
) -> list[SceneScriptResolutionValidationError]:
    evidence_by_scene = {
        int(scene.get("scene_number") or 0): scene
        for scene in evidence.get("scenes") or []
        if isinstance(scene, dict)
    }
    unit_catalog = _unit_catalog(evidence)
    errors: list[SceneScriptResolutionValidationError] = []
    validated: dict[int, dict[str, Any]] = {}
    for value in response_payload.get("scenes") or []:
        scene = dict(value or {}) if isinstance(value, dict) else {}
        try:
            scene_number, resolution = _validate_scene_payload(scene, evidence_by_scene, unit_catalog)
            if scene_number:
                validated[scene_number] = resolution
        except SceneScriptResolutionValidationError as exc:
            errors.append(exc)
    try:
        _validate_unique_unit_ownership(validated)
    except SceneScriptResolutionValidationError as exc:
        errors.append(exc)
    return errors


def _validate_scene_payload(
    scene: dict[str, Any],
    evidence_by_scene: dict[int, dict[str, Any]],
    unit_catalog: dict[str, dict[str, Any]],
) -> tuple[int, dict[str, Any]]:
    scene_number = int(float(scene.get("scene_number") or 0))
    scene_evidence = evidence_by_scene.get(scene_number)
    if not scene_number or scene_evidence is None:
        raise SceneScriptResolutionValidationError(f"unknown scene_number: {scene_number}")

    display_script = _string(scene.get("display_script"))
    spoken_transcript = _string(scene.get("spoken_transcript"))
    spoken_unit_ids = _unit_ids(scene.get("spoken_unit_ids"))
    display_unit_ids = _unit_ids(scene.get("display_unit_ids"))
    if spoken_unit_ids:
        _validate_scene_unit_ids(
            unit_ids=spoken_unit_ids,
            expected_prefix="s_",
            unit_catalog=unit_catalog,
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="spoken",
        )
    if display_unit_ids:
        _validate_scene_unit_ids(
            unit_ids=display_unit_ids,
            expected_prefix="d_",
            unit_catalog=unit_catalog,
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="display",
        )
    if spoken_unit_ids and not spoken_transcript:
        _raise_scene_validation_error(
            "spoken_unit_ids selected but spoken_transcript is empty",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="spoken",
        )
    if display_unit_ids and not display_script:
        _raise_scene_validation_error(
            "display_unit_ids selected but display_script is empty",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="display",
        )
    if spoken_transcript and _requires_scene_local_speech_confirmation(scene_evidence):
        _raise_scene_validation_error(
            "spoken_transcript has no scene-local speech confirmation",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="spoken",
        )
    if spoken_transcript and not _has_speech_evidence_or_presence(scene_evidence):
        _raise_scene_validation_error(
            "spoken_transcript has no speech evidence",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="spoken",
        )
    if display_script and not _has_subtitle_evidence(scene_evidence):
        _raise_scene_validation_error(
            "display_script has no subtitle evidence",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="display",
        )
    if spoken_transcript and not _is_supported_spoken_transcript(spoken_transcript, scene_evidence):
        _raise_scene_validation_error(
            "spoken_transcript is not supported by speech evidence",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="spoken",
        )
    if spoken_transcript and spoken_unit_ids and not _is_supported_by_selected_units(
        spoken_transcript,
        scene_evidence,
        unit_ids=spoken_unit_ids,
        candidates_key="spoken_unit_candidates",
        unit_catalog=unit_catalog,
    ):
        _raise_scene_validation_error(
            "spoken_transcript is not supported by selected spoken units",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="spoken",
        )
    if display_script and not _is_supported_by_evidence_text(
        display_script,
        scene_evidence,
        full_text_key="subtitle_full_text",
        candidates_key="subtitle_candidates",
    ):
        _raise_scene_validation_error(
            "display_script is not supported by subtitle evidence",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="display",
        )
    if display_script and display_unit_ids and not _is_supported_by_selected_units(
        display_script,
        scene_evidence,
        unit_ids=display_unit_ids,
        candidates_key="display_unit_candidates",
        unit_catalog=unit_catalog,
    ):
        _raise_scene_validation_error(
            "display_script is not supported by selected display units",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="display",
        )
    if _contains_persistent_overlay(display_script, scene_evidence):
        _raise_scene_validation_error(
            "display_script contains persistent overlay",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="display",
        )
    if _contains_repeated_sentence(display_script):
        _raise_scene_validation_error(
            "display_script contains repeated sentence",
            scene_number=scene_number,
            spoken_transcript=spoken_transcript,
            display_script=display_script,
            scene_evidence=scene_evidence,
            field="display",
        )

    return scene_number, {
        "spoken_transcript": spoken_transcript,
        "spoken_unit_ids": spoken_unit_ids,
        "spoken_sentence_ids": _unit_ids(scene.get("spoken_sentence_ids")),
        "display_script": display_script,
        "display_unit_ids": display_unit_ids,
        "display_sentence_ids": _unit_ids(scene.get("display_sentence_ids")),
        "reason": _string(scene.get("reason")),
        "confidence": _confidence(scene.get("confidence")),
    }


def _raise_scene_validation_error(
    reason: str,
    *,
    scene_number: int,
    spoken_transcript: str,
    display_script: str,
    scene_evidence: dict[str, Any],
    field: str,
) -> None:
    snapshot = _validation_snapshot(
        reason=reason,
        scene_number=scene_number,
        spoken_transcript=spoken_transcript,
        display_script=display_script,
        scene_evidence=scene_evidence,
    )
    snapshot["field"] = field
    raise SceneScriptResolutionValidationError(
        f"scene {scene_number} {reason}",
        snapshot=snapshot,
        field=field,
    )


def _unit_ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    ids = []
    seen = set()
    for item in value:
        unit_id = _string(item)
        if not unit_id or unit_id in seen:
            continue
        ids.append(unit_id)
        seen.add(unit_id)
    return ids


def _validate_scene_unit_ids(
    *,
    unit_ids: list[str],
    expected_prefix: str,
    unit_catalog: dict[str, dict[str, Any]],
    scene_number: int,
    spoken_transcript: str,
    display_script: str,
    scene_evidence: dict[str, Any],
    field: str,
) -> None:
    for unit_id in unit_ids:
        if not unit_id.startswith(expected_prefix):
            _raise_scene_validation_error(
                f"unit id has invalid prefix: {unit_id}",
                scene_number=scene_number,
                spoken_transcript=spoken_transcript,
                display_script=display_script,
                scene_evidence=scene_evidence,
                field=field,
            )
        if unit_catalog and unit_id not in unit_catalog:
            _raise_scene_validation_error(
                f"unknown unit id: {unit_id}",
                scene_number=scene_number,
                spoken_transcript=spoken_transcript,
                display_script=display_script,
                scene_evidence=scene_evidence,
                field=field,
            )


def _validate_unique_unit_ownership(resolutions: dict[int, dict[str, Any]]) -> None:
    owners: dict[str, int] = {}
    for scene_number, resolution in resolutions.items():
        for unit_id in [*_unit_ids(resolution.get("spoken_unit_ids")), *_unit_ids(resolution.get("display_unit_ids"))]:
            previous_scene_number = owners.get(unit_id)
            if previous_scene_number is not None and previous_scene_number != scene_number:
                raise SceneScriptResolutionValidationError(
                    f"unit id is used by multiple scenes: {unit_id}",
                    snapshot={
                        "reason": "duplicate_unit_ownership",
                        "unit_id": unit_id,
                        "scene_number": scene_number,
                        "previous_scene_number": previous_scene_number,
                        "target_scene_numbers": [previous_scene_number, scene_number],
                        "field": "scene",
                    },
                    field="scene",
                )
            owners[unit_id] = scene_number


def _validation_snapshot(
    *,
    reason: str,
    scene_number: int,
    spoken_transcript: str,
    display_script: str,
    scene_evidence: dict[str, Any],
) -> dict[str, Any]:
    signal = scene_evidence.get("speech_presence_signal") if isinstance(scene_evidence, dict) else {}
    return {
        "reason": reason,
        "scene_number": scene_number,
        "time_range": _clip(_string(scene_evidence.get("time_range")), 40),
        "scene_role": _clip(_string(scene_evidence.get("scene_role")), 40),
        "candidate_spoken_transcript": _clip(spoken_transcript, 240),
        "candidate_display_script": _clip(display_script, 240),
        "speech_full_text": _clip(_string(scene_evidence.get("speech_full_text")), 240),
        "subtitle_full_text": _clip(_string(scene_evidence.get("subtitle_full_text")), 240),
        "speech_presence": {
            "present": bool(signal.get("present")) if isinstance(signal, dict) else False,
            "scope": _clip(_string(signal.get("scope")) if isinstance(signal, dict) else "", 40),
            "wording_trusted": bool(signal.get("wording_trusted")) if isinstance(signal, dict) else False,
            "text": _clip(_speech_presence_source_text(scene_evidence), 240),
            "candidates": _speech_presence_snapshot_candidates(signal),
        },
        "spoken_validation_units": _spoken_validation_units(spoken_transcript),
    }


def _unit_catalog(evidence: dict[str, Any]) -> dict[str, dict[str, Any]]:
    catalog: dict[str, dict[str, Any]] = {}
    for key in ("speech_units", "display_units", "fw_word_units", "word_units"):
        for unit in evidence.get(key) or []:
            if not isinstance(unit, dict):
                continue
            unit_id = _string(unit.get("unit_id"))
            if unit_id:
                catalog[unit_id] = unit
    for scene in evidence.get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        for key in ("spoken_unit_candidates", "display_unit_candidates", "word_unit_candidates"):
            for unit in scene.get(key) or []:
                if not isinstance(unit, dict):
                    continue
                unit_id = _string(unit.get("unit_id"))
                if unit_id:
                    catalog.setdefault(unit_id, unit)
    return catalog


def _speech_presence_snapshot_candidates(signal: Any) -> list[dict[str, Any]]:
    if not isinstance(signal, dict):
        return []
    candidates = []
    for candidate in signal.get("candidates") or []:
        if not isinstance(candidate, dict):
            continue
        candidates.append(
            {
                "start_time_sec": candidate.get("start_time_sec"),
                "end_time_sec": candidate.get("end_time_sec"),
                "scope": _clip(_string(candidate.get("scope")), 40),
                "wording_trusted": bool(candidate.get("wording_trusted")),
                "text": _clip(_string(candidate.get("text")), 180),
            }
        )
    return candidates[:_SPEECH_PRESENCE_SNAPSHOT_CANDIDATE_LIMIT]


def _has_speech_evidence(scene_evidence: dict[str, Any]) -> bool:
    return bool(_string(scene_evidence.get("speech_full_text")) or scene_evidence.get("speech_candidates"))


def _has_speech_evidence_or_presence(scene_evidence: dict[str, Any]) -> bool:
    return _has_speech_evidence(scene_evidence) or _has_speech_presence_signal(scene_evidence)


def _has_speech_presence_signal(scene_evidence: dict[str, Any]) -> bool:
    signal = scene_evidence.get("speech_presence_signal")
    return isinstance(signal, dict) and bool(signal.get("present"))


def _requires_scene_local_speech_confirmation(scene_evidence: dict[str, Any]) -> bool:
    if not bool(scene_evidence.get("speech_confirmation_has_word_timing")):
        return False
    signal = scene_evidence.get("speech_presence_signal")
    if not isinstance(signal, dict):
        return True
    return not any(
        isinstance(candidate, dict) and _string(candidate.get("scope")) == "scene_local"
        for candidate in signal.get("candidates") or []
    )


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


def _is_supported_by_selected_units(
    value: str,
    scene_evidence: dict[str, Any],
    *,
    unit_ids: list[str],
    candidates_key: str,
    unit_catalog: dict[str, dict[str, Any]],
) -> bool:
    output = normalized_compare_text(value)
    if not output:
        return True
    selected_ids = set(unit_ids)
    selected = [
        _string(candidate.get("text"))
        for candidate in scene_evidence.get(candidates_key) or []
        if isinstance(candidate, dict) and _string(candidate.get("unit_id")) in selected_ids
    ]
    selected.extend(
        _string(unit_catalog[unit_id].get("text"))
        for unit_id in unit_ids
        if unit_id in unit_catalog and _string(unit_catalog[unit_id].get("text"))
    )
    source = normalized_compare_text(" ".join(text for text in selected if text))
    if not source:
        return False
    if output in source:
        return True
    if not output.startswith(source):
        return False
    return len(output[len(source):]) <= _SELECTED_UNIT_MAX_UNSUPPORTED_TAIL_CHARS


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


def _clip(value: str, limit: int) -> str:
    text = _string(value)
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _string(value: Any) -> str:
    return str(value or "").strip()
