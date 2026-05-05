from __future__ import annotations

import json
import logging
from typing import Any, Mapping

logger = logging.getLogger("BukaeWorker")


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
        base_payload = base_artifacts.model_dump(mode="python")
        merged = {
            **base_payload,
            **_sanitize_llm_artifacts(llm_artifacts, base_payload),
        }
        return planning_artifacts_factory.model_validate(merged)
    return base_artifacts


def _sanitize_llm_artifacts(llm_artifacts: Mapping[str, Any], base_payload: Mapping[str, Any]) -> dict[str, Any]:
    sanitized = dict(llm_artifacts)
    if "storyboard_rewrite_plan" in sanitized:
        raw_storyboard = sanitized.get("storyboard_rewrite_plan")
        sanitized["storyboard_rewrite_plan"] = _sanitize_storyboard_rewrite_plan(
            raw_storyboard,
            base_payload.get("storyboard_rewrite_plan"),
        )
        logger.info(
            "[PlanningArtifacts] sanitized storyboard_rewrite_plan: %s",
            json.dumps(
                _storyboard_sanitize_log_summary(
                    raw_storyboard,
                    sanitized["storyboard_rewrite_plan"],
                    base_payload.get("storyboard_rewrite_plan"),
                ),
                ensure_ascii=False,
                default=str,
            ),
        )
    return sanitized


def _sanitize_storyboard_rewrite_plan(raw_beats: Any, base_beats: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_beats, list):
        return _as_list_of_dicts(base_beats)

    fallback_beats = _as_list_of_dicts(base_beats)
    sanitized: list[dict[str, Any]] = []
    for index, raw_beat in enumerate(raw_beats):
        fallback = fallback_beats[index] if index < len(fallback_beats) else {}
        sanitized.append(_sanitize_storyboard_beat(raw_beat, fallback=fallback, index=index))
    return sanitized


def _sanitize_storyboard_beat(raw_beat: Any, *, fallback: Mapping[str, Any], index: int) -> dict[str, Any]:
    beat = _object_to_dict(raw_beat)
    fallback_beat = dict(fallback)
    raw_role_hint = " ".join(
        [
            str(beat.get("scene_role") or ""),
            str(beat.get("role") or ""),
            str(beat.get("beat_id") or ""),
        ]
    ).lower()
    fallback_role_hint = " ".join(
        [
            str(fallback_beat.get("scene_role") or ""),
            str(fallback_beat.get("role") or ""),
            str(fallback_beat.get("beat_id") or ""),
        ]
    ).lower()
    role_hint = raw_role_hint or fallback_role_hint
    allows_proof = "proof" in role_hint
    spoken_intent = _first_text(
        beat.get("spoken_intent"),
        fallback_beat.get("spoken_intent"),
        beat.get("subtitle_intent"),
        beat.get("beat_goal"),
        "핵심 메시지를 전달합니다.",
    )
    subtitle_intent = _first_text(
        beat.get("subtitle_intent"),
        fallback_beat.get("subtitle_intent"),
        spoken_intent,
    )
    return {
        "beat_id": _first_text(beat.get("beat_id"), fallback_beat.get("beat_id"), f"beat_{index + 1}"),
        "beat_goal": _first_text(beat.get("beat_goal"), fallback_beat.get("beat_goal"), "핵심 메시지 전달"),
        "visual_intent": _first_text(
            beat.get("visual_intent"),
            fallback_beat.get("visual_intent"),
            "핵심 장면을 명확히 보여줍니다.",
        ),
        "spoken_intent": spoken_intent,
        "subtitle_intent": subtitle_intent,
        "proof_insertion": (
            _optional_text(beat.get("proof_insertion"), fallback_beat.get("proof_insertion"))
            if allows_proof
            else None
        ),
        "transition_rule": _optional_text(beat.get("transition_rule"), fallback_beat.get("transition_rule")),
        "reference_dimensions": _string_list(beat.get("reference_dimensions"), fallback_beat.get("reference_dimensions")),
        "must_show": _string_list(beat.get("must_show"), fallback_beat.get("must_show")),
        "must_say": _string_list(beat.get("must_say"), fallback_beat.get("must_say")),
        "emotion_target": _optional_text(beat.get("emotion_target"), fallback_beat.get("emotion_target")),
        "retention_trigger": _optional_text(beat.get("retention_trigger"), fallback_beat.get("retention_trigger")),
        "proof_requirement": (
            _optional_text(beat.get("proof_requirement"), fallback_beat.get("proof_requirement"))
            if allows_proof
            else None
        ),
        "forbidden_moves": _string_list(beat.get("forbidden_moves"), fallback_beat.get("forbidden_moves")),
        "line_budget_chars": _positive_int_or_none(
            beat.get("line_budget_chars"),
            fallback_beat.get("line_budget_chars"),
        ),
        "subtitle_budget_chars": _positive_int_or_none(
            beat.get("subtitle_budget_chars"),
            fallback_beat.get("subtitle_budget_chars"),
        ),
    }


def _as_list_of_dicts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [_object_to_dict(item) for item in value]


def _object_to_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if hasattr(value, "model_dump"):
        try:
            dumped = value.model_dump(mode="python")
            return dict(dumped) if isinstance(dumped, Mapping) else {}
        except TypeError:
            return {}
    if hasattr(value, "__dict__"):
        return dict(value.__dict__)
    return {}


def _first_text(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _optional_text(*values: Any) -> str | None:
    text = _first_text(*values)
    return text or None


def _string_list(value: Any, fallback: Any = None) -> list[str]:
    source = value if isinstance(value, list) else fallback
    if not isinstance(source, list):
        return []
    return [str(item).strip() for item in source if str(item or "").strip()]


def _positive_int_or_none(value: Any, fallback: Any = None) -> int | None:
    for candidate in (value, fallback):
        try:
            normalized = int(candidate)
        except (TypeError, ValueError):
            continue
        if normalized >= 1:
            return normalized
    return None


def _storyboard_sanitize_log_summary(raw_beats: Any, sanitized_beats: Any, base_beats: Any) -> dict[str, Any]:
    raw_list = _as_list_of_dicts(raw_beats)
    sanitized_list = _as_list_of_dicts(sanitized_beats)
    base_list = _as_list_of_dicts(base_beats)
    raw_first = raw_list[0] if raw_list else {}
    sanitized_first = sanitized_list[0] if sanitized_list else {}
    base_first = base_list[0] if base_list else {}
    fallback_fields = [
        field
        for field in (
            "beat_id",
            "beat_goal",
            "visual_intent",
            "spoken_intent",
            "subtitle_intent",
            "line_budget_chars",
            "subtitle_budget_chars",
        )
        if raw_first.get(field) != sanitized_first.get(field) and sanitized_first.get(field) == base_first.get(field)
    ]
    defaulted_fields = [
        field
        for field in (
            "beat_id",
            "beat_goal",
            "visual_intent",
            "spoken_intent",
            "subtitle_intent",
        )
        if raw_first.get(field) != sanitized_first.get(field) and sanitized_first.get(field) != base_first.get(field)
    ]
    return {
        "raw_count": len(raw_list),
        "sanitized_count": len(sanitized_list),
        "base_count": len(base_list),
        "first_raw": _storyboard_beat_log_preview(raw_first),
        "first_sanitized": _storyboard_beat_log_preview(sanitized_first),
        "first_fallback_fields": fallback_fields,
        "first_defaulted_fields": defaulted_fields,
    }


def _storyboard_beat_log_preview(beat: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "beat_id": _truncate_for_log(beat.get("beat_id"), limit=80),
        "spoken_intent": _truncate_for_log(beat.get("spoken_intent"), limit=160),
        "subtitle_intent": _truncate_for_log(beat.get("subtitle_intent"), limit=160),
        "line_budget_chars": beat.get("line_budget_chars"),
        "subtitle_budget_chars": beat.get("subtitle_budget_chars"),
    }


def _truncate_for_log(value: Any, *, limit: int = 200) -> str:
    text = str(value or "").strip().replace("\n", "\\n")
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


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
