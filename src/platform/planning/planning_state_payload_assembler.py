from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def _build_planning_agent_input_model(
    state: Mapping[str, Any],
    *,
    planning_input_factory: Any,
    project_context_factory: Any,
    benchmark_profile_factory: Any,
    reference_selection_factory: Any,
    intake_context_factory: Any,
    product_fact_sheet_factory: Any,
    planning_context_factory: Any,
    brief_draft_factory: Any,
    adaptation_rules_factory: Any,
    risk_report_factory: Any,
    risk_item_factory: Any,
    message_factory: Any,
    map_category: Any,
    normalize_planning_mode: Any,
    normalize_narration_mode: Any,
    derive_planning_status: Any,
    build_reference_selection_profile: Any,
    build_updated_brief_draft: Any,
    build_updated_adaptation_rules: Any,
    build_updated_risk_report: Any,
    build_risk_memo: Any,
    build_must_include_phrases: Any,
    build_avoid_phrases: Any,
    build_planning_messages: Any,
    build_benchmark_dna_payload: Any,
    first_non_empty: Any,
    blank_to_none: Any,
    first_list_item: Any,
    non_empty_list: Any,
    safe_int: Any,
    extract_product_name_from_info: Any,
    extract_reference_url_from_info: Any,
) -> Any:
    video_type = str(state.get("video_type") or "미분류")
    category = map_category(video_type, state)
    filled_slots = dict(state.get("filled_slots", {}) or {})
    product_info = dict(state.get("product_info", {}) or {})
    product_facts = dict(state.get("product_facts", {}) or {})
    creative_brief = dict(state.get("creative_brief", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    claim_safety_report = dict(state.get("claim_safety_report", {}) or {})
    benchmark_profile = dict((state.get("skeleton_data", {}) or {}).get("benchmark_profile", {}) or {})
    hook_summary = (
        benchmark_profile.get("hook_summary")
        or benchmark_dna.get("hook_model")
        or str((state.get("analysis_evidence_summary", {}) or {}).get("headline") or "")
        or "벤치마크 훅 요약 대기"
    )
    target_customer = first_non_empty(
        product_facts.get("target_audience_hint"),
        filled_slots.get("target_audience"),
        creative_brief.get("target_audience"),
        benchmark_profile.get("target_audience_guess"),
        "핵심 타겟 시청자",
    )
    risk_memo = build_risk_memo(state)
    project_brief = brief_draft_factory.model_validate(
        {
            **build_updated_brief_draft(state, risk_memo=risk_memo),
            "objective": map_category(str(state.get("video_type") or "미분류"), state),
        }
    )
    adaptation_rules = adaptation_rules_factory.model_validate(build_updated_adaptation_rules(state))
    risk_report = risk_report_factory.model_validate(
        build_updated_risk_report(
            state,
            risk_item_factory=risk_item_factory,
        )
    )
    missing_fields = [str(slot) for slot in state.get("required_slots", []) or [] if not filled_slots.get(slot)]
    reference_selection_profile = build_reference_selection_profile(state)

    return planning_input_factory(
        project_context=project_context_factory(
            project_id=str(state.get("project_id") or state.get("job_id") or "project"),
            user_id=blank_to_none(product_info.get("user_id")),
            category=category,
            planning_session_id=str(state.get("planning_session_id") or state.get("job_id") or "planning-session"),
            planning_mode=normalize_planning_mode(state.get("planning_mode")),
            current_step=blank_to_none(state.get("current_stage")) or "PLANNING_IN_PROGRESS",
            brief_version_no=1,
            locale=blank_to_none(product_info.get("locale")) or "ko-KR",
            timezone=blank_to_none(product_info.get("timezone")) or "Asia/Seoul",
        ),
        benchmark_profile=benchmark_profile_factory(
            video_type=category,
            hook_summary=hook_summary,
            edit_pace=blank_to_none(benchmark_dna.get("edit_rhythm")) or "balanced",
            subtitle_density=blank_to_none(benchmark_dna.get("subtitle_density")) or "balanced",
            narration_mode=normalize_narration_mode(
                filled_slots.get("narration_type") or benchmark_dna.get("voice_style")
            ),
            persuasion_structure=build_benchmark_dna_payload(benchmark_dna)["persuasion_pattern"]["structure"],
            target_audience_guess=blank_to_none(creative_brief.get("target_audience")),
        ),
        benchmark_dna=build_benchmark_dna_payload(benchmark_dna),
        reference_selection=reference_selection_factory(
            selected_dimensions=reference_selection_profile["selected_dimensions"],
            selection_notes=reference_selection_profile["selection_notes"],
            preferred_dimensions=reference_selection_profile["preferred_dimensions"],
            avoided_dimensions=reference_selection_profile["avoided_dimensions"],
            dimension_priorities=reference_selection_profile["dimension_priorities"],
            dimension_strengths=reference_selection_profile["dimension_strengths"],
            selection_rationale_cards=reference_selection_profile["selection_rationale_cards"],
        ),
        reference_template=dict(state.get("reference_template") or {}) or None,
        intake_context=intake_context_factory(
            category=category,
            intake_version_no=1,
            required_fields_completed=not missing_fields,
            missing_fields=missing_fields,
            raw_input_summary=first_non_empty(
                product_info.get("client_request"),
                product_facts.get("summary"),
                project_brief.core_message,
            ),
        ),
        product_fact_sheet=product_fact_sheet_factory(
            product_name=first_non_empty(
                product_facts.get("product_name"),
                creative_brief.get("product_name"),
                extract_product_name_from_info(product_info),
                "상품 미정",
            ),
            product_url=blank_to_none(
                product_facts.get("reference_url")
                or creative_brief.get("product_url")
                or extract_reference_url_from_info(product_info)
            ),
            one_line_intro=blank_to_none(product_facts.get("summary") or creative_brief.get("core_message")),
            core_problem=first_non_empty(
                product_facts.get("problem_statement"),
                creative_brief.get("product_problem"),
                "해결해야 할 핵심 문제 정리 필요",
            ),
            core_benefits=non_empty_list(
                product_facts.get("primary_benefits"),
                creative_brief.get("core_message"),
            ),
            proof_points=non_empty_list(product_facts.get("proof_points"), creative_brief.get("product_proof")),
            price_or_offer=blank_to_none(first_list_item(product_facts.get("price_points"))),
            target_customer=target_customer,
            cta_goal=first_non_empty(
                product_facts.get("cta_goal"),
                creative_brief.get("cta_intent"),
                "상세페이지 클릭 유도",
            ),
            face_exposure_plan=blank_to_none(creative_brief.get("face_plan")),
            narration_style=blank_to_none(creative_brief.get("narration_type")),
            target_duration_sec=safe_int(creative_brief.get("target_duration_sec")),
            upload_platforms=non_empty_list(product_facts.get("upload_platforms")),
            shoot_environment=blank_to_none(product_facts.get("shoot_environment")),
            must_include_phrases=build_must_include_phrases(state),
            avoid_phrases=build_avoid_phrases(claim_safety_report),
        ),
        project_brief_draft=project_brief,
        adaptation_rules=adaptation_rules,
        risk_report=risk_report,
        planning_context=planning_context_factory(
            planning_status=derive_planning_status(state),
            messages=build_planning_messages(state, message_factory=message_factory),
            previous_candidate_angles=[str(item) for item in state.get("candidate_angles", []) or []],
            previous_decision_cards=list(state.get("decision_cards", []) or []),
            revision_note=blank_to_none(state.get("brief_review_feedback") or state.get("final_confirm_note")),
        ),
    )


def _build_planning_agent_output_model(
    state: Mapping[str, Any],
    *,
    planning_output_factory: Any,
    brief_draft_factory: Any,
    adaptation_rules_factory: Any,
    risk_report_factory: Any,
    risk_item_factory: Any,
    clarifying_question_factory: Any,
    candidate_angle_factory: Any,
    decision_card_factory: Any,
    decision_option_factory: Any,
    planning_artifacts_builder: Any,
    build_clarifying_questions: Any,
    build_candidate_angle_cards: Any,
    build_planning_decision_cards: Any,
    build_updated_brief_draft: Any,
    build_updated_adaptation_rules: Any,
    build_updated_risk_report: Any,
    build_risk_memo: Any,
    build_planning_summary: Any,
    map_category: Any,
) -> Any:
    clarifying_questions = build_clarifying_questions(
        state,
        clarifying_question_factory=clarifying_question_factory,
    )
    risk_memo = build_risk_memo(state)
    updated_brief = brief_draft_factory.model_validate(
        {
            **build_updated_brief_draft(state, risk_memo=risk_memo),
            "objective": map_category(str(state.get("video_type") or "미분류"), state),
        }
    )
    updated_adaptation_rules = adaptation_rules_factory.model_validate(build_updated_adaptation_rules(state))
    updated_risk_report = risk_report_factory.model_validate(
        build_updated_risk_report(
            state,
            risk_item_factory=risk_item_factory,
        )
    )
    candidate_angles = build_candidate_angle_cards(
        state,
        candidate_angle_factory=candidate_angle_factory,
    )
    decision_cards = build_planning_decision_cards(
        state,
        decision_card_factory=decision_card_factory,
        decision_option_factory=decision_option_factory,
    )
    planning_artifacts = planning_artifacts_builder(
        state,
        updated_brief=updated_brief,
        candidate_angles=candidate_angles,
        clarifying_questions=clarifying_questions,
    )
    explicit_ready = (
        bool(state.get("ready_for_approval"))
        and not planning_artifacts.approval_blockers
        and not state.get("has_error")
    )
    ready_for_approval = explicit_ready or (
        not clarifying_questions
        and not planning_artifacts.approval_blockers
        and bool(updated_brief.objective)
        and bool(updated_brief.target_audience)
        and bool(updated_brief.core_message)
        and bool(updated_brief.hook_direction)
        and bool(updated_brief.cta_direction)
        and not state.get("has_error")
    )
    planning_status = (
        "FAILED" if state.get("has_error") else "READY_FOR_APPROVAL" if ready_for_approval else "WAITING_FOR_USER"
    )
    if state.get("planning_status"):
        planning_status = str(state.get("planning_status"))
    planning_summary = build_planning_summary(
        state,
        updated_brief=updated_brief,
        planning_artifacts=planning_artifacts,
        ready_for_approval=ready_for_approval,
    )
    return planning_output_factory(
        planning_status=planning_status,
        candidate_angles=candidate_angles,
        decision_cards=decision_cards,
        clarifying_questions=clarifying_questions,
        canonical_slot_state=dict(state.get("canonical_slot_state") or {}),
        updated_brief_draft=updated_brief,
        updated_adaptation_rules=updated_adaptation_rules,
        updated_risk_report=updated_risk_report,
        planning_artifacts=planning_artifacts,
        planning_summary=planning_summary,
        ready_for_approval=ready_for_approval,
    )
