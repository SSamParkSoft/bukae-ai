from __future__ import annotations

import json
import time
from typing import Any

from src.platform.evaluation.evaluation_policy import (
    PLANNING_EVALUATION_THRESHOLDS as _QUALITY_THRESHOLDS,
)
from src.platform.planning.planning_llm_normalization import (
    dedupe as _dedupe,
    first_text as _first_text,
    normalize_angle_judge_scores as _normalize_angle_judge_scores,
    state_filled_slots as _state_filled_slots,
    string_value as _string_value,
)
from src.platform.planning.planning_fast_finalize import FastProductPromotionFinalizeComposer
from src.platform.planning.planning_llm_stage_runner import PlanningLlmStageRunner
from src.utils.settings import settings
from src.utils.runtime_logger import logger



def _truncate_log_text(value: Any, *, limit: int = 180) -> str:
    text = str(value or "").strip().replace("\n", "\\n")
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _dict_value(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _planning_artifacts_log_summary(planning_llm_artifacts: dict[str, Any]) -> dict[str, Any]:
    storyboard = list(planning_llm_artifacts.get("storyboard_rewrite_plan") or [])
    first_beat = _dict_value(storyboard[0]) if storyboard else {}
    filming_blueprint = _dict_value(planning_llm_artifacts.get("filming_guide_blueprint"))
    script_blueprint = _dict_value(planning_llm_artifacts.get("script_blueprint"))
    winning_angle = _dict_value(planning_llm_artifacts.get("winning_angle"))
    return {
        "reference_dimension_cards": len(list(planning_llm_artifacts.get("reference_dimension_cards") or [])),
        "angle_scorecard": len(list(planning_llm_artifacts.get("angle_scorecard") or [])),
        "evidence_pack": len(list(planning_llm_artifacts.get("evidence_pack") or [])),
        "storyboard_beats": len(storyboard),
        "approval_blockers": len(list(planning_llm_artifacts.get("approval_blockers") or [])),
        "winning_angle_id": _truncate_log_text(winning_angle.get("angle_id"), limit=80),
        "winning_angle_title": _truncate_log_text(winning_angle.get("title"), limit=120),
        "script_blueprint_keys": sorted(script_blueprint.keys()),
        "filming_guide_blueprint_keys": sorted(filming_blueprint.keys()),
        "first_storyboard_beat": {
            "beat_id": _truncate_log_text(first_beat.get("beat_id"), limit=80),
            "spoken_intent": _truncate_log_text(first_beat.get("spoken_intent"), limit=180),
            "subtitle_intent": _truncate_log_text(first_beat.get("subtitle_intent"), limit=180),
            "line_budget_chars": first_beat.get("line_budget_chars"),
            "subtitle_budget_chars": first_beat.get("subtitle_budget_chars"),
        },
    }


def is_planning_llm_available() -> bool:
    return bool(settings.planning_llm_enabled and settings.gemini_api_key)


async def maybe_run_llm_planning_pipeline(state: dict[str, Any]) -> dict[str, Any]:
    if not is_planning_llm_available():
        return {}

    if _should_use_fast_product_promotion_finalize(state):
        result = _build_fast_product_promotion_finalize_updates(state)
        logger.info(
            "[PlanningLLM] fast product promotion finalize used: %s",
            json.dumps(
                _planning_artifacts_log_summary(dict(result.get("planning_llm_artifacts") or {})),
                ensure_ascii=False,
                default=str,
            ),
        )
        return result

    if not bool(getattr(settings, "planning_llm_heavy_chain_enabled", False)):
        logger.info(
            "[PlanningLLM] heavy planning chain disabled; using bridge planning output "
            "planning_mode=%s category=%s",
            str(state.get("planning_mode") or "").strip(),
            str(state.get("category") or "").strip(),
        )
        return {}

    current_stage = "bootstrap"
    stage_started_at = time.perf_counter()
    pipeline_started_at = stage_started_at
    stage_runner = PlanningLlmStageRunner()

    def mark_stage(stage_name: str) -> None:
        nonlocal current_stage, stage_started_at
        current_stage = stage_name
        stage_started_at = time.perf_counter()
        logger.info(f"[PlanningLLM] stage start: {stage_name}")

    def stage_elapsed_ms() -> int:
        return int((time.perf_counter() - stage_started_at) * 1000)

    try:
        mark_stage("reference_forensics")
        reference_dimension_cards = await stage_runner.run_reference_forensics(state)
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"reference_dimension_cards={len(reference_dimension_cards)}"
        )
        mark_stage("selection_policy")
        selection_policy = await stage_runner.run_selection_policy(state, reference_dimension_cards)
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"priority_dimensions={len(selection_policy.get('priority_dimensions') or [])}"
        )
        mark_stage("angle_explorer")
        candidate_angles = await stage_runner.run_angle_explorer(state, reference_dimension_cards, selection_policy)
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"candidate_angles={len(candidate_angles)}"
        )
        mark_stage("angle_judge")
        angle_judge = await stage_runner.run_angle_judge(
            state,
            reference_dimension_cards=reference_dimension_cards,
            selection_policy=selection_policy,
            candidate_angles=candidate_angles,
        )
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"winning_angle={str((angle_judge.get('winning_angle') or {}).get('angle_id', '')).strip() or 'unknown'}"
        )
        brief_review = dict(angle_judge.get("brief_review", {}) or {})
        mark_stage("blueprint_builder")
        blueprint = await stage_runner.run_blueprint_builder(
            state,
            reference_dimension_cards=reference_dimension_cards,
            selection_policy=selection_policy,
            candidate_angles=candidate_angles,
            angle_judge=angle_judge,
        )
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"evidence_pack={len(blueprint.get('evidence_pack') or [])} "
            f"storyboard_beats={len(blueprint.get('storyboard_rewrite_plan') or [])}"
        )
        mark_stage("quality_critic")
        critic = await stage_runner.run_quality_critic(
            state,
            reference_dimension_cards=reference_dimension_cards,
            selection_policy=selection_policy,
            candidate_angles=candidate_angles,
            angle_judge=angle_judge,
            blueprint=blueprint,
        )
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"approval_blockers={len(critic.get('approval_blockers') or [])}"
        )
        repair_summaries: list[str] = []
        for _ in range(max(0, settings.planning_llm_repair_max)):
            if not _needs_repair(critic):
                break
            mark_stage("blueprint_repair")
            repair = await stage_runner.run_blueprint_repair(
                state,
                reference_dimension_cards=reference_dimension_cards,
                selection_policy=selection_policy,
                angle_judge=angle_judge,
                blueprint=blueprint,
                critic=critic,
            )
            logger.info(
                f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
                f"repair_summary_length={len(str(repair.get('repair_summary', '')).strip())}"
            )
            brief_review = _merge_revised_brief_review(brief_review, repair)
            blueprint = _merge_repaired_blueprint(blueprint, repair)
            repair_summary = str(repair.get("repair_summary", "")).strip()
            if repair_summary:
                repair_summaries.append(repair_summary)
            angle_judge = {
                **angle_judge,
                "brief_review": brief_review,
            }
            mark_stage("quality_critic_recheck")
            critic = await stage_runner.run_quality_critic(
                state,
                reference_dimension_cards=reference_dimension_cards,
                selection_policy=selection_policy,
                candidate_angles=candidate_angles,
                angle_judge=angle_judge,
                blueprint=blueprint,
            )
            logger.info(
                f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
                f"approval_blockers={len(critic.get('approval_blockers') or [])}"
            )
        mark_stage("execution_polish")
        execution_polish = await stage_runner.run_execution_polish(
            state,
            reference_dimension_cards=reference_dimension_cards,
            selection_policy=selection_policy,
            angle_judge=angle_judge,
            blueprint=blueprint,
            critic=critic,
        )
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"polish_summary_length={len(str(execution_polish.get('polish_summary', '')).strip())}"
        )
        mark_stage("clarifying_question_polish")
        clarifying_question_overrides = await stage_runner.run_clarifying_question_polish(
            state,
            reference_dimension_cards=reference_dimension_cards,
            selection_policy=selection_policy,
            angle_judge=angle_judge,
            blueprint=blueprint,
            critic=critic,
            execution_polish=execution_polish,
        )
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"question_overrides={len(clarifying_question_overrides)}"
        )
        blueprint = _merge_execution_polish(blueprint, execution_polish)
        blueprint = _merge_critic_arbitration(blueprint, critic.get("critic_arbitration", {}))
        creative_brief_review = _build_creative_brief_review_from_llm(
            angle_judge=angle_judge,
            blueprint=blueprint,
            critic=critic,
            execution_polish=execution_polish,
        )
        angle_judge = _normalize_angle_judge_scores(angle_judge)
        planning_llm_artifacts = {
            "reference_dimension_cards": reference_dimension_cards,
            "selection_policy": selection_policy,
            "angle_scorecard": angle_judge.get("angle_scorecard", []),
            "winning_angle": angle_judge.get("winning_angle", {}),
            "evidence_pack": blueprint.get("evidence_pack", []),
            "storyboard_rewrite_plan": blueprint.get("storyboard_rewrite_plan", []),
            "filming_guide_blueprint": blueprint.get("filming_guide_blueprint", {}),
            "script_blueprint": blueprint.get("script_blueprint", {}),
            "quality_scores": critic.get("quality_scores", {}),
            "approval_blockers": critic.get("approval_blockers", []),
            "planning_trace": {
                "critic_bundle": critic.get("critic_bundle", {}),
                "critic_arbitration": critic.get("critic_arbitration", {}),
                "repair_summaries": repair_summaries,
                "execution_polish_summary": str(execution_polish.get("polish_summary", "")).strip(),
                "selection_profile": {
                    "preferred_dimensions": selection_policy.get("preferred_dimensions", []),
                    "avoided_dimensions": selection_policy.get("avoided_dimensions", []),
                    "dimension_strengths": selection_policy.get("dimension_strengths", {}),
                    "dimension_priorities": selection_policy.get("dimension_priorities", {}),
                },
            },
        }
        logger.info(
            "[PlanningLLM] artifacts summary: %s",
            json.dumps(_planning_artifacts_log_summary(planning_llm_artifacts), ensure_ascii=False, default=str),
        )
        return {
            "candidate_angles": candidate_angles,
            "creative_brief_review": creative_brief_review,
            "planning_llm_artifacts": planning_llm_artifacts,
            "clarifying_question_overrides": clarifying_question_overrides,
        }
    except Exception as exc:
        total_elapsed_ms = int((time.perf_counter() - pipeline_started_at) * 1000)
        logger.warning(
            f"[PlanningLLM] planning chain failed at stage={current_stage}, "
            f"stage_elapsed_ms={stage_elapsed_ms()} total_elapsed_ms={total_elapsed_ms} "
            f"error_type={type(exc).__name__}: {exc}"
        )
        raise



def _build_creative_brief_review_from_llm(
    *,
    angle_judge: dict[str, Any],
    blueprint: dict[str, Any],
    critic: dict[str, Any],
    execution_polish: dict[str, Any] | None = None,
) -> dict[str, Any]:
    brief_review = dict(angle_judge.get("brief_review", {}) or {})
    if critic.get("proposed_summary"):
        brief_review["proposed_summary"] = critic["proposed_summary"]
    arbitration_summary = str((critic.get("critic_arbitration") or {}).get("summary", "")).strip()
    if arbitration_summary:
        brief_review["arbitration_summary"] = arbitration_summary
        brief_review["proposed_summary"] = arbitration_summary
    polish_summary = str((execution_polish or {}).get("polish_summary", "")).strip()
    if polish_summary:
        brief_review["execution_polish_summary"] = polish_summary
        brief_review["proposed_summary"] = polish_summary
    story_beats = list(blueprint.get("storyboard_rewrite_plan") or [])
    if story_beats:
        first_beat = story_beats[0]
        brief_review.setdefault("hook_line", str(first_beat.get("spoken_intent") or ""))
        brief_review.setdefault("shot_focus", str(first_beat.get("visual_intent") or ""))
    return brief_review


def _should_use_fast_product_promotion_finalize(state: dict[str, Any]) -> bool:
    if not bool(getattr(settings, "planning_llm_fast_finalize_enabled", True)):
        return False
    if str(state.get("planning_mode") or "").strip().lower() != "finalize":
        return False
    category = str(state.get("category") or "").strip().upper()
    if category and category != "PRODUCT_PROMOTION":
        return False
    if bool(getattr(settings, "planning_llm_force_product_promotion_fast_finalize", True)):
        return True
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    blocking_slots = list(
        canonical_slot_state.get("blocking_slots")
        or canonical_slot_state.get("missing_slots")
        or []
    )
    required_slots = [
        "core_subject",
        "hook_point",
        "story_direction",
        "core_message",
        "target_reaction",
        "cta_goal",
    ]
    filled_slots = _state_filled_slots(state)
    if any(str(slot).strip() for slot in blocking_slots):
        return False
    return all(_string_value(filled_slots.get(slot), "") for slot in required_slots)


def _build_fast_product_promotion_finalize_updates(state: dict[str, Any]) -> dict[str, Any]:
    return FastProductPromotionFinalizeComposer().compose(state)

def _needs_repair(critic: dict[str, Any]) -> bool:
    blockers = list(critic.get("approval_blockers") or [])
    if blockers:
        return True
    scores = dict(critic.get("quality_scores") or {})
    for key, minimum in _QUALITY_THRESHOLDS.items():
        try:
            if float(scores.get(key, 0.0) or 0.0) < minimum:
                return True
        except (TypeError, ValueError):
            return True
    return False


def _merge_revised_brief_review(current: dict[str, Any], repair: dict[str, Any]) -> dict[str, Any]:
    revised = dict(repair.get("revised_brief_review", {}) or {})
    if not revised:
        return current
    return {
        **current,
        **revised,
    }


def _merge_repaired_blueprint(current: dict[str, Any], repair: dict[str, Any]) -> dict[str, Any]:
    merged = dict(current)
    for key in (
        "evidence_pack",
        "storyboard_rewrite_plan",
        "filming_guide_blueprint",
        "script_blueprint",
    ):
        if key in repair:
            merged[key] = repair[key]
    return merged


def _merge_execution_polish(current: dict[str, Any], execution_polish: dict[str, Any]) -> dict[str, Any]:
    if not execution_polish:
        return current

    merged = dict(current)
    current_filming_blueprint = dict(merged.get("filming_guide_blueprint") or {})
    current_script_blueprint = dict(merged.get("script_blueprint") or {})
    guide_additions = dict(execution_polish.get("filming_guide_blueprint_additions") or {})
    script_additions = dict(execution_polish.get("script_blueprint_additions") or {})

    if guide_additions:
        merged["filming_guide_blueprint"] = {
            **current_filming_blueprint,
            **guide_additions,
        }
    if script_additions:
        merged["script_blueprint"] = {
            **current_script_blueprint,
            **script_additions,
        }
    return merged


def _merge_critic_arbitration(current: dict[str, Any], critic_arbitration: dict[str, Any]) -> dict[str, Any]:
    if not critic_arbitration:
        return current

    merged = dict(current)
    filming_guide_blueprint = dict(merged.get("filming_guide_blueprint") or {})
    script_blueprint = dict(merged.get("script_blueprint") or {})
    execution_guardrails = _dedupe(
        [
            *[
                str(item).strip()
                for item in filming_guide_blueprint.get("execution_guardrails", []) or []
                if str(item).strip()
            ],
            *[
                str(item).strip()
                for item in critic_arbitration.get("execution_must_haves", []) or []
                if str(item).strip()
            ],
        ]
    )
    risk_watchouts = _dedupe(
        [
            *[str(item).strip() for item in script_blueprint.get("risk_watchouts", []) or [] if str(item).strip()],
            *[str(item).strip() for item in critic_arbitration.get("risk_watchouts", []) or [] if str(item).strip()],
        ]
    )
    if execution_guardrails:
        filming_guide_blueprint["execution_guardrails"] = execution_guardrails
        merged["filming_guide_blueprint"] = filming_guide_blueprint
    if risk_watchouts:
        script_blueprint["risk_watchouts"] = risk_watchouts
        merged["script_blueprint"] = script_blueprint
    return merged



__all__ = ["is_planning_llm_available", "maybe_run_llm_planning_pipeline"]
