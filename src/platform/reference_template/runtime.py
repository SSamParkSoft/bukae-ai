from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from typing import Any

from src.agent.llm_client import llm_client
from src.platform.reference_template.contracts import (
    REFERENCE_TEMPLATE_CONTRACT_VERSION,
    REFERENCE_TEMPLATE_CREATION_MODE,
    ReferenceTemplateContractError,
    compact_reference_template_for_generation,
    normalize_reference_template_payload,
)
from src.platform.reference_transfer import (
    ReferenceTransferContractError,
    build_reference_timeline,
    compact_reference_transfer_context,
    normalize_reference_transfer_request,
)

_PROMPT_NAME = "reference_template_preparation_prompt"
_MAX_LLM_ATTEMPTS = 2
_MAX_LLM_CANDIDATES = 20
_MAX_DISPLAY_SLOTS = 12
_PROMPT_SCENE_TEXT_LIMIT = 420
_LLM_MAX_OUTPUT_TOKENS = 16384
_LLM_TIMEOUT_SECONDS = 45.0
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


def build_reference_template_preparation(context: dict[str, Any]) -> dict[str, Any]:
    llm_response = _precomputed_candidate_response(context)
    if not llm_response:
        raise ReferenceTemplateContractError(
            "reference template preparation requires AI candidate extraction"
        )
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    timeline = build_reference_timeline(analysis_raw_payload)
    script_source_choice = _script_source_choice(context)
    scene_adaptation_drafts = _normalize_llm_scene_adaptation_drafts(
        llm_response,
        timeline,
        script_source_choice=script_source_choice,
    )
    if scene_adaptation_drafts:
        return _build_scene_adaptation_template_payload(
            context=context,
            timeline=timeline,
            scene_adaptation_drafts=scene_adaptation_drafts,
            llm_response=llm_response,
        )
    candidates = _normalize_llm_candidate_response(
        llm_response,
        timeline,
        script_source_choice=script_source_choice,
    )
    return _build_reference_template_payload(
        context=context,
        timeline=timeline,
        candidates=candidates,
        llm_response=llm_response,
    )


async def build_reference_template_preparation_async(context: dict[str, Any]) -> dict[str, Any]:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    timeline = build_reference_timeline(analysis_raw_payload)
    script_source_choice = _script_source_choice(context)
    llm_response = await _extract_template_candidates_with_llm(context=context, timeline=timeline)
    scene_adaptation_drafts = _normalize_llm_scene_adaptation_drafts(
        llm_response,
        timeline,
        script_source_choice=script_source_choice,
    )
    if scene_adaptation_drafts:
        return _build_scene_adaptation_template_payload(
            context=context,
            timeline=timeline,
            scene_adaptation_drafts=scene_adaptation_drafts,
            llm_response=llm_response,
        )
    candidates = _normalize_llm_candidate_response(
        llm_response,
        timeline,
        script_source_choice=script_source_choice,
    )
    if not candidates:
        raise ReferenceTemplateContractError("AI did not return usable reference template candidates")
    return _build_reference_template_payload(
        context=context,
        timeline=timeline,
        candidates=candidates,
        llm_response=llm_response,
    )


def _build_reference_template_payload(
    *,
    context: dict[str, Any],
    timeline: list[dict[str, Any]],
    candidates: list["_SlotCandidate"],
    llm_response: dict[str, Any] | None = None,
) -> dict[str, Any]:
    display_scenes = []
    active_candidates = candidates[:_MAX_DISPLAY_SLOTS]
    script_source_choice = _script_source_choice(context)
    transition_by_scene = _transition_analysis_by_scene(context, dict(llm_response or {}))
    slots = [
        {
            "slotId": _slot_id(candidate_index),
            "label": candidate.label,
            "prompt": candidate.prompt,
            "originalText": candidate.original_text,
            "reason": candidate.reason,
            "replacementMode": "replace_text",
            "required": True,
            "source": {
                "sceneId": f"reference_scene_{candidate.scene_number}",
                "sceneNumber": candidate.scene_number,
                "field": candidate.field_name,
            },
        }
        for candidate_index, candidate in enumerate(active_candidates, start=1)
    ]
    source_mappings = []

    for index, scene in enumerate(timeline, start=1):
        scene_id = _string_value(
            scene.get("scene_id"),
            f"reference_scene_{int(scene.get('scene_number') or index)}",
        )
        scene_number = int(scene.get("scene_number") or index)
        transition = transition_by_scene.get(scene_number) or _default_transition_analysis()
        active_field_name = _script_source_field_name(scene, script_source_choice)
        active_text = _script_source_text(scene, script_source_choice)
        active_occurrences = _slot_occurrences_for_text(
            scene_id=scene_id,
            scene_number=scene_number,
            field_name=active_field_name,
            text=active_text,
            candidates=active_candidates,
        )
        scene_occurrences = active_occurrences
        slot_ids = _unique_ordered([occurrence.slot_id for occurrence in scene_occurrences])
        active_body = _with_slot_placeholders(active_text, active_occurrences)

        display_scenes.append(
            {
                "sceneId": scene_id,
                "sourceSceneIds": [scene_id],
                "sceneNumber": scene.get("scene_number") or index,
                "sceneTitle": scene.get("scene_title") or "",
                "scenePoint": scene.get("scene_point") or "",
                "timeRange": scene.get("time_range") or "",
                "role": scene.get("role") or scene.get("scene_function") or "",
                "scriptSource": script_source_choice,
                "subtitle": active_body,
                "spokenTranscript": active_body if script_source_choice == "narration" else "",
                "visualSummary": scene.get("visual_summary") or "",
                "transition": transition,
                "slotIds": slot_ids,
            }
        )
        for occurrence in scene_occurrences:
            source_mappings.append(
                {
                    "slotId": occurrence.slot_id,
                    "sceneId": scene_id,
                    "sceneNumber": scene_number,
                    "field": occurrence.field_name,
                    "originalText": occurrence.original_text,
                    "range": {"start": occurrence.start, "end": occurrence.end},
                }
            )

    generation_context = {
        "version": REFERENCE_TEMPLATE_CONTRACT_VERSION,
        "templateIntent": "preserve_reference_subtitle_and_scene_flow_with_user_replacements",
        "scriptSourceChoice": script_source_choice,
        "sceneOutline": _compact_scene_outline_for_template_context(display_scenes),
        "slotApplicationRule": (
            "Apply provided slot values as replacements for mapped source text. "
            "Keep reference order and timing shape compactly."
        ),
        "referenceTransfer": _compact_reference_transfer_for_template_context(context),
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
            "fixedOverlayNote": _normalize_llm_fixed_overlay_note(dict(llm_response or {}), timeline),
            "generationContext": generation_context,
        }
    )


def _build_scene_adaptation_template_payload(
    *,
    context: dict[str, Any],
    timeline: list[dict[str, Any]],
    scene_adaptation_drafts: list[dict[str, Any]],
    llm_response: dict[str, Any] | None = None,
) -> dict[str, Any]:
    transition_by_scene = _transition_analysis_by_scene(context, dict(llm_response or {}))
    display_scenes = []
    for index, draft in enumerate(scene_adaptation_drafts, start=1):
        scene_number = _positive_int(draft.get("sceneNumber"), index)
        transition = transition_by_scene.get(scene_number) or _default_transition_analysis()
        display_scenes.append(
            {
                "sceneId": f"reference_scene_{scene_number}",
                "sourceSceneIds": list(draft.get("sourceSceneIds") or []),
                "sceneNumber": scene_number,
                "sceneTitle": draft.get("sceneTitle") or "",
                "scenePoint": draft.get("scenePoint") or draft.get("sceneCore") or "",
                "timeRange": draft.get("timeRange") or "",
                "role": draft.get("role") or "",
                "scriptSource": "scene_adaptation",
                "subtitle": draft.get("referenceScript") or "",
                "spokenTranscript": draft.get("referenceScript") or "",
                "visualSummary": (draft.get("visualReference") or {}).get("visualRole") or draft.get("sceneCore") or "",
                "transition": transition,
                "slotIds": [],
            }
        )

    generation_context = {
        "version": REFERENCE_TEMPLATE_CONTRACT_VERSION,
        "templateIntent": "adapt_reference_scene_roles_into_user_editable_conti",
        "scriptSourceChoice": _script_source_choice(context),
        "sceneOutline": [
            {
                "sceneId": f"reference_scene_{draft.get('sceneNumber')}",
                "sourceSceneIds": list(draft.get("sourceSceneIds") or []),
                "sceneNumber": draft.get("sceneNumber"),
                "sceneTitle": _clip(draft.get("sceneTitle"), 120),
                "scenePoint": _clip(draft.get("scenePoint") or draft.get("sceneCore"), 80),
                "timeRange": draft.get("timeRange"),
                "role": _clip(draft.get("role"), 48),
            }
            for draft in scene_adaptation_drafts
        ],
        "sceneAdaptationRule": (
            "Use each scene's editableScript/finalScript as the script source. "
            "Use visualReference only for visual composition, subject focus, action, and pacing."
        ),
        "referenceTransfer": _compact_reference_transfer_for_template_context(context),
    }
    return normalize_reference_template_payload(
        {
            "contractVersion": REFERENCE_TEMPLATE_CONTRACT_VERSION,
            "displayFramework": {
                "version": "reference_template.scene_adaptation.v1",
                "summary": "레퍼런스 scene 역할과 촬영 구조를 내 영상 대사로 각색하는 콘티 초안입니다.",
                "scenes": display_scenes,
            },
            "slots": [],
            "sourceMappings": [],
            "replacementDirectives": [],
            "sceneAdaptationDrafts": scene_adaptation_drafts,
            "fixedOverlayNote": _normalize_llm_fixed_overlay_note(dict(llm_response or {}), timeline),
            "generationContext": generation_context,
        }
    )


def _compact_reference_transfer_for_template_context(context: dict[str, Any]) -> dict[str, Any]:
    compact = compact_reference_transfer_context(normalize_reference_transfer_request(context))
    return {
        "reference_usage_mode": compact.get("reference_usage_mode"),
        "reference_focus_point": compact.get("reference_focus_point"),
        "reference_scene_count": compact.get("reference_scene_count"),
        "has_meaningful_silent_gaps": compact.get("has_meaningful_silent_gaps"),
        "silent_gap_beats": list(compact.get("silent_gap_beats") or [])[:8],
    }


def _compact_scene_outline_for_template_context(display_scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "sceneId": scene.get("sceneId"),
            "sceneNumber": scene.get("sceneNumber"),
            "timeRange": scene.get("timeRange"),
            "role": _clip(scene.get("role"), 48),
        }
        for scene in display_scenes
    ]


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


def normalize_reference_template_planning_context(context: dict[str, Any]) -> dict[str, Any]:
    return normalize_reference_template_generation_context(context)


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
        payload = _merge_reference_template_payload_overrides(payload, user_payload)
    return payload


def _merge_reference_template_payload_overrides(
    payload: dict[str, Any],
    user_payload: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(payload)
    user_display_framework = user_payload.get("displayFramework") or user_payload.get("display_framework")
    final_script_scenes = user_payload.get("finalScriptScenes") or user_payload.get("final_script_scenes")
    if user_display_framework is not None:
        merged["displayFramework"] = _coerce_user_display_framework(
            user_display_framework,
            base_display_framework=payload.get("displayFramework") or payload.get("display_framework"),
            final_script_scenes=final_script_scenes,
        )

    for key in (
        "replacementDirectives",
        "replacement_directives",
    ):
        if key in user_payload:
            merged[key] = user_payload[key]
    base_scenes = list(
        (payload.get("displayFramework") or payload.get("display_framework") or {}).get("scenes") or []
    )
    for camel_key, snake_key in (
        ("adaptedScenes", "adapted_scenes"),
        ("sceneAdaptationDrafts", "scene_adaptation_drafts"),
    ):
        if camel_key in user_payload or snake_key in user_payload:
            raw_scenes = user_payload.get(camel_key) if camel_key in user_payload else user_payload.get(snake_key)
            merged[camel_key] = _canonicalize_user_scene_collection(
                raw_scenes,
                base_scenes=base_scenes,
                field_name=camel_key,
            )
    payload_slots = list(merged.get("slots") or [])
    custom_slots = list(user_payload.get("customSlots") or user_payload.get("custom_slots") or [])
    if custom_slots:
        merged["slots"] = payload_slots + custom_slots
    return merged


def _coerce_user_display_framework(
    value: Any,
    *,
    base_display_framework: Any,
    final_script_scenes: Any,
) -> dict[str, Any]:
    base = dict(base_display_framework) if isinstance(base_display_framework, dict) else {}
    base_scenes = list(base.get("scenes") or []) if isinstance(base.get("scenes"), list) else []
    base_by_id = {
        _string_value(scene.get("sceneId") or scene.get("scene_id"), ""): dict(scene)
        for scene in base_scenes
        if isinstance(scene, dict)
    }
    final_scripts_by_scene_id: dict[str, str] = {}
    for scene in list(final_script_scenes or []):
        if not isinstance(scene, dict):
            raise ReferenceTemplateContractError("finalScriptScenes[] must be objects")
        scene_id = _string_value(scene.get("sceneId") or scene.get("scene_id"), "")
        if not scene_id or scene_id not in base_by_id:
            raise ReferenceTemplateContractError("finalScriptScenes contains an unknown scene")
        if scene_id in final_scripts_by_scene_id:
            raise ReferenceTemplateContractError("finalScriptScenes contains duplicate scenes")
        final_scripts_by_scene_id[scene_id] = _string_value(scene.get("script"), "")
    raw_scenes = list(value.get("scenes") or []) if isinstance(value, dict) else list(value or []) if isinstance(value, list) else []
    if base_scenes:
        raw_scenes = _canonicalize_user_scene_collection(
            raw_scenes,
            base_scenes=base_scenes,
            field_name="displayFramework.scenes",
        )
    scenes: list[dict[str, Any]] = []
    for index, raw_scene in enumerate(raw_scenes, start=1):
        if not isinstance(raw_scene, dict):
            continue
        scene_id = _string_value(
            raw_scene.get("sceneId") or raw_scene.get("scene_id") or raw_scene.get("blockId") or raw_scene.get("block_id"),
            f"reference_scene_{index}",
        )
        base_scene = dict(base_by_id.get(scene_id) or {})
        body = _string_value(
            final_scripts_by_scene_id.get(scene_id)
            or raw_scene.get("body")
            or raw_scene.get("subtitle")
            or raw_scene.get("spokenTranscript")
            or raw_scene.get("spoken_transcript"),
            "",
        )
        scene_number = _positive_int(base_scene.get("sceneNumber"), _scene_number_from_scene_id(scene_id, index))
        scenes.append(
            {
                **base_scene,
                "sceneId": scene_id,
                "sceneNumber": scene_number,
                "timeRange": _string_value(base_scene.get("timeRange"), ""),
                "role": _string_value(raw_scene.get("role") or raw_scene.get("title") or base_scene.get("role"), ""),
                "subtitle": body,
                "spokenTranscript": body,
                "visualSummary": _string_value(
                    raw_scene.get("visualSummary")
                    or raw_scene.get("visual_summary")
                    or base_scene.get("visualSummary")
                    or base_scene.get("visual_summary"),
                    "",
                ),
                "transition": raw_scene.get("transition") or base_scene.get("transition") or {},
                "slotIds": list(raw_scene.get("slotIds") or raw_scene.get("slot_ids") or base_scene.get("slotIds") or []),
            }
        )
    return {
        "version": _string_value(base.get("version"), "reference_template.display_framework.v1"),
        "summary": _string_value(base.get("summary"), ""),
        "scenes": scenes,
    }


def _canonicalize_user_scene_collection(
    value: Any,
    *,
    base_scenes: list[dict[str, Any]],
    field_name: str,
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ReferenceTemplateContractError(f"{field_name} must be a list")
    if not base_scenes:
        return [dict(scene) for scene in value if isinstance(scene, dict)]

    canonical_by_number = {
        _positive_int(scene.get("sceneNumber") or scene.get("scene_number"), index): dict(scene)
        for index, scene in enumerate(base_scenes, start=1)
        if isinstance(scene, dict)
    }
    canonical_number_by_id = {
        _string_value(
            scene.get("sceneId") or scene.get("scene_id"),
            f"reference_scene_{scene_number}",
        ): scene_number
        for scene_number, scene in canonical_by_number.items()
    }
    provided_by_number: dict[int, dict[str, Any]] = {}
    for raw_scene in value:
        if not isinstance(raw_scene, dict):
            raise ReferenceTemplateContractError(f"{field_name}[] must be objects")
        scene_id = _string_value(
            raw_scene.get("sceneId") or raw_scene.get("scene_id") or raw_scene.get("blockId") or raw_scene.get("block_id"),
            "",
        )
        scene_number = canonical_number_by_id.get(scene_id, 0) if scene_id else 0
        if scene_number <= 0:
            scene_number = _positive_int(raw_scene.get("sceneNumber") or raw_scene.get("scene_number"), 0)
        if scene_number not in canonical_by_number:
            raise ReferenceTemplateContractError(f"{field_name} contains an unknown scene")
        if scene_number in provided_by_number:
            raise ReferenceTemplateContractError(f"{field_name} contains duplicate scenes")
        provided_by_number[scene_number] = dict(raw_scene)

    if set(provided_by_number) != set(canonical_by_number):
        raise ReferenceTemplateContractError(f"{field_name} must map every canonical scene exactly once")

    normalized: list[dict[str, Any]] = []
    for scene_number, canonical in canonical_by_number.items():
        raw_scene = provided_by_number[scene_number]
        canonical_source_scene_ids = _canonical_source_scene_ids(canonical, scene_number)
        provided_source_scene_ids = _unique_strings(
            raw_scene.get("sourceSceneIds")
            if "sourceSceneIds" in raw_scene
            else raw_scene.get("source_scene_ids")
        )
        if provided_source_scene_ids and provided_source_scene_ids != canonical_source_scene_ids:
            raise ReferenceTemplateContractError(
                f"{field_name} cannot overwrite canonical sourceSceneIds"
            )
        normalized.append(
            {
                **raw_scene,
                "sceneId": canonical.get("sceneId") or canonical.get("scene_id") or f"reference_scene_{scene_number}",
                "sceneNumber": scene_number,
                "timeRange": canonical.get("timeRange") or canonical.get("time_range") or "",
                "sourceSceneIds": canonical_source_scene_ids,
                "sourceTimeRange": (
                    canonical.get("sourceTimeRange")
                    or canonical.get("source_time_range")
                    or ""
                ),
            }
        )
    return normalized


def _scene_number_from_scene_id(scene_id: str, fallback: int) -> int:
    match = re.search(r"(\d+)$", scene_id)
    return int(match.group(1)) if match else fallback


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
        _slot_values_from_planning_messages(context),
    ]
    for candidate in candidates:
        if isinstance(candidate, dict):
            return {str(key): value for key, value in candidate.items() if value not in (None, "")}
    return {}


def _slot_values_from_planning_messages(context: dict[str, Any]) -> dict[str, Any]:
    messages = context.get("messages")
    if not isinstance(messages, list):
        return {}
    for message in reversed(messages):
        if not isinstance(message, dict):
            continue
        message_type = _string_value(message.get("message_type") or message.get("messageType"), "")
        payload = message.get("payload")
        if message_type != "reference_template_slot_values" or not isinstance(payload, dict):
            continue
        values = payload.get("slot_values") or payload.get("slotValues")
        if isinstance(values, dict):
            return {str(key): value for key, value in values.items() if value not in (None, "")}
    return {}


@dataclass(frozen=True)
class _SlotCandidate:
    field_name: str
    original_text: str
    start: int
    end: int
    label: str
    prompt: str
    reason: str
    scene_number: int


@dataclass(frozen=True)
class _SlotOccurrence:
    slot_id: str
    label: str
    original_text: str
    field_name: str
    start: int
    end: int


async def _extract_template_candidates_with_llm(
    *,
    context: dict[str, Any],
    timeline: list[dict[str, Any]],
) -> dict[str, Any]:
    prompt_data = llm_client.load_prompt(_PROMPT_NAME)
    prompt = str(prompt_data.get("prompt_template") or "").replace(
        "{reference_template_context_dump}",
        _reference_template_context_dump(context=context, timeline=timeline),
    )
    schema = _reference_template_candidate_schema()
    last_error: Exception | None = None
    for attempt in range(1, _MAX_LLM_ATTEMPTS + 1):
        try:
            response = await llm_client.generate_json_structured_async(
                system_instruction=str(prompt_data.get("system_instruction") or ""),
                prompt=prompt,
                schema=schema,
                route="fast",
                temperature=0.2,
                prompt_name=_PROMPT_NAME,
                max_output_tokens=_LLM_MAX_OUTPUT_TOKENS,
                timeout_seconds=_LLM_TIMEOUT_SECONDS,
            )
            scene_adaptation_drafts = _normalize_llm_scene_adaptation_drafts(
                response,
                timeline,
                script_source_choice=_script_source_choice(context),
            )
            candidates = list(response.get("candidates") or response.get("slots") or [])
            if scene_adaptation_drafts or candidates and _normalize_llm_candidate_response(
                response,
                timeline,
                script_source_choice=_script_source_choice(context),
            ):
                return response
            last_error = ReferenceTemplateContractError("AI candidate response had no usable candidates")
        except Exception as exc:
            last_error = exc
        if attempt >= _MAX_LLM_ATTEMPTS:
            break
    raise ReferenceTemplateContractError("reference template AI candidate extraction failed") from last_error


def _precomputed_candidate_response(context: dict[str, Any]) -> dict[str, Any]:
    candidates = (
        context.get("referenceTemplateCandidates")
        or context.get("reference_template_candidates")
        or context.get("referenceTemplateCandidateResponse")
        or context.get("reference_template_candidate_response")
    )
    if isinstance(candidates, dict):
        return dict(candidates)
    if isinstance(candidates, list):
        return {"candidates": candidates}
    return {}


def _transition_analysis_by_scene(context: dict[str, Any], response: dict[str, Any]) -> dict[int, dict[str, Any]]:
    raw = (
        response.get("transitionAnalysis")
        or response.get("transition_analysis")
        or context.get("referenceTemplateTransitionAnalysis")
        or context.get("reference_template_transition_analysis")
        or {}
    )
    raw_scenes = raw.get("scenes") if isinstance(raw, dict) else []
    result: dict[int, dict[str, Any]] = {}
    for item in list(raw_scenes or []):
        if not isinstance(item, dict):
            continue
        scene_number = _positive_int(item.get("sceneNumber") or item.get("scene_number"), 0)
        if scene_number <= 0:
            continue
        transition_type = _normalize_transition_type(item.get("type") or item.get("transitionType") or item.get("transition_type"))
        result[scene_number] = {
            "type": transition_type,
            "label": _transition_label(transition_type, item.get("label")),
            "evidence": _clean_candidate_text(item.get("evidence") or item.get("reason")),
            "confidence": _safe_confidence(item.get("confidence")),
        }
    return result


def _default_transition_analysis() -> dict[str, Any]:
    return {
        "type": "unknown",
        "label": _TRANSITION_LABELS["unknown"],
        "evidence": "",
        "confidence": 0.0,
    }


def _normalize_transition_type(value: Any) -> str:
    transition_type = str(value or "").strip().lower()
    return transition_type if transition_type in _TRANSITION_LABELS else "unknown"


def _transition_label(transition_type: str, raw_label: Any = "") -> str:
    label = _clean_candidate_text(raw_label)
    return label or _TRANSITION_LABELS.get(transition_type, _TRANSITION_LABELS["unknown"])


def _safe_confidence(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, number))


def _normalize_llm_scene_adaptation_drafts(
    response: dict[str, Any],
    timeline: list[dict[str, Any]],
    *,
    script_source_choice: str,
) -> list[dict[str, Any]]:
    raw_scenes = response.get("sceneAdaptationDrafts") or response.get("scene_adaptation_drafts") or []
    if not isinstance(raw_scenes, list):
        return []

    if not raw_scenes:
        return []

    canonical_by_number = {
        int(scene.get("scene_number") or index): scene
        for index, scene in enumerate(timeline, start=1)
    }
    canonical_by_id = {
        str(scene.get("scene_id") or f"reference_scene_{number}"): scene
        for number, scene in canonical_by_number.items()
    }
    explicit_source_ids = any(
        isinstance(raw, dict) and ("sourceSceneIds" in raw or "source_scene_ids" in raw)
        for raw in raw_scenes
    )
    if not explicit_source_ids:
        raw_by_number: dict[int, dict[str, Any]] = {}
        for raw in raw_scenes:
            if not isinstance(raw, dict):
                raise ReferenceTemplateContractError("sceneAdaptationDrafts[] must be objects")
            scene_number = _positive_int(raw.get("sceneNumber") or raw.get("scene_number"), 0)
            if scene_number not in canonical_by_number:
                raise ReferenceTemplateContractError("sceneAdaptationDrafts contains an unknown scene")
            if scene_number in raw_by_number:
                raise ReferenceTemplateContractError("sceneAdaptationDrafts contains duplicate scenes")
            raw_by_number[scene_number] = raw
        if set(raw_by_number) != set(canonical_by_number):
            raise ReferenceTemplateContractError("sceneAdaptationDrafts must map every canonical scene exactly once")
        source_specs = [
            (scene_number, [
                str(canonical_by_number[scene_number].get("scene_id") or f"reference_scene_{scene_number}")
            ], raw_by_number[scene_number], False)
            for scene_number in canonical_by_number
        ]
    else:
        source_specs = []
        covered_ids: set[str] = set()
        used_output_numbers: set[int] = set()
        for index, raw in enumerate(raw_scenes, start=1):
            if not isinstance(raw, dict):
                raise ReferenceTemplateContractError("sceneAdaptationDrafts[] must be objects")
            raw_ids = raw.get("sourceSceneIds") if "sourceSceneIds" in raw else raw.get("source_scene_ids")
            source_ids = _unique_strings(raw_ids)
            if not source_ids:
                scene_number = _positive_int(raw.get("sceneNumber") or raw.get("scene_number"), 0)
                if scene_number not in canonical_by_number:
                    raise ReferenceTemplateContractError("sceneAdaptationDrafts contains an unknown scene")
                source_ids = [
                    str(canonical_by_number[scene_number].get("scene_id") or f"reference_scene_{scene_number}")
                ]
            unknown = [source_id for source_id in source_ids if source_id not in canonical_by_id]
            if unknown:
                raise ReferenceTemplateContractError("sceneAdaptationDrafts contains an unknown source scene")
            requested_number = _positive_int(raw.get("sceneNumber") or raw.get("scene_number"), 0)
            output_number = requested_number if requested_number > 0 and requested_number not in used_output_numbers else index
            used_output_numbers.add(output_number)
            covered_ids.update(source_ids)
            source_specs.append((output_number, source_ids, raw, True))
        if covered_ids != set(canonical_by_id):
            raise ReferenceTemplateContractError("sceneAdaptationDrafts must cover every canonical source scene")

    normalized: list[dict[str, Any]] = []
    for scene_number, source_scene_ids, raw, is_split_merge in source_specs:
        source_scenes = [canonical_by_id[source_id] for source_id in source_scene_ids]
        timeline_scene = source_scenes[0]
        if len(source_scenes) > 1:
            timeline_scene = _merge_reference_source_scenes(source_scenes)
        reference_script = _clean_candidate_text(
            _script_source_text(timeline_scene, script_source_choice)
        )
        raw_reference_script = _clean_candidate_text(raw.get("referenceScript") or raw.get("reference_script"))
        if raw_reference_script and reference_script and not _scripts_equal(raw_reference_script, reference_script):
            raise ReferenceTransferContractError(
                "referenceScript must match the canonical benchmark script track"
            )
        scene_core = _clean_candidate_text(
            raw.get("sceneCore")
            or raw.get("scene_core")
            or timeline_scene.get("scene_point")
            or timeline_scene.get("visual_summary")
        )
        note = raw.get("note") if isinstance(raw.get("note"), dict) else {}
        visual_reference = raw.get("visualReference") or raw.get("visual_reference")
        if not isinstance(visual_reference, dict):
            visual_reference = {}
        overlay_text = _scene_overlay_text(timeline_scene)
        normalized.append(
            {
                "sceneNumber": scene_number,
                "sourceSceneIds": list(source_scene_ids),
                "role": _clip(raw.get("role") or timeline_scene.get("role") or timeline_scene.get("scene_function"), 80),
                "timeRange": _clip(
                    (raw.get("timeRange") or raw.get("time_range")) if is_split_merge else timeline_scene.get("time_range"),
                    40,
                ),
                "sourceTimeRange": _clip(timeline_scene.get("time_range"), 40),
                "sceneTitle": _clip(
                    raw.get("sceneTitle")
                    or raw.get("scene_title")
                    or timeline_scene.get("scene_title"),
                    120,
                ),
                "scenePoint": _clip(
                    raw.get("scenePoint")
                    or raw.get("scene_point")
                    or timeline_scene.get("scene_point"),
                    220,
                ),
                "sceneCore": _clip(scene_core, 360),
                "referenceScript": _clip(reference_script, 1200),
                "editableScript": _clip(reference_script, 1200),
                "overlayText": overlay_text,
                "editableOverlayText": overlay_text,
                "note": {
                    "sceneRole": _clip(note.get("sceneRole") or note.get("scene_role") or scene_core, 240),
                    "referenceDevice": _clip(note.get("referenceDevice") or note.get("reference_device"), 280),
                    "adaptationGuidance": _clip(note.get("adaptationGuidance") or note.get("adaptation_guidance"), 360),
                    "sourceSpecificElements": _string_list(
                        note.get("sourceSpecificElements") or note.get("source_specific_elements")
                    )[:8],
                },
                "visualReference": {
                    "visualRole": _clip(visual_reference.get("visualRole") or visual_reference.get("visual_role"), 220),
                    "subjectFocus": _clip(visual_reference.get("subjectFocus") or visual_reference.get("subject_focus"), 220),
                    "shotComposition": _clip(
                        visual_reference.get("shotComposition") or visual_reference.get("shot_composition"),
                        260,
                    ),
                    "cameraDistance": _clip(
                        visual_reference.get("cameraDistance") or visual_reference.get("camera_distance"),
                        120,
                    ),
                    "cameraMovement": _clip(
                        visual_reference.get("cameraMovement") or visual_reference.get("camera_movement"),
                        180,
                    ),
                    "keyAction": _clip(visual_reference.get("keyAction") or visual_reference.get("key_action"), 240),
                    "pacingNote": _clip(visual_reference.get("pacingNote") or visual_reference.get("pacing_note"), 240),
                    "avoidCopyingSpecifics": _string_list(
                        visual_reference.get("avoidCopyingSpecifics")
                        or visual_reference.get("avoid_copying_specifics")
                    )[:8],
                },
            }
        )
    return normalized


def _unique_strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _canonical_source_scene_ids(scene: dict[str, Any], scene_number: int) -> list[str]:
    source_ids = _unique_strings(
        scene.get("sourceSceneIds")
        if "sourceSceneIds" in scene
        else scene.get("source_scene_ids")
    )
    return source_ids or [
        _string_value(
            scene.get("sceneId") or scene.get("scene_id"),
            f"reference_scene_{scene_number}",
        )
    ]


def _merge_reference_source_scenes(scenes: list[dict[str, Any]]) -> dict[str, Any]:
    first = dict(scenes[0])
    first["start_sec"] = min(float(scene.get("start_sec") or 0.0) for scene in scenes)
    first["end_sec"] = max(float(scene.get("end_sec") or 0.0) for scene in scenes)
    first["duration_sec"] = round(max(0.0, first["end_sec"] - first["start_sec"]), 2)
    first["time_range"] = f"{first['start_sec']:.2f}s - {first['end_sec']:.2f}s"
    for field in ("spoken_transcript", "track_spoken_transcript", "on_screen_text", "track_on_screen_text", "display_script", "visual_summary", "scene_point"):
        values = [_string_value(scene.get(field), "") for scene in scenes]
        values = [value for value in values if value]
        if values:
            first[field] = " ".join(dict.fromkeys(values))
    first["overlay_text"] = _unique_ordered(
        overlay
        for scene in scenes
        for overlay in _scene_overlay_text(scene)
    )
    return first


def _scene_overlay_text(scene: dict[str, Any]) -> list[str]:
    raw = (
        scene.get("track_overlay_text")
        or scene.get("overlay_text")
        or scene.get("overlayText")
        or scene.get("global_overlay_text")
        or scene.get("globalOverlayText")
    )
    return _string_list(raw)[:8]


def _normalize_llm_fixed_overlay_note(response: dict[str, Any], timeline: list[dict[str, Any]]) -> dict[str, Any]:
    raw = response.get("fixedOverlayNote") or response.get("fixed_overlay_note")
    note = raw if isinstance(raw, dict) else {}
    overlay_text = _unique_ordered(
        overlay
        for scene in timeline
        for overlay in _scene_overlay_text(scene)
    )[:12]
    source_specific_elements = (
        _string_list(note.get("sourceSpecificElements") or note.get("source_specific_elements"))[:12]
        or overlay_text
    )
    return {
        "cardRole": _clip(
            note.get("cardRole")
            or note.get("card_role")
            or "영상 전체 또는 여러 씬에 반복 노출되는 제목형 문구를 한 번에 수정하는 카드입니다.",
            240,
        ),
        "editingGuidance": _clip(
            note.get("editingGuidance")
            or note.get("editing_guidance")
            or "씬별 대사와 달리 상황 설명, 시리즈 제목, 고정 훅처럼 영상 전반에 유지될 문장으로 바꿔주세요.",
            360,
        ),
        "sourceSpecificElements": source_specific_elements,
    }


def _normalize_llm_candidate_response(
    response: dict[str, Any],
    timeline: list[dict[str, Any]],
    *,
    script_source_choice: str = "narration",
) -> list[_SlotCandidate]:
    raw_candidates = response.get("candidates") or response.get("slots") or []
    if not isinstance(raw_candidates, list):
        return []
    normalized: list[_SlotCandidate] = []
    seen: set[tuple[int, str, str, str]] = set()
    for raw in raw_candidates[:_MAX_LLM_CANDIDATES]:
        if not isinstance(raw, dict):
            continue
        candidate = _candidate_from_llm_item(raw, timeline, script_source_choice=script_source_choice)
        if candidate is None:
            continue
        identity = (
            candidate.scene_number,
            candidate.field_name,
            candidate.label,
            candidate.original_text,
        )
        if identity in seen:
            continue
        normalized.append(candidate)
        seen.add(identity)
        if len(normalized) >= _MAX_DISPLAY_SLOTS:
            break
    return sorted(normalized, key=lambda item: (item.scene_number, _field_priority(item.field_name), item.start))


def _candidate_from_llm_item(
    raw: dict[str, Any],
    timeline: list[dict[str, Any]],
    *,
    script_source_choice: str,
) -> _SlotCandidate | None:
    original_text = _clean_candidate_text(raw.get("originalText") or raw.get("original_text") or raw.get("text"))
    label = _clean_candidate_text(raw.get("label") or raw.get("slotLabel") or raw.get("slot_label"))
    if not original_text or not label:
        return None
    scene_number = _positive_int(raw.get("sceneNumber") or raw.get("scene_number"), 0)
    scene = _find_scene(timeline, scene_number)
    if not scene:
        return None
    preferred_field = _normalize_field_name(raw.get("field") or raw.get("sourceField") or raw.get("source_field"))
    located = _locate_candidate_in_scene(
        scene,
        original_text,
        preferred_field=preferred_field,
        allowed_fields=_script_source_allowed_fields(script_source_choice),
    )
    if located is None:
        return None
    field_name, start, end = located
    prompt = _clean_candidate_text(raw.get("prompt") or raw.get("replacementHint") or raw.get("replacement_hint"))
    return _SlotCandidate(
        field_name=field_name,
        original_text=original_text,
        start=start,
        end=end,
        label=label,
        prompt=prompt or f"새 영상에서 바꿀 {label}을 입력해주세요.",
        reason=_clean_candidate_text(raw.get("reason") or raw.get("evidence")),
        scene_number=int(scene.get("scene_number") or scene_number),
    )


def _locate_candidate_in_scene(
    scene: dict[str, Any],
    original_text: str,
    *,
    preferred_field: str = "",
    allowed_fields: tuple[str, ...] = ("spoken_transcript", "on_screen_text", "display_script"),
) -> tuple[str, int, int] | None:
    field_names = [preferred_field] if preferred_field and preferred_field in allowed_fields else []
    field_names.extend(field for field in allowed_fields if field not in field_names)
    for field_name in field_names:
        text = _string_value(scene.get(field_name), "")
        if not text:
            continue
        start, end = _locate_clean_value(text, 0, len(text), original_text)
        if start >= 0 and end > start and text[start:end] == original_text:
            return field_name, start, end
    return None


def _find_scene(timeline: list[dict[str, Any]], scene_number: int) -> dict[str, Any]:
    for index, scene in enumerate(timeline, start=1):
        if int(scene.get("scene_number") or index) == scene_number:
            return scene
    if scene_number <= 0 and timeline:
        return timeline[0]
    return {}


def _normalize_field_name(value: Any) -> str:
    field = str(value or "").strip()
    aliases = {
        "spokenTranscript": "spoken_transcript",
        "spoken_transcript": "spoken_transcript",
        "onScreenText": "on_screen_text",
        "on_screen_text": "on_screen_text",
        "subtitle": "on_screen_text",
        "displayScript": "display_script",
        "display_script": "display_script",
    }
    return aliases.get(field, "")


def _reference_template_context_dump(*, context: dict[str, Any], timeline: list[dict[str, Any]]) -> str:
    script_source_choice = _script_source_choice(context)
    payload = {
        "projectId": context.get("projectId"),
        "benchmarkAnalysisId": context.get("benchmarkAnalysisId"),
        "scriptSourceChoice": script_source_choice,
        "videoTitle": _pick_title(context),
        "fixedOverlayCandidates": _unique_ordered(
            overlay
            for scene in timeline
            for overlay in _scene_overlay_text(scene)
        )[:12],
        "scenes": [
            {
                "sceneNumber": int(scene.get("scene_number") or index),
                "timeRange": scene.get("time_range") or "",
                "role": scene.get("role") or scene.get("scene_function") or "",
                "spokenTranscript": _clip(
                    _script_source_text(scene, script_source_choice) if script_source_choice == "narration" else "",
                    _PROMPT_SCENE_TEXT_LIMIT,
                ),
                "onScreenText": _clip(
                    _script_source_text(scene, script_source_choice) if script_source_choice == "subtitle" else "",
                    _PROMPT_SCENE_TEXT_LIMIT,
                ),
                "overlayText": _scene_overlay_text(scene),
                "visualSummary": _clip(scene.get("visual_summary"), 220),
            }
            for index, scene in enumerate(timeline, start=1)
        ],
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _pick_title(context: dict[str, Any]) -> str:
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    for key in ("title", "videoTitle", "video_title", "sourceTitle", "source_title"):
        value = context.get(key) or analysis_raw_payload.get(key)
        if value:
            return _clip(value, 160)
    metadata = analysis_raw_payload.get("metadata") if isinstance(analysis_raw_payload.get("metadata"), dict) else {}
    return _clip(metadata.get("title") or metadata.get("videoTitle"), 160)


def _reference_template_candidate_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "sceneAdaptationDrafts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "sceneNumber": {"type": "integer"},
                        "sourceSceneIds": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "role": {"type": "string"},
                        "timeRange": {"type": "string"},
                        "sourceTimeRange": {"type": "string"},
                        "sceneTitle": {"type": "string"},
                        "scenePoint": {"type": "string"},
                        "sceneCore": {"type": "string"},
                        "referenceScript": {"type": "string"},
                        "editableScript": {"type": "string"},
                        "note": {
                            "type": "object",
                            "properties": {
                                "sceneRole": {"type": "string"},
                                "referenceDevice": {"type": "string"},
                                "adaptationGuidance": {"type": "string"},
                                "sourceSpecificElements": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": [
                                "sceneRole",
                                "referenceDevice",
                                "adaptationGuidance",
                                "sourceSpecificElements",
                            ],
                        },
                        "visualReference": {
                            "type": "object",
                            "properties": {
                                "visualRole": {"type": "string"},
                                "subjectFocus": {"type": "string"},
                                "shotComposition": {"type": "string"},
                                "cameraDistance": {"type": "string"},
                                "cameraMovement": {"type": "string"},
                                "keyAction": {"type": "string"},
                                "pacingNote": {"type": "string"},
                                "avoidCopyingSpecifics": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": [
                                "visualRole",
                                "subjectFocus",
                                "shotComposition",
                                "cameraDistance",
                                "cameraMovement",
                                "keyAction",
                                "pacingNote",
                                "avoidCopyingSpecifics",
                            ],
                        },
                    },
                    "required": [
                        "sceneNumber",
                        "role",
                        "timeRange",
                        "sceneCore",
                        "referenceScript",
                        "editableScript",
                        "note",
                        "visualReference",
                    ],
                },
            },
            "fixedOverlayNote": {
                "type": "object",
                "properties": {
                    "cardRole": {"type": "string"},
                    "editingGuidance": {"type": "string"},
                    "sourceSpecificElements": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": ["cardRole", "editingGuidance", "sourceSpecificElements"],
            },
            "transitionAnalysis": {
                "type": "object",
                "properties": {
                    "scenes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "sceneNumber": {"type": "integer"},
                                "type": {"type": "string"},
                                "label": {"type": "string"},
                                "evidence": {"type": "string"},
                                "confidence": {"type": "number"},
                            },
                            "required": ["sceneNumber", "type", "label", "evidence", "confidence"],
                        },
                    }
                },
                "required": ["scenes"],
            },
        },
        "required": ["sceneAdaptationDrafts", "fixedOverlayNote", "transitionAnalysis"],
    }


def _field_priority(field_name: str) -> int:
    return {
        "spoken_transcript": 0,
        "on_screen_text": 1,
        "display_script": 2,
    }.get(field_name, 9)


def _slot_id(candidate_index: int) -> str:
    return f"reference_slot_{candidate_index}"


def _display_field_name(scene: dict[str, Any]) -> str:
    if _string_value(scene.get("on_screen_text"), ""):
        return "on_screen_text"
    if _string_value(scene.get("display_script"), ""):
        return "display_script"
    return "on_screen_text"


def _script_source_choice(context: dict[str, Any]) -> str:
    intake = dict(context.get("intakeContext") or {})
    value = _string_value(
        context.get("scriptSourceChoice")
        or context.get("script_source_choice")
        or intake.get("scriptSourceChoice")
        or intake.get("script_source_choice"),
        "",
    ).strip().lower()
    return "subtitle" if value == "subtitle" else "narration"


def _script_source_allowed_fields(script_source_choice: str) -> tuple[str, ...]:
    if script_source_choice == "subtitle":
        return ("on_screen_text", "display_script")
    return ("spoken_transcript",)


def _script_source_field_name(scene: dict[str, Any], script_source_choice: str) -> str:
    if script_source_choice == "subtitle":
        return _display_field_name(scene)
    return "spoken_transcript"


def _script_source_text(scene: dict[str, Any], script_source_choice: str) -> str:
    if script_source_choice == "subtitle":
        return _string_value(scene.get("track_on_screen_text"), "")
    return _string_value(scene.get("track_spoken_transcript"), "")


def _scripts_equal(left: str, right: str) -> bool:
    return " ".join(str(left or "").split()) == " ".join(str(right or "").split())


def _field_group(field_name: str) -> str:
    if field_name == "spoken_transcript":
        return "spoken"
    if field_name in {"on_screen_text", "display_script"}:
        return "display"
    return ""


def _slot_occurrences_for_text(
    *,
    scene_id: str,
    scene_number: int,
    field_name: str,
    text: Any,
    candidates: list[_SlotCandidate],
) -> list[_SlotOccurrence]:
    del scene_id, scene_number
    source_text = _string_value(text, "")
    if not source_text:
        return []
    field_group = _field_group(field_name)
    selected: list[_SlotOccurrence] = []
    occupied: list[tuple[int, int]] = []
    indexed_candidates = [
        (candidate_index, candidate)
        for candidate_index, candidate in enumerate(candidates, start=1)
        if _field_group(candidate.field_name) == field_group
    ]
    for candidate_index, candidate in sorted(
        indexed_candidates,
        key=lambda item: (-len(item[1].original_text), item[1].scene_number, item[1].start),
    ):
        for start, end in _find_all_exact(source_text, candidate.original_text):
            if any(start < occupied_end and end > occupied_start for occupied_start, occupied_end in occupied):
                continue
            selected.append(
                _SlotOccurrence(
                    slot_id=_slot_id(candidate_index),
                    label=candidate.label,
                    original_text=candidate.original_text,
                    field_name=field_name,
                    start=start,
                    end=end,
                )
            )
            occupied.append((start, end))
    return sorted(selected, key=lambda occurrence: occurrence.start)


def _find_all_exact(text: str, needle: str) -> list[tuple[int, int]]:
    if not needle:
        return []
    matches = []
    start = 0
    while True:
        index = text.find(needle, start)
        if index < 0:
            break
        end = index + len(needle)
        matches.append((index, end))
        start = end
    return matches


def _unique_ordered(values: list[str]) -> list[str]:
    result = []
    seen = set()
    for value in values:
        if value in seen:
            continue
        result.append(value)
        seen.add(value)
    return result


def _with_slot_placeholders(
    value: Any,
    occurrences: list[_SlotOccurrence],
) -> str:
    text = _string_value(value, "")
    if not text:
        return ""
    result = text
    for occurrence in sorted(
        occurrences,
        key=lambda item: item.start,
        reverse=True,
    ):
        result = f"{result[:occurrence.start]}[{occurrence.label}]{result[occurrence.end:]}"
    return result


def _clean_candidate_text(value: Any) -> str:
    text = _string_value(value, "")
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \t\r\n'\"“”‘’()[]{}<>.,!?~")


def _locate_clean_value(text: str, start: int, end: int, value: str) -> tuple[int, int]:
    exact_start = text.find(value, start, end + 8)
    if exact_start >= 0:
        return exact_start, exact_start + len(value)
    return -1, -1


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


def _positive_int(value: Any, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return number if number > 0 else fallback


def _clip(value: Any, max_length: int) -> str:
    text = _string_value(value, "")
    if len(text) <= max_length:
        return text
    return text[: max_length - 3].rstrip() + "..."


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    values = []
    for item in value:
        text = _clip(item, 160)
        if text:
            values.append(text)
    return values
