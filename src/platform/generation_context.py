from __future__ import annotations

from typing import Any

from src.platform.category_profiles import video_type_label_from_category
from src.utils.artifact_validation import build_generation_validation_context


def to_legacy_creative_brief(project_brief: dict[str, Any], fact_sheet: dict[str, Any]) -> dict[str, Any]:
    return {
        "product_name": _string_value(fact_sheet.get("product_name"), ""),
        "product_url": _string_value(fact_sheet.get("product_url"), ""),
        "target_audience": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
        "core_message": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "hook_model": _string_value(project_brief.get("hook_direction"), ""),
        "style_preference": _string_value(project_brief.get("tone_direction"), ""),
        "cta_intent": _string_value(project_brief.get("cta_direction"), fact_sheet.get("cta_goal") or ""),
        "product_problem": _string_value(fact_sheet.get("core_problem"), ""),
        "product_proof": _first_list_item(fact_sheet.get("proof_points")),
        "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
        "narration_type": _string_value(fact_sheet.get("narration_style"), ""),
        "target_duration_sec": fact_sheet.get("target_duration_sec"),
    }


def to_generation_product_facts(fact_sheet: dict[str, Any]) -> dict[str, Any]:
    return {
        "product_name": _string_value(fact_sheet.get("product_name"), ""),
        "reference_url": _string_value(fact_sheet.get("product_url"), ""),
        "summary": _string_value(fact_sheet.get("one_line_intro"), ""),
        "problem_statement": _string_value(fact_sheet.get("core_problem"), ""),
        "primary_benefits": _normalize_string_list(fact_sheet.get("core_benefits")),
        "proof_points": _normalize_string_list(fact_sheet.get("proof_points")),
        "price_points": [_string_value(fact_sheet.get("price_or_offer"), "")] if fact_sheet.get("price_or_offer") else [],
        "target_audience_hint": _string_value(fact_sheet.get("target_customer"), ""),
        "cta_goal": _string_value(fact_sheet.get("cta_goal"), ""),
    }


def to_claim_safety_report(risk_report: dict[str, Any]) -> dict[str, Any]:
    claim_items = [
        _string_value(item.get("description"), "")
        for item in list(risk_report.get("risk_items") or [])
        if _string_value(item.get("type"), "") == "claim_risk" and _string_value(item.get("description"), "")
    ]
    return {
        "risk_level": _string_value(risk_report.get("claim_risk_level"), "low"),
        "risky_claims": claim_items,
        "safe_usage_instruction": _string_value(
            (risk_report.get("safe_borrowing_rules") or [""])[0] if isinstance(risk_report.get("safe_borrowing_rules"), list) else "",
            "",
        ),
    }


def build_filled_slots_from_context(context: dict[str, Any]) -> dict[str, Any]:
    fact_sheet = dict(context.get("productFactSheet") or {})
    project_brief = dict(context.get("projectBrief") or {})
    slots = {
        "product_name": _string_value(fact_sheet.get("product_name"), ""),
        "target_audience": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
        "core_message": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "cta_intent": _string_value(project_brief.get("cta_direction"), fact_sheet.get("cta_goal") or ""),
        "style_preference": _string_value(project_brief.get("tone_direction"), ""),
    }
    return {key: value for key, value in slots.items() if value}


def derive_generation_validation_context(context: dict[str, Any]) -> dict[str, Any]:
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    total_cuts = 6 if _string_value(benchmark_profile.get("edit_pace"), "medium") == "fast" else 5
    cps = 5.0 if _string_value(benchmark_profile.get("narration_mode"), "voiceover") == "voiceover" else 3.5
    silence_ratio = 0.12 if _string_value(benchmark_profile.get("narration_mode"), "voiceover") == "voiceover" else 0.25
    face_appears_in_video = _string_value(benchmark_dna.get("face_presence_model"), "") == "face-led"
    return build_generation_validation_context(
        total_cuts=total_cuts,
        cps=cps,
        silence_ratio=silence_ratio,
        face_appears_in_video=face_appears_in_video,
        video_type=video_type_label_from_context(context, {}),
    )


def video_type_label_from_context(context: dict[str, Any], validation_context: dict[str, Any]) -> str:
    category = video_type_label_from_category(_string_value(context.get("category"), ""))
    if category != "미분류":
        return category
    validation_video_type = _string_value(validation_context.get("video_type"), "")
    if validation_video_type:
        return validation_video_type
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    raw = _string_value(benchmark_profile.get("content_category"), "")
    return raw or "미분류"


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return _dedupe([str(item).strip() for item in value if item is not None and str(item).strip()])


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for item in values:
        text = _string_value(item, "")
        if text:
            return text
    return ""


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = _string_value(value, "")
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result
