from __future__ import annotations

from typing import Any

from src.domain.category_profiles import video_type_label_from_category
from src.platform.reference_transfer import compact_reference_transfer_context, normalize_reference_transfer_request
from src.utils.artifact_validation import build_generation_validation_context


def build_generation_creative_brief_payload(
    project_brief: dict[str, Any],
    fact_sheet: dict[str, Any],
    canonical_slot_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source_prefill = _source_prefill_subject_card(canonical_slot_state or {})
    slot_prefill = _source_prefill_slots(canonical_slot_state or {})
    reference_transfer = dict((canonical_slot_state or {}).get("reference_transfer") or {})
    return {
        "promotion_subject_type": _string_value(source_prefill.get("promotion_subject_type"), ""),
        "promotion_subject_reason": _string_value(source_prefill.get("promotion_subject_reason"), ""),
        "product_name": _string_value(fact_sheet.get("product_name"), _string_value(source_prefill.get("product_name"), "")),
        "product_url": _string_value(fact_sheet.get("product_url"), _string_value(source_prefill.get("product_url"), "")),
        "target_audience": _string_value(project_brief.get("target_audience"), _string_value(fact_sheet.get("target_customer"), _string_value(slot_prefill.get("target_audience"), ""))),
        "story_direction": _string_value(
            project_brief.get("story_direction"),
            project_brief.get("editing_direction") or project_brief.get("reference_transfer_intent") or "",
        ),
        "core_message": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "hook_model": _string_value(project_brief.get("hook_direction"), _string_value(fact_sheet.get("core_problem"), _string_value(slot_prefill.get("hook_point"), ""))),
        "target_reaction": _string_value(project_brief.get("target_reaction"), ""),
        "style_preference": _string_value(project_brief.get("tone_direction"), ""),
        "cta_intent": _string_value(project_brief.get("cta_direction"), _string_value(fact_sheet.get("cta_goal"), _string_value(slot_prefill.get("cta_goal"), ""))),
        "cta_goal": _string_value(project_brief.get("cta_direction"), _string_value(fact_sheet.get("cta_goal"), _string_value(slot_prefill.get("cta_goal"), ""))),
        "product_problem": _string_value(fact_sheet.get("core_problem"), _string_value(slot_prefill.get("hook_point"), _string_value(slot_prefill.get("viewer_problem"), ""))),
        "product_proof": _first_list_item(fact_sheet.get("proof_points")) or _string_value(slot_prefill.get("proof_source"), ""),
        "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
        "narration_type": _string_value(fact_sheet.get("narration_style"), ""),
        "target_duration_sec": fact_sheet.get("target_duration_sec"),
        "upload_platforms": _normalize_string_list(fact_sheet.get("upload_platforms")),
        "shoot_environment": _string_value(fact_sheet.get("shoot_environment"), ""),
        "reference_usage_mode": _string_value(reference_transfer.get("reference_usage_mode"), ""),
        "reference_focus_point": _string_value(reference_transfer.get("reference_focus_point"), ""),
    }


def build_generation_revision_hints(
    project_brief: dict[str, Any],
    adaptation_rules: dict[str, Any],
    canonical_slot_state: dict[str, Any],
) -> dict[str, Any]:
    slot_state = dict(canonical_slot_state or {})
    reopened_slots = _normalize_string_list(slot_state.get("reopened_slots"))
    priority_slots = _normalize_string_list(slot_state.get("priority_slots"))
    revision_target_slots = _normalize_string_list(slot_state.get("revision_target_slots"))
    targeted_slots = reopened_slots or revision_target_slots or priority_slots
    requested_values = {
        str(key).strip(): str(value).strip()
        for key, value in dict(slot_state.get("requested_values") or {}).items()
        if str(key).strip() and str(value).strip()
    }
    storyboard_rewrite_plan = list(project_brief.get("storyboard_rewrite_plan") or [])
    script_blueprint = dict(project_brief.get("script_blueprint") or {})
    selection_policy = dict(adaptation_rules.get("selection_policy") or {})
    scene_targets: list[dict[str, Any]] = []
    for slot in targeted_slots:
        beat = _scene_target_for_slot(slot, storyboard_rewrite_plan)
        if not beat:
            continue
        scene_targets.append(
            {
                "slot": slot,
                "beat_id": _string_value(beat.get("beat_id"), ""),
                "scene_role": _infer_scene_role_from_beat(beat),
                "rewrite_focus": _string_value(beat.get("beat_goal"), _string_value(beat.get("visual_intent"), "")),
            }
        )
    script_targets = _script_targets_for_slots(targeted_slots, script_blueprint)
    return {
        "revision_summary": _string_value(
            slot_state.get("revision_summary"),
            _string_value(project_brief.get("revision_note"), ""),
        ),
        "reopened_slots": reopened_slots,
        "priority_slots": priority_slots,
        "revision_target_slots": revision_target_slots,
        "requested_values": requested_values,
        "scene_rewrite_targets": scene_targets,
        "script_rewrite_targets": script_targets,
        "selection_priority_dimensions": _normalize_string_list(selection_policy.get("priority_dimensions")),
    }


def to_generation_product_facts(fact_sheet: dict[str, Any]) -> dict[str, Any]:
    return to_generation_product_facts_with_slots(fact_sheet, {})


def to_generation_product_facts_with_slots(
    fact_sheet: dict[str, Any],
    canonical_slot_state: dict[str, Any] | None,
) -> dict[str, Any]:
    source_prefill = _source_prefill_subject_card(canonical_slot_state or {})
    slot_prefill = _source_prefill_slots(canonical_slot_state or {})
    reference_transfer = dict((canonical_slot_state or {}).get("reference_transfer") or {})
    return {
        "promotion_subject_type": _string_value(source_prefill.get("promotion_subject_type"), ""),
        "promotion_subject_reason": _string_value(source_prefill.get("promotion_subject_reason"), ""),
        "product_name": _string_value(fact_sheet.get("product_name"), _string_value(source_prefill.get("product_name"), "")),
        "reference_url": _string_value(fact_sheet.get("product_url"), _string_value(source_prefill.get("product_url"), "")),
        "summary": _string_value(fact_sheet.get("one_line_intro"), ""),
        "problem_statement": _string_value(fact_sheet.get("core_problem"), _string_value(slot_prefill.get("viewer_problem"), "")),
        "primary_benefits": _normalize_string_list(fact_sheet.get("core_benefits")) or _normalize_string_list([slot_prefill.get("main_benefit")]),
        "proof_points": _normalize_string_list(fact_sheet.get("proof_points")) or _normalize_string_list([slot_prefill.get("proof_source")]),
        "price_points": (
            [_string_value(fact_sheet.get("price_or_offer"), "")]
            if fact_sheet.get("price_or_offer")
            else []
        ),
        "target_audience_hint": _string_value(fact_sheet.get("target_customer"), _string_value(slot_prefill.get("target_audience"), "")),
        "cta_goal": _string_value(fact_sheet.get("cta_goal"), _string_value(slot_prefill.get("cta_goal"), "")),
        "face_exposure_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
        "narration_style": _string_value(fact_sheet.get("narration_style"), ""),
        "target_duration_sec": fact_sheet.get("target_duration_sec"),
        "upload_platforms": _normalize_string_list(fact_sheet.get("upload_platforms")),
        "shoot_environment": _string_value(fact_sheet.get("shoot_environment"), ""),
        "reference_usage_mode": _string_value(reference_transfer.get("reference_usage_mode"), ""),
        "reference_focus_point": _string_value(reference_transfer.get("reference_focus_point"), ""),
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
            (
                (risk_report.get("safe_borrowing_rules") or [""])[0]
                if isinstance(risk_report.get("safe_borrowing_rules"), list)
                else ""
            ),
            "",
        ),
    }


def build_filled_slots_from_context(context: dict[str, Any]) -> dict[str, Any]:
    fact_sheet = dict(context.get("productFactSheet") or {})
    project_brief = dict(context.get("projectBrief") or {})
    canonical_slot_state = dict(context.get("canonicalSlotState") or {})
    source_prefill = _source_prefill_subject_card(canonical_slot_state)
    slot_prefill = _source_prefill_slots(canonical_slot_state)
    reference_transfer = normalize_reference_transfer_request(context)
    silent_gap_strategy = _structure_transfer_silent_gap_strategy(
        reference_transfer,
        project_brief.get("silent_gap_strategy"),
        slot_prefill.get("silent_gap_strategy"),
    )
    slots = {
        "promotion_subject_type": _string_value(source_prefill.get("promotion_subject_type"), ""),
        "promotion_subject_reason": _string_value(source_prefill.get("promotion_subject_reason"), ""),
        "product_name": _string_value(fact_sheet.get("product_name"), _string_value(source_prefill.get("product_name"), "")),
        "target_audience": _string_value(project_brief.get("target_audience"), _string_value(fact_sheet.get("target_customer"), _string_value(slot_prefill.get("target_audience"), ""))),
        "story_direction": _string_value(
            project_brief.get("story_direction"),
            project_brief.get("editing_direction") or project_brief.get("reference_transfer_intent") or "",
        ),
        "core_message": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "hook_point": _string_value(project_brief.get("hook_direction"), _string_value(fact_sheet.get("core_problem"), _string_value(slot_prefill.get("hook_point"), ""))),
        "target_reaction": _string_value(project_brief.get("target_reaction"), ""),
        "cta_intent": _string_value(project_brief.get("cta_direction"), _string_value(fact_sheet.get("cta_goal"), _string_value(slot_prefill.get("cta_goal"), ""))),
        "cta_goal": _string_value(project_brief.get("cta_direction"), _string_value(fact_sheet.get("cta_goal"), _string_value(slot_prefill.get("cta_goal"), ""))),
        "style_preference": _string_value(project_brief.get("tone_direction"), ""),
        "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
        "narration_type": _string_value(fact_sheet.get("narration_style"), ""),
        "target_duration_sec": fact_sheet.get("target_duration_sec"),
        "upload_platforms": ", ".join(_normalize_string_list(fact_sheet.get("upload_platforms"))),
        "shoot_environment": _string_value(fact_sheet.get("shoot_environment"), ""),
        "reference_usage_mode": reference_transfer["reference_usage_mode"],
        "reference_focus_point": reference_transfer["reference_focus_point"],
        "silent_gap_strategy": silent_gap_strategy,
        "reference_transfer": compact_reference_transfer_context(reference_transfer),
    }
    return {key: value for key, value in slots.items() if value not in (None, "", [])}


def derive_generation_validation_context(context: dict[str, Any]) -> dict[str, Any]:
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    fact_sheet = dict(context.get("productFactSheet") or {})
    total_cuts = 6 if _string_value(benchmark_profile.get("edit_pace"), "medium") == "fast" else 5
    cps = 5.0 if _string_value(benchmark_profile.get("narration_mode"), "voiceover") == "voiceover" else 3.5
    silence_ratio = 0.12 if _string_value(benchmark_profile.get("narration_mode"), "voiceover") == "voiceover" else 0.25
    face_appears_in_video = _string_value(benchmark_dna.get("face_presence_model"), "") == "face-led"
    reference_transfer = compact_reference_transfer_context(normalize_reference_transfer_request(context))
    return build_generation_validation_context(
        total_cuts=total_cuts,
        cps=cps,
        silence_ratio=silence_ratio,
        face_appears_in_video=face_appears_in_video,
        video_type=video_type_label_from_context(context, {}),
        face_exposure_plan=_string_value(fact_sheet.get("face_exposure_plan"), ""),
        reference_transfer=reference_transfer,
    )


def normalize_generation_validation_context(
    context: dict[str, Any],
    raw_validation_context: dict[str, Any] | None,
) -> dict[str, Any]:
    derived = derive_generation_validation_context(context)
    raw = dict(raw_validation_context or {})
    if not raw:
        return derived

    face_appears_in_video = raw.get("face_appears_in_video")
    if not isinstance(face_appears_in_video, bool):
        face_appears_in_video = bool(derived["face_appears_in_video"])

    return build_generation_validation_context(
        total_cuts=_safe_positive_int(raw.get("total_cuts"), derived["total_cuts"]),
        cps=_safe_positive_float(raw.get("cps"), derived["cps"]),
        silence_ratio=_safe_ratio(raw.get("silence_ratio"), derived["silence_ratio"]),
        face_appears_in_video=face_appears_in_video,
        video_type=_string_value(raw.get("video_type"), derived.get("video_type") or "미분류"),
        face_exposure_plan=_string_value(raw.get("face_exposure_plan"), derived.get("face_exposure_plan") or ""),
        reference_transfer=dict(raw.get("reference_transfer") or derived.get("reference_transfer") or {}),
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


def _structure_transfer_silent_gap_strategy(reference_transfer: dict[str, Any], *values: Any) -> str:
    if reference_transfer.get("reference_usage_mode") != "structure_transfer":
        return ""
    if not reference_transfer.get("has_meaningful_silent_gaps"):
        return ""
    for value in values:
        text = _string_value(value, "")
        if text:
            return text
    return ""


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for item in values:
        text = _string_value(item, "")
        if text:
            return text
    return ""


def _safe_positive_int(value: Any, default: int) -> int:
    try:
        normalized = int(value)
    except (TypeError, ValueError):
        return int(default)
    return normalized if normalized > 0 else int(default)


def _safe_positive_float(value: Any, default: float) -> float:
    try:
        normalized = float(value)
    except (TypeError, ValueError):
        return float(default)
    return normalized if normalized > 0 else float(default)


def _safe_ratio(value: Any, default: float) -> float:
    try:
        normalized = float(value)
    except (TypeError, ValueError):
        return float(default)
    return normalized if 0.0 < normalized <= 1.0 else float(default)


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = _strip_internal_context_markers(str(value).strip())
    return text if text else fallback


def _strip_internal_context_markers(text: str) -> str:
    if not text:
        return ""
    if "사용자 답변:" in text:
        answer = text.split("사용자 답변:", 1)[1]
        for marker in (" / 질문 의도:", " / 대상 슬롯:", " / 질문 맥락:"):
            answer = answer.split(marker, 1)[0]
        text = answer.strip()
    for marker in ("질문 맥락:", "질문 의도:", "대상 슬롯:"):
        text = text.replace(marker, "").strip()
    return " ".join(text.split())


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = _string_value(value, "")
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _source_prefill_subject_card(canonical_slot_state: dict[str, Any]) -> dict[str, Any]:
    source_prefill = dict(canonical_slot_state.get("source_prefill") or {})
    subject_card = dict(source_prefill.get("subject_card") or source_prefill.get("subjectCard") or {})
    return {
        "promotion_subject_type": _string_value(subject_card.get("promotion_subject_type"), ""),
        "promotion_subject_reason": _string_value(subject_card.get("promotion_subject_reason"), ""),
        "product_category": _string_value(subject_card.get("product_category"), ""),
        "product_name": _string_value(subject_card.get("product_name"), ""),
        "product_url": _string_value(subject_card.get("product_url"), ""),
    }


def _source_prefill_slots(canonical_slot_state: dict[str, Any]) -> dict[str, Any]:
    source_prefill = dict(canonical_slot_state.get("source_prefill") or {})
    slot_prefill = dict(source_prefill.get("slot_prefill") or source_prefill.get("slotPrefill") or {})
    return {str(key): _string_value(value, "") for key, value in slot_prefill.items() if _string_value(value, "")}


def _scene_target_for_slot(slot: str, storyboard_rewrite_plan: list[dict[str, Any]]) -> dict[str, Any] | None:
    desired_role = {
        "hook_point": "hook",
        "cta_goal": "cta",
    }.get(slot)
    if desired_role:
        for beat in storyboard_rewrite_plan:
            if _infer_scene_role_from_beat(beat) == desired_role:
                return beat
    if slot == "story_direction" and storyboard_rewrite_plan:
        return storyboard_rewrite_plan[0]
    if slot == "target_reaction":
        for beat in storyboard_rewrite_plan:
            if _string_value(beat.get("emotion_target"), ""):
                return beat
    if slot == "core_message":
        for beat in storyboard_rewrite_plan:
            if _string_value(beat.get("spoken_intent"), "") or _string_value(beat.get("subtitle_intent"), ""):
                return beat
    return storyboard_rewrite_plan[0] if storyboard_rewrite_plan else None


def _infer_scene_role_from_beat(beat: dict[str, Any]) -> str:
    beat_id = _string_value(beat.get("beat_id"), "").lower()
    if "hook" in beat_id:
        return "hook"
    if "cta" in beat_id:
        return "cta"
    if "proof" in beat_id:
        return "proof"
    return "body"


def _script_targets_for_slots(targeted_slots: list[str], script_blueprint: dict[str, Any]) -> list[dict[str, Any]]:
    mapping = {
        "hook_point": ("hook_line_candidates", "opening_hook"),
        "story_direction": ("beat_script_outline", "scene_flow"),
        "core_message": ("message_ladder", "core_message_line"),
        "target_reaction": ("tone_anchors", "reaction_tone"),
        "cta_goal": ("cta_variants", "closing_cta"),
    }
    targets: list[dict[str, Any]] = []
    for slot in targeted_slots:
        blueprint_field, focus = mapping.get(slot, ("beat_script_outline", "general_rewrite"))
        if blueprint_field == "beat_script_outline":
            if not list(script_blueprint.get("beat_script_outline") or []):
                continue
        elif blueprint_field == "hook_line_candidates":
            if not list(script_blueprint.get("hook_line_candidates") or []):
                continue
        elif blueprint_field == "cta_variants":
            if not list(script_blueprint.get("cta_variants") or []):
                continue
        targets.append(
            {
                "slot": slot,
                "blueprint_field": blueprint_field,
                "rewrite_focus": focus,
            }
        )
    return targets
