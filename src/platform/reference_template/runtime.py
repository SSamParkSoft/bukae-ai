from __future__ import annotations

from typing import Any

from src.platform.reference_template.contracts import (
    REFERENCE_TEMPLATE_CONTRACT_VERSION,
    REFERENCE_TEMPLATE_CREATION_MODE,
    ReferenceTemplateContractError,
    compact_reference_template_for_generation,
    normalize_reference_template_payload,
)
from src.platform.reference_transfer import (
    build_reference_timeline,
    compact_reference_transfer_context,
    normalize_reference_transfer_request,
)


def build_reference_template_preparation(context: dict[str, Any]) -> dict[str, Any]:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    timeline = build_reference_timeline(analysis_raw_payload)
    display_scenes = []
    slots = []
    source_mappings = []

    for index, scene in enumerate(timeline[:16], start=1):
        scene_id = f"reference_scene_{int(scene.get('scene_number') or index)}"
        field_name, original_text = _primary_editable_text(scene)
        slot_id = f"{scene_id}_{field_name}" if original_text else ""
        display_scenes.append(
            {
                "sceneId": scene_id,
                "sceneNumber": scene.get("scene_number") or index,
                "timeRange": scene.get("time_range") or "",
                "role": scene.get("role") or scene.get("scene_function") or "",
                "subtitle": scene.get("on_screen_text") or scene.get("display_script") or "",
                "spokenTranscript": scene.get("spoken_transcript") or "",
                "visualSummary": scene.get("visual_summary") or "",
                "slotIds": [slot_id] if slot_id else [],
            }
        )
        if not slot_id:
            continue
        slots.append(
            {
                "slotId": slot_id,
                "label": f"{index}번 씬 문구",
                "prompt": "이 씬에서 바꿀 새 문구나 소재를 입력해주세요.",
                "originalText": original_text,
                "replacementMode": "replace_text",
                "required": True,
                "source": {
                    "sceneId": scene_id,
                    "sceneNumber": scene.get("scene_number") or index,
                    "field": field_name,
                },
            }
        )
        source_mappings.append(
            {
                "slotId": slot_id,
                "sceneId": scene_id,
                "sceneNumber": scene.get("scene_number") or index,
                "field": field_name,
                "originalText": original_text,
                "range": {"start": 0, "end": len(original_text)},
            }
        )

    generation_context = {
        "version": REFERENCE_TEMPLATE_CONTRACT_VERSION,
        "templateIntent": "preserve_reference_subtitle_and_scene_flow_with_user_replacements",
        "sceneOutline": [
            {
                "sceneId": scene.get("sceneId"),
                "sceneNumber": scene.get("sceneNumber"),
                "timeRange": scene.get("timeRange"),
                "role": scene.get("role"),
                "subtitle": _clip(scene.get("subtitle"), 160),
                "spokenTranscript": _clip(scene.get("spokenTranscript"), 180),
                "visualSummary": _clip(scene.get("visualSummary"), 180),
            }
            for scene in display_scenes
        ],
        "slotApplicationRule": (
            "Apply provided slot values as replacements for mapped source text. "
            "Keep reference order and timing shape compactly."
        ),
        "referenceTransfer": compact_reference_transfer_context(normalize_reference_transfer_request(context)),
    }
    return normalize_reference_template_payload(
        {
            "contractVersion": REFERENCE_TEMPLATE_CONTRACT_VERSION,
            "displayFramework": {
                "version": "reference_template.display_framework.v1",
                "summary": (
                    "레퍼런스 자막/씬 흐름을 기반으로 가변영역을 입력하는 템플릿입니다."
                ),
                "scenes": display_scenes,
            },
            "slots": slots,
            "sourceMappings": source_mappings,
            "generationContext": generation_context,
        }
    )


def normalize_reference_template_generation_context(context: dict[str, Any]) -> dict[str, Any]:
    mode = _selected_creation_mode(context)
    if mode != REFERENCE_TEMPLATE_CREATION_MODE:
        return {}

    payload = _reference_template_payload(context)
    if not payload:
        raise ReferenceTemplateContractError(
            "selectedCreationMode=reference_template requires referenceTemplate payload"
        )

    normalized = normalize_reference_template_payload(payload)
    merged = _merge_user_slot_values(normalized, _slot_values(context))
    compact = compact_reference_template_for_generation(merged)
    preparation_id = _string_value(
        context.get("referenceTemplatePreparationId")
        or context.get("reference_template_preparation_id")
        or payload.get("preparationId")
        or payload.get("preparation_id"),
        "",
    )
    if preparation_id:
        compact["referenceTemplatePreparationId"] = preparation_id
    compact["selectedCreationMode"] = REFERENCE_TEMPLATE_CREATION_MODE
    return compact


def _merge_user_slot_values(payload: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    if not values:
        return payload
    merged = dict(payload)
    slots = []
    for slot in list(payload.get("slots") or []):
        updated = dict(slot)
        slot_id = str(updated.get("slotId") or "")
        if slot_id in values:
            updated["value"] = values[slot_id]
        slots.append(updated)
    merged["slots"] = slots
    return merged


def _selected_creation_mode(context: dict[str, Any]) -> str:
    intake = dict(context.get("intakeContext") or {})
    return _string_value(
        context.get("selectedCreationMode")
        or context.get("selected_creation_mode")
        or intake.get("selectedCreationMode")
        or intake.get("selected_creation_mode"),
        "",
    )


def _reference_template_payload(context: dict[str, Any]) -> dict[str, Any]:
    value = (
        context.get("referenceTemplate")
        or context.get("reference_template")
        or context.get("referenceTemplatePreparation")
        or context.get("reference_template_preparation")
        or {}
    )
    if isinstance(value, dict):
        payload = dict(value)
    else:
        payload = {}

    user_payload = context.get("referenceTemplatePayload") or context.get("reference_template_payload")
    if isinstance(user_payload, dict):
        for key in ("displayFramework", "display_framework", "generationContext", "generation_context"):
            if key in user_payload and key not in payload:
                payload[key] = user_payload[key]
        payload_slots = list(payload.get("slots") or [])
        custom_slots = list(user_payload.get("customSlots") or user_payload.get("custom_slots") or [])
        if custom_slots:
            payload["slots"] = payload_slots + custom_slots
    return payload


def _slot_values(context: dict[str, Any]) -> dict[str, Any]:
    reference_template = _reference_template_payload(context)
    candidates = [
        context.get("referenceTemplateSlotValues"),
        context.get("reference_template_slot_values"),
        context.get("referenceTemplatePayload", {}).get("slotValues")
        if isinstance(context.get("referenceTemplatePayload"), dict)
        else None,
        context.get("reference_template_payload", {}).get("slot_values")
        if isinstance(context.get("reference_template_payload"), dict)
        else None,
        reference_template.get("slotValues"),
        reference_template.get("slot_values"),
    ]
    for candidate in candidates:
        if isinstance(candidate, dict):
            return {str(key): value for key, value in candidate.items() if value not in (None, "")}
    return {}


def _primary_editable_text(scene: dict[str, Any]) -> tuple[str, str]:
    for field_name in ("spoken_transcript", "on_screen_text", "display_script"):
        value = _string_value(scene.get(field_name), "")
        if value:
            return field_name, _clip(value, 420)
    return "", ""


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _clip(value: Any, max_length: int) -> str:
    text = str(value or "").strip()
    if len(text) <= max_length:
        return text
    return text[: max_length - 3].rstrip() + "..."
