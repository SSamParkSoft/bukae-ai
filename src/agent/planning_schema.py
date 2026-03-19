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


class PlanningAgentOutput(_StrictModel):
    planning_status: str = Field(min_length=1)
    candidate_angles: list[PlanningCandidateAngle] = Field(default_factory=list)
    decision_cards: list[PlanningDecisionCard] = Field(default_factory=list)
    clarifying_questions: list[PlanningClarifyingQuestion] = Field(default_factory=list)
    updated_brief_draft: PlanningBriefDraft
    updated_adaptation_rules: PlanningAdaptationRules
    updated_risk_report: PlanningRiskReport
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
            selected_dimensions=_build_selected_dimensions(state),
            selection_notes=_build_reference_selection_note(state),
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
    ready_for_approval = (
        not clarifying_questions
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


def _build_selected_dimensions(state: Mapping[str, Any]) -> list[str]:
    selected = ["structure"]
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    if benchmark_dna.get("subtitle_style"):
        selected.append("subtitle_style")
    if benchmark_dna.get("hook_model"):
        selected.append("hook_idea")
    if state.get("candidate_angles"):
        selected.append("tone")
    seen: set[str] = set()
    ordered: list[str] = []
    for item in selected:
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def _build_reference_selection_note(state: Mapping[str, Any]) -> str:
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
    angles = [str(item).strip() for item in state.get("candidate_angles", []) or [] if str(item).strip()]
    payload: list[PlanningCandidateAngle] = []
    for index, angle in enumerate(angles, start=1):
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
    ready_for_approval: bool,
) -> str:
    review = dict(state.get("creative_brief_review", {}) or {})
    if _blank_to_none(review.get("proposed_summary")):
        return str(review["proposed_summary"])
    if ready_for_approval:
        return (
            f"{updated_brief.target_audience}에게 '{updated_brief.core_message}'를 전달하는 방향으로 정리됐고, "
            f"훅은 {updated_brief.hook_direction}, CTA는 {updated_brief.cta_direction}로 맞추는 안이 가장 적합합니다."
        )
    return (
        f"{updated_brief.target_audience} 기준 기획은 잡혔지만 아직 확인할 결정이 남아 있습니다. "
        f"현재 추천 방향은 {updated_brief.hook_direction}이며, CTA는 {updated_brief.cta_direction} 쪽이 유력합니다."
    )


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


__all__ = [
    "PlanningAgentInput",
    "PlanningAgentOutput",
    "build_planning_agent_input",
    "build_planning_agent_output",
    "build_planning_state_payload",
]
