from __future__ import annotations

from typing import Any, Mapping

from pydantic import BaseModel, ConfigDict, Field

from src.agent.interview_slots import (
    extract_product_name_from_info,
    extract_reference_url_from_info,
    slot_label,
)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PlanningProjectContext(_StrictModel):
    project_id: str = Field(min_length=1)
    user_id: str | None = None
    category: str = Field(min_length=1)
    planning_session_id: str | None = None
    planning_mode: str = Field(min_length=1)
    current_step: str | None = None
    brief_version_no: int | None = Field(default=None, ge=1)
    locale: str | None = None
    timezone: str | None = None


class PlanningBenchmarkProfile(_StrictModel):
    video_type: str = Field(min_length=1)
    hook_summary: str = Field(min_length=1)
    edit_pace: str = Field(min_length=1)
    subtitle_density: str | None = None
    narration_mode: str | None = None
    persuasion_structure: list[str] = Field(default_factory=list)
    target_audience_guess: str | None = None


class PlanningReferenceSelection(_StrictModel):
    selected_dimensions: list[str] = Field(default_factory=list)
    selection_notes: str | None = None
    preferred_dimensions: list[str] = Field(default_factory=list)
    avoided_dimensions: list[str] = Field(default_factory=list)
    dimension_priorities: dict[str, int] = Field(default_factory=dict)
    dimension_strengths: dict[str, str] = Field(default_factory=dict)
    selection_rationale_cards: list[dict[str, Any]] = Field(default_factory=list)


class PlanningIntakeContext(_StrictModel):
    category: str = Field(min_length=1)
    intake_version_no: int | None = Field(default=None, ge=1)
    required_fields_completed: bool
    missing_fields: list[str] = Field(default_factory=list)
    raw_input_summary: str | None = None


class PlanningProductFactSheet(_StrictModel):
    product_name: str = Field(min_length=1)
    product_url: str | None = None
    one_line_intro: str | None = None
    core_problem: str = Field(min_length=1)
    core_benefits: list[str] = Field(min_length=1)
    proof_points: list[str] = Field(default_factory=list)
    price_or_offer: str | None = None
    target_customer: str = Field(min_length=1)
    cta_goal: str = Field(min_length=1)
    face_exposure_plan: str | None = None
    narration_style: str | None = None
    target_duration_sec: int | None = Field(default=None, ge=1)
    must_include_phrases: list[str] = Field(default_factory=list)
    avoid_phrases: list[str] = Field(default_factory=list)


class PlanningBriefDraft(_StrictModel):
    objective: str = Field(min_length=1)
    target_audience: str = Field(min_length=1)
    core_message: str = Field(min_length=1)
    hook_direction: str | None = None
    tone_direction: str | None = None
    cta_direction: str | None = None
    editing_direction: str | None = None
    must_keep: list[str] = Field(default_factory=list)
    must_avoid: list[str] = Field(default_factory=list)
    risk_memo: list[str] = Field(default_factory=list)


class PlanningAdaptationRules(_StrictModel):
    keep_rules: list[str] = Field(default_factory=list)
    change_rules: list[str] = Field(default_factory=list)
    copy_guardrails: list[str] = Field(default_factory=list)


class PlanningRiskItem(_StrictModel):
    type: str = Field(min_length=1)
    severity: str = Field(min_length=1)
    description: str = Field(min_length=1)


class PlanningRiskReport(_StrictModel):
    copy_risk_level: str | None = None
    claim_risk_level: str | None = None
    risk_items: list[PlanningRiskItem] = Field(default_factory=list)
    safe_borrowing_rules: list[str] = Field(default_factory=list)


class PlanningMessage(_StrictModel):
    role: str = Field(min_length=1)
    message_type: str = Field(min_length=1)
    content: str = Field(min_length=1)


class PlanningContext(_StrictModel):
    planning_status: str = Field(min_length=1)
    messages: list[PlanningMessage] = Field(default_factory=list)
    previous_candidate_angles: list[str] = Field(default_factory=list)
    previous_decision_cards: list[dict[str, Any]] = Field(default_factory=list)
    revision_note: str | None = None


class PlanningAgentInput(_StrictModel):
    project_context: PlanningProjectContext
    benchmark_profile: PlanningBenchmarkProfile
    benchmark_dna: dict[str, Any]
    reference_selection: PlanningReferenceSelection
    intake_context: PlanningIntakeContext
    product_fact_sheet: PlanningProductFactSheet
    project_brief_draft: PlanningBriefDraft
    adaptation_rules: PlanningAdaptationRules
    risk_report: PlanningRiskReport
    planning_context: PlanningContext


class PlanningCandidateAngle(_StrictModel):
    angle_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    why_it_fits: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    recommended: bool


class PlanningDecisionOption(_StrictModel):
    option_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)


class PlanningDecisionCard(_StrictModel):
    decision_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str | None = None
    options: list[PlanningDecisionOption] = Field(min_length=1)
    recommended_option_id: str | None = None
    reason: str | None = None
    required: bool


class PlanningQuestionOption(_StrictModel):
    option_id: str = Field(min_length=1)
    label: str = Field(min_length=1)


class PlanningClarifyingQuestion(_StrictModel):
    question_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    question: str = Field(min_length=1)
    question_type: str = Field(min_length=1)
    options: list[PlanningQuestionOption] = Field(default_factory=list)
    required: bool


class PlanningReferenceDimensionCard(_StrictModel):
    dimension_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    action: str = Field(min_length=1)
    priority: int = Field(ge=1)
    rationale: str = Field(min_length=1)
    evidence: list[str] = Field(default_factory=list)
    application_rule: str = Field(min_length=1)
    copy_risk: str = Field(min_length=1)


class PlanningAngleScore(_StrictModel):
    angle_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    scores: dict[str, float] = Field(default_factory=dict)
    overall: float = Field(ge=0.0, le=1.0)
    recommended: bool
    verdict: str = Field(min_length=1)


class PlanningEvidenceItem(_StrictModel):
    evidence_id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    insight: str = Field(min_length=1)
    usage_rule: str = Field(min_length=1)


class PlanningStoryboardBeat(_StrictModel):
    beat_id: str = Field(min_length=1)
    beat_goal: str = Field(min_length=1)
    visual_intent: str = Field(min_length=1)
    spoken_intent: str = Field(min_length=1)
    subtitle_intent: str = Field(min_length=1)
    proof_insertion: str | None = None
    transition_rule: str | None = None
    reference_dimensions: list[str] = Field(default_factory=list)
    must_show: list[str] = Field(default_factory=list)
    must_say: list[str] = Field(default_factory=list)
    emotion_target: str | None = None
    retention_trigger: str | None = None
    proof_requirement: str | None = None
    forbidden_moves: list[str] = Field(default_factory=list)
    line_budget_chars: int | None = Field(default=None, ge=1)
    subtitle_budget_chars: int | None = Field(default=None, ge=1)


class PlanningArtifacts(_StrictModel):
    reference_dimension_cards: list[PlanningReferenceDimensionCard] = Field(default_factory=list)
    selection_policy: dict[str, Any] = Field(default_factory=dict)
    angle_scorecard: list[PlanningAngleScore] = Field(default_factory=list)
    winning_angle: dict[str, Any] = Field(default_factory=dict)
    evidence_pack: list[PlanningEvidenceItem] = Field(default_factory=list)
    storyboard_rewrite_plan: list[PlanningStoryboardBeat] = Field(default_factory=list)
    filming_guide_blueprint: dict[str, Any] = Field(default_factory=dict)
    script_blueprint: dict[str, Any] = Field(default_factory=dict)
    quality_scores: dict[str, float] = Field(default_factory=dict)
    approval_blockers: list[str] = Field(default_factory=list)
    planning_trace: dict[str, Any] = Field(default_factory=dict)


class PlanningAgentOutput(_StrictModel):
    planning_status: str = Field(min_length=1)
    candidate_angles: list[PlanningCandidateAngle] = Field(default_factory=list)
    decision_cards: list[PlanningDecisionCard] = Field(default_factory=list)
    clarifying_questions: list[PlanningClarifyingQuestion] = Field(default_factory=list)
    updated_brief_draft: PlanningBriefDraft
    updated_adaptation_rules: PlanningAdaptationRules
    updated_risk_report: PlanningRiskReport
    planning_artifacts: PlanningArtifacts
    planning_summary: str = Field(min_length=1)
    ready_for_approval: bool


def build_planning_state_payload(state: Mapping[str, Any]) -> dict[str, Any]:
    planning_input = build_planning_agent_input(state)
    planning_output = build_planning_agent_output(state)
    output_payload = planning_output.model_dump(mode="json")
    return {
        "planning_input_payload": planning_input.model_dump(mode="json"),
        "planning_output_payload": output_payload,
        "planning_status": output_payload["planning_status"],
        "clarifying_questions": output_payload["clarifying_questions"],
        "updated_adaptation_rules": output_payload["updated_adaptation_rules"],
        "updated_risk_report": output_payload["updated_risk_report"],
        "planning_artifacts": output_payload["planning_artifacts"],
        "planning_summary": output_payload["planning_summary"],
        "ready_for_approval": output_payload["ready_for_approval"],
    }


def build_planning_agent_input(state: Mapping[str, Any]) -> PlanningAgentInput:
    video_type = str(state.get("video_type") or "미분류")
    category = _map_category(video_type, state)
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
    target_customer = _first_non_empty(
        product_facts.get("target_audience_hint"),
        filled_slots.get("target_audience"),
        creative_brief.get("target_audience"),
        benchmark_profile.get("target_audience_guess"),
        "핵심 타겟 시청자",
    )
    project_brief = _build_updated_brief_draft(state)
    adaptation_rules = _build_updated_adaptation_rules(state)
    risk_report = _build_updated_risk_report(state)
    missing_fields = [str(slot) for slot in state.get("required_slots", []) or [] if not filled_slots.get(slot)]
    reference_selection_profile = _build_reference_selection_profile(state)

    payload = PlanningAgentInput(
        project_context=PlanningProjectContext(
            project_id=str(state.get("project_id") or state.get("job_id") or "legacy-job"),
            user_id=_blank_to_none(product_info.get("user_id")),
            category=category,
            planning_session_id=str(state.get("planning_session_id") or state.get("job_id") or "legacy-job"),
            planning_mode=_normalize_planning_mode(state.get("planning_mode")),
            current_step=_blank_to_none(state.get("current_stage")) or "PLANNING_IN_PROGRESS",
            brief_version_no=1,
            locale=_blank_to_none(product_info.get("locale")) or "ko-KR",
            timezone=_blank_to_none(product_info.get("timezone")) or "Asia/Seoul",
        ),
        benchmark_profile=PlanningBenchmarkProfile(
            video_type=category,
            hook_summary=hook_summary,
            edit_pace=_blank_to_none(benchmark_dna.get("edit_rhythm")) or "balanced",
            subtitle_density=_blank_to_none(benchmark_dna.get("subtitle_density")) or "balanced",
            narration_mode=_normalize_narration_mode(filled_slots.get("narration_type") or benchmark_dna.get("voice_style")),
            persuasion_structure=_build_persuasion_structure(benchmark_dna),
            target_audience_guess=_blank_to_none(creative_brief.get("target_audience")),
        ),
        benchmark_dna=_build_benchmark_dna_payload(benchmark_dna),
        reference_selection=PlanningReferenceSelection(
            selected_dimensions=reference_selection_profile["selected_dimensions"],
            selection_notes=reference_selection_profile["selection_notes"],
            preferred_dimensions=reference_selection_profile["preferred_dimensions"],
            avoided_dimensions=reference_selection_profile["avoided_dimensions"],
            dimension_priorities=reference_selection_profile["dimension_priorities"],
            dimension_strengths=reference_selection_profile["dimension_strengths"],
            selection_rationale_cards=reference_selection_profile["selection_rationale_cards"],
        ),
        intake_context=PlanningIntakeContext(
            category=category,
            intake_version_no=1,
            required_fields_completed=not missing_fields,
            missing_fields=missing_fields,
            raw_input_summary=_first_non_empty(
                product_info.get("client_request"),
                product_facts.get("summary"),
                project_brief.core_message,
            ),
        ),
        product_fact_sheet=PlanningProductFactSheet(
            product_name=_first_non_empty(
                product_facts.get("product_name"),
                creative_brief.get("product_name"),
                extract_product_name_from_info(product_info),
                "상품 미정",
            ),
            product_url=_blank_to_none(
                product_facts.get("reference_url")
                or creative_brief.get("product_url")
                or extract_reference_url_from_info(product_info)
            ),
            one_line_intro=_blank_to_none(product_facts.get("summary") or creative_brief.get("core_message")),
            core_problem=_first_non_empty(
                product_facts.get("problem_statement"),
                creative_brief.get("product_problem"),
                "해결해야 할 핵심 문제 정리 필요",
            ),
            core_benefits=_non_empty_list(
                product_facts.get("primary_benefits"),
                creative_brief.get("core_message"),
            ),
            proof_points=_non_empty_list(product_facts.get("proof_points"), creative_brief.get("product_proof")),
            price_or_offer=_blank_to_none(_first_list_item(product_facts.get("price_points"))),
            target_customer=target_customer,
            cta_goal=_first_non_empty(
                product_facts.get("cta_goal"),
                creative_brief.get("cta_intent"),
                "상세페이지 클릭 유도",
            ),
            face_exposure_plan=_blank_to_none(creative_brief.get("face_plan")),
            narration_style=_blank_to_none(creative_brief.get("narration_type")),
            target_duration_sec=_safe_int(creative_brief.get("target_duration_sec")),
            must_include_phrases=_build_must_include_phrases(state),
            avoid_phrases=_build_avoid_phrases(claim_safety_report),
        ),
        project_brief_draft=project_brief,
        adaptation_rules=adaptation_rules,
        risk_report=risk_report,
        planning_context=PlanningContext(
            planning_status=_derive_planning_status(state),
            messages=_build_planning_messages(state),
            previous_candidate_angles=[str(item) for item in state.get("candidate_angles", []) or []],
            previous_decision_cards=list(state.get("decision_cards", []) or []),
            revision_note=_blank_to_none(state.get("brief_review_feedback") or state.get("final_confirm_note")),
        ),
    )
    return payload


def build_planning_agent_output(state: Mapping[str, Any]) -> PlanningAgentOutput:
    clarifying_questions = _build_clarifying_questions(state)
    updated_brief = _build_updated_brief_draft(state)
    updated_adaptation_rules = _build_updated_adaptation_rules(state)
    updated_risk_report = _build_updated_risk_report(state)
    candidate_angles = _build_candidate_angle_cards(state)
    decision_cards = _build_planning_decision_cards(state)
    planning_artifacts = _build_planning_artifacts(
        state,
        updated_brief=updated_brief,
        candidate_angles=candidate_angles,
        clarifying_questions=clarifying_questions,
    )
    ready_for_approval = (
        not clarifying_questions
        and not planning_artifacts.approval_blockers
        and bool(updated_brief.objective)
        and bool(updated_brief.target_audience)
        and bool(updated_brief.core_message)
        and bool(updated_brief.hook_direction)
        and bool(updated_brief.cta_direction)
        and not state.get("has_error")
    )
    planning_status = "FAILED" if state.get("has_error") else "READY_FOR_APPROVAL" if ready_for_approval else "WAITING_FOR_USER"
    if state.get("planning_status"):
        planning_status = str(state.get("planning_status"))
    planning_summary = _build_planning_summary(
        state,
        updated_brief=updated_brief,
        planning_artifacts=planning_artifacts,
        ready_for_approval=ready_for_approval,
    )
    return PlanningAgentOutput(
        planning_status=planning_status,
        candidate_angles=candidate_angles,
        decision_cards=decision_cards,
        clarifying_questions=clarifying_questions,
        updated_brief_draft=updated_brief,
        updated_adaptation_rules=updated_adaptation_rules,
        updated_risk_report=updated_risk_report,
        planning_artifacts=planning_artifacts,
        planning_summary=planning_summary,
        ready_for_approval=ready_for_approval,
    )


def _build_benchmark_dna_payload(benchmark_dna: Mapping[str, Any]) -> dict[str, Any]:
    hook_model = str(benchmark_dna.get("hook_model") or "hook")
    edit_rhythm = str(benchmark_dna.get("edit_rhythm") or "balanced")
    subtitle_style = str(benchmark_dna.get("subtitle_style") or "balanced")
    return {
        "hook_pattern": {
            "type": hook_model,
            "strength": _safe_float(benchmark_dna.get("hook_strength"), default=0.7),
            "time_window_sec": [0.0, 2.5],
        },
        "edit_rhythm": {
            "pace": edit_rhythm,
            "avg_cut_sec": _safe_float(benchmark_dna.get("avg_cut_sec"), default=1.8),
            "tempo_curve": "front_loaded" if "fast" in edit_rhythm else "balanced",
        },
        "subtitle_style": {
            "density": str(benchmark_dna.get("subtitle_density") or "balanced"),
            "placement": "bottom",
            "emphasis_style": subtitle_style,
        },
        "voice_style": {
            "delivery": str(benchmark_dna.get("voice_style") or "unknown"),
            "narration_mode": _normalize_narration_mode(benchmark_dna.get("voice_style")),
        },
        "persuasion_pattern": {
            "structure": _build_persuasion_structure(benchmark_dna),
        },
    }


_DIMENSION_LABELS = {
    "structure": "전개 구조",
    "hook_idea": "훅 아이디어",
    "edit_pace": "편집 템포",
    "subtitle_style": "자막 스타일",
    "tone": "톤/말투",
    "cta": "CTA 설계",
    "proof": "증거 배치",
    "narration": "나레이션 방식",
}

_DIMENSION_PRIORITIES = {
    "hook_idea": 1,
    "structure": 2,
    "proof": 3,
    "cta": 4,
    "edit_pace": 5,
    "subtitle_style": 6,
    "tone": 7,
    "narration": 8,
}


def _build_reference_selection_profile(state: Mapping[str, Any]) -> dict[str, Any]:
    reference_selection = dict(state.get("reference_selection", {}) or {})
    explicit_dimensions = _normalize_dimension_list(reference_selection.get("selected_dimensions"))
    explicit_preferred = _normalize_dimension_list(reference_selection.get("preferred_dimensions"))
    explicit_avoided = _normalize_dimension_list(reference_selection.get("avoided_dimensions"))
    selection_notes = _blank_to_none(reference_selection.get("selection_notes"))
    selected_dimensions = explicit_dimensions or _build_selected_dimensions(state)
    preferred_dimensions = explicit_preferred or list(selected_dimensions)
    preferred_dimensions = [item for item in preferred_dimensions if item not in explicit_avoided]
    avoided_dimensions = [item for item in explicit_avoided if item not in preferred_dimensions]

    dimension_priorities = {
        dimension: _safe_int(priority, default=_DIMENSION_PRIORITIES.get(dimension, index + 1)) or (index + 1)
        for index, (dimension, priority) in enumerate(
            dict(reference_selection.get("dimension_priorities", {}) or {}).items()
        )
        if str(dimension).strip()
    }
    if not dimension_priorities:
        dimension_priorities = {
            dimension: _DIMENSION_PRIORITIES.get(dimension, index + 1)
            for index, dimension in enumerate(selected_dimensions, start=1)
        }

    explicit_strengths = {
        str(dimension).strip(): _normalize_strength_label(value)
        for dimension, value in dict(reference_selection.get("dimension_strengths", {}) or {}).items()
        if str(dimension).strip()
    }
    default_strength = "high" if "강하게" in (selection_notes or "") else "medium"
    dimension_strengths = {
        dimension: explicit_strengths.get(
            dimension,
            "high" if index < 2 and default_strength == "high" else default_strength,
        )
        for index, dimension in enumerate(selected_dimensions)
    }

    rationale_cards = list(reference_selection.get("selection_rationale_cards") or [])
    if not rationale_cards:
        rationale_cards = [
            {
                "dimension_id": dimension,
                "intent": "prefer" if dimension in preferred_dimensions else "avoid" if dimension in avoided_dimensions else "observe",
                "priority": dimension_priorities.get(dimension, index + 1),
                "strength": dimension_strengths.get(dimension, "medium"),
                "reason": selection_notes or f"{_DIMENSION_LABELS.get(dimension, dimension)} 차원을 현재 기획에 맞게 조정합니다.",
            }
            for index, dimension in enumerate(selected_dimensions, start=1)
        ]

    return {
        "selected_dimensions": selected_dimensions,
        "selection_notes": selection_notes or _build_reference_selection_note(state),
        "preferred_dimensions": preferred_dimensions,
        "avoided_dimensions": avoided_dimensions,
        "dimension_priorities": dimension_priorities,
        "dimension_strengths": dimension_strengths,
        "selection_rationale_cards": rationale_cards,
    }


def _build_selected_dimensions(state: Mapping[str, Any]) -> list[str]:
    reference_selection = dict(state.get("reference_selection", {}) or {})
    explicit_dimensions = _normalize_dimension_list(reference_selection.get("selected_dimensions"))
    if explicit_dimensions:
        return explicit_dimensions

    selected = ["structure"]
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    if benchmark_dna.get("subtitle_style"):
        selected.append("subtitle_style")
    if benchmark_dna.get("hook_model"):
        selected.append("hook_idea")
    if benchmark_dna.get("edit_rhythm"):
        selected.append("edit_pace")
    if benchmark_dna.get("proof_style"):
        selected.append("proof")
    if benchmark_dna.get("cta_style"):
        selected.append("cta")
    if state.get("candidate_angles"):
        selected.append("tone")
    return _normalize_dimension_list(selected)


def _build_reference_selection_note(state: Mapping[str, Any]) -> str:
    reference_selection = dict(state.get("reference_selection", {}) or {})
    explicit_note = _blank_to_none(reference_selection.get("selection_notes"))
    if explicit_note:
        return explicit_note
    creative_brief = dict(state.get("creative_brief", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    style = _blank_to_none(creative_brief.get("style_preference")) or "말투와 표현은 현재 제품에 맞춰 조정"
    keep = _blank_to_none(benchmark_dna.get("edit_rhythm")) or "벤치마크 리듬"
    return f"{keep}와 구조는 참고하되 {style}"


def _build_updated_brief_draft(state: Mapping[str, Any]) -> PlanningBriefDraft:
    creative_brief = dict(state.get("creative_brief", {}) or {})
    creative_brief_review = dict(state.get("creative_brief_review", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    target_audience = _first_non_empty(
        creative_brief_review.get("audience_frame"),
        creative_brief.get("target_audience"),
        "핵심 타겟 시청자",
    )
    core_message = _first_non_empty(
        creative_brief_review.get("core_promise"),
        creative_brief.get("core_message"),
        "핵심 메시지 정리 필요",
    )
    hook_direction = _first_non_empty(
        creative_brief_review.get("hook_line"),
        creative_brief_review.get("final_angle"),
        creative_brief.get("hook_model"),
        benchmark_dna.get("hook_model"),
        "문제 제기형",
    )
    tone_direction = _first_non_empty(
        creative_brief_review.get("tone_direction"),
        creative_brief.get("style_preference"),
        "생활 밀착형",
    )
    cta_direction = _first_non_empty(
        creative_brief.get("cta_intent"),
        "상세페이지 클릭 유도",
    )
    must_keep = _non_empty_list(
        [creative_brief_review.get("shot_focus"), benchmark_dna.get("edit_rhythm"), benchmark_dna.get("subtitle_style")],
        "벤치마크 구조 리듬 유지",
    )
    must_avoid = _build_copy_guardrails(state)
    risk_memo = _build_risk_memo(state)
    return PlanningBriefDraft(
        objective=_map_category(str(state.get("video_type") or "미분류"), state),
        target_audience=target_audience,
        core_message=core_message,
        hook_direction=hook_direction,
        tone_direction=tone_direction,
        cta_direction=cta_direction,
        editing_direction=_first_non_empty(
            benchmark_dna.get("edit_rhythm"),
            creative_brief_review.get("shot_focus"),
            "초반 템포는 빠르게, 자막은 짧고 강하게",
        ),
        must_keep=must_keep,
        must_avoid=must_avoid,
        risk_memo=risk_memo,
    )


def _build_updated_adaptation_rules(state: Mapping[str, Any]) -> PlanningAdaptationRules:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    creative_brief_review = dict(state.get("creative_brief_review", {}) or {})
    keep_rules = _non_empty_list(
        [
            benchmark_dna.get("edit_rhythm"),
            benchmark_dna.get("hook_model"),
            benchmark_dna.get("subtitle_style"),
            creative_brief_review.get("must_keep_signals"),
        ],
        "문제-해결 구조 유지",
    )
    change_rules = _non_empty_list(
        [
            creative_brief_review.get("tone_direction"),
            creative_brief_review.get("differentiation_note"),
            "자막 문장은 제품 기준으로 새로 작성",
        ],
        "벤치마크 문구 직접 재사용 금지",
    )
    return PlanningAdaptationRules(
        keep_rules=keep_rules,
        change_rules=change_rules,
        copy_guardrails=_build_copy_guardrails(state),
    )


def _build_updated_risk_report(state: Mapping[str, Any]) -> PlanningRiskReport:
    claim_safety_report = dict(state.get("claim_safety_report", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    person_identity_hint = dict(state.get("person_identity_hint", {}) or {})
    risk_items: list[PlanningRiskItem] = []
    risky_claims = [str(item).strip() for item in claim_safety_report.get("risky_claims", []) or [] if str(item).strip()]
    for claim in risky_claims:
        risk_items.append(
            PlanningRiskItem(
                type="claim_risk",
                severity=str(claim_safety_report.get("risk_level") or "medium"),
                description=f"'{claim}' 표현은 검증 가능한 근거 없이 사실 claim처럼 쓰면 안 됩니다.",
            )
        )
    if benchmark_dna.get("public_figure_context"):
        risk_items.append(
            PlanningRiskItem(
                type="reference_risk",
                severity="high",
                description="정치인·공인 맥락이 있는 레퍼런스라 카피/오인 리스크가 높습니다.",
            )
        )
    if person_identity_hint.get("status") in {"medium", "high"}:
        risk_items.append(
            PlanningRiskItem(
                type="identity_risk",
                severity=str(person_identity_hint.get("status")),
                description="특정 인물 오인 가능성이 있어 인물 묘사와 카피를 더 보수적으로 써야 합니다.",
            )
        )
    if not risk_items:
        risk_items.append(
            PlanningRiskItem(
                type="copy_risk",
                severity="low",
                description="벤치마크 리듬은 참고 가능하지만 자막/장면 문구는 새로 작성해야 합니다.",
            )
        )
    return PlanningRiskReport(
        copy_risk_level=str(benchmark_dna.get("reference_risk_level") or "low"),
        claim_risk_level=str(claim_safety_report.get("risk_level") or "low"),
        risk_items=risk_items,
        safe_borrowing_rules=_build_copy_guardrails(state),
    )


def _build_candidate_angle_cards(state: Mapping[str, Any]) -> list[PlanningCandidateAngle]:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    target_audience = _first_non_empty(
        dict(state.get("creative_brief", {}) or {}).get("target_audience"),
        "핵심 타겟 시청자",
    )
    payload: list[PlanningCandidateAngle] = []
    for index, raw_angle in enumerate(state.get("candidate_angles", []) or [], start=1):
        if isinstance(raw_angle, Mapping):
            angle_id = _first_non_empty(raw_angle.get("angle_id"), f"angle_{index}")
            title = _first_non_empty(raw_angle.get("title"), raw_angle.get("summary"), f"angle {index}")
            summary = _first_non_empty(raw_angle.get("summary"), title)
            why_it_fits = _normalize_string_values(
                raw_angle.get("why_it_fits"),
                fallback=[
                    f"{benchmark_dna.get('hook_model') or '벤치마크 훅'}과 잘 맞습니다.",
                    f"{target_audience}에게 바로 이해되는 메시지 구조입니다.",
                ],
            )
            tradeoffs = _normalize_string_values(
                raw_angle.get("tradeoffs"),
                fallback=["표현을 강하게 밀면 감성 톤은 줄어들 수 있습니다."],
            )
            payload.append(
                PlanningCandidateAngle(
                    angle_id=angle_id,
                    title=_truncate(title, 36),
                    summary=summary,
                    why_it_fits=why_it_fits,
                    tradeoffs=tradeoffs,
                    recommended=bool(raw_angle.get("recommended")) if raw_angle.get("recommended") is not None else index == 1,
                )
            )
            continue

        angle = str(raw_angle).strip()
        if not angle:
            continue
        payload.append(
            PlanningCandidateAngle(
                angle_id=f"angle_{index}",
                title=_truncate(angle, 36),
                summary=angle,
                why_it_fits=[
                    f"{benchmark_dna.get('hook_model') or '벤치마크 훅'}과 잘 맞습니다.",
                    f"{target_audience}에게 바로 이해되는 메시지 구조입니다.",
                ],
                tradeoffs=["표현을 강하게 밀면 감성 톤은 줄어들 수 있습니다."],
                recommended=index == 1,
            )
        )
    if not payload:
        payload.append(
            PlanningCandidateAngle(
                angle_id="angle_1",
                title="기본 기획 방향",
                summary="벤치마크의 구조를 참고하되 우리 제품 정보에 맞게 재작성합니다.",
                why_it_fits=["현재 확보된 정보만으로도 시작 가능한 가장 안전한 방향입니다."],
                tradeoffs=["추가 답변이 오면 더 정교하게 바뀔 수 있습니다."],
                recommended=True,
            )
        )
    return payload[:3]


def _build_planning_decision_cards(state: Mapping[str, Any]) -> list[PlanningDecisionCard]:
    cards = list(state.get("decision_cards", []) or [])
    payload: list[PlanningDecisionCard] = []
    for card in cards[:4]:
        slot = str(card.get("slot") or "").strip()
        if not slot:
            continue
        suggested_value = _blank_to_none((state.get("filled_slots", {}) or {}).get(slot))
        options = [
            PlanningDecisionOption(
                option_id=f"{slot}:keep",
                label="현재 방향 유지",
                summary=suggested_value or f"{slot_label(slot)} 방향을 현재 추천안 기준으로 정리합니다.",
                pros=["빠르게 다음 단계로 넘어갈 수 있습니다."],
                cons=["세부 취향이 다르면 수정이 필요할 수 있습니다."],
            ),
            PlanningDecisionOption(
                option_id=f"{slot}:revise",
                label="직접 지정",
                summary=f"{slot_label(slot)}을(를) 사용자가 직접 구체화합니다.",
                pros=["의도 반영이 더 정확합니다."],
                cons=["추가 입력이 필요합니다."],
            ),
        ]
        recommended_option_id = options[0].option_id if card.get("status") in {"suggested", "confirmed"} else options[1].option_id
        payload.append(
            PlanningDecisionCard(
                decision_id=str(card.get("decision_id") or f"decision:{slot}"),
                title=slot_label(slot),
                description=_blank_to_none(card.get("why_needed")) or _blank_to_none(card.get("goal")),
                options=options,
                recommended_option_id=recommended_option_id,
                reason=_blank_to_none(card.get("why_needed")) or _blank_to_none(card.get("goal")),
                required=True,
            )
        )
    return payload


def _build_clarifying_questions(state: Mapping[str, Any]) -> list[PlanningClarifyingQuestion]:
    if state.get("has_error"):
        return []
    questions: list[PlanningClarifyingQuestion] = []
    current_question = _blank_to_none(state.get("current_question"))
    current_target_slots = [str(item).strip() for item in state.get("current_target_slots", []) or [] if str(item).strip()]
    if current_question:
        slot = current_target_slots[0] if current_target_slots else "planning"
        questions.append(
            PlanningClarifyingQuestion(
                question_id=f"q_{slot}",
                title=slot_label(slot),
                question=current_question,
                question_type="short_text",
                options=[],
                required=True,
            )
        )
    for decision in list(state.get("open_decisions", []) or [])[: max(0, 3 - len(questions))]:
        slot = str(decision.get("slot") or "").strip()
        prompt = _blank_to_none(decision.get("question")) or _blank_to_none(decision.get("reason"))
        if not slot or not prompt:
            continue
        question_id = f"q_{slot}"
        if any(item.question_id == question_id for item in questions):
            continue
        questions.append(
            PlanningClarifyingQuestion(
                question_id=question_id,
                title=slot_label(slot),
                question=prompt,
                question_type="short_text",
                options=[],
                required=True,
            )
        )
    return questions


def _build_planning_summary(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    planning_artifacts: PlanningArtifacts,
    ready_for_approval: bool,
) -> str:
    review = dict(state.get("creative_brief_review", {}) or {})
    if _blank_to_none(review.get("proposed_summary")):
        return str(review["proposed_summary"])
    winning_angle_title = _first_non_empty(
        planning_artifacts.winning_angle.get("title"),
        updated_brief.hook_direction or "현재 추천 훅",
    )
    blockers = planning_artifacts.approval_blockers
    if ready_for_approval:
        return (
            f"{updated_brief.target_audience}에게 '{updated_brief.core_message}'를 전달하는 방향으로 정리됐고, "
            f"레퍼런스 반영은 {winning_angle_title} 중심으로 묶였으며 CTA는 {updated_brief.cta_direction}로 맞추는 안이 가장 적합합니다."
        )
    if blockers:
        blocker_text = blockers[0]
        return (
            f"{updated_brief.target_audience} 기준 기획 방향은 {winning_angle_title}으로 수렴했지만 "
            f"승인 전 '{blocker_text}'를 먼저 해소해야 합니다."
        )
    return (
        f"{updated_brief.target_audience} 기준 기획은 잡혔지만 아직 확인할 결정이 남아 있습니다. "
        f"현재 추천 방향은 {winning_angle_title}이며, CTA는 {updated_brief.cta_direction} 쪽이 유력합니다."
    )


def _build_planning_artifacts(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    candidate_angles: list[PlanningCandidateAngle],
    clarifying_questions: list[PlanningClarifyingQuestion],
) -> PlanningArtifacts:
    reference_dimension_cards = _build_reference_dimension_cards(state, updated_brief=updated_brief)
    selection_policy = _build_selection_policy(
        state,
        updated_brief=updated_brief,
        reference_dimension_cards=reference_dimension_cards,
    )
    angle_scorecard, winning_angle = _build_angle_scorecard(
        state,
        updated_brief=updated_brief,
        candidate_angles=candidate_angles,
        reference_dimension_cards=reference_dimension_cards,
    )
    evidence_pack = _build_evidence_pack(
        state,
        updated_brief=updated_brief,
        reference_dimension_cards=reference_dimension_cards,
    )
    storyboard_rewrite_plan = _build_storyboard_rewrite_plan(
        state,
        updated_brief=updated_brief,
        winning_angle=winning_angle,
        reference_dimension_cards=reference_dimension_cards,
    )
    filming_guide_blueprint = _build_filming_guide_blueprint(
        state,
        updated_brief=updated_brief,
        storyboard_rewrite_plan=storyboard_rewrite_plan,
        reference_dimension_cards=reference_dimension_cards,
        selection_policy=selection_policy,
    )
    script_blueprint = _build_script_blueprint(
        state,
        updated_brief=updated_brief,
        storyboard_rewrite_plan=storyboard_rewrite_plan,
        winning_angle=winning_angle,
    )
    quality_scores = _build_quality_scores(
        state,
        updated_brief=updated_brief,
        clarifying_questions=clarifying_questions,
        reference_dimension_cards=reference_dimension_cards,
        evidence_pack=evidence_pack,
        storyboard_rewrite_plan=storyboard_rewrite_plan,
        script_blueprint=script_blueprint,
    )
    approval_blockers = _build_approval_blockers(
        state,
        clarifying_questions=clarifying_questions,
        quality_scores=quality_scores,
        reference_dimension_cards=reference_dimension_cards,
    )
    base_artifacts = PlanningArtifacts(
        reference_dimension_cards=reference_dimension_cards,
        selection_policy=selection_policy,
        angle_scorecard=angle_scorecard,
        winning_angle=winning_angle,
        evidence_pack=evidence_pack,
        storyboard_rewrite_plan=storyboard_rewrite_plan,
        filming_guide_blueprint=filming_guide_blueprint,
        script_blueprint=script_blueprint,
        quality_scores=quality_scores,
        approval_blockers=approval_blockers,
        planning_trace=_build_planning_trace(
            state,
            selection_policy=selection_policy,
            winning_angle=winning_angle,
            quality_scores=quality_scores,
            approval_blockers=approval_blockers,
        ),
    )
    llm_artifacts = dict(state.get("planning_llm_artifacts", {}) or {})
    if llm_artifacts:
        merged = {
            **base_artifacts.model_dump(mode="python"),
            **llm_artifacts,
        }
        return PlanningArtifacts.model_validate(merged)
    return base_artifacts


def _build_reference_dimension_cards(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
) -> list[PlanningReferenceDimensionCard]:
    selected_dimensions = _build_selected_dimensions(state)
    selection_note = _build_reference_selection_note(state)
    cards: list[PlanningReferenceDimensionCard] = []
    for dimension_id in selected_dimensions[:6]:
        label = _DIMENSION_LABELS.get(dimension_id, dimension_id.replace("_", " ").title())
        evidence = _build_dimension_evidence(dimension_id, state, updated_brief=updated_brief)
        cards.append(
            PlanningReferenceDimensionCard(
                dimension_id=dimension_id,
                label=label,
                action=_derive_dimension_action(dimension_id, selection_note),
                priority=_DIMENSION_PRIORITIES.get(dimension_id, len(cards) + 1),
                rationale=_build_dimension_rationale(dimension_id, state, updated_brief=updated_brief),
                evidence=evidence,
                application_rule=_build_dimension_application_rule(dimension_id, state, updated_brief=updated_brief),
                copy_risk=_build_dimension_copy_risk(dimension_id, state),
            )
        )
    return sorted(cards, key=lambda item: (item.priority, item.dimension_id))


def _build_selection_policy(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    reference_dimension_cards: list[PlanningReferenceDimensionCard],
) -> dict[str, Any]:
    selection_profile = _build_reference_selection_profile(state)
    selection_note = selection_profile["selection_notes"]
    borrow_rules = [
        f"{card.label}: {card.application_rule}"
        for card in reference_dimension_cards
        if card.action in {"keep", "adapt"}
    ]
    adapt_rules = [
        f"{card.label}: {card.rationale}"
        for card in reference_dimension_cards
        if card.action == "adapt"
    ]
    avoid_rules = _dedupe(
        [
            *[f"{card.label}: {card.copy_risk}" for card in reference_dimension_cards if card.action == "avoid"],
            *_build_copy_guardrails(state),
        ]
    )
    return {
        "priority_dimensions": [card.dimension_id for card in reference_dimension_cards[:4]],
        "preferred_dimensions": list(selection_profile["preferred_dimensions"]),
        "avoided_dimensions": list(selection_profile["avoided_dimensions"]),
        "dimension_priorities": dict(selection_profile["dimension_priorities"]),
        "dimension_strengths": dict(selection_profile["dimension_strengths"]),
        "selection_rationale_cards": list(selection_profile["selection_rationale_cards"]),
        "transfer_principle": (
            f"{updated_brief.core_message}를 중심으로 레퍼런스의 구조와 리듬은 유지하되 "
            "표현과 제품 맥락은 현재 프로젝트 기준으로 다시 쓴다."
        ),
        "note_interpretation": selection_note,
        "borrow_rules": borrow_rules,
        "adapt_rules": adapt_rules,
        "avoid_rules": avoid_rules,
        "originality_rule": "레퍼런스의 장면 문맥과 문장을 복제하지 않고 기능적 원리만 차용한다.",
    }


def _build_angle_scorecard(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    candidate_angles: list[PlanningCandidateAngle],
    reference_dimension_cards: list[PlanningReferenceDimensionCard],
) -> tuple[list[PlanningAngleScore], dict[str, Any]]:
    selected_dimensions = {card.dimension_id for card in reference_dimension_cards}
    proof_available = bool(_first_list_item((state.get("product_facts", {}) or {}).get("proof_points")))
    scored: list[PlanningAngleScore] = []
    for index, angle in enumerate(candidate_angles, start=1):
        text = f"{angle.title} {angle.summary}".lower()
        selection_fit = 0.72 + (0.04 * min(len(selected_dimensions), 4))
        if "문제" in text and "문제" in (updated_brief.hook_direction or ""):
            selection_fit += 0.06
        if "proof" in text or "데모" in text:
            selection_fit += 0.03

        product_fit = 0.7
        if updated_brief.target_audience:
            product_fit += 0.08
        if updated_brief.core_message:
            product_fit += 0.08
        if proof_available:
            product_fit += 0.06

        originality = 0.82 if _build_copy_guardrails(state) else 0.72
        if any(card.action == "avoid" for card in reference_dimension_cards):
            originality += 0.05

        persuasion = 0.68
        if updated_brief.hook_direction:
            persuasion += 0.08
        if updated_brief.cta_direction:
            persuasion += 0.08
        if proof_available:
            persuasion += 0.06

        production = 0.72
        if (state.get("filled_slots", {}) or {}).get("target_duration_sec"):
            production += 0.06
        if (state.get("filled_slots", {}) or {}).get("face_plan"):
            production += 0.03
        if (state.get("filled_slots", {}) or {}).get("narration_type"):
            production += 0.03

        scores = {
            "selection_fidelity": round(min(selection_fit, 0.98), 2),
            "product_fit": round(min(product_fit, 0.98), 2),
            "originality": round(min(originality, 0.98), 2),
            "persuasion": round(min(persuasion, 0.98), 2),
            "production_feasibility": round(min(production, 0.98), 2),
        }
        overall = round(sum(scores.values()) / len(scores), 2)
        scored.append(
            PlanningAngleScore(
                angle_id=angle.angle_id,
                title=angle.title,
                scores=scores,
                overall=overall,
                recommended=index == 1,
                verdict=(
                    f"{updated_brief.target_audience} 타겟에 맞고 "
                    f"{_DIMENSION_LABELS.get(next(iter(selected_dimensions), 'structure'), '핵심 차원')} 반영도가 높습니다."
                ),
            )
        )

    if not scored:
        fallback = PlanningAngleScore(
            angle_id="angle_1",
            title="기본 기획 방향",
            scores={
                "selection_fidelity": 0.8,
                "product_fit": 0.8,
                "originality": 0.85,
                "persuasion": 0.78,
                "production_feasibility": 0.8,
            },
            overall=0.81,
            recommended=True,
            verdict="기본 브리프를 기준으로 안전하게 발전시킬 수 있는 방향입니다.",
        )
        scored = [fallback]

    winner = max(scored, key=lambda item: (item.overall, item.scores.get("selection_fidelity", 0.0)))
    winning_angle = {
        "angle_id": winner.angle_id,
        "title": winner.title,
        "overall": winner.overall,
        "score_breakdown": winner.scores,
        "selected_dimensions": [card.dimension_id for card in reference_dimension_cards[:4]],
        "summary": next(
            (angle.summary for angle in candidate_angles if angle.angle_id == winner.angle_id),
            winner.verdict,
        ),
    }
    return scored, winning_angle


def _build_evidence_pack(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    reference_dimension_cards: list[PlanningReferenceDimensionCard],
) -> list[PlanningEvidenceItem]:
    product_facts = dict(state.get("product_facts", {}) or {})
    proof_point = _first_list_item(product_facts.get("proof_points")) or "추가 근거 확보 필요"
    evidence: list[PlanningEvidenceItem] = [
        PlanningEvidenceItem(
            evidence_id="audience-fit",
            source="intake",
            insight=f"핵심 타겟은 {updated_brief.target_audience}입니다.",
            usage_rule="훅과 예시는 타겟의 실제 생활 맥락에서 시작합니다.",
        ),
        PlanningEvidenceItem(
            evidence_id="core-promise",
            source="brief",
            insight=f"이번 영상의 핵심 약속은 '{updated_brief.core_message}'입니다.",
            usage_rule="모든 장면은 이 핵심 약속을 증명하는 데 기여해야 합니다.",
        ),
        PlanningEvidenceItem(
            evidence_id="proof-point",
            source="product_fact_sheet",
            insight=f"가장 먼저 쓸 수 있는 증거는 '{proof_point}'입니다.",
            usage_rule="중반 proof beat에서 구체 장면이나 자막으로 이 근거를 보여줍니다.",
        ),
    ]
    for card in reference_dimension_cards[:4]:
        evidence.append(
            PlanningEvidenceItem(
                evidence_id=f"reference-{card.dimension_id}",
                source="benchmark",
                insight=f"{card.label} 차원에서 참고할 핵심 단서는 {', '.join(card.evidence[:2]) or card.rationale}입니다.",
                usage_rule=card.application_rule,
            )
        )
    return evidence


def _build_storyboard_rewrite_plan(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    winning_angle: dict[str, Any],
    reference_dimension_cards: list[PlanningReferenceDimensionCard],
) -> list[PlanningStoryboardBeat]:
    product_facts = dict(state.get("product_facts", {}) or {})
    product_name = _first_non_empty(product_facts.get("product_name"), "상품")
    product_problem = _first_non_empty(product_facts.get("problem_statement"), "문제 맥락 정리 필요")
    proof_point = _first_non_empty(_first_list_item(product_facts.get("proof_points")), "핵심 증거")
    duration = _safe_int((state.get("filled_slots", {}) or {}).get("target_duration_sec"), default=25) or 25
    beat_templates = [
        ("hook", "첫 2초 안에 문제와 긴장감을 만든다."),
        ("problem", "타겟이 공감할 불편을 더 구체화한다."),
        ("solution", f"{product_name}을 해결 수단으로 제시한다."),
        ("proof", f"{proof_point}로 약속을 증명한다."),
        ("cta", updated_brief.cta_direction or "행동 유도를 명확히 한다."),
    ]
    if duration <= 20:
        beat_templates = [beat_templates[0], beat_templates[2], beat_templates[3], beat_templates[4]]

    beats: list[PlanningStoryboardBeat] = []
    for index, (beat_key, beat_goal) in enumerate(beat_templates, start=1):
        must_show = _build_beat_must_show(
            beat_key,
            product_name=product_name,
            product_problem=product_problem,
            proof_point=proof_point,
        )
        must_say = _build_beat_must_say(
            beat_key,
            updated_brief=updated_brief,
            product_problem=product_problem,
            proof_point=proof_point,
        )
        beats.append(
            PlanningStoryboardBeat(
                beat_id=f"beat_{index}_{beat_key}",
                beat_goal=beat_goal,
                visual_intent=_build_beat_visual_intent(
                    beat_key,
                    updated_brief=updated_brief,
                    product_name=product_name,
                    product_problem=product_problem,
                    proof_point=proof_point,
                ),
                spoken_intent=_build_beat_spoken_intent(
                    beat_key,
                    updated_brief=updated_brief,
                    product_name=product_name,
                    product_problem=product_problem,
                    winning_angle=winning_angle,
                ),
                subtitle_intent=_build_beat_subtitle_intent(
                    beat_key,
                    updated_brief=updated_brief,
                    product_problem=product_problem,
                    proof_point=proof_point,
                ),
                proof_insertion=proof_point if beat_key == "proof" else None,
                transition_rule="hard_cut" if beat_key != "cta" else "hold_and_resolve",
                reference_dimensions=_reference_dimensions_for_beat(beat_key, reference_dimension_cards),
                must_show=must_show,
                must_say=must_say,
                emotion_target=_beat_emotion_target(beat_key),
                retention_trigger=_beat_retention_trigger(beat_key),
                proof_requirement=_beat_proof_requirement(beat_key, proof_point),
                forbidden_moves=_beat_forbidden_moves(beat_key),
                line_budget_chars=_beat_line_budget(beat_key, field_name="narration"),
                subtitle_budget_chars=_beat_line_budget(beat_key, field_name="subtitle"),
            )
        )
    return beats


def _build_filming_guide_blueprint(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    storyboard_rewrite_plan: list[PlanningStoryboardBeat],
    reference_dimension_cards: list[PlanningReferenceDimensionCard],
    selection_policy: dict[str, Any],
) -> dict[str, Any]:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    face_plan = _first_non_empty((state.get("filled_slots", {}) or {}).get("face_plan"), "제품/손 위주")
    must_capture_shots = [
        f"{beat.beat_goal}를 보여주는 핵심 샷"
        for beat in storyboard_rewrite_plan
    ]
    return {
        "camera_energy": _first_non_empty(benchmark_dna.get("edit_rhythm"), updated_brief.editing_direction, "balanced"),
        "subtitle_system": _first_non_empty(benchmark_dna.get("subtitle_style"), "핵심 키워드만 강조"),
        "face_exposure": face_plan,
        "must_capture_shots": must_capture_shots,
        "editing_rules": _dedupe(
            [
                *selection_policy.get("borrow_rules", []),
                f"CTA는 {updated_brief.cta_direction}가 즉시 보이게 자막과 화면을 정렬합니다.",
            ]
        )[:6],
        "proof_focus": next(
            (beat.proof_insertion for beat in storyboard_rewrite_plan if beat.proof_insertion),
            "",
        ),
        "reference_dimensions": [card.dimension_id for card in reference_dimension_cards],
        "execution_contract": [
            {
                "beat_id": beat.beat_id,
                "must_show": list(beat.must_show),
                "must_say": list(beat.must_say),
                "emotion_target": beat.emotion_target,
                "retention_trigger": beat.retention_trigger,
                "proof_requirement": beat.proof_requirement,
                "forbidden_moves": list(beat.forbidden_moves),
            }
            for beat in storyboard_rewrite_plan
        ],
    }


def _build_script_blueprint(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    storyboard_rewrite_plan: list[PlanningStoryboardBeat],
    winning_angle: dict[str, Any],
) -> dict[str, Any]:
    product_facts = dict(state.get("product_facts", {}) or {})
    product_name = _first_non_empty(product_facts.get("product_name"), "상품")
    product_problem = _first_non_empty(product_facts.get("problem_statement"), "불편")
    proof_point = _first_non_empty(_first_list_item(product_facts.get("proof_points")), "핵심 장점")
    return {
        "hook_line_candidates": _dedupe(
            [
                f"{product_problem}, 아직도 그냥 참고 넘기고 있나요?",
                f"{product_name} 하나로 {updated_brief.core_message}",
                f"{winning_angle.get('title', updated_brief.hook_direction or '문제 제기형')}으로 시작하고 바로 해결 장면으로 전환",
            ]
        )[:3],
        "beat_script_outline": [
            {
                "beat_id": beat.beat_id,
                "spoken_intent": beat.spoken_intent,
                "subtitle_intent": beat.subtitle_intent,
            }
            for beat in storyboard_rewrite_plan
        ],
        "cta_variants": _dedupe(
            [
                updated_brief.cta_direction or "상세페이지 클릭 유도",
                f"지금 {product_name} 상세페이지에서 바로 확인해 보세요.",
                f"{proof_point}가 궁금하면 바로 다음 화면으로 이동하세요.",
            ]
        )[:3],
        "banned_phrases": _build_avoid_phrases(dict(state.get("claim_safety_report", {}) or {})),
        "execution_contract": [
            {
                "beat_id": beat.beat_id,
                "must_say": list(beat.must_say),
                "line_budget_chars": beat.line_budget_chars,
                "subtitle_budget_chars": beat.subtitle_budget_chars,
                "forbidden_moves": list(beat.forbidden_moves),
            }
            for beat in storyboard_rewrite_plan
        ],
    }


def _build_planning_trace(
    state: Mapping[str, Any],
    *,
    selection_policy: dict[str, Any],
    winning_angle: dict[str, Any],
    quality_scores: dict[str, float],
    approval_blockers: list[str],
) -> dict[str, Any]:
    return {
        "selection_profile": {
            "selected_dimensions": _build_selected_dimensions(state),
            "selection_note": _build_reference_selection_note(state),
            "preferred_dimensions": list(selection_policy.get("preferred_dimensions") or []),
            "avoided_dimensions": list(selection_policy.get("avoided_dimensions") or []),
            "dimension_strengths": dict(selection_policy.get("dimension_strengths") or {}),
        },
        "quality_gate": {
            "overall": quality_scores.get("overall"),
            "approval_blockers": list(approval_blockers),
        },
        "execution_contract_summary": {
            "priority_dimensions": list(selection_policy.get("priority_dimensions") or []),
            "winning_angle": str(winning_angle.get("title") or ""),
            "must_keep_count": len(list(dict(state.get("creative_brief_review", {}) or {}).get("must_keep_signals") or [])),
        },
    }


def _build_beat_must_show(
    beat_key: str,
    *,
    product_name: str,
    product_problem: str,
    proof_point: str,
) -> list[str]:
    mapping = {
        "hook": [product_problem],
        "problem": [product_problem],
        "solution": [product_name],
        "proof": [proof_point],
        "cta": [product_name, "CTA 화면"],
    }
    return _normalize_string_values(mapping.get(beat_key, []))


def _build_beat_must_say(
    beat_key: str,
    *,
    updated_brief: PlanningBriefDraft,
    product_problem: str,
    proof_point: str,
) -> list[str]:
    mapping = {
        "hook": [updated_brief.hook_direction or product_problem],
        "problem": [product_problem],
        "solution": [updated_brief.core_message],
        "proof": [proof_point],
        "cta": [updated_brief.cta_direction or "지금 바로 확인하기"],
    }
    return _normalize_string_values(mapping.get(beat_key, []))


def _beat_emotion_target(beat_key: str) -> str:
    return {
        "hook": "멈칫함",
        "problem": "공감",
        "solution": "안도감",
        "proof": "신뢰",
        "cta": "즉시 행동",
    }.get(beat_key, "이해")


def _beat_retention_trigger(beat_key: str) -> str:
    return {
        "hook": "첫 문장 충격",
        "problem": "내 얘기 같은 불편 공감",
        "solution": "문제 해결 전환",
        "proof": "왜 믿어야 하는지 증명",
        "cta": "행동 문장 고정",
    }.get(beat_key, "리듬 유지")


def _beat_proof_requirement(beat_key: str, proof_point: str) -> str | None:
    if beat_key == "proof":
        return proof_point
    if beat_key == "solution":
        return "해결 장면이 실제 사용 맥락과 연결돼야 함"
    return None


def _beat_forbidden_moves(beat_key: str) -> list[str]:
    mapping = {
        "hook": ["설명을 길게 시작하지 않는다"],
        "problem": ["문제를 두 문장 이상 반복하지 않는다"],
        "solution": ["기능만 나열하지 않는다"],
        "proof": ["근거 없는 체감 과장을 쓰지 않는다"],
        "cta": ["모호한 CTA로 닫지 않는다"],
    }
    return list(mapping.get(beat_key, []))


def _beat_line_budget(beat_key: str, *, field_name: str) -> int:
    if field_name == "subtitle":
        return {
            "hook": 16,
            "problem": 18,
            "solution": 18,
            "proof": 14,
            "cta": 16,
        }.get(beat_key, 18)
    return {
        "hook": 34,
        "problem": 36,
        "solution": 38,
        "proof": 34,
        "cta": 30,
    }.get(beat_key, 36)


def _build_quality_scores(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    clarifying_questions: list[PlanningClarifyingQuestion],
    reference_dimension_cards: list[PlanningReferenceDimensionCard],
    evidence_pack: list[PlanningEvidenceItem],
    storyboard_rewrite_plan: list[PlanningStoryboardBeat],
    script_blueprint: dict[str, Any],
) -> dict[str, float]:
    selected_dimensions = _build_selected_dimensions(state)
    selection_fidelity = 0.7
    if selected_dimensions:
        selection_fidelity += 0.05 * min(len(reference_dimension_cards), 4)
    if _build_reference_selection_note(state):
        selection_fidelity += 0.04

    evidence_coverage = 0.68 + (0.04 * min(len(evidence_pack), 5))
    if _first_list_item((state.get("product_facts", {}) or {}).get("proof_points")):
        evidence_coverage += 0.06

    persuasion_potential = 0.66
    if updated_brief.hook_direction:
        persuasion_potential += 0.08
    if updated_brief.core_message:
        persuasion_potential += 0.08
    if updated_brief.cta_direction:
        persuasion_potential += 0.06

    production_feasibility = 0.7
    if storyboard_rewrite_plan:
        production_feasibility += 0.06
    if len(storyboard_rewrite_plan) <= 5:
        production_feasibility += 0.05
    if (state.get("filled_slots", {}) or {}).get("target_duration_sec"):
        production_feasibility += 0.04

    originality = 0.78 + (0.02 * min(len(_build_copy_guardrails(state)), 3))
    if any(card.action == "avoid" for card in reference_dimension_cards):
        originality += 0.06

    script_readiness = 0.7
    if script_blueprint.get("hook_line_candidates"):
        script_readiness += 0.08
    if script_blueprint.get("cta_variants"):
        script_readiness += 0.06
    if len(script_blueprint.get("beat_script_outline") or []) == len(storyboard_rewrite_plan):
        script_readiness += 0.06
    if clarifying_questions:
        script_readiness -= 0.12

    scores = {
        "selection_fidelity": round(min(max(selection_fidelity, 0.0), 0.99), 2),
        "evidence_coverage": round(min(max(evidence_coverage, 0.0), 0.99), 2),
        "persuasion_potential": round(min(max(persuasion_potential, 0.0), 0.99), 2),
        "production_feasibility": round(min(max(production_feasibility, 0.0), 0.99), 2),
        "originality": round(min(max(originality, 0.0), 0.99), 2),
        "script_readiness": round(min(max(script_readiness, 0.0), 0.99), 2),
    }
    scores["overall"] = round(sum(scores.values()) / len(scores), 2)
    return scores


def _build_approval_blockers(
    state: Mapping[str, Any],
    *,
    clarifying_questions: list[PlanningClarifyingQuestion],
    quality_scores: dict[str, float],
    reference_dimension_cards: list[PlanningReferenceDimensionCard],
) -> list[str]:
    blockers: list[str] = []
    if clarifying_questions:
        blockers.append(f"{clarifying_questions[0].title} 확인이 아직 남아 있습니다.")
    if _build_selected_dimensions(state) and not reference_dimension_cards:
        blockers.append("선택한 레퍼런스 차원이 planning 결과에 아직 반영되지 않았습니다.")
    if quality_scores.get("selection_fidelity", 0.0) < 0.85:
        blockers.append("레퍼런스 선택 반영도가 아직 부족합니다.")
    if quality_scores.get("evidence_coverage", 0.0) < 0.82:
        blockers.append("상품 근거와 벤치마크 근거를 더 촘촘하게 연결해야 합니다.")
    if quality_scores.get("script_readiness", 0.0) < 0.84:
        blockers.append("guide/script로 바로 전개할 수 있는 정도까지 구조가 덜 닫혔습니다.")
    if quality_scores.get("overall", 0.0) < 0.86:
        blockers.append("planning 품질 게이트 점수가 승인 기준에 아직 못 미칩니다.")
    return _dedupe(blockers)


def _build_dimension_evidence(
    dimension_id: str,
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
) -> list[str]:
    benchmark_profile = dict((state.get("skeleton_data", {}) or {}).get("benchmark_profile", {}) or {})
    if not benchmark_profile:
        benchmark_profile = dict(state.get("benchmark_profile", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    product_facts = dict(state.get("product_facts", {}) or {})
    evidence_map = {
        "structure": _non_empty_list(
            " > ".join(_build_persuasion_structure(benchmark_dna)),
            benchmark_dna.get("story_arc"),
            updated_brief.editing_direction,
        ),
        "hook_idea": _non_empty_list(
            benchmark_profile.get("hook_summary"),
            benchmark_dna.get("hook_model"),
            updated_brief.hook_direction,
        ),
        "edit_pace": _non_empty_list(
            benchmark_dna.get("edit_rhythm"),
            updated_brief.editing_direction,
        ),
        "subtitle_style": _non_empty_list(
            benchmark_dna.get("subtitle_style"),
            benchmark_dna.get("subtitle_density"),
        ),
        "tone": _non_empty_list(
            updated_brief.tone_direction,
            dict(state.get("creative_brief", {}) or {}).get("style_preference"),
        ),
        "cta": _non_empty_list(
            updated_brief.cta_direction,
            benchmark_dna.get("cta_style"),
        ),
        "proof": _non_empty_list(
            _first_list_item(product_facts.get("proof_points")),
            benchmark_dna.get("proof_style"),
        ),
        "narration": _non_empty_list(
            product_facts.get("narration_style"),
            benchmark_profile.get("narration_mode"),
        ),
    }
    return evidence_map.get(dimension_id, ["기본 레퍼런스 단서"])[:3]


def _derive_dimension_action(dimension_id: str, selection_note: str) -> str:
    note = selection_note.lower()
    if any(token in note for token in ["피하고", "금지", "avoid", "카피", "과하게"]):
        if dimension_id in {"subtitle_style", "tone"}:
            return "avoid"
    if dimension_id in {"structure", "edit_pace"}:
        return "keep"
    return "adapt"


def _build_dimension_rationale(
    dimension_id: str,
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
) -> str:
    target_audience = updated_brief.target_audience or "핵심 타겟"
    product_name = _first_non_empty((state.get("product_facts", {}) or {}).get("product_name"), "상품")
    rationale_map = {
        "structure": f"{target_audience}이 메시지를 빠르게 이해하려면 문제-해결-증거-CTA 구조를 유지하는 편이 유리합니다.",
        "hook_idea": f"{product_name}의 핵심 문제를 첫 순간에 끌어올려야 스크롤을 멈출 가능성이 높아집니다.",
        "edit_pace": "초반 템포를 유지해야 벤치마크에서 작동하던 집중 곡선을 재현할 수 있습니다.",
        "subtitle_style": "짧고 강한 자막 패턴을 유지해야 핵심 메시지가 무음 시청에서도 전달됩니다.",
        "tone": f"{target_audience}에게 맞는 말투와 온도를 유지해야 공감과 설득이 같이 살아납니다.",
        "cta": "마지막 행동 유도가 약하면 전환 손실이 커지므로 CTA 설계를 따로 닫아야 합니다.",
        "proof": "상품 증거를 중반에 배치해야 훅이 단순 주장으로 끝나지 않습니다.",
        "narration": "나레이션 방식이 확정돼야 컷 길이와 자막량을 맞출 수 있습니다.",
    }
    return rationale_map.get(dimension_id, "레퍼런스 차원을 현재 프로젝트에 맞게 재해석해야 합니다.")


def _build_dimension_application_rule(
    dimension_id: str,
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
) -> str:
    product_name = _first_non_empty((state.get("product_facts", {}) or {}).get("product_name"), "상품")
    proof_point = _first_non_empty(_first_list_item((state.get("product_facts", {}) or {}).get("proof_points")), "핵심 장점")
    rules = {
        "structure": "첫 장면은 문제, 중반은 해결과 proof, 마지막은 CTA로 닫는 구조를 유지합니다.",
        "hook_idea": f"훅은 '{updated_brief.hook_direction}'를 유지하되 제품 문장은 {product_name} 기준으로 새로 씁니다.",
        "edit_pace": "컷 길이는 짧게 유지하되 정보가 필요한 proof 장면만 반 박자 더 잡습니다.",
        "subtitle_style": "자막은 키워드 중심으로 짧게 쓰고 레퍼런스 문장은 직접 재사용하지 않습니다.",
        "tone": f"톤은 '{updated_brief.tone_direction or '생활 밀착형'}'을 유지하되 과장 표현은 줄입니다.",
        "cta": f"CTA는 '{updated_brief.cta_direction}'가 화면과 나레이션에 동시에 보이게 합니다.",
        "proof": f"'{proof_point}'를 보여주는 장면과 자막을 같은 beat에 묶어 증거 체감도를 높입니다.",
        "narration": "나레이션 길이는 자막보다 약간 길게 두고 핵심 키워드는 자막으로 재강조합니다.",
    }
    return rules.get(dimension_id, "레퍼런스의 기능적 원리만 참고하고 현재 상품 맥락으로 재작성합니다.")


def _build_dimension_copy_risk(dimension_id: str, state: Mapping[str, Any]) -> str:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    if benchmark_dna.get("public_figure_context"):
        return "공인/인물 연상 리스크가 있어 분위기만 참고하고 장면·문구는 새로 설계해야 합니다."
    if dimension_id in {"subtitle_style", "hook_idea", "tone"}:
        return "문장 단위 재사용 위험이 높아 같은 의미라도 표현은 반드시 새로 써야 합니다."
    return "구조와 리듬은 차용 가능하지만 장면 순서와 문구는 1:1 복제하면 안 됩니다."


def _build_beat_visual_intent(
    beat_key: str,
    *,
    updated_brief: PlanningBriefDraft,
    product_name: str,
    product_problem: str,
    proof_point: str,
) -> str:
    mapping = {
        "hook": f"{product_problem}가 즉시 보이는 생활 장면 또는 표정 컷으로 시작합니다.",
        "problem": f"타겟이 {product_problem}를 반복적으로 겪는 상황을 더 명확히 보여줍니다.",
        "solution": f"{product_name} 등장 컷에서 해결의 시작이 한눈에 보이게 합니다.",
        "proof": f"{proof_point}가 실제로 느껴지는 근접 데모 컷을 넣습니다.",
        "cta": f"{updated_brief.cta_direction or '행동 유도'}가 화면에서 바로 보이게 마무리합니다.",
    }
    return mapping.get(beat_key, "핵심 메시지를 시각적으로 명확히 보여줍니다.")


def _build_beat_spoken_intent(
    beat_key: str,
    *,
    updated_brief: PlanningBriefDraft,
    product_name: str,
    product_problem: str,
    winning_angle: Mapping[str, Any],
) -> str:
    mapping = {
        "hook": f"{product_problem}를 한 문장으로 찌르며 {winning_angle.get('title', updated_brief.hook_direction or '추천 훅')} 감각을 살립니다.",
        "problem": "타겟이 왜 이 문제에 즉시 반응하는지 공감 언어로 압축합니다.",
        "solution": f"{product_name}가 문제를 어떻게 끊는지 짧고 직설적으로 설명합니다.",
        "proof": "과장 없이 구체 근거와 체감 포인트를 붙여 신뢰를 만듭니다.",
        "cta": updated_brief.cta_direction or "다음 행동을 바로 제안합니다.",
    }
    return mapping.get(beat_key, updated_brief.core_message or "핵심 메시지를 전달합니다.")


def _build_beat_subtitle_intent(
    beat_key: str,
    *,
    updated_brief: PlanningBriefDraft,
    product_problem: str,
    proof_point: str,
) -> str:
    mapping = {
        "hook": f"{product_problem}를 짧은 키워드 자막으로 먼저 박습니다.",
        "problem": "공감 포인트를 1문장 이내로 잘라 보여줍니다.",
        "solution": updated_brief.core_message or "핵심 해결 문장을 자막으로 강조합니다.",
        "proof": f"{proof_point}를 근거형 자막으로 보여줍니다.",
        "cta": updated_brief.cta_direction or "CTA 키워드를 마지막 자막으로 고정합니다.",
    }
    return mapping.get(beat_key, updated_brief.core_message or "핵심 문장을 자막으로 강조합니다.")


def _reference_dimensions_for_beat(
    beat_key: str,
    reference_dimension_cards: list[PlanningReferenceDimensionCard],
) -> list[str]:
    dimension_ids = [card.dimension_id for card in reference_dimension_cards]
    if beat_key == "hook":
        preferred = ["hook_idea", "edit_pace", "subtitle_style"]
    elif beat_key == "problem":
        preferred = ["structure", "tone"]
    elif beat_key == "solution":
        preferred = ["structure", "tone", "narration"]
    elif beat_key == "proof":
        preferred = ["proof", "subtitle_style"]
    else:
        preferred = ["cta", "structure"]
    ordered = [dimension for dimension in preferred if dimension in dimension_ids]
    return ordered or dimension_ids[:2]


def _build_planning_messages(state: Mapping[str, Any]) -> list[PlanningMessage]:
    messages: list[PlanningMessage] = []
    for item in state.get("chat_history", []) or []:
        role = str(item.get("role") or "").strip()
        content = str(item.get("content") or "").strip()
        if not role or not content:
            continue
        messages.append(
            PlanningMessage(
                role=role,
                message_type="free_text",
                content=content,
            )
        )
    if not messages:
        product_info = dict(state.get("product_info", {}) or {})
        client_request = _blank_to_none(product_info.get("client_request"))
        if client_request:
            messages.append(
                PlanningMessage(
                    role="user",
                    message_type="free_text",
                    content=client_request,
                )
            )
    return messages


def _build_must_include_phrases(state: Mapping[str, Any]) -> list[str]:
    phrases = _non_empty_list(
        [
            dict(state.get("creative_brief_review", {}) or {}).get("core_promise"),
            dict(state.get("creative_brief", {}) or {}).get("core_message"),
        ]
    )
    return phrases[:3]


def _build_avoid_phrases(claim_safety_report: Mapping[str, Any]) -> list[str]:
    risky_claims = [str(item).strip() for item in claim_safety_report.get("risky_claims", []) or [] if str(item).strip()]
    return risky_claims[:5]


def _build_copy_guardrails(state: Mapping[str, Any]) -> list[str]:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    rules = [
        "장면 구성 1:1 복제 금지",
        "레퍼런스 자막 문구 직접 재사용 금지",
    ]
    if benchmark_dna.get("public_figure_context"):
        rules.append("공인/정치 맥락은 분위기만 참고하고 인물·문구는 직접 차용하지 않기")
    return rules


def _build_risk_memo(state: Mapping[str, Any]) -> list[str]:
    review = dict(state.get("creative_brief_review", {}) or {})
    claim_safety_report = dict(state.get("claim_safety_report", {}) or {})
    memos = _non_empty_list(review.get("risk_checks"))
    if claim_safety_report.get("safe_usage_instruction"):
        memos.append(str(claim_safety_report["safe_usage_instruction"]))
    return memos[:4]


def _build_persuasion_structure(benchmark_dna: Mapping[str, Any]) -> list[str]:
    structure = benchmark_dna.get("story_arc")
    if isinstance(structure, list):
        return [str(item).strip() for item in structure if str(item).strip()]
    if isinstance(structure, str) and structure.strip():
        return [segment.strip() for segment in structure.split(">") if segment.strip()]
    return ["hook", "problem", "proof", "cta"]


def _derive_planning_status(state: Mapping[str, Any]) -> str:
    if state.get("has_error"):
        return "FAILED"
    if state.get("ready_for_approval"):
        return "READY_FOR_APPROVAL"
    if state.get("current_question") or state.get("open_decisions"):
        return "WAITING_FOR_USER"
    return "DRAFTING"


def _normalize_planning_mode(raw_value: Any) -> str:
    value = str(raw_value or "").strip().lower()
    allowed = {"initial", "revise", "compare", "tighten", "refresh_options"}
    if value in allowed:
        return value
    if value == "delta":
        return "revise"
    if value == "full":
        return "initial"
    return "initial"


def _normalize_narration_mode(raw_value: Any) -> str:
    value = str(raw_value or "").strip().lower()
    if value in {"ai_tts", "tts", "voiceover"}:
        return "voiceover"
    if value in {"직접녹음", "human_voice", "human"}:
        return "onscreen_or_human"
    return "voiceover"


def _map_category(video_type: str, state: Mapping[str, Any]) -> str:
    raw_category = str((state.get("product_info", {}) or {}).get("category") or "").strip().upper()
    if raw_category:
        return raw_category
    category_map = {
        "상품홍보": "PRODUCT_PROMOTION",
        "개인브랜딩": "PERSONAL_BRANDING",
        "일상브이로그": "DAILY_VLOG",
        "정보튜토리얼": "INFORMATION_TUTORIAL",
        "후기리뷰": "REVIEW",
        "엔터테인먼트": "ENTERTAINMENT",
        "이벤트장소홍보": "EVENT_PROMOTION",
        "미분류": "PRODUCT_PROMOTION",
    }
    return category_map.get(video_type, "PRODUCT_PROMOTION")


def _normalize_dimension_list(values: Any) -> list[str]:
    aliases = {
        "hook": "hook_idea",
        "hook_model": "hook_idea",
        "hookidea": "hook_idea",
        "hook_idea": "hook_idea",
        "structure": "structure",
        "story": "structure",
        "story_arc": "structure",
        "edit": "edit_pace",
        "edit_pace": "edit_pace",
        "pace": "edit_pace",
        "subtitle": "subtitle_style",
        "subtitle_style": "subtitle_style",
        "tone": "tone",
        "cta": "cta",
        "cta_style": "cta",
        "proof": "proof",
        "proof_style": "proof",
        "narration": "narration",
        "narration_mode": "narration",
    }
    ordered: list[str] = []
    seen: set[str] = set()
    raw_values = values if isinstance(values, list) else [values]
    for value in raw_values:
        normalized = str(value).strip().lower()
        if not normalized:
            continue
        normalized = normalized.replace("-", "_").replace(" ", "_")
        canonical = aliases.get(normalized, normalized)
        if canonical in seen:
            continue
        seen.add(canonical)
        ordered.append(canonical)
    return ordered


def _normalize_string_values(values: Any, *, fallback: list[str] | None = None) -> list[str]:
    normalized = _non_empty_list(values)
    if normalized:
        return normalized
    return list(fallback or [])


def _normalize_strength_label(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"very_high", "critical", "highest"}:
        return "high"
    if normalized in {"low", "medium", "high"}:
        return normalized
    if normalized in {"soft", "light"}:
        return "low"
    if normalized in {"strong", "hard"}:
        return "high"
    return "medium"


def _first_non_empty(*values: Any) -> str:
    for value in values:
        if isinstance(value, str):
            normalized = value.strip()
            if normalized:
                return normalized
    return ""


def _first_list_item(values: Any) -> str:
    if isinstance(values, list):
        for value in values:
            normalized = str(value).strip()
            if normalized:
                return normalized
    return ""


def _blank_to_none(value: Any) -> str | None:
    normalized = str(value).strip() if value is not None else ""
    return normalized or None


def _truncate(text: str, limit: int) -> str:
    normalized = " ".join(text.split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 1].rstrip() + "…"


def _safe_int(value: Any, default: int | None = None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _non_empty_list(*values: Any) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for value in values:
        items = value if isinstance(value, list) else [value]
        for item in items:
            normalized = str(item).strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            ordered.append(normalized)
    return ordered


def _dedupe(values: list[str]) -> list[str]:
    return _non_empty_list(values)


__all__ = [
    "PlanningAgentInput",
    "PlanningAgentOutput",
    "build_planning_agent_input",
    "build_planning_agent_output",
    "build_planning_state_payload",
]
