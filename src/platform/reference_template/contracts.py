from __future__ import annotations

import ast
import json
import re
from typing import Any

REFERENCE_TEMPLATE_CREATION_MODE = "reference_template"
REFERENCE_TEMPLATE_CONTRACT_VERSION = "reference_template.v1"

MAX_SLOTS = 24
MAX_SOURCE_MAPPINGS = 32
MAX_REPLACEMENT_DIRECTIVES = 32
MAX_GENERATION_CONTEXT_CHARS = 12000
_TRANSITION_LABELS = {
    "cut": "바로 다음 장면으로 전환",
    "jump_cut": "같은 구도에서 시간을 건너뛰듯 끊어 전환",
    "match_cut": "비슷한 구도/동작/형태를 맞춰 전환",
    "fade": "서서히 사라지거나 나타나며 전환",
    "dissolve": "두 장면이 겹치며 전환",
    "slide": "화면이 밀리듯 전환",
    "wipe": "화면을 쓸고 지나가듯 전환",
    "zoom": "줌 움직임으로 전환",
    "whip_pan": "빠른 카메라 회전/모션 블러로 전환",
    "flash": "번쩍이는 빛으로 전환",
    "glitch": "화면 깨짐/노이즈 효과로 전환",
    "mask": "물체가 화면을 가렸다가 다음 장면으로 전환",
    "hold": "같은 화면 유지 후 전환",
    "unknown": "전환 방식 판단 불가",
}


class ReferenceTemplateContractError(ValueError):
    pass


def normalize_reference_template_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ReferenceTemplateContractError("referenceTemplate must be an object")

    display_framework = _normalize_display_framework(_pick(payload, "displayFramework", "display_framework"))
    slots = _normalize_slots(_pick(payload, "slots"))
    source_mappings = _normalize_source_mappings(_pick(payload, "sourceMappings", "source_mappings"))
    replacement_directives = _normalize_replacement_directives(
        _pick(payload, "replacementDirectives", "replacement_directives")
    )
    scene_adaptation_drafts = _normalize_scene_adaptation_drafts(
        _pick(payload, "sceneAdaptationDrafts", "scene_adaptation_drafts")
    )
    adapted_scenes = _normalize_adapted_scenes(_pick(payload, "adaptedScenes", "adapted_scenes"))
    fixed_overlay_note = _normalize_fixed_overlay_note(_pick(payload, "fixedOverlayNote", "fixed_overlay_note"))
    generation_context = _normalize_generation_context(_pick(payload, "generationContext", "generation_context"))

    _validate_generation_context_budget(generation_context)
    return {
        "contractVersion": _string_value(
            _pick(payload, "contractVersion", "contract_version"),
            REFERENCE_TEMPLATE_CONTRACT_VERSION,
        ),
        "displayFramework": display_framework,
        "slots": slots,
        "sourceMappings": source_mappings,
        "replacementDirectives": replacement_directives,
        "sceneAdaptationDrafts": scene_adaptation_drafts,
        "adaptedScenes": adapted_scenes,
        "fixedOverlayNote": fixed_overlay_note,
        "generationContext": generation_context,
    }


def compact_reference_template_for_generation(payload: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_reference_template_payload(payload)
    return {
        "contractVersion": normalized["contractVersion"],
        "displayFrameworkSummary": {
            "sceneCount": len(list(normalized["displayFramework"].get("scenes") or [])),
            "scenes": [
                {
                    "sceneId": scene.get("sceneId"),
                    "sourceSceneIds": list(scene.get("sourceSceneIds") or []),
                    "sceneNumber": scene.get("sceneNumber"),
                    "sceneTitle": _clip(scene.get("sceneTitle"), 120),
                    "scenePoint": _clip(scene.get("scenePoint"), 220),
                    "timeRange": scene.get("timeRange"),
                    "role": _clip(scene.get("role"), 80),
                    "subtitle": _clip(scene.get("subtitle"), 160),
                    "spokenTranscript": _clip(scene.get("spokenTranscript"), 180),
                    "scriptSource": _script_source_choice(scene),
                    "visualSummary": _clip(scene.get("visualSummary"), 180),
                    "transition": _normalize_transition(scene.get("transition")),
                    "slotIds": list(scene.get("slotIds") or [])[:8],
                }
                for scene in list(normalized["displayFramework"].get("scenes") or [])
                if isinstance(scene, dict)
            ],
        },
        "slots": [
            {
                "slotId": slot["slotId"],
                "label": _clip(slot.get("label"), 80),
                "prompt": _clip(slot.get("prompt"), 160),
                "originalText": _clip(slot.get("originalText"), 180),
                "reason": _clip(slot.get("reason"), 180),
                "replacementMode": slot.get("replacementMode"),
                "required": bool(slot.get("required")),
                "value": _clip(slot.get("value"), 220),
            }
            for slot in normalized["slots"][:MAX_SLOTS]
        ],
        "sourceMappings": normalized["sourceMappings"][:MAX_SOURCE_MAPPINGS],
        "replacementDirectives": normalized["replacementDirectives"][:MAX_REPLACEMENT_DIRECTIVES],
        "sceneAdaptationDrafts": normalized["sceneAdaptationDrafts"],
        "adaptedScenes": normalized["adaptedScenes"],
        "fixedOverlayNote": normalized["fixedOverlayNote"],
        "generationContext": dict(normalized["generationContext"]),
    }


def _normalize_display_framework(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReferenceTemplateContractError("displayFramework must be an object")
    scenes = value.get("scenes")
    if not isinstance(scenes, list):
        raise ReferenceTemplateContractError("displayFramework.scenes must be a list")
    return {
        "version": _string_value(value.get("version"), "display_framework.v1"),
        "summary": _clip(value.get("summary"), 500),
        "scenes": [
            _normalize_display_scene(scene, index)
            for index, scene in enumerate(scenes, 1)
        ],
    }


def _normalize_display_scene(scene: Any, index: int) -> dict[str, Any]:
    if not isinstance(scene, dict):
        raise ReferenceTemplateContractError("displayFramework.scenes[] must be objects")
    scene_id = _string_value(_pick(scene, "sceneId", "scene_id"), f"scene_{index}")
    return {
        "sceneId": scene_id,
        "sourceSceneIds": _unique_string_list(_pick(scene, "sourceSceneIds", "source_scene_ids")),
        "sceneNumber": _positive_int(_pick(scene, "sceneNumber", "scene_number"), index),
        "sceneTitle": _clip(_pick(scene, "sceneTitle", "scene_title", "title"), 120),
        "scenePoint": _clip(_pick(scene, "scenePoint", "scene_point", "point"), 220),
        "timeRange": _clip(_pick(scene, "timeRange", "time_range"), 40),
        "role": _clip(scene.get("role"), 80),
        "subtitle": _clip(_pick(scene, "subtitle", "onScreenText", "on_screen_text"), 320),
        "spokenTranscript": _clip(_pick(scene, "spokenTranscript", "spoken_transcript"), 420),
        "scriptSource": _script_source_choice(scene),
        "visualSummary": _clip(_pick(scene, "visualSummary", "visual_summary"), 320),
        "transition": _normalize_transition(scene.get("transition")),
        "slotIds": _string_list(_pick(scene, "slotIds", "slot_ids"))[:8],
    }


def _normalize_transition(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {
            "type": "unknown",
            "label": "전환 방식 판단 불가",
            "evidence": "",
            "confidence": 0.0,
        }
    transition_type = _string_value(_pick(value, "type", "transitionType", "transition_type"), "unknown")
    if transition_type not in _TRANSITION_LABELS:
        transition_type = "unknown"
    return {
        "type": transition_type,
        "label": _clip(value.get("label"), 120) or _transition_label(transition_type),
        "evidence": _clip(_pick(value, "evidence", "reason"), 240),
        "confidence": _bounded_float(value.get("confidence")),
    }


def _script_source_choice(value: dict[str, Any]) -> str:
    raw = _string_value(_pick(value, "scriptSource", "script_source", "scriptSourceChoice", "script_source_choice"), "")
    return "subtitle" if raw.strip().lower() == "subtitle" else "narration"


def _transition_label(transition_type: str) -> str:
    return _TRANSITION_LABELS.get(transition_type, _TRANSITION_LABELS["unknown"])


def _normalize_slots(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ReferenceTemplateContractError("slots must be a list")
    return [_normalize_slot(slot, index) for index, slot in enumerate(value[:MAX_SLOTS], 1)]


def _normalize_slot(slot: Any, index: int) -> dict[str, Any]:
    if not isinstance(slot, dict):
        raise ReferenceTemplateContractError("slots[] must be objects")
    slot_id = _string_value(_pick(slot, "slotId", "slot_id"), f"slot_{index}")
    return {
        "slotId": slot_id,
        "label": _clip(slot.get("label"), 100) or f"가변영역 {index}",
        "prompt": _clip(slot.get("prompt"), 240) or "변경할 내용을 입력해주세요.",
        "originalText": _clip(_pick(slot, "originalText", "original_text", "sourceText", "source_text"), 420),
        "reason": _clip(_pick(slot, "reason", "evidence"), 240),
        "replacementMode": _string_value(_pick(slot, "replacementMode", "replacement_mode"), "replace_text"),
        "required": bool(slot.get("required", True)),
        "value": _clip(_pick(slot, "value", "userValue", "user_value"), 500),
        "source": _normalize_source_ref(slot.get("source") or {}),
    }


def _normalize_replacement_directives(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ReferenceTemplateContractError("replacementDirectives must be a list")
    normalized = []
    for index, directive in enumerate(value[:MAX_REPLACEMENT_DIRECTIVES], 1):
        if not isinstance(directive, dict):
            raise ReferenceTemplateContractError("replacementDirectives[] must be objects")
        original_text = _clip(_pick(directive, "originalText", "original_text"), 240)
        replacement_text = _clip(_pick(directive, "replacementText", "replacement_text"), 240)
        if not original_text or not replacement_text or original_text == replacement_text:
            continue
        normalized.append(
            {
                "slotId": _string_value(_pick(directive, "slotId", "slot_id"), f"slot_{index}"),
                "label": _clip(directive.get("label"), 80),
                "originalText": original_text,
                "replacementText": replacement_text,
                "source": _string_value(directive.get("source"), "ai"),
                "applyTo": _normalize_apply_to(_pick(directive, "applyTo", "apply_to")),
            }
        )
    return normalized


def _normalize_apply_to(value: Any) -> list[str]:
    allowed = {"script", "visualGuide", "directorComment"}
    if not isinstance(value, list):
        return ["script", "visualGuide", "directorComment"]
    normalized = [
        str(item)
        for item in value
        if isinstance(item, str) and item in allowed
    ]
    return normalized or ["script", "visualGuide", "directorComment"]


def _normalize_source_mappings(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ReferenceTemplateContractError("sourceMappings must be a list")
    normalized = []
    for index, mapping in enumerate(value[:MAX_SOURCE_MAPPINGS], 1):
        if not isinstance(mapping, dict):
            raise ReferenceTemplateContractError("sourceMappings[] must be objects")
        normalized.append(
            {
                "slotId": _string_value(_pick(mapping, "slotId", "slot_id"), f"slot_{index}"),
                "sceneId": _string_value(_pick(mapping, "sceneId", "scene_id"), ""),
                "sceneNumber": _positive_int(_pick(mapping, "sceneNumber", "scene_number"), 0),
                "field": _string_value(mapping.get("field"), ""),
                "originalText": _clip(_pick(mapping, "originalText", "original_text"), 420),
                "range": _normalize_range(mapping.get("range") or {}),
            }
        )
    return normalized


def _normalize_scene_adaptation_drafts(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ReferenceTemplateContractError("sceneAdaptationDrafts must be a list")
    return [
        _normalize_scene_adaptation_draft(scene, index)
        for index, scene in enumerate(value, 1)
    ]


def _normalize_scene_adaptation_draft(scene: Any, index: int) -> dict[str, Any]:
    if not isinstance(scene, dict):
        raise ReferenceTemplateContractError("sceneAdaptationDrafts[] must be objects")
    reference_script = _clip(_pick(scene, "referenceScript", "reference_script"), 1200)
    editable_script = _clip(_pick(scene, "editableScript", "editable_script"), 1200) or reference_script
    overlay_text = _string_list(_pick(scene, "overlayText", "overlay_text"))[:8]
    editable_overlay_text = _string_list(
        _pick(scene, "editableOverlayText", "editable_overlay_text", "finalOverlayText", "final_overlay_text")
    )[:8] or overlay_text
    return {
        "sceneNumber": _positive_int(_pick(scene, "sceneNumber", "scene_number"), index),
        "sourceSceneIds": _unique_string_list(_pick(scene, "sourceSceneIds", "source_scene_ids")),
        "role": _clip(scene.get("role"), 80),
        "timeRange": _clip(_pick(scene, "timeRange", "time_range"), 40),
        "sourceTimeRange": _clip(_pick(scene, "sourceTimeRange", "source_time_range"), 40),
        "sceneTitle": _clip(_pick(scene, "sceneTitle", "scene_title", "title"), 120),
        "scenePoint": _clip(_pick(scene, "scenePoint", "scene_point", "point"), 220),
        "sceneCore": _clip(_pick(scene, "sceneCore", "scene_core"), 360),
        "referenceScript": reference_script,
        "editableScript": editable_script,
        "overlayText": overlay_text,
        "editableOverlayText": editable_overlay_text,
        "note": _normalize_scene_note(scene.get("note") or {}),
        "visualReference": _normalize_visual_reference(
            _pick(scene, "visualReference", "visual_reference") or {}
        ),
    }


def _normalize_adapted_scenes(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ReferenceTemplateContractError("adaptedScenes must be a list")
    normalized: list[dict[str, Any]] = []
    for index, scene in enumerate(value, 1):
        if not isinstance(scene, dict):
            raise ReferenceTemplateContractError("adaptedScenes[] must be objects")
        normalized.append(
            {
                "sceneNumber": _positive_int(_pick(scene, "sceneNumber", "scene_number"), index),
                "sourceSceneIds": _unique_string_list(_pick(scene, "sourceSceneIds", "source_scene_ids")),
                "role": _clip(scene.get("role"), 80),
                "timeRange": _clip(_pick(scene, "timeRange", "time_range"), 40),
                "sourceTimeRange": _clip(_pick(scene, "sourceTimeRange", "source_time_range"), 40),
                "sceneTitle": _clip(_pick(scene, "sceneTitle", "scene_title", "title"), 120),
                "scenePoint": _clip(_pick(scene, "scenePoint", "scene_point", "point"), 220),
                "sceneCore": _clip(_pick(scene, "sceneCore", "scene_core"), 360),
                "referenceScript": _clip(_pick(scene, "referenceScript", "reference_script"), 1200),
                "finalScript": _clip(_pick(scene, "finalScript", "final_script"), 1200),
                "overlayText": _string_list(
                    _pick(scene, "overlayText", "overlay_text", "finalOverlayText", "final_overlay_text")
                )[:8],
                "note": _normalize_scene_note(scene.get("note") or {}),
                "visualReference": _normalize_visual_reference(
                    _pick(scene, "visualReference", "visual_reference") or {}
                ),
            }
        )
    return normalized


def _normalize_scene_note(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        value = {}
    return {
        "sceneRole": _clip(_pick(value, "sceneRole", "scene_role"), 240),
        "referenceDevice": _clip(_pick(value, "referenceDevice", "reference_device"), 280),
        "adaptationGuidance": _clip(_pick(value, "adaptationGuidance", "adaptation_guidance"), 360),
        "sourceSpecificElements": _string_list(
            _pick(value, "sourceSpecificElements", "source_specific_elements")
        )[:8],
    }


def _normalize_visual_reference(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        value = {}
    return {
        "visualRole": _clip(_pick(value, "visualRole", "visual_role"), 220),
        "subjectFocus": _clip(_pick(value, "subjectFocus", "subject_focus"), 220),
        "shotComposition": _clip(_pick(value, "shotComposition", "shot_composition"), 260),
        "cameraDistance": _clip(_pick(value, "cameraDistance", "camera_distance"), 120),
        "cameraMovement": _clip(_pick(value, "cameraMovement", "camera_movement"), 180),
        "keyAction": _clip(_pick(value, "keyAction", "key_action"), 240),
        "pacingNote": _clip(_pick(value, "pacingNote", "pacing_note"), 240),
        "avoidCopyingSpecifics": _string_list(
            _pick(value, "avoidCopyingSpecifics", "avoid_copying_specifics")
        )[:8],
    }


def _normalize_fixed_overlay_note(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        value = {}
    return {
        "cardRole": _clip(_pick(value, "cardRole", "card_role"), 240),
        "editingGuidance": _clip(_pick(value, "editingGuidance", "editing_guidance"), 360),
        "sourceSpecificElements": _string_list(
            _pick(value, "sourceSpecificElements", "source_specific_elements")
        )[:12],
    }


def _normalize_generation_context(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ReferenceTemplateContractError("generationContext must be an object")
    if "analysisRawPayload" in value or "analysis_raw_payload" in value:
        raise ReferenceTemplateContractError("generationContext must not embed analysisRawPayload")
    context = dict(value)
    context.setdefault("version", REFERENCE_TEMPLATE_CONTRACT_VERSION)
    return _shrink_nested(context)


def _validate_generation_context_budget(value: dict[str, Any]) -> None:
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
    except TypeError as exc:
        raise ReferenceTemplateContractError("generationContext must be JSON serializable") from exc
    if len(encoded) > MAX_GENERATION_CONTEXT_CHARS:
        raise ReferenceTemplateContractError("generationContext is too large")


def _normalize_source_ref(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {
        "sceneId": _string_value(_pick(value, "sceneId", "scene_id"), ""),
        "sceneNumber": _positive_int(_pick(value, "sceneNumber", "scene_number"), 0),
        "field": _string_value(value.get("field"), ""),
    }


def _normalize_range(value: dict[str, Any]) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    start = _positive_int(value.get("start"), 0)
    end = _positive_int(value.get("end"), 0)
    return {"start": start, "end": max(start, end)}


def _shrink_nested(value: Any, *, max_string: int = 600, max_items: int = 24, depth: int = 0) -> Any:
    if depth >= 5:
        return _clip(value, max_string)
    if isinstance(value, dict):
        return {
            str(key): _shrink_nested(item, max_string=max_string, max_items=max_items, depth=depth + 1)
            for key, item in list(value.items())[:max_items]
            if key not in {"analysisRawPayload", "analysis_raw_payload"}
        }
    if isinstance(value, list):
        return [
            _shrink_nested(item, max_string=max_string, max_items=max_items, depth=depth + 1)
            for item in value
        ]
    if isinstance(value, str):
        return _clip(value, max_string)
    return value


def _pick(mapping: dict[str, Any], *keys: str) -> Any:
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        value = mapping.get(key)
        if value not in (None, ""):
            return value
    return None


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, list):
        text = " ".join(_string_value(item, "") for item in value).strip()
        return text if text else fallback
    text = _unwrap_stringified_list(str(value).strip())
    return text if text else fallback


def _unwrap_stringified_list(text: str) -> str:
    if not (text.startswith("[") and text.endswith("]")):
        return text
    try:
        parsed = ast.literal_eval(text)
    except (SyntaxError, ValueError):
        return text
    if not isinstance(parsed, list):
        return text
    return " ".join(_string_value(item, "") for item in parsed).strip()


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item or "").strip()]


def _unique_string_list(value: Any) -> list[str]:
    result: list[str] = []
    for item in _string_list(value):
        if item not in result:
            result.append(item)
    return result


def _positive_int(value: Any, default: int) -> int:
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        return default
    return numeric if numeric >= 0 else default


def _bounded_float(value: Any) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, numeric))


def _clip(value: Any, max_length: int) -> str:
    text = _string_value(value, "")
    if len(text) <= max_length:
        return text
    return text[: max_length - 3].rstrip() + "..."
