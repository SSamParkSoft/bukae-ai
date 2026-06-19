from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.agent.interview_slots import (
    extract_product_name_from_info,
    extract_reference_url_from_info,
)
from src.platform.planning.planning_state_payload_assembler import (
    _build_planning_agent_input_model,
    _build_planning_agent_output_model,
)
from src.platform.planning.planning_state_payload_blueprints import (
    _build_approval_blockers,
    _build_evidence_pack,
    _build_filming_guide_blueprint,
    _build_planning_trace,
    _build_quality_scores,
    _build_script_blueprint,
    _build_storyboard_rewrite_plan,
)
from src.platform.planning.planning_state_payload_briefing import (
    _build_updated_adaptation_rules,
    _build_updated_brief_draft,
    _build_updated_risk_report,
)
from src.platform.planning.planning_state_payload_interactions import (
    _build_candidate_angle_cards,
    _build_clarifying_questions,
    _build_must_include_phrases,
    _build_planning_decision_cards,
    _build_planning_messages,
    _build_planning_summary,
    _build_risk_memo,
)
from src.platform.planning.planning_state_payload_runtime import (
    _build_avoid_phrases,
    _build_benchmark_dna_payload,
    _build_planning_artifacts_model,
    _derive_planning_status,
    _map_category,
    _normalize_narration_mode,
    _normalize_planning_mode,
)
from src.platform.planning.planning_state_payload_strategy import (
    _build_angle_scorecard,
    _build_reference_dimension_cards,
    _build_selection_policy,
)
from src.platform.planning.planning_state_payload_support import (
    _blank_to_none,
    _build_persuasion_structure,
    _build_reference_selection_profile,
    _first_list_item,
    _first_non_empty,
    _non_empty_list,
    _safe_float,
    _safe_int,
)
from src.domain.category_profiles import (
    category_from_video_type_label,
    normalize_project_category,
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


class PlanningReferenceTemplateContext(_StrictModel):
    selectedCreationMode: str | None = None
    referenceTemplatePreparationId: str | None = None
    contractVersion: str | None = None
    displayFrameworkSummary: dict[str, Any] = Field(default_factory=dict)
    slots: list[dict[str, Any]] = Field(default_factory=list)
    sourceMappings: list[dict[str, Any]] = Field(default_factory=list)
    replacementDirectives: list[dict[str, Any]] = Field(default_factory=list)
    sceneAdaptationDrafts: list[dict[str, Any]] = Field(default_factory=list)
    adaptedScenes: list[dict[str, Any]] = Field(default_factory=list)
    fixedOverlayNote: dict[str, Any] = Field(default_factory=dict)
    generationContext: dict[str, Any] = Field(default_factory=dict)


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
    upload_platforms: list[str] = Field(default_factory=list)
    shoot_environment: str | None = None
    must_include_phrases: list[str] = Field(default_factory=list)
    avoid_phrases: list[str] = Field(default_factory=list)


class PlanningBriefDraft(_StrictModel):
    objective: str = Field(min_length=1)
    target_audience: str = Field(min_length=1)
    core_message: str = Field(min_length=1)
    hook_direction: str | None = None
    story_direction: str | None = None
    target_reaction: str | None = None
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
    payload: dict[str, Any] = Field(default_factory=dict)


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
    reference_template: PlanningReferenceTemplateContext | None = None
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
    value: str | None = None
    description: str | None = None


class PlanningClarifyingQuestion(_StrictModel):
    question_id: str = Field(min_length=1)
    slot_key: str = Field(min_length=1)
    title: str = Field(min_length=1)
    question: str = Field(min_length=1)
    reference_insight: str | None = None
    reference_application: str | None = None
    question_axis: str | None = None
    reason_why_asked: str | None = None
    question_type: str = Field(min_length=1)
    options: list[PlanningQuestionOption] = Field(default_factory=list)
    allow_custom: bool = False
    custom_placeholder: str | None = None
    required: bool
    priority: int | None = Field(default=None, ge=1)


class PlanningReferenceDimensionCard(_StrictModel):
    dimension_id: str = Field(min_length=1)
    reference_axis: str | None = None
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
    canonical_slot_state: dict[str, Any] = Field(default_factory=dict)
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
        "canonical_slot_state": output_payload["canonical_slot_state"],
        "updated_adaptation_rules": output_payload["updated_adaptation_rules"],
        "updated_risk_report": output_payload["updated_risk_report"],
        "planning_artifacts": output_payload["planning_artifacts"],
        "planning_summary": output_payload["planning_summary"],
        "ready_for_approval": output_payload["ready_for_approval"],
    }


def build_planning_agent_input(state: Mapping[str, Any]) -> PlanningAgentInput:
    return _build_planning_agent_input_model(
        state,
        planning_input_factory=PlanningAgentInput,
        project_context_factory=PlanningProjectContext,
        benchmark_profile_factory=PlanningBenchmarkProfile,
        reference_selection_factory=PlanningReferenceSelection,
        intake_context_factory=PlanningIntakeContext,
        product_fact_sheet_factory=PlanningProductFactSheet,
        planning_context_factory=PlanningContext,
        brief_draft_factory=PlanningBriefDraft,
        adaptation_rules_factory=PlanningAdaptationRules,
        risk_report_factory=PlanningRiskReport,
        risk_item_factory=PlanningRiskItem,
        message_factory=PlanningMessage,
        map_category=lambda video_type, raw_state: _map_category(
            video_type,
            raw_state,
            normalize_project_category=normalize_project_category,
            category_from_video_type_label=category_from_video_type_label,
        ),
        normalize_planning_mode=_normalize_planning_mode,
        normalize_narration_mode=_normalize_narration_mode,
        derive_planning_status=_derive_planning_status,
        build_reference_selection_profile=_build_reference_selection_profile,
        build_updated_brief_draft=_build_updated_brief_draft,
        build_updated_adaptation_rules=_build_updated_adaptation_rules,
        build_updated_risk_report=_build_updated_risk_report,
        build_risk_memo=_build_risk_memo,
        build_must_include_phrases=_build_must_include_phrases,
        build_avoid_phrases=_build_avoid_phrases,
        build_planning_messages=_build_planning_messages,
        build_benchmark_dna_payload=lambda benchmark_dna: _build_benchmark_dna_payload(
            benchmark_dna,
            safe_float=_safe_float,
            normalize_narration_mode=_normalize_narration_mode,
            build_persuasion_structure=_build_persuasion_structure,
        ),
        first_non_empty=_first_non_empty,
        blank_to_none=_blank_to_none,
        first_list_item=_first_list_item,
        non_empty_list=_non_empty_list,
        safe_int=_safe_int,
        extract_product_name_from_info=extract_product_name_from_info,
        extract_reference_url_from_info=extract_reference_url_from_info,
    )


def build_planning_agent_output(state: Mapping[str, Any]) -> PlanningAgentOutput:
    return _build_planning_agent_output_model(
        state,
        planning_output_factory=PlanningAgentOutput,
        brief_draft_factory=PlanningBriefDraft,
        adaptation_rules_factory=PlanningAdaptationRules,
        risk_report_factory=PlanningRiskReport,
        risk_item_factory=PlanningRiskItem,
        clarifying_question_factory=PlanningClarifyingQuestion,
        candidate_angle_factory=PlanningCandidateAngle,
        decision_card_factory=PlanningDecisionCard,
        decision_option_factory=PlanningDecisionOption,
        planning_artifacts_builder=_build_planning_artifacts,
        build_clarifying_questions=_build_clarifying_questions,
        build_candidate_angle_cards=_build_candidate_angle_cards,
        build_planning_decision_cards=_build_planning_decision_cards,
        build_updated_brief_draft=_build_updated_brief_draft,
        build_updated_adaptation_rules=_build_updated_adaptation_rules,
        build_updated_risk_report=_build_updated_risk_report,
        build_risk_memo=_build_risk_memo,
        build_planning_summary=_build_planning_summary,
        map_category=lambda video_type, raw_state: _map_category(
            video_type,
            raw_state,
            normalize_project_category=normalize_project_category,
            category_from_video_type_label=category_from_video_type_label,
        ),
    )

def _build_planning_artifacts(
    state: Mapping[str, Any],
    *,
    updated_brief: PlanningBriefDraft,
    candidate_angles: list[PlanningCandidateAngle],
    clarifying_questions: list[PlanningClarifyingQuestion],
) -> PlanningArtifacts:
    return _build_planning_artifacts_model(
        state,
        updated_brief=updated_brief,
        candidate_angles=candidate_angles,
        clarifying_questions=clarifying_questions,
        planning_artifacts_factory=PlanningArtifacts,
        reference_dimension_card_factory=PlanningReferenceDimensionCard,
        angle_score_factory=PlanningAngleScore,
        evidence_item_factory=PlanningEvidenceItem,
        storyboard_beat_factory=PlanningStoryboardBeat,
        build_reference_dimension_cards=_build_reference_dimension_cards,
        build_selection_policy=_build_selection_policy,
        build_angle_scorecard=_build_angle_scorecard,
        build_evidence_pack=_build_evidence_pack,
        build_storyboard_rewrite_plan=_build_storyboard_rewrite_plan,
        build_filming_guide_blueprint=_build_filming_guide_blueprint,
        build_script_blueprint=_build_script_blueprint,
        build_quality_scores=_build_quality_scores,
        build_approval_blockers=_build_approval_blockers,
        build_planning_trace=_build_planning_trace,
    )


__all__ = [
    "PlanningAgentInput",
    "PlanningAgentOutput",
    "build_planning_agent_input",
    "build_planning_agent_output",
    "build_planning_state_payload",
]
