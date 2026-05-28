from __future__ import annotations

from typing import Any

from src.agent.interview_slots import analyze_brief_review_feedback
from src.domain.category_profiles import (
    planning_priority_slots_for_category,
    planning_required_slots_for_category,
    video_type_label_from_category,
)
from src.platform.generation.generation_context import (
    build_generation_creative_brief_payload,
    to_claim_safety_report,
    to_generation_product_facts_with_slots,
)
from src.platform.planning.pt1_question_profiles import (
    PRODUCT_PROMOTION_AXIS_SLOT_MAP,
    PRODUCT_PROMOTION_REFERENCE_AXES,
    PRODUCT_PROMOTION_REQUIRED_SLOTS,
)
from src.platform.reference_transfer import (
    REFERENCE_USAGE_STRUCTURE_TRANSFER,
    compact_reference_transfer_context,
    normalize_reference_transfer_request,
)
from src.platform.reference_template import normalize_reference_template_planning_context


def build_planning_bridge_state(
    context: dict[str, Any],
    *,
    planning_mode: str,
    force_ready: bool,
) -> dict[str, Any]:
    fact_sheet = dict(context.get("productFactSheet") or {})
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    risk_report = dict(context.get("benchmarkRiskReport") or {})
    intake_context = dict(context.get("intakeContext") or {})
    latest_brief = dict(context.get("latestBrief") or {})
    messages = list(context.get("messages") or [])
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    reference_transfer = normalize_reference_transfer_request(context)
    reference_transfer_compact = compact_reference_transfer_context(reference_transfer)
    reference_template = normalize_reference_template_planning_context(context)
    deep_dive_analysis = dict(analysis_raw_payload.get("deep_dive_analysis") or {})
    latest_generation_feedback = dict(context.get("latestGenerationFeedback") or {})
    slot_answers = _extract_structured_slot_answers(messages)
    pt2_context_evidence = _extract_pt2_context_evidence(messages)
    pt2_answer_counts = _count_pt2_answer_turns(messages)
    source_prefill = _extract_source_prefill_context(context)
    revision_focus = _build_revision_focus(
        messages=messages,
        latest_generation_feedback=latest_generation_feedback,
        planning_mode=planning_mode,
    )

    project_brief = dict(latest_brief.get("project_brief") or {})
    _apply_source_prefill(fact_sheet=fact_sheet, project_brief=project_brief, source_prefill=source_prefill)
    _apply_structured_slot_answers(
        fact_sheet=fact_sheet,
        project_brief=project_brief,
        slot_answers=slot_answers,
    )

    product_name = _string_value(fact_sheet.get("product_name"), "")
    target_audience = _string_value(fact_sheet.get("target_customer"), "")
    core_message = _first_non_empty(
        _string_value(project_brief.get("core_message"), ""),
        _first_list_item(fact_sheet.get("core_benefits")),
        fact_sheet.get("one_line_intro"),
    )
    product_problem = _string_value(fact_sheet.get("core_problem"), "")
    product_proof = _first_list_item(fact_sheet.get("proof_points"))
    cta_intent = _string_value(fact_sheet.get("cta_goal"), "")
    style_preference = _string_value(benchmark_profile.get("profile_summary"), "")

    canonical_slot_state = _build_canonical_slot_state(
        category=_string_value(context.get("category"), "PRODUCT_PROMOTION"),
        fact_sheet=fact_sheet,
        project_brief=project_brief,
        benchmark_profile=benchmark_profile,
        benchmark_dna=benchmark_dna,
        force_ready=force_ready,
    )
    runtime_filled_slots = {
        "product_name": product_name,
        "target_audience": target_audience or _string_value(project_brief.get("target_audience"), ""),
        "hook_point": _string_value(canonical_slot_state["filled_slots"].get("hook_point"), ""),
        "story_direction": _string_value(canonical_slot_state["filled_slots"].get("story_direction"), ""),
        "core_message": core_message,
        "target_reaction": _string_value(canonical_slot_state["filled_slots"].get("target_reaction"), ""),
        "product_problem": product_problem,
        "product_proof": product_proof,
        "cta_intent": cta_intent or _string_value(project_brief.get("cta_direction"), ""),
        "cta_goal": _string_value(
            canonical_slot_state["filled_slots"].get("cta_goal"),
            cta_intent or _string_value(project_brief.get("cta_direction"), ""),
        ),
        "style_preference": style_preference or _string_value(project_brief.get("tone_direction"), ""),
        "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
        "narration_type": _string_value(fact_sheet.get("narration_style"), ""),
        "target_duration_sec": fact_sheet.get("target_duration_sec"),
        "product_url": _string_value(fact_sheet.get("product_url"), ""),
        "upload_platforms": ", ".join(_normalize_string_list(fact_sheet.get("upload_platforms"))),
        "shoot_environment": _string_value(fact_sheet.get("shoot_environment"), ""),
    }
    filled_slots = {
        **dict(canonical_slot_state.get("filled_slots") or {}),
        **runtime_filled_slots,
    }
    filled_slots["reference_usage_mode"] = reference_transfer["reference_usage_mode"]
    filled_slots["reference_transfer"] = reference_transfer_compact
    if reference_transfer["reference_focus_point"]:
        filled_slots["reference_focus_point"] = reference_transfer["reference_focus_point"]
    filled_slots = {key: value for key, value in filled_slots.items() if value not in (None, "")}
    if pt2_context_evidence:
        filled_slots["pt2_context_evidence"] = pt2_context_evidence

    candidate_angles = _build_candidate_angle_summaries(
        product_name=product_name,
        target_audience=target_audience,
        benchmark_profile=benchmark_profile,
        benchmark_dna=benchmark_dna,
        project_brief=project_brief,
        fact_sheet=fact_sheet,
        revision_focus=revision_focus,
    )

    category = _string_value(context.get("category"), "PRODUCT_PROMOTION")
    required_slots = planning_required_slots_for_category(category, force_ready=force_ready)
    missing_slots = [slot for slot in required_slots if not _has_slot_value(filled_slots.get(slot))]
    missing_slots = _merge_conditional_missing_slots(missing_slots, filled_slots)
    revision_target_slots = _normalize_string_list(
        revision_focus.get("targeted_canonical_slots") or revision_focus.get("targeted_slots")
    )
    priority_slots = _build_priority_slots(
        category=category,
        missing_slots=missing_slots,
        revision_target_slots=revision_target_slots if planning_mode in {"revise", "refresh"} else [],
    )
    open_decisions = (
        []
        if force_ready
        else _build_open_decisions(
            priority_slots,
            reopened_slots=revision_target_slots,
        )
    )

    slot_status = dict(canonical_slot_state.get("slot_status") or {})
    for slot in revision_target_slots:
        if slot in slot_status:
            slot_status[slot] = "reopened"
    canonical_slot_state = {
        **canonical_slot_state,
        "source_prefill": source_prefill,
        "slot_status": slot_status,
        "priority_slots": priority_slots,
        "reopened_slots": revision_target_slots,
        "revision_target_slots": revision_target_slots,
        "revision_target_canonical_slots": _normalize_string_list(revision_focus.get("targeted_canonical_slots")),
        "requested_values": dict(revision_focus.get("requested_values") or {}),
        "revision_summary": _string_value(revision_focus.get("summary"), ""),
        "reference_usage_mode": reference_transfer["reference_usage_mode"],
        "reference_focus_point": reference_transfer["reference_focus_point"],
        "reference_transfer": reference_transfer_compact,
    }
    if pt2_context_evidence:
        canonical_slot_state["pt2_context_evidence"] = pt2_context_evidence

    if planning_mode in {"revise", "refresh"} and _string_value(revision_focus.get("combined_note"), ""):
        project_brief["revision_note"] = _string_value(revision_focus.get("combined_note"), "")

    creative_brief = build_generation_creative_brief_payload(
        project_brief,
        fact_sheet,
        canonical_slot_state,
    )
    product_info = {
        "category": category,
        "client_request": _string_value(intake_context.get("raw_input_summary"), core_message or product_problem),
        "reference_url": _string_value(fact_sheet.get("product_url"), ""),
        "user_id": None,
        "locale": "ko-KR",
        "timezone": "Asia/Seoul",
    }
    planning_llm_context = build_planning_llm_context_summary(
        benchmark_profile=benchmark_profile,
        benchmark_dna=benchmark_dna,
        analysis_raw_payload=analysis_raw_payload,
        deep_dive_analysis=deep_dive_analysis,
        latest_generation_feedback=latest_generation_feedback,
        revision_focus=revision_focus,
        reference_transfer=reference_transfer_compact,
        reference_template=reference_template,
    )
    return {
        "project_id": _string_value(context.get("projectId"), "project"),
        "planning_session_id": context.get("planningSessionId"),
        "planning_mode": planning_mode,
        "current_stage": _string_value(context.get("currentStep"), "PLANNING"),
        "video_type": video_type_label_from_category(category),
        "product_info": product_info,
        "product_facts": to_generation_product_facts_with_slots(fact_sheet, canonical_slot_state),
        "reference_selection": _build_runtime_reference_selection(context),
        "creative_brief": creative_brief,
        "creative_brief_review": _build_creative_brief_review(
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            project_brief=project_brief,
            fact_sheet=fact_sheet,
            planning_mode=planning_mode,
            latest_generation_feedback=latest_generation_feedback,
            revision_focus=revision_focus,
        ),
        "benchmark_dna": benchmark_dna,
        "analysis_evidence_summary": dict(planning_llm_context.get("analysis_evidence_summary") or {}),
        "deep_dive_analysis": dict(planning_llm_context.get("deep_dive_summary") or {}),
        "claim_safety_report": to_claim_safety_report(risk_report),
        "latest_generation_feedback": latest_generation_feedback,
        "revision_focus": revision_focus,
        "reference_transfer": reference_transfer_compact,
        "reference_template": reference_template,
        "planning_llm_context": planning_llm_context,
        "skeleton_data": {
            "benchmark_profile": dict(planning_llm_context.get("benchmark_summary") or {}),
            "benchmark_breakdown": dict(planning_llm_context.get("benchmark_scene_summary") or {}),
            "deep_dive_analysis": dict(planning_llm_context.get("deep_dive_summary") or {}),
        },
        "filled_slots": filled_slots,
        "pt2_answer_counts": pt2_answer_counts,
        "required_slots": [] if force_ready else required_slots,
        "candidate_angles": candidate_angles,
        "decision_cards": _build_decision_cards(open_decisions),
        "open_decisions": open_decisions,
        "current_question": open_decisions[0]["question"] if open_decisions else None,
        "current_target_slots": [open_decisions[0]["slot"]] if open_decisions else [],
        "canonical_slot_state": canonical_slot_state,
        "chat_history": messages,
        "ready_for_approval": force_ready and not missing_slots,
        "planning_status": "READY_FOR_APPROVAL" if force_ready and not missing_slots else None,
        "brief_review_feedback": _string_value(revision_focus.get("combined_note"), "")
        if planning_mode == "revise"
        else None,
    }


def _extract_source_prefill_context(context: dict[str, Any]) -> dict[str, Any]:
    planning_artifacts = dict(context.get("planningArtifacts") or {})
    pt1_context = dict(planning_artifacts.get("pt1_question_context") or {})
    canonical_slot_state = dict(context.get("canonicalSlotState") or {})
    raw = (
        pt1_context.get("source_prefill")
        or canonical_slot_state.get("source_prefill")
        or {}
    )
    if not isinstance(raw, dict):
        return {}
    subject_card = dict(raw.get("subject_card") or raw.get("subjectCard") or {})
    slot_prefill = dict(raw.get("slot_prefill") or raw.get("slotPrefill") or {})
    normalized = {
        "subject_card": {
            key: _string_value(value, "")
            for key, value in subject_card.items()
            if _has_slot_value(value)
        },
        "slot_prefill": {
            key: _string_value(value, "")
            for key, value in slot_prefill.items()
            if _has_slot_value(value)
        },
    }
    key_features = subject_card.get("key_features") or subject_card.get("keyFeatures") or []
    if isinstance(key_features, list):
        normalized_features = [str(item).strip() for item in key_features if str(item).strip()]
        if normalized_features:
            normalized["subject_card"]["key_features"] = normalized_features
    return normalized


def _apply_source_prefill(
    *,
    fact_sheet: dict[str, Any],
    project_brief: dict[str, Any],
    source_prefill: dict[str, Any],
) -> None:
    if not source_prefill:
        return
    subject_card = dict(source_prefill.get("subject_card") or {})
    slot_prefill = dict(source_prefill.get("slot_prefill") or {})

    if _has_slot_value(subject_card.get("promotion_subject_type")):
        fact_sheet["promotion_subject_type"] = _string_value(subject_card.get("promotion_subject_type"), "")
    if _has_slot_value(subject_card.get("promotion_subject_reason")):
        fact_sheet["promotion_subject_reason"] = _string_value(subject_card.get("promotion_subject_reason"), "")
    if not _has_slot_value(fact_sheet.get("product_name")) and _has_slot_value(subject_card.get("product_name")):
        fact_sheet["product_name"] = _string_value(subject_card.get("product_name"), "")
    if not _has_slot_value(fact_sheet.get("product_url")) and _has_slot_value(subject_card.get("product_url")):
        fact_sheet["product_url"] = _string_value(subject_card.get("product_url"), "")
    if not _has_slot_value(fact_sheet.get("cta_goal")) and _has_slot_value(slot_prefill.get("cta_goal")):
        fact_sheet["cta_goal"] = _string_value(slot_prefill.get("cta_goal"), "")
    if not _has_slot_value(fact_sheet.get("target_customer")) and _has_slot_value(slot_prefill.get("target_audience")):
        fact_sheet["target_customer"] = _string_value(slot_prefill.get("target_audience"), "")
    if not _has_slot_value(fact_sheet.get("core_problem")) and _has_slot_value(slot_prefill.get("viewer_problem")):
        fact_sheet["core_problem"] = _string_value(slot_prefill.get("viewer_problem"), "")
    if not _has_slot_value(fact_sheet.get("proof_points")) and _has_slot_value(slot_prefill.get("proof_source")):
        fact_sheet["proof_points"] = [_string_value(slot_prefill.get("proof_source"), "")]
    if (
        not _has_slot_value(fact_sheet.get("core_benefits"))
        and _has_slot_value(slot_prefill.get("main_benefit"))
    ):
        fact_sheet["core_benefits"] = [_string_value(slot_prefill.get("main_benefit"), "")]
    if not _has_slot_value(project_brief.get("target_audience")) and _has_slot_value(slot_prefill.get("target_audience")):
        project_brief["target_audience"] = _string_value(slot_prefill.get("target_audience"), "")
    if not _has_slot_value(project_brief.get("cta_direction")) and _has_slot_value(slot_prefill.get("cta_goal")):
        project_brief["cta_direction"] = _string_value(slot_prefill.get("cta_goal"), "")


def _extract_structured_slot_answers(messages: list[dict[str, Any]]) -> dict[str, Any]:
    answers: dict[str, Any] = {}
    for item in messages or []:
        message_type = _string_value(item.get("message_type") or item.get("messageType"), "")
        payload = dict(item.get("payload") or {})
        slot_key = _string_value(
            payload.get("slot_key")
            or payload.get("slotKey")
            or payload.get("question_id")
            or payload.get("questionId"),
            "",
        )
        question_axis = _normalize_reference_question_axis(
            payload.get("question_axis") or payload.get("questionAxis")
        )
        if not slot_key:
            continue
        answer_source = _string_value(payload.get("answer_source") or payload.get("answerSource"), "")
        event_type = _string_value(payload.get("event_type") or payload.get("eventType"), "")
        is_pt1_answer = message_type == "slot_answer" and answer_source == "planning_pt1"
        is_pt2_answer = (
            message_type in {"free_text", "revision_note"}
            and (event_type == "pt2_answer" or answer_source == "planning_pt2")
        )
        if not is_pt1_answer and not is_pt2_answer:
            continue
        value = _first_non_empty(
            _summarize_pt1_form_field_values(payload.get("field_values") or payload.get("fieldValues")),
            payload.get("custom_value"),
            payload.get("customValue"),
            payload.get("selected_option_value"),
            payload.get("selectedOptionValue"),
            payload.get("selected_option_label"),
            payload.get("selectedOptionLabel"),
            item.get("content"),
        )
        if is_pt2_answer:
            value = _contextualize_pt2_answer(
                slot=slot_key,
                raw_answer=value,
                message=item,
                payload=payload,
            )
        if _has_slot_value(value):
            canonical_slot = _canonical_slot_for_reference_axis(slot=slot_key, axis=question_axis)
            answers[canonical_slot] = _merge_slot_answer_values(answers.get(canonical_slot), value)
    return answers


def _canonical_slot_for_reference_axis(*, slot: str, axis: str = "") -> str:
    normalized_slot = _string_value(slot, "")
    if normalized_slot in PRODUCT_PROMOTION_REQUIRED_SLOTS:
        return normalized_slot
    normalized_axis = _normalize_reference_question_axis(axis)
    if normalized_axis:
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(normalized_axis, normalized_slot)
    if normalized_slot in PRODUCT_PROMOTION_REFERENCE_AXES:
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(normalized_slot, normalized_slot)
    if normalized_slot.startswith("reference_") and normalized_slot.endswith("_application"):
        candidate_axis = normalized_slot.removeprefix("reference_").removesuffix("_application")
        return PRODUCT_PROMOTION_AXIS_SLOT_MAP.get(candidate_axis, normalized_slot)
    return normalized_slot


def _normalize_reference_question_axis(value: Any) -> str:
    axis = _string_value(value, "")
    return axis if axis in PRODUCT_PROMOTION_REFERENCE_AXES else ""


def _summarize_pt1_form_field_values(field_values: Any) -> str:
    if not isinstance(field_values, dict):
        return ""
    labels = {
        "product_name": "홍보 대상",
        "product_url": "관련 URL",
        "price_point": "가격/혜택/조건",
        "key_features": "핵심 정보",
        "differentiator": "차별점",
        "proof_material": "보여줄 근거/장면",
    }
    parts = []
    for key, label in labels.items():
        value = _string_value(field_values.get(key), "")
        if value:
            parts.append(f"{label}: {value}")
    for key, value in field_values.items():
        if key in labels:
            continue
        text = _string_value(value, "")
        if text:
            parts.append(f"{key}: {text}")
    return " / ".join(parts)


def _contextualize_pt2_answer(
    *,
    slot: str,
    raw_answer: Any,
    message: dict[str, Any],
    payload: dict[str, Any],
) -> str:
    answer = _string_value(
        payload.get("raw_answer")
        or payload.get("rawAnswer")
        or raw_answer
        or message.get("content"),
        "",
    )
    question_text = _string_value(
        payload.get("question_text")
        or payload.get("questionText")
        or payload.get("question")
        or payload.get("question_title")
        or payload.get("questionTitle"),
        "",
    )
    reference = _string_value(
        payload.get("reference_insight")
        or payload.get("referenceInsight")
        or payload.get("reason_why_asked")
        or payload.get("reasonWhyAsked"),
        "",
    )
    if not question_text:
        return answer
    parts = [
        f"질문 맥락: {question_text}",
        f"사용자 답변: {answer}",
    ]
    if reference:
        parts.append(f"질문 의도: {reference}")
    parts.append(f"대상 슬롯: {slot}")
    return " / ".join(part for part in parts if _has_slot_value(part))


def _extract_pt2_context_evidence(messages: list[dict[str, Any]]) -> dict[str, Any]:
    answers: list[dict[str, Any]] = []
    for item in messages or []:
        message_type = _string_value(item.get("message_type") or item.get("messageType"), "")
        if message_type not in {"free_text", "revision_note"}:
            continue
        payload = dict(item.get("payload") or {})
        answer_source = _string_value(payload.get("answer_source") or payload.get("answerSource"), "")
        event_type = _string_value(payload.get("event_type") or payload.get("eventType"), "")
        if event_type != "pt2_answer" and answer_source != "planning_pt2":
            continue
        slot_key = _string_value(payload.get("slot_key") or payload.get("slotKey"), "")
        if not slot_key:
            continue
        raw_answer = _string_value(
            payload.get("raw_answer")
            or payload.get("rawAnswer")
            or payload.get("custom_value")
            or payload.get("customValue")
            or item.get("content"),
            "",
        )
        if not raw_answer:
            continue
        question_text = _string_value(
            payload.get("question_text")
            or payload.get("questionText")
            or payload.get("question")
            or payload.get("question_title")
            or payload.get("questionTitle"),
            "",
        )
        reference = _string_value(
            payload.get("reference_insight")
            or payload.get("referenceInsight")
            or payload.get("reason_why_asked")
            or payload.get("reasonWhyAsked"),
            "",
        )
        answers.append(
            {
                "slot_key": slot_key,
                "question_id": _string_value(payload.get("question_id") or payload.get("questionId"), ""),
                "question_text": question_text,
                "raw_answer": raw_answer,
                "reference_insight": reference,
            }
        )
    if not answers:
        return {}
    return {
        "purpose": "LLM slot evaluator cross-slot evidence",
        "instruction": (
            "PT2 answers often contain evidence for adjacent slots. Evaluate each answer with its question_text "
            "and use it as supporting evidence for proof_source, viewer_problem, main_benefit, target_audience, "
            "cta_goal, benchmark_transfer_intent, and production_constraints when semantically relevant."
        ),
        "answers": answers[-8:],
    }


def _merge_slot_answer_values(previous: Any, current: Any) -> str:
    previous_text = _string_value(previous, "")
    current_text = _string_value(current, "")
    if not previous_text:
        return current_text
    if not current_text or current_text in previous_text:
        return previous_text
    if previous_text in current_text:
        return current_text
    return f"{previous_text}\n{current_text}"


def _count_pt2_answer_turns(messages: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in messages or []:
        message_type = _string_value(item.get("message_type") or item.get("messageType"), "")
        if message_type not in {"free_text", "revision_note"}:
            continue
        payload = dict(item.get("payload") or {})
        answer_source = _string_value(payload.get("answer_source") or payload.get("answerSource"), "")
        event_type = _string_value(payload.get("event_type") or payload.get("eventType"), "")
        if event_type != "pt2_answer" and answer_source != "planning_pt2":
            continue
        slot_key = _string_value(payload.get("slot_key") or payload.get("slotKey"), "")
        if not slot_key:
            continue
        counts[slot_key] = counts.get(slot_key, 0) + 1
    return counts


def _apply_structured_slot_answers(
    *,
    fact_sheet: dict[str, Any],
    project_brief: dict[str, Any],
    slot_answers: dict[str, Any],
) -> None:
    for slot, value in slot_answers.items():
        if not _has_slot_value(value):
            continue
        normalized = _normalize_slot_answer_value(slot, value)
        if slot == "core_subject":
            if isinstance(value, dict):
                product_name = _string_value(value.get("product_name") or value.get("productName"), "")
                product_url = _string_value(value.get("product_url") or value.get("productUrl"), "")
                proof_material = _string_value(value.get("proof_material") or value.get("proofMaterial"), "")
                differentiator = _string_value(value.get("differentiator"), "")
                key_features = _string_value(value.get("key_features") or value.get("keyFeatures"), "")
                target_customer = _string_value(value.get("target_customer") or value.get("targetCustomer"), "")
                price_point = _string_value(value.get("price_point") or value.get("pricePoint"), "")
                if product_name:
                    fact_sheet["product_name"] = product_name
                elif _has_slot_value(normalized):
                    fact_sheet["product_name"] = normalized
                if product_url:
                    fact_sheet["product_url"] = product_url
                if target_customer:
                    fact_sheet["target_customer"] = target_customer
                    project_brief.setdefault("target_audience", target_customer)
                if price_point:
                    fact_sheet["price_point"] = price_point
                if key_features and not _has_slot_value(fact_sheet.get("core_benefits")):
                    fact_sheet["core_benefits"] = [key_features]
                if proof_material and not _has_slot_value(fact_sheet.get("proof_points")):
                    fact_sheet["proof_points"] = [proof_material]
                if differentiator and not _has_slot_value(fact_sheet.get("core_benefits")):
                    fact_sheet["core_benefits"] = [differentiator]
            else:
                fact_sheet["product_name"] = normalized
        elif slot == "product_name":
            fact_sheet["product_name"] = normalized
        elif slot == "target_audience":
            project_brief["target_audience"] = normalized
            if not _has_slot_value(fact_sheet.get("target_customer")):
                fact_sheet["target_customer"] = normalized
        elif slot == "viewer_problem":
            fact_sheet["core_problem"] = normalized
            project_brief.setdefault("hook_direction", normalized)
        elif slot == "main_benefit":
            fact_sheet["core_benefits"] = [normalized]
            if not _has_slot_value(project_brief.get("core_message")):
                project_brief["core_message"] = normalized
        elif slot == "proof_source":
            fact_sheet["proof_points"] = [normalized]
        elif slot == "benchmark_transfer_intent":
            project_brief["style_direction"] = normalized
            project_brief.setdefault("reference_transfer_intent", normalized)
            project_brief.setdefault("story_direction", normalized)
        elif slot == "production_constraints":
            fact_sheet["shoot_environment"] = normalized
        elif slot == "hook_point":
            project_brief["hook_direction"] = normalized
            if not _has_slot_value(fact_sheet.get("core_problem")):
                fact_sheet["core_problem"] = normalized
        elif slot == "story_direction":
            project_brief["story_direction"] = normalized
            project_brief.setdefault("editing_direction", normalized)
            project_brief.setdefault("reference_transfer_intent", normalized)
        elif slot == "core_message":
            project_brief["core_message"] = normalized
            if not _has_slot_value(fact_sheet.get("one_line_intro")):
                fact_sheet["one_line_intro"] = normalized
            if not _has_slot_value(fact_sheet.get("core_benefits")):
                fact_sheet["core_benefits"] = [normalized]
        elif slot == "target_reaction":
            project_brief["target_reaction"] = normalized
        elif slot == "product_problem":
            fact_sheet["core_problem"] = normalized
        elif slot == "product_proof":
            fact_sheet["proof_points"] = [normalized]
        elif slot in {"cta_goal", "cta_intent"}:
            project_brief["cta_direction"] = normalized
            if not _has_slot_value(fact_sheet.get("cta_goal")):
                fact_sheet["cta_goal"] = normalized
        elif slot == "style_preference":
            project_brief["tone_direction"] = normalized
        elif slot == "face_plan":
            fact_sheet["face_exposure_plan"] = normalized
        elif slot == "narration_type":
            fact_sheet["narration_style"] = normalized
        elif slot == "target_duration_sec":
            fact_sheet["target_duration_sec"] = normalized
        elif slot == "product_url":
            fact_sheet["product_url"] = normalized
        elif slot == "shoot_environment":
            fact_sheet["shoot_environment"] = normalized
        elif slot == "silent_gap_strategy":
            project_brief["silent_gap_strategy"] = normalized
        else:
            project_brief.setdefault(slot, normalized)


def _normalize_slot_answer_value(slot: str, value: Any) -> Any:
    if slot == "target_duration_sec":
        if isinstance(value, (int, float)):
            return int(value)
        text = _string_value(value, "")
        digits = "".join(ch for ch in text if ch.isdigit())
        return int(digits) if digits else text
    return _string_value(value, "")


def build_planning_llm_context_summary(
    *,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    analysis_raw_payload: dict[str, Any],
    deep_dive_analysis: dict[str, Any],
    latest_generation_feedback: dict[str, Any],
    revision_focus: dict[str, Any],
    reference_transfer: dict[str, Any] | None = None,
    reference_template: dict[str, Any] | None = None,
) -> dict[str, Any]:
    benchmark_breakdown = dict(analysis_raw_payload.get("benchmark_breakdown") or {})
    analysis_evidence_summary = dict(analysis_raw_payload.get("analysis_evidence_summary") or {})
    benchmark_summary = summarize_benchmark_breakdown_for_planning(
        benchmark_profile=benchmark_profile,
        benchmark_dna=benchmark_dna,
        benchmark_breakdown=benchmark_breakdown,
    )
    deep_dive_summary = summarize_deep_dive_for_planning(deep_dive_analysis)
    generation_feedback_summary = summarize_generation_feedback_for_planning(latest_generation_feedback)
    revision_focus_summary = summarize_revision_focus_for_planning(revision_focus)
    analysis_evidence_compact = summarize_analysis_evidence_for_planning(analysis_evidence_summary)
    reference_transfer = dict(reference_transfer or {})
    reference_template = dict(reference_template or {})
    reference_scene_count = int(reference_transfer.get("reference_scene_count") or 0)
    template_scene_count = int((reference_template.get("displayFrameworkSummary") or {}).get("sceneCount") or 0)
    template_slot_count = len(list(reference_template.get("slots") or []))
    silent_gap_count = len(list(reference_transfer.get("silent_gap_beats") or []))
    benchmark_scene_summary = dict(benchmark_summary.get("scene_summary", {}) or {})
    if reference_transfer:
        benchmark_scene_summary["reference_transfer"] = reference_transfer
    if reference_template:
        benchmark_scene_summary["reference_template"] = reference_template
    return {
        "benchmark_summary": benchmark_summary,
        "benchmark_scene_summary": benchmark_scene_summary,
        "reference_transfer": reference_transfer,
        "reference_template": reference_template,
        "analysis_evidence_summary": analysis_evidence_compact,
        "deep_dive_summary": deep_dive_summary,
        "generation_feedback_summary": generation_feedback_summary,
        "revision_focus_summary": revision_focus_summary,
        "token_budget_report": {
            "benchmark_scene_count": int(benchmark_summary.get("scene_summary", {}).get("scene_count", 0) or 0),
            "reference_transfer_scene_count": reference_scene_count,
            "reference_transfer_silent_gap_count": silent_gap_count,
            "reference_template_scene_count": template_scene_count,
            "reference_template_slot_count": template_slot_count,
            "deep_dive_takeaway_count": len(list(deep_dive_summary.get("applied_takeaways") or [])),
            "feedback_target_count": len(list(revision_focus_summary.get("carryover_targets") or [])),
        },
    }


def merge_planning_state(state: dict[str, Any], llm_updates: dict[str, Any]) -> dict[str, Any]:
    merged = dict(state)
    for key in ("candidate_angles", "planning_llm_artifacts", "clarifying_question_overrides"):
        if key in llm_updates:
            merged[key] = llm_updates[key]

    if "creative_brief_review" in llm_updates:
        merged["creative_brief_review"] = {
            **dict(state.get("creative_brief_review", {}) or {}),
            **dict(llm_updates.get("creative_brief_review", {}) or {}),
        }

    if "reference_selection" in llm_updates:
        merged["reference_selection"] = {
            **dict(state.get("reference_selection", {}) or {}),
            **dict(llm_updates.get("reference_selection", {}) or {}),
        }
    return merged


def build_planning_assistant_message(planning_status: str, ready_for_approval: bool, planning_summary: str) -> str:
    if ready_for_approval or planning_status == "READY_FOR_APPROVAL":
        return "기획과 브리프를 승인 가능한 수준으로 정리했습니다. 브리프 검토로 넘어가면 됩니다."
    return f"planning 결과를 갱신했습니다. {planning_summary}"


def _build_runtime_reference_selection(context: dict[str, Any]) -> dict[str, Any]:
    preferred_dimensions = [
        str(item).strip() for item in list(context.get("preferredDimensions") or []) if str(item).strip()
    ]
    avoided_dimensions = [
        str(item).strip() for item in list(context.get("avoidedDimensions") or []) if str(item).strip()
    ]
    explicit_priorities = dict(context.get("dimensionPriorities") or {})
    explicit_strengths = dict(context.get("dimensionStrengths") or {})
    return {
        "selected_dimensions": [],
        "selection_notes": "",
        "preferred_dimensions": [item for item in preferred_dimensions if item not in avoided_dimensions],
        "avoided_dimensions": [item for item in avoided_dimensions if item not in preferred_dimensions],
        "dimension_priorities": {
            str(key): int(value)
            for key, value in explicit_priorities.items()
            if str(key).strip() and _safe_int(value, default=None) is not None
        }
        or {},
        "dimension_strengths": {
            str(key): _normalize_strength_label(value) for key, value in explicit_strengths.items() if str(key).strip()
        }
        or {},
        "selection_rationale_cards": list(context.get("selectionRationaleCards") or []),
    }


def _build_candidate_angle_summaries(
    *,
    product_name: str,
    target_audience: str,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    project_brief: dict[str, Any],
    fact_sheet: dict[str, Any],
    revision_focus: dict[str, Any] | None = None,
) -> list[str]:
    hook_model = _string_value(project_brief.get("hook_direction"), benchmark_dna.get("hook_model") or "문제 제기형 훅")
    proof_point = _first_list_item(fact_sheet.get("proof_points")) or _string_value(
        fact_sheet.get("one_line_intro"), "핵심 장점"
    )
    product_problem = _string_value(fact_sheet.get("core_problem"), "고객의 불편")
    cta_goal = _string_value(fact_sheet.get("cta_goal"), "행동 유도")
    product_name = product_name or "상품"
    target_audience = target_audience or _string_value(
        benchmark_profile.get("target_audience_guess"), "핵심 타겟 시청자"
    )
    profile_summary = _string_value(
        benchmark_profile.get("profile_summary"), "벤치마크 리듬"
    )
    candidates = [
        (
            f"{hook_model}을 앞세워 {target_audience}이 겪는 "
            f"'{product_problem}'를 먼저 보여준 뒤 {product_name} 해결 컷으로 전환"
        ),
        f"{product_name}의 '{proof_point}'를 첫 데모 컷에서 바로 드러내고 {cta_goal}로 연결",
        f"{profile_summary}을 유지하되 카피와 장면 문맥은 우리 제품에 맞게 재작성",
    ]
    revision_targets = _normalize_string_list((revision_focus or {}).get("carryover_targets"))
    if revision_targets:
        candidates.insert(
            0,
            (
                f"직전 generation 검수에서 지적된 '{revision_targets[0]}'를 "
                "먼저 해소하면서도 레퍼런스 구조는 유지하는 보정형 angle"
            ),
        )
    return _dedupe(candidates)[:4]


def _build_open_decisions(missing_slots: list[str], *, reopened_slots: list[str] | None = None) -> list[dict[str, Any]]:
    reopened_slot_set = set(reopened_slots or [])
    question_map = {
        "core_subject": "무엇을 홍보하는 영상인지 구체화해야 훅과 데모 컷을 실제 대상 기준으로 설계할 수 있습니다.",
        "viewer_problem": "시청자가 이미 겪는 불편을 알아야 초반 문제 제기와 공감 포인트가 선명해집니다.",
        "main_benefit": "가장 크게 기억시킬 장점을 정해야 반복 자막과 데모 포인트가 흔들리지 않습니다.",
        "proof_source": "보여줄 근거와 장면이 있어야 신뢰를 만드는 데모와 증명 컷을 설계할 수 있습니다.",
        "benchmark_transfer_intent": "레퍼런스에서 무엇을 가져오고 무엇을 바꿀지 정해야 구조 차용이 선명해집니다.",
        "production_constraints": "지금 실제로 찍을 수 있는 컷과 환경을 알아야 실행 가능한 촬영가이드를 만들 수 있습니다.",
        "product_name": "상품명을 확정해야 훅과 자막을 실제 제품 기준으로 재작성할 수 있습니다.",
        "target_audience": "누구에게 꽂히는 영상인지 정해야 훅과 소구점이 선명해집니다.",
        "hook_point": "레퍼런스의 시작 방식 중 어떤 포인트를 가져갈지 정해야 초반 2초 훅을 설계할 수 있습니다.",
        "story_direction": "결과 먼저, 과정 먼저, 반전 중심 중 어떤 전개로 갈지 정해야 전체 흐름을 설계할 수 있습니다.",
        "core_message": "영상 끝에 시청자가 기억해야 할 핵심 메시지가 필요합니다.",
        "target_reaction": "부러움, 공감, 신뢰, 정보 납득 등 어떤 반응을 노릴지 정해야 톤과 장면 구성이 선명해집니다.",
        "cta_goal": "댓글, 팔로우, 구매, 다음 편 중 어떤 행동을 만들지 정해야 마지막 장면과 CTA가 또렷해집니다.",
        "target_duration_sec": "목표 길이를 정해야 씬 수와 대사 밀도, 컷 템포를 맞출 수 있습니다.",
        "face_plan": "얼굴 노출 여부를 알아야 인물 중심으로 갈지 제품/손 위주로 갈지 정할 수 있습니다.",
        "upload_platforms": "업로드 플랫폼이 있어야 비율, 템포, CTA 톤을 맞춰 설계할 수 있습니다.",
        "shoot_environment": "촬영 환경이 있어야 현실적으로 가능한 장면과 구도를 고를 수 있습니다.",
        "cta_intent": "영상 마지막 행동 유도 방향을 정해야 CTA가 또렷해집니다.",
        "product_problem": "상품이 해결하는 핵심 불편이 있어야 공감형 훅을 설계할 수 있습니다.",
        "product_proof": "숫자, 기능, 후기 같은 근거가 있어야 데모와 proof 컷이 살아납니다.",
        "style_preference": "레퍼런스에서 무엇을 살리고 무엇을 바꿀지 정해야 기획 톤이 안정됩니다.",
        "silent_gap_strategy": "레퍼런스의 무음 구간을 그대로 살릴지, 자막/효과음으로 바꿀지 정해야 구조 전이가 정확해집니다.",
    }
    return [
        {
            "slot": slot,
            "question": (
                (
                    f"수정 요청이 들어온 {slot} 방향을 다시 맞춰야 합니다. "
                    f"{question_map.get(slot, f'{slot} 결정을 내려야 합니다.')}"
                )
                if slot in reopened_slot_set
                else question_map.get(slot, f"{slot} 결정을 내려야 합니다.")
            ),
            "reason": (
                f"기존 값이 있지만 수정 요청이 들어와 {slot} 방향을 다시 확인해야 합니다."
                if slot in reopened_slot_set
                else question_map.get(slot, f"{slot} 결정을 내려야 합니다.")
            ),
            "priority": index + 1,
            "reopened": slot in reopened_slot_set,
        }
        for index, slot in enumerate(missing_slots)
    ]


def _build_decision_cards(open_decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cards = []
    for item in open_decisions[:4]:
        slot = _string_value(item.get("slot"), "planning")
        reason = _string_value(item.get("reason"), f"{slot} 결정 필요")
        cards.append(
            {
                "decision_id": f"decision:{slot}",
                "slot": slot,
                "goal": reason,
                "why_needed": reason,
                "status": "needs_input",
            }
        )
    return cards


def _build_creative_brief_review(
    *,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    project_brief: dict[str, Any],
    fact_sheet: dict[str, Any],
    planning_mode: str,
    latest_generation_feedback: dict[str, Any] | None = None,
    revision_focus: dict[str, Any] | None = None,
) -> dict[str, Any]:
    latest_generation_feedback = latest_generation_feedback or {}
    revision_focus = revision_focus or {}
    generation_quality_review = dict(latest_generation_feedback.get("generation_quality_review") or {})
    selected_variant_summary = dict(latest_generation_feedback.get("selected_variant_summary") or {})
    corrective_actions = _normalize_string_list(generation_quality_review.get("corrective_actions"))
    risk_flags = _normalize_string_list(generation_quality_review.get("risk_flags"))
    reviewer_verdict = _string_value(generation_quality_review.get("verdict"), "")
    selected_variant_focus = _string_value(selected_variant_summary.get("focus"), "")
    proposed_summary = ""
    if planning_mode == "revise" and reviewer_verdict:
        proposed_summary = f"직전 generation reviewer verdict를 반영해 '{reviewer_verdict}' 보완 방향으로 수정합니다."
    elif planning_mode == "revise":
        proposed_summary = "기존 브리프를 기준으로 수정 포인트를 반영했습니다."

    return {
        "audience_frame": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
        "core_promise": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "hook_line": _string_value(project_brief.get("hook_direction"), benchmark_dna.get("hook_model") or ""),
        "final_angle": _string_value(project_brief.get("hook_direction"), benchmark_profile.get("hook_summary") or ""),
        "tone_direction": _string_value(
            project_brief.get("tone_direction"), benchmark_profile.get("profile_summary") or ""
        ),
        "shot_focus": _string_value(
            benchmark_dna.get("proof_style"), benchmark_profile.get("subtitle_style_summary") or ""
        ),
        "must_keep_signals": _dedupe(
            [
                _string_value(benchmark_dna.get("edit_rhythm"), ""),
                "문제-해결 구조 유지",
                selected_variant_focus,
            ]
        ),
        "differentiation_note": (
            f"{selected_variant_focus} 쪽 강점은 유지하되 카피와 제품 맥락은 현재 프로젝트 기준으로 다시 작성"
            if selected_variant_focus
            else "카피와 제품 맥락은 현재 프로젝트 기준으로 다시 작성"
        ),
        "proposed_summary": proposed_summary,
        "risk_checks": _dedupe(
            [
                *(
                    [item for item in (project_brief.get("risk_memo") or [])[:3]]
                    if isinstance(project_brief.get("risk_memo"), list)
                    else []
                ),
                *corrective_actions[:3],
                *risk_flags[:2],
            ]
        ),
        "reviewer_verdict": reviewer_verdict,
        "reviewer_corrective_actions": corrective_actions[:4],
        "selected_variant_focus": selected_variant_focus,
        "revision_focus_summary": _string_value(revision_focus.get("summary"), ""),
    }


def _build_revision_focus(
    *,
    messages: list[dict[str, Any]],
    latest_generation_feedback: dict[str, Any],
    planning_mode: str,
) -> dict[str, Any]:
    user_revision_note = _extract_revision_note(messages)
    generation_quality_review = dict(latest_generation_feedback.get("generation_quality_review") or {})
    selected_variant_summary = dict(latest_generation_feedback.get("selected_variant_summary") or {})
    corrective_actions = _normalize_string_list(generation_quality_review.get("corrective_actions"))
    risk_flags = _normalize_string_list(generation_quality_review.get("risk_flags"))
    reviewer_verdict = _string_value(generation_quality_review.get("verdict"), "")
    selected_variant_focus = _string_value(selected_variant_summary.get("focus"), "")
    revision_analysis = analyze_brief_review_feedback(
        " ".join(
            item
            for item in [
                user_revision_note or "",
                reviewer_verdict,
                *corrective_actions,
                *risk_flags,
            ]
            if item
        )
    )
    targeted_slots = _normalize_string_list(revision_analysis.get("reopened_slots"))
    targeted_canonical_slots = _dedupe(
        [
            canonical_slot
            for slot in targeted_slots
            for canonical_slot in [_canonical_slot_for_revision_target(slot)]
            if canonical_slot
        ]
    )
    carryover_targets = _dedupe(
        [
            *corrective_actions[:4],
            *risk_flags[:2],
            reviewer_verdict,
        ]
    )
    summary_parts = []
    if user_revision_note:
        summary_parts.append(f"사용자 수정 요청: {user_revision_note}")
    if reviewer_verdict:
        summary_parts.append(f"직전 generation reviewer verdict: {reviewer_verdict}")
    if corrective_actions:
        summary_parts.append(f"보완 포인트: {'; '.join(corrective_actions[:3])}")
    combined_note = " / ".join(summary_parts).strip()
    revision_goal = (
        reviewer_verdict
        or (
            f"선택된 variant의 '{selected_variant_focus}' 강점을 유지하면서 보완 포인트를 해결"
            if selected_variant_focus
            else ""
        )
        or (f"사용자 수정 요청 '{user_revision_note}'을 반영" if user_revision_note else "")
        or ""
    )
    return {
        "planning_mode": planning_mode,
        "user_revision_note": user_revision_note,
        "reviewer_verdict": reviewer_verdict,
        "corrective_actions": corrective_actions,
        "risk_flags": risk_flags,
        "selected_variant_focus": selected_variant_focus,
        "variant_scorecard": list(latest_generation_feedback.get("variant_scorecard") or []),
        "carryover_targets": carryover_targets,
        "targeted_slots": targeted_slots,
        "targeted_canonical_slots": targeted_canonical_slots,
        "requested_values": dict(revision_analysis.get("requested_values") or {}),
        "revision_goal": revision_goal,
        "summary": combined_note or reviewer_verdict or user_revision_note or "",
        "combined_note": combined_note or user_revision_note or reviewer_verdict or "",
    }


def summarize_benchmark_breakdown_for_planning(
    *,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
) -> dict[str, Any]:
    scenes = list(benchmark_breakdown.get("scenes") or [])
    representative_scenes: list[dict[str, Any]] = []
    seen_roles: set[str] = set()
    for scene in scenes:
        role = _string_value(scene.get("scene_role"), "")
        if not role or role in seen_roles:
            continue
        seen_roles.add(role)
        representative_scenes.append(
            {
                "role": role,
                "summary": _string_value(
                    scene.get("summary"),
                    _string_value(scene.get("narrative"), _string_value(scene.get("visual_summary"), "")),
                ),
                "subtitle": _string_value(scene.get("subtitle_summary"), ""),
            }
        )
        if len(representative_scenes) >= 5:
            break
    return {
        "profile_summary": _string_value(benchmark_profile.get("profile_summary"), ""),
        "hook_summary": _string_value(benchmark_profile.get("hook_summary"), ""),
        "target_audience_guess": _string_value(benchmark_profile.get("target_audience_guess"), ""),
        "hook_model": _string_value(benchmark_dna.get("hook_model"), ""),
        "edit_rhythm": _string_value(benchmark_dna.get("edit_rhythm"), ""),
        "scene_summary": {
            "scene_count": len(scenes),
            "representative_scenes": representative_scenes,
        },
    }


def summarize_deep_dive_for_planning(deep_dive_analysis: dict[str, Any]) -> dict[str, Any]:
    final_deep_dive = dict(deep_dive_analysis.get("final_deep_dive") or {})
    trend_overlay = dict(deep_dive_analysis.get("trend_overlay") or {})
    analysis_summary = _string_value(final_deep_dive.get("analysis_summary_long"), "")
    if len(analysis_summary) > 600:
        analysis_summary = analysis_summary[:597] + "..."
    trend_notes = _dedupe(
        [
            _string_value(trend_overlay.get("trend_summary"), ""),
            _string_value(trend_overlay.get("hook_trend_context"), ""),
            _string_value(trend_overlay.get("editing_trend_context"), ""),
            _string_value(trend_overlay.get("cta_trend_context"), ""),
        ]
    )[:3]
    return {
        "summary": analysis_summary,
        "applied_takeaways": _normalize_string_list(final_deep_dive.get("applied_takeaways"))[:5],
        "trend_notes": trend_notes,
    }


def summarize_generation_feedback_for_planning(latest_generation_feedback: dict[str, Any]) -> dict[str, Any]:
    generation_quality_review = dict(latest_generation_feedback.get("generation_quality_review") or {})
    selected_variant_summary = dict(latest_generation_feedback.get("selected_variant_summary") or {})
    variant_scorecard = list(latest_generation_feedback.get("variant_scorecard") or [])
    condensed_scorecard = [
        {
            "variant_id": _string_value(item.get("variant_id"), ""),
            "overall_score": item.get("overall_score"),
            "approved": bool(item.get("approved", False)),
            "verdict": _string_value(item.get("verdict"), ""),
        }
        for item in variant_scorecard[:3]
    ]
    return {
        "reviewer_verdict": _string_value(generation_quality_review.get("verdict"), ""),
        "corrective_actions": _normalize_string_list(generation_quality_review.get("corrective_actions"))[:4],
        "risk_flags": _normalize_string_list(generation_quality_review.get("risk_flags"))[:3],
        "selected_variant_focus": _string_value(selected_variant_summary.get("focus"), ""),
        "variant_scorecard": condensed_scorecard,
    }


def summarize_revision_focus_for_planning(revision_focus: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary": _string_value(revision_focus.get("summary"), ""),
        "reviewer_verdict": _string_value(revision_focus.get("reviewer_verdict"), ""),
        "selected_variant_focus": _string_value(revision_focus.get("selected_variant_focus"), ""),
        "carryover_targets": _normalize_string_list(revision_focus.get("carryover_targets"))[:3],
        "targeted_slots": _normalize_string_list(revision_focus.get("targeted_slots"))[:5],
        "targeted_canonical_slots": _normalize_string_list(revision_focus.get("targeted_canonical_slots"))[:5],
        "revision_goal": _string_value(revision_focus.get("revision_goal"), ""),
    }


def summarize_analysis_evidence_for_planning(analysis_evidence_summary: dict[str, Any]) -> dict[str, Any]:
    summary = _string_value(analysis_evidence_summary.get("headline"), "")
    if len(summary) > 400:
        summary = summary[:397] + "..."
    supporting_points = _normalize_string_list(analysis_evidence_summary.get("key_points"))[:5]
    if not supporting_points:
        supporting_points = _dedupe(
            [
                _string_value(analysis_evidence_summary.get("hook_summary"), ""),
                _string_value(analysis_evidence_summary.get("proof_summary"), ""),
                _string_value(analysis_evidence_summary.get("cta_summary"), ""),
            ]
        )[:3]
    return {
        "headline": summary,
        "key_points": supporting_points,
    }


def _extract_revision_note(messages: list[dict[str, Any]]) -> str | None:
    if not messages:
        return None
    for item in reversed(messages):
        message_type = _string_value(item.get("message_type") or item.get("messageType"), "")
        if message_type in {"slot_answer", "refresh_request", "planning_workspace_entered", "finalize_planning"}:
            continue
        payload = dict(item.get("payload") or {})
        event_type = _string_value(payload.get("event_type") or payload.get("eventType"), "")
        answer_source = _string_value(payload.get("answer_source") or payload.get("answerSource"), "")
        if event_type == "pt2_answer" or answer_source == "planning_pt2":
            continue
        latest_text = _string_value(item.get("content"), "")
        if latest_text:
            return latest_text
    return None


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return _dedupe([str(item).strip() for item in value if item is not None and str(item).strip()])


def _build_priority_slots(*, category: str, missing_slots: list[str], revision_target_slots: list[str]) -> list[str]:
    prioritized_revision_slots = _order_slot_priority(revision_target_slots, category=category)
    prioritized_missing_slots = _order_slot_priority(
        [slot for slot in missing_slots if slot not in prioritized_revision_slots],
        category=category,
    )
    return _dedupe([*prioritized_revision_slots, *prioritized_missing_slots])


def _canonical_slot_for_revision_target(slot: str) -> str | None:
    mapping = {
        "product_name": "core_subject",
        "product_problem": "hook_point",
        "product_proof": "proof_source",
        "core_message": "core_message",
        "main_benefit": "core_message",
        "viewer_problem": "hook_point",
        "hook_point": "hook_point",
        "benchmark_transfer_intent": "story_direction",
        "story_direction": "story_direction",
        "target_reaction": "target_reaction",
        "cta_goal": "cta_goal",
        "cta_intent": "cta_goal",
        "shoot_environment": "production_constraints",
    }
    normalized = str(slot or "").strip()
    return mapping.get(normalized)


def _normalize_strength_label(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"soft", "light", "low"}:
        return "low"
    if normalized in {"strong", "hard", "high", "critical"}:
        return "high"
    return "medium"


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for value in values:
        normalized = str(value).strip()
        if normalized:
            return normalized
    return ""


def _first_non_empty(*values: Any) -> Any:
    for value in values:
        if _has_slot_value(value):
            return value
    return ""


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback


def _build_canonical_slot_state(
    *,
    category: str,
    fact_sheet: dict[str, Any],
    project_brief: dict[str, Any],
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    force_ready: bool,
) -> dict[str, Any]:
    if category == "PRODUCT_PROMOTION":
        required_slots = [] if force_ready else planning_required_slots_for_category(category, force_ready=False)
        supporting_slots = (
            []
            if force_ready
            else [
                "target_audience",
                "proof_source",
                "production_constraints",
                "target_duration_sec",
                "face_plan",
                "upload_platforms",
                "product_url",
            ]
        )
        filled_slots = {
            "core_subject": _string_value(
                fact_sheet.get("product_name"),
                _string_value(project_brief.get("product_name"), ""),
            ),
            "target_audience": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
            "hook_point": _first_non_empty(
                _string_value(project_brief.get("hook_direction"), ""),
                _string_value(fact_sheet.get("core_problem"), ""),
            ),
            "story_direction": _first_non_empty(
                _string_value(project_brief.get("story_direction"), ""),
                _string_value(project_brief.get("editing_direction"), ""),
                _string_value(project_brief.get("reference_transfer_intent"), ""),
            ),
            "core_message": _first_non_empty(
                _string_value(project_brief.get("core_message"), ""),
                _first_list_item(fact_sheet.get("core_benefits")),
                fact_sheet.get("one_line_intro"),
            ),
            "viewer_problem": _string_value(fact_sheet.get("core_problem"), ""),
            "main_benefit": _first_non_empty(
                _first_list_item(fact_sheet.get("core_benefits")),
                _string_value(project_brief.get("core_message"), ""),
                fact_sheet.get("one_line_intro"),
            ),
            "target_reaction": _string_value(project_brief.get("target_reaction"), ""),
            "proof_source": _first_non_empty(
                _first_list_item(fact_sheet.get("proof_points")),
                _string_value(project_brief.get("proof_source"), ""),
            ),
            "cta_goal": _string_value(project_brief.get("cta_direction"), fact_sheet.get("cta_goal") or ""),
            "benchmark_transfer_intent": _first_non_empty(
                _string_value(project_brief.get("reference_transfer_intent"), ""),
                _string_value(project_brief.get("style_direction"), ""),
                _string_value(project_brief.get("hook_direction"), ""),
                _string_value(project_brief.get("story_direction"), ""),
            ),
            "production_constraints": _string_value(
                fact_sheet.get("shoot_environment"),
                _string_value(project_brief.get("production_constraints"), ""),
            ),
            "target_duration_sec": fact_sheet.get("target_duration_sec"),
            "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
            "upload_platforms": ", ".join(_normalize_string_list(fact_sheet.get("upload_platforms"))),
            "product_url": _string_value(fact_sheet.get("product_url"), ""),
        }
    else:
        required_slots = (
            [] if force_ready else ["hook_point", "story_direction", "core_message", "target_reaction", "cta_goal"]
        )
        supporting_slots = (
            []
            if force_ready
            else ["target_audience", "target_duration_sec", "face_plan", "upload_platforms", "shoot_environment"]
        )
        if category == "REVIEW":
            supporting_slots.append("product_name")

        filled_slots = {
            "product_name": _string_value(fact_sheet.get("product_name"), ""),
            "target_audience": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
            "hook_point": _string_value(project_brief.get("hook_direction"), ""),
            "story_direction": _string_value(
                project_brief.get("story_direction"), _string_value(project_brief.get("editing_direction"), "")
            ),
            "core_message": _string_value(project_brief.get("core_message"), ""),
            "target_reaction": _string_value(project_brief.get("target_reaction"), ""),
            "cta_goal": _string_value(project_brief.get("cta_direction"), fact_sheet.get("cta_goal") or ""),
            "target_duration_sec": fact_sheet.get("target_duration_sec"),
            "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
            "upload_platforms": ", ".join(_normalize_string_list(fact_sheet.get("upload_platforms"))),
            "shoot_environment": _string_value(fact_sheet.get("shoot_environment"), ""),
        }
    filled_slots = {key: value for key, value in filled_slots.items() if _has_slot_value(value)}

    missing_required_slots = [slot for slot in required_slots if not _has_slot_value(filled_slots.get(slot))]
    missing_supporting_slots = [slot for slot in supporting_slots if not _has_slot_value(filled_slots.get(slot))]
    slot_status = {
        slot: {
            "status": "filled" if _has_slot_value(filled_slots.get(slot)) else "pending",
            "value": filled_slots.get(slot),
        }
        for slot in [*required_slots, *supporting_slots]
    }
    return {
        "required_slots": required_slots,
        "supporting_slots": supporting_slots,
        "filled_slots": filled_slots,
        "missing_slots": missing_required_slots,
        "missing_supporting_slots": missing_supporting_slots,
        "slot_status": slot_status,
    }


def _merge_conditional_missing_slots(missing_slots: list[str], filled_slots: dict[str, Any]) -> list[str]:
    merged = list(missing_slots)
    if (
        not _has_slot_value(filled_slots.get("shoot_environment"))
        and not _has_slot_value(filled_slots.get("production_constraints"))
    ):
        merged.append("shoot_environment")
    reference_transfer = dict(filled_slots.get("reference_transfer") or {})
    if (
        filled_slots.get("reference_usage_mode") == REFERENCE_USAGE_STRUCTURE_TRANSFER
        and reference_transfer.get("has_meaningful_silent_gaps") is True
        and not _has_slot_value(filled_slots.get("silent_gap_strategy"))
    ):
        merged.append("silent_gap_strategy")
    return _dedupe(merged)


def _order_slot_priority(slots: list[str], *, category: str) -> list[str]:
    fallback_priority = [
        "core_subject",
        "viewer_problem",
        "main_benefit",
        "proof_source",
        "benchmark_transfer_intent",
        "production_constraints",
        "hook_point",
        "story_direction",
        "core_message",
        "target_reaction",
        "cta_goal",
        "target_audience",
        "product_name",
        "target_duration_sec",
        "face_plan",
        "upload_platforms",
        "shoot_environment",
        "silent_gap_strategy",
        "style_preference",
        "product_problem",
        "product_proof",
        "narration_type",
        "cta_intent",
    ]
    category_priority = planning_priority_slots_for_category(category, force_ready=False)
    ordered_priority = category_priority + [slot for slot in fallback_priority if slot not in category_priority]
    priority_order = {slot: index for index, slot in enumerate(ordered_priority)}
    deduped = _dedupe([str(slot or "").strip() for slot in slots if str(slot or "").strip()])
    return sorted(deduped, key=lambda slot: (priority_order.get(slot, 999), slot))


def _has_slot_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(str(item).strip() for item in value if item is not None)
    if isinstance(value, dict):
        return any(_has_slot_value(item) for item in value.values())
    return True


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if item is not None and str(item).strip()]


def _safe_int(value: Any, *, default: int | None) -> int | None:
    try:
        return int(value)
    except Exception:
        return default


def _dedupe(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    return seen
