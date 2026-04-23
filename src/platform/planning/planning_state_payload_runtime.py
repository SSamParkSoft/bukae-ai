from __future__ import annotations

from typing import Any, Mapping


def _build_benchmark_dna_payload(
    benchmark_dna: Mapping[str, Any],
    *,
    safe_float: Any,
    normalize_narration_mode: Any,
    build_persuasion_structure: Any,
) -> dict[str, Any]:
    hook_model = str(benchmark_dna.get("hook_model") or "hook")
    edit_rhythm = str(benchmark_dna.get("edit_rhythm") or "balanced")
    subtitle_style = str(benchmark_dna.get("subtitle_style") or "balanced")
    return {
        "hook_pattern": {
            "type": hook_model,
            "strength": safe_float(benchmark_dna.get("hook_strength"), default=0.7),
            "time_window_sec": [0.0, 2.5],
        },
        "edit_rhythm": {
            "pace": edit_rhythm,
            "avg_cut_sec": safe_float(benchmark_dna.get("avg_cut_sec"), default=1.8),
            "tempo_curve": "front_loaded" if "fast" in edit_rhythm else "balanced",
        },
        "subtitle_style": {
            "density": str(benchmark_dna.get("subtitle_density") or "balanced"),
            "placement": "bottom",
            "emphasis_style": subtitle_style,
        },
        "voice_style": {
            "delivery": str(benchmark_dna.get("voice_style") or "unknown"),
            "narration_mode": normalize_narration_mode(benchmark_dna.get("voice_style")),
        },
        "persuasion_pattern": {
            "structure": build_persuasion_structure(benchmark_dna),
        },
    }


def _build_planning_artifacts_model(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    candidate_angles: list[Any],
    clarifying_questions: list[Any],
    planning_artifacts_factory: Any,
    reference_dimension_card_factory: Any,
    angle_score_factory: Any,
    evidence_item_factory: Any,
    storyboard_beat_factory: Any,
    build_reference_dimension_cards: Any,
    build_selection_policy: Any,
    build_angle_scorecard: Any,
    build_evidence_pack: Any,
    build_storyboard_rewrite_plan: Any,
    build_filming_guide_blueprint: Any,
    build_script_blueprint: Any,
    build_quality_scores: Any,
    build_approval_blockers: Any,
    build_planning_trace: Any,
) -> Any:
    reference_dimension_cards = build_reference_dimension_cards(
        state,
        updated_brief=updated_brief,
        reference_dimension_card_factory=reference_dimension_card_factory,
    )
    selection_policy = build_selection_policy(
        state,
        updated_brief=updated_brief,
        reference_dimension_cards=reference_dimension_cards,
    )
    angle_scorecard, winning_angle = build_angle_scorecard(
        state,
        updated_brief=updated_brief,
        candidate_angles=candidate_angles,
        reference_dimension_cards=reference_dimension_cards,
        angle_score_factory=angle_score_factory,
    )
    evidence_pack = build_evidence_pack(
        state,
        updated_brief=updated_brief,
        reference_dimension_cards=reference_dimension_cards,
        evidence_item_factory=evidence_item_factory,
    )
    storyboard_rewrite_plan = build_storyboard_rewrite_plan(
        state,
        updated_brief=updated_brief,
        winning_angle=winning_angle,
        reference_dimension_cards=reference_dimension_cards,
        storyboard_beat_factory=storyboard_beat_factory,
    )
    filming_guide_blueprint = build_filming_guide_blueprint(
        state,
        updated_brief=updated_brief,
        storyboard_rewrite_plan=storyboard_rewrite_plan,
        reference_dimension_cards=reference_dimension_cards,
        selection_policy=selection_policy,
    )
    script_blueprint = build_script_blueprint(
        state,
        updated_brief=updated_brief,
        storyboard_rewrite_plan=storyboard_rewrite_plan,
        winning_angle=winning_angle,
    )
    quality_scores = build_quality_scores(
        state,
        updated_brief=updated_brief,
        clarifying_questions=clarifying_questions,
        reference_dimension_cards=reference_dimension_cards,
        evidence_pack=evidence_pack,
        storyboard_rewrite_plan=storyboard_rewrite_plan,
        script_blueprint=script_blueprint,
    )
    approval_blockers = build_approval_blockers(
        state,
        clarifying_questions=clarifying_questions,
        quality_scores=quality_scores,
        reference_dimension_cards=reference_dimension_cards,
    )
    base_artifacts = planning_artifacts_factory(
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
        planning_trace=build_planning_trace(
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
        return planning_artifacts_factory.model_validate(merged)
    return base_artifacts


def _build_avoid_phrases(claim_safety_report: Mapping[str, Any]) -> list[str]:
    risky_claims = [str(item).strip() for item in claim_safety_report.get("risky_claims", []) or [] if str(item).strip()]
    return risky_claims[:5]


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
    allowed = {"initial", "revise", "compare", "tighten", "refresh", "refresh_options", "finalize"}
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


def _map_category(
    video_type: str,
    state: Mapping[str, Any],
    *,
    normalize_project_category: Any,
    category_from_video_type_label: Any,
) -> str:
    raw_category = str((state.get("product_info", {}) or {}).get("category") or "").strip()
    if raw_category:
        return normalize_project_category(raw_category)
    return category_from_video_type_label(video_type, default="PRODUCT_PROMOTION")
