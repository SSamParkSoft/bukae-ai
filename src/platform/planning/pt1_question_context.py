from __future__ import annotations

import json
from typing import Any

from src.agent.sanitized_context import sanitize_for_llm
from src.platform.planning.pt1_question_profiles import (
    PRODUCT_PROMOTION_AXIS_SLOT_MAP,
    PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS,
    PRODUCT_PROMOTION_REFERENCE_AXES,
)


def build_user_intake(context: dict[str, Any]) -> dict[str, Any]:
    intake_context = dict(context.get("intakeContext") or {})
    product_facts = dict(context.get("productFactSheet") or {})
    fixed_inputs = dict(intake_context.get("fixed_inputs") or {})
    return {
        "core_material": first_text(
            product_facts.get("core_material"), fixed_inputs.get("core_material"), product_facts.get("one_line_intro")
        ),
        "shoot_planned": product_facts.get("shoot_planned")
        if product_facts.get("shoot_planned") is not None
        else fixed_inputs.get("shoot_planned"),
        "face_exposure_plan": first_text(
            product_facts.get("face_exposure_plan"), fixed_inputs.get("face_exposure_plan")
        ),
        "target_duration_sec": product_facts.get("target_duration_sec") or fixed_inputs.get("target_duration_sec"),
        "shoot_environment": first_text(product_facts.get("shoot_environment"), fixed_inputs.get("shoot_environment")),
        "raw_input_summary": first_text(intake_context.get("raw_input_summary")),
    }


def extract_pt1_slot_answers(messages: list[dict[str, Any]]) -> dict[str, Any]:
    answers: dict[str, Any] = {}
    for message in messages:
        payload = dict(message.get("payload") or {})
        if str(message.get("message_type") or message.get("messageType") or "").strip() != "slot_answer":
            continue
        if str(payload.get("answer_source") or "").strip() != "planning_pt1":
            continue
        slot = str(payload.get("slot_key") or payload.get("slotKey") or "").strip()
        axis = normalize_question_axis(payload.get("question_axis") or payload.get("questionAxis"))
        field_values = payload.get("field_values") or payload.get("fieldValues")
        if slot == "core_subject" and isinstance(field_values, dict):
            core_summary = summarize_core_subject_field_values(field_values)
            target_customer = first_text(field_values.get("target_customer"))
            proof_material = first_text(field_values.get("proof_material"))
            if core_summary:
                answers["core_subject"] = core_summary
            if target_customer and "target_audience" not in answers:
                answers["target_audience"] = target_customer
            if proof_material and "proof_source" not in answers:
                answers["proof_source"] = proof_material
            continue
        form_summary = summarize_form_field_values(field_values)
        value = first_text(
            form_summary,
            payload.get("custom_value"),
            payload.get("selected_option_value"),
            payload.get("selected_option_label"),
            message.get("content"),
        )
        if slot and value:
            canonical_slot = canonical_product_promotion_slot(slot=slot, axis=axis)
            answers[canonical_slot] = value
    return answers


def normalize_question_axis(value: Any) -> str:
    axis = str(value or "").strip()
    return axis if axis in PRODUCT_PROMOTION_REFERENCE_AXES else ""


def canonical_product_promotion_slot(*, slot: str, axis: str = "") -> str:
    normalized_slot = str(slot or "").strip()
    legacy_slot_map = {
        "viewer_problem": "hook_point",
        "benchmark_transfer_intent": "story_direction",
        "main_benefit": "core_message",
    }
    if normalized_slot in legacy_slot_map:
        return legacy_slot_map[normalized_slot]
    if normalized_slot in PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS:
        return normalized_slot
    normalized_axis = normalize_question_axis(axis)
    if normalized_axis:
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(normalized_axis, normalized_slot)
    if normalized_slot in PRODUCT_PROMOTION_REFERENCE_AXES:
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(normalized_slot, normalized_slot)
    if normalized_slot.startswith("reference_") and normalized_slot.endswith("_application"):
        candidate_axis = normalized_slot.removeprefix("reference_").removesuffix("_application")
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(candidate_axis, normalized_slot)
    return normalized_slot


def summarize_form_field_values(field_values: Any) -> str:
    if not isinstance(field_values, dict):
        return ""
    labels = {
        "product_name": "홍보 대상",
        "product_url": "관련 URL",
        "price_point": "가격/혜택/조건",
        "target_customer": "주요 타겟",
        "key_features": "핵심 정보",
        "differentiator": "차별점",
        "proof_material": "보여줄 근거/장면",
    }
    parts = []
    for key, label in labels.items():
        value = first_text(field_values.get(key))
        if value:
            parts.append(f"{label}: {value}")
    for key, value in field_values.items():
        if key in labels:
            continue
        text = first_text(value)
        if text:
            parts.append(f"{key}: {text}")
    return " / ".join(parts)


def summarize_core_subject_field_values(field_values: Any) -> str:
    if not isinstance(field_values, dict):
        return ""
    labels = {
        "product_name": "홍보 대상",
        "product_url": "관련 URL",
        "price_point": "가격/혜택/조건",
        "key_features": "핵심 정보",
        "differentiator": "차별점",
    }
    parts = []
    for key, label in labels.items():
        value = first_text(field_values.get(key))
        if value:
            parts.append(f"{label}: {value}")
    for key, value in field_values.items():
        if key in labels or key in {"target_customer", "proof_material"}:
            continue
        text = first_text(value)
        if text:
            parts.append(f"{key}: {text}")
    return " / ".join(parts)


def extract_slots_from_text_classification(text_classification: dict[str, Any]) -> dict[str, Any]:
    slots: dict[str, Any] = {}
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        for slot, value in dict(item.get("mappedSlots") or {}).items():
            text = first_text(value)
            if slot and text and slot not in slots:
                slots[slot] = text
        product = dict(item.get("extractedProduct") or {})
        core_subject = first_text(
            product.get("product_name"),
            join_strings(product.get("key_features")),
            product.get("product_category"),
        )
        if core_subject and "core_subject" not in slots:
            slots["core_subject"] = core_subject
        if product.get("proof_material") and "proof_source" not in slots:
            slots["proof_source"] = first_text(product.get("proof_material"))
        if product.get("differentiator") and "main_benefit" not in slots:
            slots["main_benefit"] = first_text(product.get("differentiator"))
    return slots


def extract_source_prefill(text_classification: dict[str, Any]) -> dict[str, Any]:
    canonical: dict[str, Any] = {
        "subject_card": {},
        "slot_prefill": {},
    }
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        product = dict(item.get("extractedProduct") or {})
        if not canonical["subject_card"]:
            subject_card = {
                "promotion_subject_type": normalize_promotion_subject_type(
                    item.get("promotionSubjectType")
                    or item.get("promotion_subject_type")
                    or product.get("promotion_subject_type")
                    or product.get("promotionSubjectType")
                ),
                "promotion_subject_reason": first_text(
                    item.get("promotionSubjectReason")
                    or item.get("promotion_subject_reason")
                    or product.get("promotion_subject_reason")
                    or product.get("promotionSubjectReason")
                ),
                "product_category": first_text(product.get("product_category")),
                "product_name": first_text(product.get("product_name")),
                "product_url": first_text(product.get("product_url")),
                "price_point": first_text(product.get("price_point")),
                "differentiator": first_text(product.get("differentiator")),
                "proof_material": first_text(product.get("proof_material")),
                "key_features": normalize_string_list(product.get("key_features") or []),
                "missing_detail_axes": normalize_string_list(item.get("missingDetailAxes") or []),
            }
            canonical["subject_card"] = {key: value for key, value in subject_card.items() if value}
        for slot, value in dict(item.get("mappedSlots") or {}).items():
            text = first_text(value)
            if slot and text and slot not in canonical["slot_prefill"]:
                canonical["slot_prefill"][slot] = text
    return canonical


def classification_for_slot(text_classification: dict[str, Any], slot: str) -> dict[str, Any]:
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        mapped_slots = dict(item.get("mappedSlots") or {})
        if slot in mapped_slots:
            return item
        if slot == "core_subject" and (
            str(item.get("fieldKey") or "") == "intake.core_material"
            or str(item.get("slotKey") or "") == "core_subject"
        ):
            return item
    return {}


def clean_text_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(raw or "").strip() for key, raw in value.items() if str(raw or "").strip()}


def clean_product_extraction(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    cleaned: dict[str, Any] = {}
    for key in (
        "product_category",
        "product_name",
        "product_url",
        "price_point",
        "differentiator",
        "proof_material",
        "promotion_subject_type",
        "promotion_subject_reason",
    ):
        text = first_text(value.get(key))
        if text:
            cleaned[key] = text
    features = normalize_string_list(value.get("key_features") or [])
    if features:
        cleaned["key_features"] = features[:6]
    return cleaned


def compact_text_classification_for_prompt(text_classification: dict[str, Any]) -> dict[str, Any]:
    fields: list[dict[str, Any]] = []
    for item in text_classification.get("fields") or []:
        if not isinstance(item, dict):
            continue
        compact = {
            "fieldKey": first_text(item.get("fieldKey")),
            "rawText": first_text(item.get("rawText")),
            "textKind": first_text(item.get("textKind")),
            "concreteness": first_text(item.get("concreteness")),
            "mappedSlots": dict(item.get("mappedSlots") or {}),
            "promotionSubjectType": normalize_promotion_subject_type(item.get("promotionSubjectType")),
            "promotionSubjectReason": first_text(item.get("promotionSubjectReason")),
            "missingDetailAxes": normalize_string_list(item.get("missingDetailAxes") or []),
            "needsDetailForm": item.get("needsDetailForm") is True,
        }
        fields.append({key: value for key, value in compact.items() if value not in ("", [], {})})
    return {
        "source": first_text(text_classification.get("source")),
        "fields": fields[:8],
    }


def normalize_promotion_subject_type(value: Any) -> str:
    normalized = first_text(value).lower().replace("-", "_").replace(" ", "_")
    allowed = {
        "product",
        "service",
        "recipe",
        "place",
        "event",
        "course",
        "content",
        "campaign",
        "other",
    }
    return normalized if normalized in allowed else ""


def join_strings(value: Any) -> str:
    return " / ".join(normalize_string_list(value if isinstance(value, list) else [value]))


def safe_float(value: Any, *, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def first_list_item(value: Any) -> str:
    if isinstance(value, list):
        for item in value:
            text = str(item or "").strip()
            if text:
                return text
    return ""


def first_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            value = first_list_item(value)
        text = str(value or "").strip()
        if text:
            return text
    return ""


def is_usable(value: Any) -> bool:
    return bool(str(value or "").strip())


def normalize_string_list(values: Any) -> list[str]:
    if not isinstance(values, list):
        values = [values]
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def json_dump(payload: Any) -> str:
    return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)
