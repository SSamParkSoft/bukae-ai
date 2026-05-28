from __future__ import annotations

import re
from dataclasses import dataclass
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
        scene_candidates = _extract_variable_units(scene)
        slot_ids: list[str] = []
        for candidate_index, candidate in enumerate(scene_candidates, start=1):
            slot_ids.append(f"{scene_id}_{candidate.slot_key}_{candidate_index}")

        display_scenes.append(
            {
                "sceneId": scene_id,
                "sceneNumber": scene.get("scene_number") or index,
                "timeRange": scene.get("time_range") or "",
                "role": scene.get("role") or scene.get("scene_function") or "",
                "subtitle": _with_slot_placeholders(
                    scene.get("on_screen_text") or scene.get("display_script") or "",
                    scene_candidates,
                    ("on_screen_text", "display_script"),
                ),
                "spokenTranscript": _with_slot_placeholders(
                    scene.get("spoken_transcript") or "",
                    scene_candidates,
                    ("spoken_transcript",),
                ),
                "visualSummary": scene.get("visual_summary") or "",
                "slotIds": slot_ids,
            }
        )
        for slot_id, candidate in zip(slot_ids, scene_candidates, strict=False):
            slots.append(
                {
                    "slotId": slot_id,
                    "label": candidate.label,
                    "prompt": candidate.prompt,
                    "originalText": candidate.original_text,
                    "replacementMode": "replace_text",
                    "required": True,
                    "source": {
                        "sceneId": scene_id,
                        "sceneNumber": scene.get("scene_number") or index,
                        "field": candidate.field_name,
                    },
                }
            )
            source_mappings.append(
                {
                    "slotId": slot_id,
                    "sceneId": scene_id,
                    "sceneNumber": scene.get("scene_number") or index,
                    "field": candidate.field_name,
                    "originalText": candidate.original_text,
                    "range": {"start": candidate.start, "end": candidate.end},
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
    slot_key: str


_VARIABLE_PATTERNS: tuple[tuple[re.Pattern[str], str, str, str], ...] = (
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]{2,20})(?:은|는)\s+(?:[0-9]+%?\s*)?(?:환불|보장|무료|지원)"),
        "브랜드명",
        "새 영상에서 바꿀 브랜드명이나 서비스명을 입력해주세요.",
        "brand_name",
    ),
    (
        re.compile(r"(?P<value>[0-9]+%?\s*(?:다\s*)?(?:환불|보장|무료))"),
        "핵심 혜택",
        "새 영상에서 바꿀 핵심 혜택을 입력해주세요.",
        "core_benefit",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]+(?:\s+[가-힣A-Za-z0-9+#&·]+){0,2})(?:하시느라|하느라)"),
        "고객의 목적",
        "새 영상에서 바꿀 고객의 목적을 입력해주세요.",
        "customer_goal",
    ),
    (
        re.compile(r"(?P<value>모집\s+공고\s+하나만(?:\s+오픈)?)"),
        "최소 행동 요구",
        "새 영상에서 바꿀 최소 행동 요구를 입력해주세요.",
        "minimum_action",
    ),
    (
        re.compile(r"(?P<value>원고료,\s*가이드라인에\s*동의한)"),
        "참여 조건",
        "새 영상에서 바꿀 참여 조건을 입력해주세요.",
        "participation_condition",
    ),
    (
        re.compile(r"(?P<value>인플루언서)(?:만\s+지원|가\s+지원)"),
        "메인 타겟",
        "새 영상에서 바꿀 메인 타겟을 입력해주세요.",
        "main_target",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]+(?:\s+[가-힣A-Za-z0-9+#&·]+){0,3}\s+인플루언서)"),
        "서브 타겟",
        "새 영상에서 바꿀 서브 타겟을 입력해주세요.",
        "sub_target",
    ),
    (
        re.compile(r"(?P<value>[0-9]+차\s+활용은\s+평생\s+무료)"),
        "추가 혜택",
        "새 영상에서 바꿀 추가 혜택을 입력해주세요.",
        "additional_benefit",
    ),
    (
        re.compile(r"(?:무려\s*)?(?P<value>[가-힣A-Za-z0-9+#&·]{1,12})\s*당일"),
        "핵심 상황",
        "새 영상에서 바꿀 핵심 상황을 입력해주세요.",
        "core_situation",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]{1,12})(?:을|를)\s+하러"),
        "행동/소재",
        "새 영상에서 바꿀 행동이나 소재를 입력해주세요.",
        "action_subject",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]+(?:\s+[가-힣A-Za-z0-9+#&·]+){0,2})(?:을|를)\s+(?:도전|시도|실천|성공|실패)"),
        "핵심 도전/목표",
        "새 영상에서 바꿀 핵심 도전이나 목표를 입력해주세요.",
        "core_challenge",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]+(?:\s+[가-힣A-Za-z0-9+#&·]+){0,2})\s+(?:도전|챌린지|루틴)"),
        "핵심 도전/목표",
        "새 영상에서 바꿀 핵심 도전이나 목표를 입력해주세요.",
        "core_challenge",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]{1,12})(?:이나|나)\s+기르자"),
        "대상/소재",
        "새 영상에서 바꿀 대상이나 소재를 입력해주세요.",
        "subject",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]{1,12})(?:을|를)\s+(?:추천|증명|소개|비교|리뷰)"),
        "핵심 소재",
        "새 영상에서 바꿀 핵심 소재를 입력해주세요.",
        "core_subject",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]{1,12})(?:이|가)\s*[^.?!]{0,20}증명"),
        "핵심 소재",
        "새 영상에서 바꿀 핵심 소재를 입력해주세요.",
        "core_subject",
    ),
    (
        re.compile(r"(?P<value>[0-9]+(?:만|천|백)?\s*(?:원|명|개|회|번|일|주|개월|년))"),
        "수치/조건",
        "새 영상에서 바꿀 수치나 조건을 입력해주세요.",
        "number_condition",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]{2,20}\s+(?:건면|라면|버거|치킨|커피|스무디|팩|크림|앰플|세럼|샴푸|틴트|쿠션|패드))"),
        "브랜드/상품명",
        "새 영상에서 바꿀 브랜드나 상품명을 입력해주세요.",
        "brand_product",
    ),
    (
        re.compile(r"(?P<value>[가-힣A-Za-z0-9+#&·]{1,12}(?:이|가)\s+[가-힣A-Za-z0-9+#&· ]{1,12}\?\s*[가-힣A-Za-z0-9+#&·]{2,12}(?:\s+[가-힣A-Za-z0-9+#&·]{1,12}){0,1})(?:\s+이런\s+농담|\s+농담)?"),
        "농담/밈 문구",
        "새 영상에서 바꿀 농담이나 밈 문구를 입력해주세요.",
        "joke_meme",
    ),
)


def _extract_variable_units(scene: dict[str, Any]) -> list[_SlotCandidate]:
    candidates: list[_SlotCandidate] = []
    seen: set[str] = set()

    for field_name in ("spoken_transcript", "on_screen_text", "display_script"):
        text = _string_value(scene.get(field_name), "")
        if not text:
            continue
        for pattern, label, prompt, slot_key in _VARIABLE_PATTERNS:
            for match in pattern.finditer(text):
                value = _clean_candidate_text(match.group("value"))
                if slot_key == "core_challenge":
                    value = re.sub(r"(?:을|를)$", "", value).strip()
                if not _is_usable_candidate(value, slot_key=slot_key) or value in seen:
                    continue
                start, end = _locate_clean_value(text, match.start("value"), match.end("value"), value)
                candidates.append(
                    _SlotCandidate(
                        field_name=field_name,
                        original_text=value,
                        start=start,
                        end=end,
                        label=label,
                        prompt=prompt,
                        slot_key=slot_key,
                    )
                )
                seen.add(value)
                if len(candidates) >= 8:
                    return candidates

    fallback = _fallback_short_variable(scene, seen)
    if fallback:
        candidates.append(fallback)
    return candidates


def _fallback_short_variable(scene: dict[str, Any], seen: set[str]) -> _SlotCandidate | None:
    for field_name in ("on_screen_text", "display_script", "spoken_transcript"):
        text = _string_value(scene.get(field_name), "")
        value = _clean_candidate_text(text)
        if _is_usable_candidate(value) and value not in seen:
            start, end = _locate_clean_value(text, 0, len(text), value)
            return _SlotCandidate(
                field_name=field_name,
                original_text=value,
                start=start,
                end=end,
                label="핵심 문구",
                prompt="새 영상에서 바꿀 핵심 문구를 입력해주세요.",
                slot_key="core_phrase",
            )
    return None


def _with_slot_placeholders(
    value: Any,
    candidates: list[_SlotCandidate],
    field_names: tuple[str, ...],
) -> str:
    text = _string_value(value, "")
    if not text:
        return ""
    result = text
    for candidate in sorted(
        (candidate for candidate in candidates if candidate.field_name in field_names),
        key=lambda candidate: candidate.start,
        reverse=True,
    ):
        result = f"{result[:candidate.start]}[{candidate.label}]{result[candidate.end:]}"
    return result


def _clean_candidate_text(value: Any) -> str:
    text = _string_value(value, "")
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \t\r\n'\"“”‘’()[]{}<>.,!?~")


def _is_usable_candidate(value: str, *, slot_key: str = "") -> bool:
    text = _clean_candidate_text(value)
    if slot_key == "joke_meme":
        if len(text) < 2 or len(text) > 28:
            return False
        return bool(re.search(r"[가-힣A-Za-z0-9]", text))
    if len(text) < 2 or len(text) > 16:
        return False
    if any(mark in text for mark in (".", "?", "!", "。", "，")):
        return False
    if re.search(r"(습니다|합니다|했어요|돼요|되죠|는데요|더라고요|입니다|인가요)$", text):
        return False
    if len(text.split()) > 4:
        return False
    return bool(re.search(r"[가-힣A-Za-z0-9]", text))


def _locate_clean_value(text: str, start: int, end: int, value: str) -> tuple[int, int]:
    exact_start = text.find(value, start, end + 8)
    if exact_start >= 0:
        return exact_start, exact_start + len(value)
    return start, min(end, len(text))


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
