from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from src.agent.llm_client import llm_client
from src.agent.sanitized_context import sanitize_for_llm
from src.platform.evaluation.evaluation_policy import (
    PLANNING_EVALUATION_FOCUS as _QUALITY_SCORE_ORDER,
)
from src.platform.evaluation.evaluation_policy import (
    PLANNING_EVALUATION_THRESHOLDS as _QUALITY_THRESHOLDS,
)
from src.platform.prompt_budgeting import budgeted_json_dump
from src.utils.settings import settings
from src.utils.runtime_logger import logger

_EXPLORER_MODES: list[tuple[str, str]] = [
    ("problem_first", "문제 공감형"),
    ("proof_first", "증거 선행형"),
    ("cta_first", "행동 유도 선행형"),
    ("originality_first", "차별화 우선형"),
]

_PROMPT_TEMPERATURES = {
    "planning_reference_forensics_prompt": 0.28,
    "planning_selection_policy_prompt": 0.32,
    "planning_angle_explorer_prompt": 0.62,
    "planning_angle_judge_prompt": 0.34,
    "planning_blueprint_prompt": 0.24,
    "planning_execution_polish_prompt": 0.48,
    "planning_selection_critic_prompt": 0.18,
    "planning_originality_critic_prompt": 0.22,
    "planning_production_critic_prompt": 0.2,
    "planning_hook_critic_prompt": 0.18,
    "planning_proof_critic_prompt": 0.18,
    "planning_cta_critic_prompt": 0.18,
    "planning_brand_voice_critic_prompt": 0.2,
    "planning_critic_arbitration_prompt": 0.24,
    "planning_repair_prompt": 0.3,
    "planning_clarifying_question_prompt": 0.42,
}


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


def _planning_evidence_item_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "evidence_id": {"type": "string"},
            "source": {"type": "string"},
            "insight": {"type": "string"},
            "usage_rule": {"type": "string"},
        },
        "required": ["evidence_id", "source", "insight", "usage_rule"],
    }


def _planning_storyboard_beat_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "beat_id": {"type": "string"},
            "beat_goal": {"type": "string"},
            "visual_intent": {"type": "string"},
            "spoken_intent": {"type": "string"},
            "subtitle_intent": {"type": "string"},
            "proof_insertion": {"type": "string"},
            "transition_rule": {"type": "string"},
            "reference_dimensions": {"type": "array", "items": {"type": "string"}},
            "must_show": {"type": "array", "items": {"type": "string"}},
            "must_say": {"type": "array", "items": {"type": "string"}},
            "emotion_target": {"type": "string"},
            "retention_trigger": {"type": "string"},
            "proof_requirement": {"type": "string"},
            "forbidden_moves": {"type": "array", "items": {"type": "string"}},
            "line_budget_chars": {"type": "integer"},
            "subtitle_budget_chars": {"type": "integer"},
        },
        "required": [
            "beat_id",
            "beat_goal",
            "visual_intent",
            "spoken_intent",
            "subtitle_intent",
            "transition_rule",
            "reference_dimensions",
            "must_show",
            "must_say",
            "forbidden_moves",
        ],
    }


def _filming_execution_contract_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "beat_id": {"type": "string"},
            "must_show": {"type": "array", "items": {"type": "string"}},
            "must_say": {"type": "array", "items": {"type": "string"}},
            "emotion_target": {"type": "string"},
            "retention_trigger": {"type": "string"},
            "proof_requirement": {"type": "string"},
            "forbidden_moves": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["beat_id", "must_show", "must_say", "forbidden_moves"],
    }


def _script_execution_contract_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "beat_id": {"type": "string"},
            "must_say": {"type": "array", "items": {"type": "string"}},
            "line_budget_chars": {"type": "integer"},
            "subtitle_budget_chars": {"type": "integer"},
            "forbidden_moves": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["beat_id", "must_say", "forbidden_moves"],
    }


def _filming_guide_blueprint_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "camera_energy": {"type": "string"},
            "subtitle_system": {"type": "string"},
            "face_exposure": {"type": "string"},
            "must_capture_shots": {"type": "array", "items": {"type": "string"}},
            "editing_rules": {"type": "array", "items": {"type": "string"}},
            "proof_focus": {"type": "string"},
            "reference_dimensions": {"type": "array", "items": {"type": "string"}},
            "execution_contract": {
                "type": "array",
                "items": _filming_execution_contract_schema(),
            },
        },
        "required": [
            "camera_energy",
            "subtitle_system",
            "face_exposure",
            "must_capture_shots",
            "editing_rules",
        ],
    }


def _script_blueprint_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "hook_line_candidates": {"type": "array", "items": {"type": "string"}},
            "beat_script_outline": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "beat_id": {"type": "string"},
                        "spoken_intent": {"type": "string"},
                        "subtitle_intent": {"type": "string"},
                    },
                    "required": ["beat_id", "spoken_intent", "subtitle_intent"],
                },
            },
            "cta_variants": {"type": "array", "items": {"type": "string"}},
            "banned_phrases": {"type": "array", "items": {"type": "string"}},
            "execution_contract": {
                "type": "array",
                "items": _script_execution_contract_schema(),
            },
        },
        "required": ["hook_line_candidates", "beat_script_outline", "cta_variants"],
    }


def _clarifying_question_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "question_id": {"type": "string"},
            "slot_key": {"type": "string"},
            "title": {"type": "string"},
            "question": {"type": "string"},
            "reference_insight": {"type": "string"},
            "reason_why_asked": {"type": "string"},
            "question_type": {"type": "string"},
            "options": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "option_id": {"type": "string"},
                        "label": {"type": "string"},
                        "value": {"type": "string"},
                    },
                    "required": ["option_id", "label", "value"],
                },
            },
            "allow_custom": {"type": "boolean"},
            "custom_placeholder": {"type": "string"},
            "required": {"type": "boolean"},
            "priority": {"type": "integer"},
        },
        "required": [
            "question_id",
            "slot_key",
            "title",
            "question",
            "reference_insight",
            "reason_why_asked",
            "question_type",
            "options",
            "allow_custom",
            "required",
            "priority",
        ],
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

    def mark_stage(stage_name: str) -> None:
        nonlocal current_stage, stage_started_at
        current_stage = stage_name
        stage_started_at = time.perf_counter()
        logger.info(f"[PlanningLLM] stage start: {stage_name}")

    def stage_elapsed_ms() -> int:
        return int((time.perf_counter() - stage_started_at) * 1000)

    try:
        mark_stage("reference_forensics")
        reference_dimension_cards = await _run_reference_forensics(state)
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"reference_dimension_cards={len(reference_dimension_cards)}"
        )
        mark_stage("selection_policy")
        selection_policy = await _run_selection_policy(state, reference_dimension_cards)
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"priority_dimensions={len(selection_policy.get('priority_dimensions') or [])}"
        )
        mark_stage("angle_explorer")
        candidate_angles = await _run_angle_explorer(state, reference_dimension_cards, selection_policy)
        logger.info(
            f"[PlanningLLM] stage complete: {current_stage} elapsed_ms={stage_elapsed_ms()} "
            f"candidate_angles={len(candidate_angles)}"
        )
        mark_stage("angle_judge")
        angle_judge = await _run_angle_judge(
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
        blueprint = await _run_blueprint_builder(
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
        critic = await _run_quality_critic(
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
            repair = await _run_blueprint_repair(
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
            critic = await _run_quality_critic(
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
        execution_polish = await _run_execution_polish(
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
        clarifying_question_overrides = await _run_clarifying_question_polish(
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
            f"error_type={type(exc).__name__} fallback planner will be used: {exc}"
        )
        return {}


async def _run_reference_forensics(state: dict[str, Any]) -> list[dict[str, Any]]:
    llm_context = _llm_context(state)
    prompt = _format_prompt(
        "planning_reference_forensics_prompt",
        benchmark_profile_dump=_prompt_dump(
            "planning_reference_forensics_prompt",
            "benchmark_profile_dump",
            _first_non_empty_payload(
                llm_context.get("benchmark_summary"),
                {},
            ),
        ),
        benchmark_dna_dump=_prompt_dump(
            "planning_reference_forensics_prompt", "benchmark_dna_dump", state.get("benchmark_dna", {})
        ),
        reference_selection_dump=_prompt_dump(
            "planning_reference_forensics_prompt", "reference_selection_dump", state.get("reference_selection", {})
        ),
        analysis_evidence_dump=_prompt_dump(
            "planning_reference_forensics_prompt",
            "analysis_evidence_dump",
            _first_non_empty_payload(
                llm_context.get("analysis_evidence_summary"),
                {},
            ),
        ),
        deep_dive_dump=_prompt_dump(
            "planning_reference_forensics_prompt",
            "deep_dive_dump",
            _first_non_empty_payload(
                llm_context.get("deep_dive_summary"),
                {},
            ),
        ),
        product_facts_dump=_prompt_dump(
            "planning_reference_forensics_prompt", "product_facts_dump", state.get("product_facts", {})
        ),
        current_brief_dump=_prompt_dump(
            "planning_reference_forensics_prompt", "current_brief_dump", state.get("creative_brief", {})
        ),
    )
    schema = {
        "type": "object",
        "properties": {
            "reference_dimension_cards": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "dimension_id": {"type": "string"},
                        "reference_axis": {"type": "string"},
                        "label": {"type": "string"},
                        "action": {"type": "string"},
                        "priority": {"type": "integer"},
                        "rationale": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "application_rule": {"type": "string"},
                        "copy_risk": {"type": "string"},
                    },
                    "required": [
                        "dimension_id",
                        "reference_axis",
                        "label",
                        "action",
                        "priority",
                        "rationale",
                        "evidence",
                        "application_rule",
                        "copy_risk",
                    ],
                },
            }
        },
        "required": ["reference_dimension_cards"],
    }
    response = await _generate_json("planning_reference_forensics_prompt", prompt, schema, route="quality")
    return list(response.get("reference_dimension_cards") or [])


async def _run_selection_policy(
    state: dict[str, Any],
    reference_dimension_cards: list[dict[str, Any]],
) -> dict[str, Any]:
    llm_context = _llm_context(state)
    prompt = _format_prompt(
        "planning_selection_policy_prompt",
        reference_dimension_cards_dump=_prompt_dump(
            "planning_selection_policy_prompt", "reference_dimension_cards_dump", reference_dimension_cards
        ),
        product_facts_dump=_prompt_dump(
            "planning_selection_policy_prompt", "product_facts_dump", state.get("product_facts", {})
        ),
        creative_brief_dump=_prompt_dump(
            "planning_selection_policy_prompt", "creative_brief_dump", state.get("creative_brief", {})
        ),
        reference_selection_dump=_prompt_dump(
            "planning_selection_policy_prompt", "reference_selection_dump", state.get("reference_selection", {})
        ),
        deep_dive_dump=_prompt_dump(
            "planning_selection_policy_prompt",
            "deep_dive_dump",
            _first_non_empty_payload(
                llm_context.get("deep_dive_summary"),
                {},
            ),
        ),
        risk_report_dump=_prompt_dump(
            "planning_selection_policy_prompt", "risk_report_dump", state.get("claim_safety_report", {})
        ),
    )
    schema = {
        "type": "object",
        "properties": {
            "priority_dimensions": {"type": "array", "items": {"type": "string"}},
            "transfer_principle": {"type": "string"},
            "note_interpretation": {"type": "string"},
            "borrow_rules": {"type": "array", "items": {"type": "string"}},
            "adapt_rules": {"type": "array", "items": {"type": "string"}},
            "avoid_rules": {"type": "array", "items": {"type": "string"}},
            "originality_rule": {"type": "string"},
        },
        "required": [
            "priority_dimensions",
            "transfer_principle",
            "note_interpretation",
            "borrow_rules",
            "adapt_rules",
            "avoid_rules",
            "originality_rule",
        ],
    }
    return await _generate_json("planning_selection_policy_prompt", prompt, schema, route="quality")


async def _run_angle_explorer(
    state: dict[str, Any],
    reference_dimension_cards: list[dict[str, Any]],
    selection_policy: dict[str, Any],
) -> list[dict[str, Any]]:
    llm_context = _llm_context(state)
    schema = {
        "type": "object",
        "properties": {
            "candidate_angles": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "angle_id": {"type": "string"},
                        "title": {"type": "string"},
                        "summary": {"type": "string"},
                        "why_it_fits": {"type": "array", "items": {"type": "string"}},
                        "tradeoffs": {"type": "array", "items": {"type": "string"}},
                        "recommended": {"type": "boolean"},
                    },
                    "required": ["angle_id", "title", "summary", "why_it_fits", "tradeoffs", "recommended"],
                },
            }
        },
        "required": ["candidate_angles"],
    }
    per_mode_count = max(1, min(2, settings.planning_llm_angle_count))
    tasks = []
    for mode_key, mode_label in _active_explorer_modes(state):
        prompt = _format_prompt(
            "planning_angle_explorer_prompt",
            product_facts_dump=_prompt_dump(
                "planning_angle_explorer_prompt", "product_facts_dump", state.get("product_facts", {})
            ),
            creative_brief_dump=_prompt_dump(
                "planning_angle_explorer_prompt", "creative_brief_dump", state.get("creative_brief", {})
            ),
            benchmark_profile_dump=_prompt_dump(
                "planning_angle_explorer_prompt",
                "benchmark_profile_dump",
                _first_non_empty_payload(
                    llm_context.get("benchmark_summary"),
                    {},
                ),
            ),
            reference_dimension_cards_dump=_prompt_dump(
                "planning_angle_explorer_prompt", "reference_dimension_cards_dump", reference_dimension_cards
            ),
            selection_policy_dump=_prompt_dump(
                "planning_angle_explorer_prompt", "selection_policy_dump", selection_policy
            ),
            deep_dive_dump=_prompt_dump(
                "planning_angle_explorer_prompt",
                "deep_dive_dump",
                _first_non_empty_payload(
                    llm_context.get("deep_dive_summary"),
                    {},
                ),
            ),
            latest_generation_feedback_dump=_prompt_dump(
                "planning_angle_explorer_prompt",
                "latest_generation_feedback_dump",
                _first_non_empty_payload(
                    llm_context.get("generation_feedback_summary"),
                    state.get("latest_generation_feedback", {}),
                ),
            ),
            revision_focus_dump=_prompt_dump(
                "planning_angle_explorer_prompt",
                "revision_focus_dump",
                _first_non_empty_payload(
                    llm_context.get("revision_focus_summary"),
                    state.get("revision_focus", {}),
                ),
            ),
            exploration_mode=f"{mode_key}:{mode_label}",
            angle_count=str(per_mode_count),
        )
        tasks.append(_generate_json("planning_angle_explorer_prompt", prompt, schema, route="quality"))
    responses = await asyncio.gather(*tasks)
    candidates: list[dict[str, Any]] = []
    for response in responses:
        candidates.extend(list(response.get("candidate_angles") or []))
    deduped = _dedupe_candidate_angles(candidates)
    if deduped and not any(bool(candidate.get("recommended")) for candidate in deduped):
        deduped[0]["recommended"] = True
    return deduped[: max(settings.planning_llm_angle_count, 6)]


async def _run_angle_judge(
    state: dict[str, Any],
    *,
    reference_dimension_cards: list[dict[str, Any]],
    selection_policy: dict[str, Any],
    candidate_angles: list[dict[str, Any]],
) -> dict[str, Any]:
    llm_context = _llm_context(state)
    prompt = _format_prompt(
        "planning_angle_judge_prompt",
        product_facts_dump=_prompt_dump(
            "planning_angle_judge_prompt", "product_facts_dump", state.get("product_facts", {})
        ),
        creative_brief_dump=_prompt_dump(
            "planning_angle_judge_prompt", "creative_brief_dump", state.get("creative_brief", {})
        ),
        candidate_angles_dump=_prompt_dump("planning_angle_judge_prompt", "candidate_angles_dump", candidate_angles),
        reference_dimension_cards_dump=_prompt_dump(
            "planning_angle_judge_prompt", "reference_dimension_cards_dump", reference_dimension_cards
        ),
        selection_policy_dump=_prompt_dump("planning_angle_judge_prompt", "selection_policy_dump", selection_policy),
        benchmark_dna_dump=_prompt_dump(
            "planning_angle_judge_prompt", "benchmark_dna_dump", state.get("benchmark_dna", {})
        ),
        deep_dive_dump=_prompt_dump(
            "planning_angle_judge_prompt",
            "deep_dive_dump",
            _first_non_empty_payload(
                llm_context.get("deep_dive_summary"),
                {},
            ),
        ),
        latest_generation_feedback_dump=_prompt_dump(
            "planning_angle_judge_prompt",
            "latest_generation_feedback_dump",
            _first_non_empty_payload(
                llm_context.get("generation_feedback_summary"),
                state.get("latest_generation_feedback", {}),
            ),
        ),
        revision_focus_dump=_prompt_dump(
            "planning_angle_judge_prompt",
            "revision_focus_dump",
            _first_non_empty_payload(
                llm_context.get("revision_focus_summary"),
                state.get("revision_focus", {}),
            ),
        ),
    )
    schema = {
        "type": "object",
        "properties": {
            "winning_angle": {
                "type": "object",
                "properties": {
                    "angle_id": {"type": "string"},
                    "title": {"type": "string"},
                    "overall": {"type": "number"},
                    "score_breakdown": {"type": "object"},
                    "selected_dimensions": {"type": "array", "items": {"type": "string"}},
                    "summary": {"type": "string"},
                },
                "required": ["angle_id", "title", "overall", "score_breakdown", "selected_dimensions", "summary"],
            },
            "angle_scorecard": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "angle_id": {"type": "string"},
                        "title": {"type": "string"},
                        "scores": {"type": "object"},
                        "overall": {"type": "number"},
                        "recommended": {"type": "boolean"},
                        "verdict": {"type": "string"},
                    },
                    "required": ["angle_id", "title", "scores", "overall", "recommended", "verdict"],
                },
            },
            "brief_review": {
                "type": "object",
                "properties": {
                    "confirmed_summary": {"type": "string"},
                    "proposed_summary": {"type": "string"},
                    "pending_summary": {"type": "string"},
                    "final_angle": {"type": "string"},
                    "hook_line": {"type": "string"},
                    "tone_direction": {"type": "string"},
                    "audience_frame": {"type": "string"},
                    "core_promise": {"type": "string"},
                    "shot_focus": {"type": "string"},
                    "differentiation_note": {"type": "string"},
                    "must_keep_signals": {"type": "array", "items": {"type": "string"}},
                    "risk_checks": {"type": "array", "items": {"type": "string"}},
                },
                "required": [
                    "confirmed_summary",
                    "proposed_summary",
                    "pending_summary",
                    "final_angle",
                    "hook_line",
                    "tone_direction",
                    "audience_frame",
                    "core_promise",
                    "shot_focus",
                    "differentiation_note",
                    "must_keep_signals",
                    "risk_checks",
                ],
            },
        },
        "required": ["winning_angle", "angle_scorecard", "brief_review"],
    }
    return await _generate_json("planning_angle_judge_prompt", prompt, schema, route="review")


async def _run_blueprint_builder(
    state: dict[str, Any],
    *,
    reference_dimension_cards: list[dict[str, Any]],
    selection_policy: dict[str, Any],
    candidate_angles: list[dict[str, Any]],
    angle_judge: dict[str, Any],
) -> dict[str, Any]:
    llm_context = _llm_context(state)
    prompt = _format_prompt(
        "planning_blueprint_prompt",
        product_facts_dump=_prompt_dump(
            "planning_blueprint_prompt", "product_facts_dump", state.get("product_facts", {})
        ),
        creative_brief_dump=_prompt_dump(
            "planning_blueprint_prompt", "creative_brief_dump", state.get("creative_brief", {})
        ),
        winning_angle_dump=_prompt_dump(
            "planning_blueprint_prompt", "winning_angle_dump", angle_judge.get("winning_angle", {})
        ),
        brief_review_dump=_prompt_dump(
            "planning_blueprint_prompt", "brief_review_dump", angle_judge.get("brief_review", {})
        ),
        reference_dimension_cards_dump=_prompt_dump(
            "planning_blueprint_prompt", "reference_dimension_cards_dump", reference_dimension_cards[:4]
        ),
        selection_policy_dump=_prompt_dump("planning_blueprint_prompt", "selection_policy_dump", selection_policy),
        candidate_angles_dump=_prompt_dump("planning_blueprint_prompt", "candidate_angles_dump", candidate_angles),
        benchmark_breakdown_dump=_prompt_dump(
            "planning_blueprint_prompt",
            "benchmark_breakdown_dump",
            _first_non_empty_payload(
                llm_context.get("benchmark_scene_summary"),
                {},
            ),
        ),
        deep_dive_dump=_prompt_dump(
            "planning_blueprint_prompt",
            "deep_dive_dump",
            _first_non_empty_payload(
                llm_context.get("deep_dive_summary"),
                {},
            ),
        ),
        latest_generation_feedback_dump=_prompt_dump(
            "planning_blueprint_prompt",
            "latest_generation_feedback_dump",
            _first_non_empty_payload(
                llm_context.get("generation_feedback_summary"),
                state.get("latest_generation_feedback", {}),
            ),
        ),
        revision_focus_dump=_prompt_dump(
            "planning_blueprint_prompt",
            "revision_focus_dump",
            _first_non_empty_payload(
                llm_context.get("revision_focus_summary"),
                state.get("revision_focus", {}),
            ),
        ),
    )
    schema = {
        "type": "object",
        "properties": {
            "evidence_pack": {"type": "array", "items": _planning_evidence_item_schema()},
            "storyboard_rewrite_plan": {"type": "array", "items": _planning_storyboard_beat_schema()},
            "filming_guide_blueprint": _filming_guide_blueprint_schema(),
            "script_blueprint": _script_blueprint_schema(),
        },
        "required": [
            "evidence_pack",
            "storyboard_rewrite_plan",
            "filming_guide_blueprint",
            "script_blueprint",
        ],
    }
    return await _generate_json("planning_blueprint_prompt", prompt, schema, route="quality")


async def _run_quality_critic(
    state: dict[str, Any],
    *,
    reference_dimension_cards: list[dict[str, Any]],
    selection_policy: dict[str, Any],
    candidate_angles: list[dict[str, Any]],
    angle_judge: dict[str, Any],
    blueprint: dict[str, Any],
) -> dict[str, Any]:
    llm_context = _llm_context(state)
    common_kwargs = {
        "reference_dimension_cards_dump": _prompt_dump(
            "planning_quality_critic", "reference_dimension_cards_dump", reference_dimension_cards
        ),
        "selection_policy_dump": _prompt_dump("planning_quality_critic", "selection_policy_dump", selection_policy),
        "candidate_angles_dump": _prompt_dump("planning_quality_critic", "candidate_angles_dump", candidate_angles),
        "winning_angle_dump": _prompt_dump(
            "planning_quality_critic", "winning_angle_dump", angle_judge.get("winning_angle", {})
        ),
        "brief_review_dump": _prompt_dump(
            "planning_quality_critic", "brief_review_dump", angle_judge.get("brief_review", {})
        ),
        "blueprint_dump": _prompt_dump("planning_quality_critic", "blueprint_dump", blueprint),
        "open_decisions_dump": _prompt_dump(
            "planning_quality_critic", "open_decisions_dump", state.get("open_decisions", [])
        ),
        "product_facts_dump": _prompt_dump(
            "planning_quality_critic", "product_facts_dump", state.get("product_facts", {})
        ),
        "benchmark_breakdown_dump": _prompt_dump(
            "planning_quality_critic",
            "benchmark_breakdown_dump",
            _first_non_empty_payload(
                llm_context.get("benchmark_scene_summary"),
                {},
            ),
        ),
        "analysis_evidence_dump": _prompt_dump(
            "planning_quality_critic",
            "analysis_evidence_dump",
            _first_non_empty_payload(
                llm_context.get("analysis_evidence_summary"),
                {},
            ),
        ),
        "deep_dive_dump": _prompt_dump(
            "planning_quality_critic",
            "deep_dive_dump",
            _first_non_empty_payload(
                llm_context.get("deep_dive_summary"),
                {},
            ),
        ),
        "claim_safety_report_dump": _prompt_dump(
            "planning_quality_critic", "claim_safety_report_dump", state.get("claim_safety_report", {})
        ),
        "latest_generation_feedback_dump": _prompt_dump(
            "planning_quality_critic",
            "latest_generation_feedback_dump",
            _first_non_empty_payload(
                llm_context.get("generation_feedback_summary"),
                state.get("latest_generation_feedback", {}),
            ),
        ),
        "revision_focus_dump": _prompt_dump(
            "planning_quality_critic",
            "revision_focus_dump",
            _first_non_empty_payload(
                llm_context.get("revision_focus_summary"),
                state.get("revision_focus", {}),
            ),
        ),
    }
    if bool(getattr(settings, "planning_llm_compact_critic_enabled", True)):
        return await _run_compact_quality_critic(**common_kwargs)

    critic_results = await asyncio.gather(
        _run_specialized_critic(
            "planning_selection_critic_prompt",
            {
                "selection_fidelity": "selection_fidelity",
                "evidence_coverage": "evidence_coverage",
            },
            **common_kwargs,
        ),
        _run_specialized_critic(
            "planning_originality_critic_prompt",
            {
                "originality": "originality",
                "persuasion_potential": "persuasion_potential",
            },
            **common_kwargs,
        ),
        _run_specialized_critic(
            "planning_production_critic_prompt",
            {
                "production_feasibility": "production_feasibility",
                "script_readiness": "script_readiness",
            },
            **common_kwargs,
        ),
        _run_specialized_critic(
            "planning_hook_critic_prompt",
            {
                "hook_strength": "hook_strength",
            },
            **common_kwargs,
        ),
        _run_specialized_critic(
            "planning_proof_critic_prompt",
            {
                "proof_clarity": "proof_clarity",
            },
            **common_kwargs,
        ),
        _run_specialized_critic(
            "planning_cta_critic_prompt",
            {
                "cta_force": "cta_force",
            },
            **common_kwargs,
        ),
        _run_specialized_critic(
            "planning_brand_voice_critic_prompt",
            {
                "brand_voice_fit": "brand_voice_fit",
            },
            **common_kwargs,
        ),
    )
    critic_bundle = {
        "selection": critic_results[0],
        "originality": critic_results[1],
        "production": critic_results[2],
        "hook": critic_results[3],
        "proof": critic_results[4],
        "cta": critic_results[5],
        "brand_voice": critic_results[6],
    }
    quality_scores = _aggregate_quality_scores(critic_bundle)
    critic_arbitration = await _run_critic_arbitration(
        reference_dimension_cards=reference_dimension_cards,
        selection_policy=selection_policy,
        angle_judge=angle_judge,
        blueprint=blueprint,
        critic_bundle=critic_bundle,
        state=state,
    )
    approval_blockers = _dedupe(
        [
            *_aggregate_approval_blockers(critic_bundle),
            *[str(item).strip() for item in critic_arbitration.get("approval_blockers", []) if str(item).strip()],
        ]
    )
    return {
        "quality_scores": quality_scores,
        "approval_blockers": approval_blockers,
        "proposed_summary": _build_quality_summary(
            critic_bundle,
            quality_scores,
            approval_blockers,
            critic_arbitration=critic_arbitration,
        ),
        "critic_bundle": critic_bundle,
        "critic_arbitration": critic_arbitration,
    }


async def _run_compact_quality_critic(**prompt_kwargs: str) -> dict[str, Any]:
    prompt = _format_prompt("planning_quality_critic", **prompt_kwargs)
    score_properties = {key: {"type": "number"} for key in [*_QUALITY_SCORE_ORDER, "overall"]}
    schema = {
        "type": "object",
        "properties": {
            "quality_scores": {
                "type": "object",
                "properties": score_properties,
                "required": list(score_properties.keys()),
            },
            "approval_blockers": {"type": "array", "items": {"type": "string"}},
            "execution_must_haves": {"type": "array", "items": {"type": "string"}},
            "risk_watchouts": {"type": "array", "items": {"type": "string"}},
            "proposed_summary": {"type": "string"},
        },
        "required": [
            "quality_scores",
            "approval_blockers",
            "execution_must_haves",
            "risk_watchouts",
            "proposed_summary",
        ],
    }
    response = await _generate_json("planning_quality_critic", prompt, schema, route="review")
    raw_scores = dict(response.get("quality_scores") or {})
    quality_scores = {
        key: _clamp_quality_score(raw_scores.get(key))
        for key in _QUALITY_SCORE_ORDER
    }
    quality_scores["overall"] = _clamp_quality_score(
        raw_scores.get("overall")
        if raw_scores.get("overall") is not None
        else sum(quality_scores[key] for key in _QUALITY_SCORE_ORDER) / len(_QUALITY_SCORE_ORDER)
    )
    approval_blockers = [str(item).strip() for item in response.get("approval_blockers", []) if str(item).strip()]
    critic_arbitration = {
        "approval_blockers": approval_blockers,
        "execution_must_haves": [
            str(item).strip() for item in response.get("execution_must_haves", []) if str(item).strip()
        ],
        "risk_watchouts": [str(item).strip() for item in response.get("risk_watchouts", []) if str(item).strip()],
        "summary": str(response.get("proposed_summary", "")).strip(),
    }
    return {
        "quality_scores": quality_scores,
        "approval_blockers": approval_blockers,
        "proposed_summary": str(response.get("proposed_summary", "")).strip(),
        "critic_bundle": {
            "compact": {
                "quality_scores": quality_scores,
                "approval_blockers": approval_blockers,
                "summary": str(response.get("proposed_summary", "")).strip(),
            }
        },
        "critic_arbitration": critic_arbitration,
    }


async def _run_blueprint_repair(
    state: dict[str, Any],
    *,
    reference_dimension_cards: list[dict[str, Any]],
    selection_policy: dict[str, Any],
    angle_judge: dict[str, Any],
    blueprint: dict[str, Any],
    critic: dict[str, Any],
) -> dict[str, Any]:
    llm_context = _llm_context(state)
    prompt = _format_prompt(
        "planning_repair_prompt",
        reference_dimension_cards_dump=_prompt_dump(
            "planning_repair_prompt", "reference_dimension_cards_dump", reference_dimension_cards
        ),
        selection_policy_dump=_prompt_dump("planning_repair_prompt", "selection_policy_dump", selection_policy),
        winning_angle_dump=_prompt_dump(
            "planning_repair_prompt", "winning_angle_dump", angle_judge.get("winning_angle", {})
        ),
        brief_review_dump=_prompt_dump(
            "planning_repair_prompt", "brief_review_dump", angle_judge.get("brief_review", {})
        ),
        blueprint_dump=_prompt_dump("planning_repair_prompt", "blueprint_dump", blueprint),
        critic_dump=_prompt_dump("planning_repair_prompt", "critic_dump", critic),
        product_facts_dump=_prompt_dump("planning_repair_prompt", "product_facts_dump", state.get("product_facts", {})),
        deep_dive_dump=_prompt_dump(
            "planning_repair_prompt",
            "deep_dive_dump",
            _first_non_empty_payload(
                llm_context.get("deep_dive_summary"),
                {},
            ),
        ),
        latest_generation_feedback_dump=_prompt_dump(
            "planning_repair_prompt",
            "latest_generation_feedback_dump",
            _first_non_empty_payload(
                llm_context.get("generation_feedback_summary"),
                state.get("latest_generation_feedback", {}),
            ),
        ),
        revision_focus_dump=_prompt_dump(
            "planning_repair_prompt",
            "revision_focus_dump",
            _first_non_empty_payload(
                llm_context.get("revision_focus_summary"),
                state.get("revision_focus", {}),
            ),
        ),
    )
    schema = {
        "type": "object",
        "properties": {
            "revised_brief_review": {
                "type": "object",
                "properties": {
                    "confirmed_summary": {"type": "string"},
                    "proposed_summary": {"type": "string"},
                    "pending_summary": {"type": "string"},
                    "final_angle": {"type": "string"},
                    "hook_line": {"type": "string"},
                    "tone_direction": {"type": "string"},
                    "audience_frame": {"type": "string"},
                    "core_promise": {"type": "string"},
                    "shot_focus": {"type": "string"},
                    "differentiation_note": {"type": "string"},
                    "must_keep_signals": {"type": "array", "items": {"type": "string"}},
                    "risk_checks": {"type": "array", "items": {"type": "string"}},
                },
                "required": [
                    "confirmed_summary",
                    "proposed_summary",
                    "pending_summary",
                    "final_angle",
                    "hook_line",
                    "tone_direction",
                    "audience_frame",
                    "core_promise",
                    "shot_focus",
                    "differentiation_note",
                    "must_keep_signals",
                    "risk_checks",
                ],
            },
            "evidence_pack": {"type": "array", "items": _planning_evidence_item_schema()},
            "storyboard_rewrite_plan": {"type": "array", "items": _planning_storyboard_beat_schema()},
            "filming_guide_blueprint": _filming_guide_blueprint_schema(),
            "script_blueprint": _script_blueprint_schema(),
            "repair_summary": {"type": "string"},
        },
        "required": [
            "revised_brief_review",
            "evidence_pack",
            "storyboard_rewrite_plan",
            "filming_guide_blueprint",
            "script_blueprint",
            "repair_summary",
        ],
    }
    return await _generate_json("planning_repair_prompt", prompt, schema, route="review")


async def _run_execution_polish(
    state: dict[str, Any],
    *,
    reference_dimension_cards: list[dict[str, Any]],
    selection_policy: dict[str, Any],
    angle_judge: dict[str, Any],
    blueprint: dict[str, Any],
    critic: dict[str, Any],
) -> dict[str, Any]:
    llm_context = _llm_context(state)
    prompt = _format_prompt(
        "planning_execution_polish_prompt",
        reference_dimension_cards_dump=_prompt_dump(
            "planning_execution_polish_prompt", "reference_dimension_cards_dump", reference_dimension_cards
        ),
        selection_policy_dump=_prompt_dump(
            "planning_execution_polish_prompt", "selection_policy_dump", selection_policy
        ),
        winning_angle_dump=_prompt_dump(
            "planning_execution_polish_prompt", "winning_angle_dump", angle_judge.get("winning_angle", {})
        ),
        brief_review_dump=_prompt_dump(
            "planning_execution_polish_prompt", "brief_review_dump", angle_judge.get("brief_review", {})
        ),
        blueprint_dump=_prompt_dump("planning_execution_polish_prompt", "blueprint_dump", blueprint),
        critic_dump=_prompt_dump("planning_execution_polish_prompt", "critic_dump", critic),
        product_facts_dump=_prompt_dump(
            "planning_execution_polish_prompt", "product_facts_dump", state.get("product_facts", {})
        ),
        deep_dive_dump=_prompt_dump(
            "planning_execution_polish_prompt",
            "deep_dive_dump",
            _first_non_empty_payload(
                llm_context.get("deep_dive_summary"),
                {},
            ),
        ),
        latest_generation_feedback_dump=_prompt_dump(
            "planning_execution_polish_prompt",
            "latest_generation_feedback_dump",
            _first_non_empty_payload(
                llm_context.get("generation_feedback_summary"),
                state.get("latest_generation_feedback", {}),
            ),
        ),
        revision_focus_dump=_prompt_dump(
            "planning_execution_polish_prompt",
            "revision_focus_dump",
            _first_non_empty_payload(
                llm_context.get("revision_focus_summary"),
                state.get("revision_focus", {}),
            ),
        ),
    )
    schema = {
        "type": "object",
        "properties": {
            "filming_guide_blueprint_additions": {"type": "object"},
            "script_blueprint_additions": {"type": "object"},
            "polish_summary": {"type": "string"},
        },
        "required": [
            "filming_guide_blueprint_additions",
            "script_blueprint_additions",
            "polish_summary",
        ],
    }
    return await _generate_json("planning_execution_polish_prompt", prompt, schema, route="quality")


async def _run_clarifying_question_polish(
    state: dict[str, Any],
    *,
    reference_dimension_cards: list[dict[str, Any]],
    selection_policy: dict[str, Any],
    angle_judge: dict[str, Any],
    blueprint: dict[str, Any],
    critic: dict[str, Any],
    execution_polish: dict[str, Any],
) -> list[dict[str, Any]]:
    slots = _clarifying_question_target_slots(state)
    if not slots:
        return []
    llm_context = _llm_context(state)
    prompt = _format_prompt(
        "planning_clarifying_question_prompt",
        target_slots_dump=_prompt_dump("planning_clarifying_question_prompt", "target_slots_dump", slots),
        open_decisions_dump=_prompt_dump(
            "planning_clarifying_question_prompt", "open_decisions_dump", state.get("open_decisions", [])
        ),
        canonical_slot_state_dump=_prompt_dump(
            "planning_clarifying_question_prompt", "canonical_slot_state_dump", state.get("canonical_slot_state", {})
        ),
        product_facts_dump=_prompt_dump(
            "planning_clarifying_question_prompt", "product_facts_dump", state.get("product_facts", {})
        ),
        creative_brief_dump=_prompt_dump(
            "planning_clarifying_question_prompt", "creative_brief_dump", state.get("creative_brief", {})
        ),
        benchmark_summary_dump=_prompt_dump(
            "planning_clarifying_question_prompt",
            "benchmark_summary_dump",
            _first_non_empty_payload(
                llm_context.get("benchmark_summary"),
                {},
            ),
        ),
        deep_dive_dump=_prompt_dump(
            "planning_clarifying_question_prompt",
            "deep_dive_dump",
            _first_non_empty_payload(
                llm_context.get("deep_dive_summary"),
                {},
            ),
        ),
        winning_angle_dump=_prompt_dump(
            "planning_clarifying_question_prompt", "winning_angle_dump", angle_judge.get("winning_angle", {})
        ),
        blueprint_dump=_prompt_dump("planning_clarifying_question_prompt", "blueprint_dump", blueprint),
        critic_dump=_prompt_dump("planning_clarifying_question_prompt", "critic_dump", critic),
        execution_polish_dump=_prompt_dump(
            "planning_clarifying_question_prompt", "execution_polish_dump", execution_polish
        ),
        reference_dimension_cards_dump=_prompt_dump(
            "planning_clarifying_question_prompt", "reference_dimension_cards_dump", reference_dimension_cards[:4]
        ),
        selection_policy_dump=_prompt_dump(
            "planning_clarifying_question_prompt", "selection_policy_dump", selection_policy
        ),
    )
    schema = {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "items": _clarifying_question_schema(),
            },
        },
        "required": ["questions"],
    }
    response = await _generate_json("planning_clarifying_question_prompt", prompt, schema, route="fast")
    return _normalize_clarifying_question_overrides(response.get("questions"), allowed_slots=set(slots))


def _clarifying_question_target_slots(state: dict[str, Any]) -> list[str]:
    slots: list[str] = []
    for item in state.get("current_target_slots", []) or []:
        slot = str(item or "").strip()
        if slot:
            slots.append(slot)
    for decision in state.get("open_decisions", []) or []:
        slot = str((decision or {}).get("slot") or "").strip()
        if slot:
            slots.append(slot)
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    for key in ("priority_slots", "missing_slots", "missing_supporting_slots"):
        for item in canonical_slot_state.get(key, []) or []:
            slot = str(item or "").strip()
            if slot:
                slots.append(slot)
    return _dedupe(slots)[:6]


def _normalize_clarifying_question_overrides(raw_questions: Any, *, allowed_slots: set[str]) -> list[dict[str, Any]]:
    if not isinstance(raw_questions, list):
        return []
    normalized_questions: list[dict[str, Any]] = []
    seen_slots: set[str] = set()
    for index, raw_question in enumerate(raw_questions, start=1):
        if not isinstance(raw_question, dict):
            continue
        slot_key = str(raw_question.get("slot_key") or raw_question.get("slotKey") or "").strip()
        if not slot_key or slot_key not in allowed_slots or slot_key in seen_slots:
            continue
        question_text = str(raw_question.get("question") or "").strip()
        if not _is_usable_clarifying_question(question_text):
            continue
        options = _normalize_clarifying_question_options(raw_question.get("options"), slot_key=slot_key)
        if options and len(options) < 2:
            continue
        if options and _has_overlapping_option_labels(options):
            continue
        reference_insight = str(
            raw_question.get("reference_insight") or raw_question.get("referenceInsight") or ""
        ).strip()
        reason_why_asked = str(raw_question.get("reason_why_asked") or raw_question.get("reasonWhyAsked") or "").strip()
        normalized_questions.append(
            {
                "question_id": str(
                    raw_question.get("question_id") or raw_question.get("questionId") or f"q_{slot_key}"
                ).strip(),
                "slot_key": slot_key,
                "title": str(raw_question.get("title") or slot_key).strip(),
                "question": question_text,
                "reference_insight": reference_insight,
                "reason_why_asked": reason_why_asked,
                "question_type": str(
                    raw_question.get("question_type")
                    or raw_question.get("questionType")
                    or ("single_select_with_custom" if options else "short_text")
                ).strip(),
                "options": options[:6],
                "allow_custom": bool(
                    raw_question.get("allow_custom") if raw_question.get("allow_custom") is not None else True
                ),
                "custom_placeholder": str(
                    raw_question.get("custom_placeholder") or raw_question.get("customPlaceholder") or ""
                ).strip(),
                "required": bool(raw_question.get("required") if raw_question.get("required") is not None else True),
                "priority": int(raw_question.get("priority") or index),
            }
        )
        seen_slots.add(slot_key)
        if len(normalized_questions) >= 6:
            break
    return normalized_questions


def _is_usable_clarifying_question(question_text: str) -> bool:
    normalized = str(question_text or "").strip()
    if len(normalized) < 12:
        return False
    too_generic = {
        "어떤 느낌인가요?",
        "어떤 스타일인가요?",
        "무엇을 원하시나요?",
        "어떻게 할까요?",
    }
    if normalized in too_generic:
        return False
    if normalized.count("?") + normalized.count("나요") > 2:
        return False
    return True


def _has_overlapping_option_labels(options: list[dict[str, str]]) -> bool:
    labels = [str(option.get("label") or "").strip() for option in options if str(option.get("label") or "").strip()]
    if len(labels) != len(set(labels)):
        return True
    normalized = [_compact_option_label(label) for label in labels]
    return len(normalized) != len(set(normalized))


def _compact_option_label(label: str) -> str:
    compacted = str(label or "").strip().lower()
    for token in ("형", "중심", "강조", "위주", "방식", "스타일"):
        compacted = compacted.replace(token, "")
    return "".join(ch for ch in compacted if ch.isalnum())


def _normalize_clarifying_question_options(raw_options: Any, *, slot_key: str) -> list[dict[str, str]]:
    if not isinstance(raw_options, list):
        return []
    options: list[dict[str, str]] = []
    for index, raw_option in enumerate(raw_options, start=1):
        if isinstance(raw_option, dict):
            label = str(raw_option.get("label") or raw_option.get("value") or "").strip()
            value = str(raw_option.get("value") or label).strip()
            option_id = str(raw_option.get("option_id") or raw_option.get("optionId") or f"{slot_key}:{index}").strip()
        else:
            label = str(raw_option or "").strip()
            value = label
            option_id = f"{slot_key}:{index}"
        if not label:
            continue
        options.append({"option_id": option_id, "label": label, "value": value})
    return options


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
    filled_slots = _state_filled_slots(state)
    product_facts = dict(state.get("product_facts") or {})
    creative_brief = dict(state.get("creative_brief") or {})
    llm_context = _llm_context(state)
    benchmark_summary = dict(_first_non_empty_payload(llm_context.get("benchmark_summary"), {}))
    deep_dive_summary = dict(_first_non_empty_payload(llm_context.get("deep_dive_summary"), {}))
    benchmark_scene_summary = dict(_first_non_empty_payload(llm_context.get("benchmark_scene_summary"), {}))

    product_name = _first_product_name_text(
        product_facts.get("product_name"),
        creative_brief.get("product_name"),
        filled_slots.get("core_subject"),
        "상품",
    )
    hook_point = _first_display_text(
        filled_slots.get("hook_point"),
        product_facts.get("problem_statement"),
        product_facts.get("core_problem"),
        "초반에 바로 보여줄 문제/변화",
    )
    story_direction = _first_display_text(filled_slots.get("story_direction"), "문제 제기 후 해결")
    core_message = _first_display_text(
        filled_slots.get("core_message"),
        creative_brief.get("core_message"),
        product_facts.get("summary"),
        product_name,
    )
    target_reaction = _first_display_text(
        filled_slots.get("target_reaction"),
        creative_brief.get("target_reaction"),
        "저장하고 따라 해보고 싶다는 반응",
    )
    cta_goal = _first_display_text(
        filled_slots.get("cta_goal"),
        creative_brief.get("cta_intent"),
        product_facts.get("cta_goal"),
        "저장/공유 유도",
    )
    proof_source = _first_display_text(
        filled_slots.get("proof_source"),
        _first_list_text(product_facts.get("proof_points")),
        creative_brief.get("product_proof"),
        "실제 사용 장면",
    )
    reference_hook = _first_text(
        benchmark_summary.get("hook_summary"),
        deep_dive_summary.get("hook_summary"),
        deep_dive_summary.get("headline"),
        "초반에 강한 문제/결과를 먼저 보여주는 구조",
    )
    reference_structure = _first_text(
        benchmark_summary.get("structure_summary"),
        deep_dive_summary.get("structure_summary"),
        benchmark_scene_summary.get("summary"),
        "문제 제기, 해결 과정, 근거, 행동 유도로 이어지는 구조",
    )
    reference_cta = _first_text(
        benchmark_summary.get("cta_summary"),
        deep_dive_summary.get("cta_summary"),
        "마지막에 행동을 분명히 닫는 구조",
    )

    reference_dimension_cards = [
        _fast_reference_card(
            "hook",
            "후킹",
            reference_hook,
            f"{product_name}에서는 '{hook_point}'를 첫 장면에 배치합니다.",
            1,
        ),
        _fast_reference_card(
            "story",
            "스토리 구조",
            reference_structure,
            f"사용자 선택 전개는 '{story_direction}'입니다.",
            2,
        ),
        _fast_reference_card(
            "message",
            "핵심 메시지",
            f"레퍼런스의 메시지 압축 방식을 '{core_message}'로 변환합니다.",
            "장점 나열보다 시청자에게 남길 한 문장을 우선합니다.",
            3,
        ),
        _fast_reference_card(
            "proof",
            "근거",
            f"주장을 화면 근거로 뒷받침하는 구조를 '{proof_source}'로 변환합니다.",
            "말보다 촬영 가능한 증거를 먼저 배치합니다.",
            4,
        ),
        _fast_reference_card(
            "cta",
            "CTA",
            reference_cta,
            f"마지막 행동은 '{cta_goal}'로 좁힙니다.",
            5,
        ),
    ]
    selection_policy = {
        "priority_dimensions": ["hook", "story", "proof", "cta"],
        "preferred_dimensions": ["hook", "story", "proof", "cta"],
        "avoided_dimensions": ["copy", "fixed_category_form"],
        "dimension_priorities": {"hook": 1, "story": 2, "proof": 3, "cta": 4},
        "dimension_strengths": {"hook": "high", "story": "high", "proof": "high", "cta": "high"},
        "transfer_principle": "레퍼런스의 문구가 아니라 바이럴 구조만 사용자 상품 맥락으로 변환합니다.",
        "note_interpretation": "PT1/PT2 답변을 최종 장면, 자막, 촬영지시에 직접 반영합니다.",
        "borrow_rules": ["초반 후킹 방식", "문제-해결-근거-CTA 흐름", "행동을 닫는 마무리 구조"],
        "adapt_rules": ["상품명, 재료, 효익, CTA는 사용자 답변 기준으로 새로 작성"],
        "avoid_rules": ["레퍼런스 문구 복제 금지", "씬별 역할 중복 금지", "CTA 장면에 proof 행동 섞기 금지"],
        "originality_rule": "표현과 촬영 소재는 사용자 상품/레시피에 맞게 새로 만든다.",
    }
    winning_angle = {
        "angle_id": "fast_product_promotion_reference_transfer",
        "title": f"{product_name} 레퍼런스 구조 변환형",
        "summary": f"{hook_point}로 멈춰 세우고, {story_direction} 흐름으로 {core_message}를 설득한 뒤 {cta_goal}로 닫습니다.",
        "recommended": True,
        "overall": 0.9,
        "score_breakdown": {
            "selection_fidelity": 0.9,
            "production_feasibility": 0.9,
            "script_readiness": 0.9,
        },
    }
    angle_scorecard = [
        {
            "angle_id": winning_angle["angle_id"],
            "title": winning_angle["title"],
            "overall": 0.9,
            "scores": dict(winning_angle["score_breakdown"]),
            "recommended": True,
            "verdict": "사용자 답변과 레퍼런스 구조를 바로 4씬 제작 구조로 변환합니다.",
        }
    ]
    evidence_pack = [
        {
            "evidence_id": "reference-hook",
            "source": "benchmark_analysis",
            "insight": reference_hook,
            "usage_rule": "Scene 1 Hook의 정지 이유로 사용합니다.",
        },
        {
            "evidence_id": "user-hook",
            "source": "pt1_answer",
            "insight": hook_point,
            "usage_rule": "첫 자막과 첫 화면 소재에 직접 반영합니다.",
        },
        {
            "evidence_id": "user-proof",
            "source": "pt1_answer",
            "insight": proof_source,
            "usage_rule": "Scene 3 Proof의 실제 촬영 장면으로 사용합니다.",
        },
        {
            "evidence_id": "user-cta",
            "source": "pt1_answer",
            "insight": cta_goal,
            "usage_rule": "Scene 4 CTA의 행동 문장으로 사용합니다.",
        },
    ]
    storyboard = [
        _fast_storyboard_beat(
            beat_id="scene_1_hook",
            role="hook",
            visual=f"{hook_point}가 바로 이해되는 완성/문제 장면 클로즈업",
            spoken=f"{hook_point}, 바로 달라집니다.",
            subtitle=hook_point,
            goal="초반 3초 안에 레퍼런스처럼 시청자를 멈춰 세웁니다.",
            rationale=f"레퍼런스 후킹 포인트 '{reference_hook}'를 사용자 훅 소재 '{hook_point}'로 변환했습니다.",
            reference_mapping=reference_hook,
            must_show=[hook_point, product_name],
            must_say=[hook_point],
            reference_dimensions=["hook"],
        ),
        _fast_storyboard_beat(
            beat_id="scene_2_problem",
            role="problem",
            visual=f"{product_name}을 기존 방식으로 소비할 때의 아쉬움과 문제 상황",
            spoken=f"매번 비슷하게 끝났다면, 이번에는 {story_direction} 흐름으로 보여줍니다.",
            subtitle="맨날 같은 조합이 지겹다면",
            goal="상황 설명과 문제 공감으로 시청자가 자기 상황을 떠올리게 합니다.",
            rationale=f"사용자가 선택한 스토리 방향 '{story_direction}'를 문제 맥락으로 배치했습니다.",
            reference_mapping=reference_structure,
            must_show=[product_name, "기존 방식의 아쉬움"],
            must_say=[story_direction],
            reference_dimensions=["story"],
        ),
        _fast_storyboard_beat(
            beat_id="scene_3_proof",
            role="proof",
            visual=f"{proof_source}를 한 컷씩 보여주는 실제 시연",
            spoken=f"핵심은 {core_message}. 화면으로 바로 확인되게 보여줍니다.",
            subtitle=core_message,
            goal="주장을 실제 촬영 가능한 장면으로 증명합니다.",
            rationale=f"사용자 근거 입력 '{proof_source}'를 proof scene의 핵심 촬영 지시로 반영했습니다.",
            reference_mapping=reference_structure,
            must_show=[proof_source],
            must_say=[core_message],
            reference_dimensions=["proof"],
            proof_insertion=proof_source,
        ),
        _fast_storyboard_beat(
            beat_id="scene_4_cta",
            role="cta",
            visual=f"{cta_goal} 행동이 보이는 마지막 화면과 저장/공유 유도 자막",
            spoken=f"따라 해보고 싶다면 {cta_goal}.",
            subtitle=cta_goal,
            goal="마지막 2초를 행동 유도에만 사용합니다.",
            rationale=f"사용자 CTA 입력 '{cta_goal}'를 마지막 행동으로 좁혀 전환을 분명히 합니다.",
            reference_mapping=reference_cta,
            must_show=[cta_goal],
            must_say=[cta_goal],
            reference_dimensions=["cta"],
        ),
    ]
    script_outline = [
        {
            "beat_id": beat["beat_id"],
            "spoken_intent": beat["spoken_intent"],
            "subtitle_intent": beat["subtitle_intent"],
        }
        for beat in storyboard
    ]
    filming_blueprint = {
        "camera_energy": "빠른 하드컷과 핵심 장면 클로즈업",
        "subtitle_system": "초반은 큰 문제/변화 자막, 중반은 재료/근거 키워드, 마지막은 CTA 한 줄",
        "face_exposure": _first_text(filled_slots.get("face_plan"), product_facts.get("face_exposure_plan"), "제품/손 위주"),
        "must_capture_shots": [
            storyboard[0]["visual_intent"],
            storyboard[1]["visual_intent"],
            storyboard[2]["visual_intent"],
            storyboard[3]["visual_intent"],
        ],
        "editing_rules": [
            "Scene 1은 1.5초 안에 핵심 훅을 보여줍니다.",
            "Scene 2는 문제만 설명하고 proof 행동을 섞지 않습니다.",
            "Scene 3은 실제 근거 장면만 보여줍니다.",
            "Scene 4는 CTA 문장과 행동 화면만 남깁니다.",
        ],
        "scene_emphasis": {
            "hook": hook_point,
            "problem": story_direction,
            "proof": proof_source,
            "cta": cta_goal,
        },
        "execution_guardrails": [
            "Scene 1~4의 역할을 합치지 않습니다.",
            "자막과 오디오는 같은 문장을 그대로 반복하지 않습니다.",
            "CTA scene에는 조리/시연/proof 행동을 넣지 않습니다.",
        ],
    }
    script_blueprint = {
        "hook_line_candidates": [storyboard[0]["spoken_intent"]],
        "beat_script_outline": script_outline,
        "cta_variants": [cta_goal, f"{cta_goal}하고 나중에 따라 해보세요."],
        "message_ladder": {
            "hook": hook_point,
            "problem": story_direction,
            "proof": proof_source,
            "cta": cta_goal,
        },
        "subtitle_keywords": _dedupe([product_name, hook_point, core_message, proof_source, cta_goal])[:6],
        "proof_bridge_lines": [f"{proof_source}를 화면으로 보여줘 '{core_message}'를 증명합니다."],
        "tone_anchors": [target_reaction, "레퍼런스 구조 기반", "사용자 답변 직접 반영"],
        "risk_watchouts": ["레퍼런스 문구 복제 금지", "씬별 역할 중복 금지"],
    }
    brief_review = {
        "confirmed_summary": "PT1/PT2 입력이 충분해 추가 질문 없이 최종 기획안 생성이 가능합니다.",
        "proposed_summary": f"{product_name}을 {story_direction} 구조로 전개하고, {cta_goal}로 닫는 4씬 상품홍보 기획입니다.",
        "pending_summary": "",
        "final_angle": str(winning_angle["title"]),
        "hook_line": storyboard[0]["spoken_intent"],
        "tone_direction": target_reaction,
        "audience_frame": _first_text(filled_slots.get("target_audience"), creative_brief.get("target_audience"), "핵심 타겟"),
        "core_promise": core_message,
        "shot_focus": proof_source,
        "differentiation_note": "레퍼런스 구조만 차용하고 장면/문구는 사용자 상품 맥락으로 새로 작성합니다.",
        "must_keep_signals": [hook_point, story_direction, proof_source, cta_goal],
        "risk_checks": ["씬 중복 금지", "CTA 오염 금지", "근거 없는 과장 금지"],
    }
    planning_llm_artifacts = {
        "reference_dimension_cards": reference_dimension_cards,
        "selection_policy": selection_policy,
        "angle_scorecard": angle_scorecard,
        "winning_angle": winning_angle,
        "evidence_pack": evidence_pack,
        "storyboard_rewrite_plan": storyboard,
        "filming_guide_blueprint": filming_blueprint,
        "script_blueprint": script_blueprint,
        "quality_scores": {
            "selection_fidelity": 0.9,
            "evidence_coverage": 0.9,
            "persuasion_potential": 0.88,
            "production_feasibility": 0.92,
            "originality": 0.86,
            "script_readiness": 0.9,
            "hook_strength": 0.9,
            "proof_clarity": 0.9,
            "cta_force": 0.9,
            "brand_voice_fit": 0.86,
            "overall": 0.892,
        },
        "approval_blockers": [],
        "planning_trace": {
            "fast_finalize": True,
            "skipped_llm_stages": [
                "reference_forensics",
                "selection_policy",
                "angle_explorer",
                "angle_judge",
                "blueprint_builder",
                "quality_critic",
                "execution_polish",
                "clarifying_question_polish",
            ],
            "critic_bundle": {},
            "critic_arbitration": {
                "approval_blockers": [],
                "execution_must_haves": list(filming_blueprint["execution_guardrails"]),
                "risk_watchouts": list(script_blueprint["risk_watchouts"]),
                "summary": "fast finalize contract generated deterministic product promotion artifacts.",
            },
            "repair_summaries": [],
            "execution_polish_summary": "",
            "selection_profile": {
                "preferred_dimensions": selection_policy["preferred_dimensions"],
                "avoided_dimensions": selection_policy["avoided_dimensions"],
                "dimension_strengths": selection_policy["dimension_strengths"],
                "dimension_priorities": selection_policy["dimension_priorities"],
            },
        },
    }
    return {
        "candidate_angles": [],
        "creative_brief_review": brief_review,
        "planning_llm_artifacts": planning_llm_artifacts,
        "clarifying_question_overrides": [],
    }


def _state_filled_slots(state: dict[str, Any]) -> dict[str, Any]:
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    return {
        **dict(canonical_slot_state.get("filled_slots") or {}),
        **dict(state.get("filled_slots") or {}),
    }


def _fast_reference_card(
    dimension_id: str,
    label: str,
    evidence: str,
    application_rule: str,
    priority: int,
) -> dict[str, Any]:
    return {
        "dimension_id": dimension_id,
        "label": label,
        "action": "adapt",
        "priority": priority,
        "rationale": evidence,
        "evidence": [evidence],
        "application_rule": application_rule,
        "copy_risk": "문구는 복제하지 않고 현재 상품/사용자 답변 기준으로 새로 작성합니다.",
    }


def _fast_storyboard_beat(
    *,
    beat_id: str,
    role: str,
    visual: str,
    spoken: str,
    subtitle: str,
    goal: str,
    rationale: str,
    reference_mapping: str,
    must_show: list[str],
    must_say: list[str],
    reference_dimensions: list[str],
    proof_insertion: str = "",
) -> dict[str, Any]:
    line_budget = {"hook": 34, "problem": 36, "proof": 34, "cta": 30}.get(role, 34)
    subtitle_budget = {"hook": 16, "problem": 18, "proof": 16, "cta": 16}.get(role, 16)
    safe_proof = proof_insertion if role == "proof" else ""
    return {
        "beat_id": beat_id,
        "beat_goal": goal,
        "visual_intent": visual,
        "spoken_intent": _budget_display_text(spoken, line_budget),
        "subtitle_intent": _budget_display_text(subtitle, subtitle_budget),
        "proof_insertion": safe_proof,
        "transition_rule": "hold" if role == "cta" else "hard_cut",
        "reference_dimensions": reference_dimensions,
        "must_show": must_show,
        "must_say": must_say,
        "emotion_target": {
            "hook": "호기심",
            "problem": "공감",
            "proof": "납득",
            "cta": "즉시 행동",
        }.get(role, "이해"),
        "retention_trigger": {
            "hook": "첫 장면 정지",
            "problem": "문제 공감",
            "proof": "화면 근거",
            "cta": "행동 문장",
        }.get(role, "흐름 유지"),
        "proof_requirement": safe_proof,
        "forbidden_moves": ["레퍼런스 문구 복제 금지", *_role_forbidden_moves(role)],
        "line_budget_chars": line_budget,
        "subtitle_budget_chars": subtitle_budget,
    }


def _first_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            text = _first_list_text(value)
        else:
            text = _string_value(value, "")
        if text:
            return text
    return ""


def _first_display_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            candidates = [_display_slot_text(item) for item in value]
            text = next((item for item in candidates if item), "")
        else:
            text = _display_slot_text(value)
        if text:
            return text
    return ""


def _first_product_name_text(*values: Any) -> str:
    for value in values:
        text = _display_product_name_text(value)
        if text:
            return text
    return ""


def _display_product_name_text(value: Any) -> str:
    text = _display_slot_text(value)
    if not text:
        return ""
    label_markers = (
        "상품명 / 모델명:",
        "상품명/모델명:",
        "상품명:",
        "모델명:",
        "product_name:",
        "productName:",
    )
    for marker in label_markers:
        if marker in text:
            text = text.split(marker, 1)[1].strip()
            break
    for delimiter in (" / ", "\n", "|", ", 핵심", " 핵심 기능", " 차별점", " target_customer:"):
        if delimiter in text:
            text = text.split(delimiter, 1)[0].strip()
    return text.strip(" /")


def _display_slot_text(value: Any) -> str:
    text = _string_value(value, "")
    if not text:
        return ""
    if "사용자 답변:" in text:
        text = text.split("사용자 답변:", 1)[1]
    for marker in (" / 질문 의도:", " / 대상 슬롯:", " / 질문 맥락:"):
        if marker in text:
            text = text.split(marker, 1)[0]
    for marker in ("질문 의도:", "대상 슬롯:", "질문 맥락:"):
        if marker in text:
            text = text.split(marker, 1)[0]
    return text.strip(" /")


def _budget_display_text(value: Any, budget: int) -> str:
    text = _display_slot_text(value)
    if not text or budget <= 0 or len(text) <= budget:
        return text
    for separator in (" / ", ". ", " - ", " 그리고 ", " 하지만 "):
        if separator in text:
            candidate = text.split(separator, 1)[0].strip()
            if candidate and len(candidate) <= budget:
                return candidate
    if budget <= 1:
        return text[:budget]
    return text[: budget - 1].rstrip() + "…"


def _role_forbidden_moves(role: str) -> list[str]:
    if role == "hook":
        return ["첫 장면에서 긴 설명 금지"]
    if role == "problem":
        return ["초반 문제 없이 근거만 제시 금지"]
    if role == "proof":
        return ["근거 없는 과장 금지"]
    if role == "cta":
        return ["모호한 행동 유도 금지"]
    return ["generic 문장 금지"]


def _first_list_text(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for value in values:
        text = _string_value(value, "")
        if text:
            return text
    return ""


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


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


async def _run_specialized_critic(
    prompt_name: str,
    score_fields: dict[str, str],
    **prompt_kwargs: str,
) -> dict[str, Any]:
    prompt = _format_prompt(prompt_name, **prompt_kwargs)
    schema = {
        "type": "object",
        "properties": {
            **{field_name: {"type": "number"} for field_name in score_fields},
            "approval_blockers": {"type": "array", "items": {"type": "string"}},
            "summary": {"type": "string"},
        },
        "required": [*score_fields.keys(), "approval_blockers", "summary"],
    }
    response = await _generate_json(prompt_name, prompt, schema, route="review")
    normalized_scores = {
        score_name: _clamp_quality_score(response.get(field_name)) for field_name, score_name in score_fields.items()
    }
    return {
        "quality_scores": normalized_scores,
        "approval_blockers": [str(item).strip() for item in response.get("approval_blockers", []) if str(item).strip()],
        "summary": str(response.get("summary", "")).strip(),
    }


async def _run_critic_arbitration(
    *,
    reference_dimension_cards: list[dict[str, Any]],
    selection_policy: dict[str, Any],
    angle_judge: dict[str, Any],
    blueprint: dict[str, Any],
    critic_bundle: dict[str, dict[str, Any]],
    state: dict[str, Any],
) -> dict[str, Any]:
    llm_context = _llm_context(state)
    prompt = _format_prompt(
        "planning_critic_arbitration_prompt",
        reference_dimension_cards_dump=_json_dump(reference_dimension_cards),
        selection_policy_dump=_json_dump(selection_policy),
        winning_angle_dump=_json_dump(angle_judge.get("winning_angle", {})),
        brief_review_dump=_json_dump(angle_judge.get("brief_review", {})),
        blueprint_dump=_json_dump(blueprint),
        critic_bundle_dump=_json_dump(critic_bundle),
        product_facts_dump=_json_dump(state.get("product_facts", {})),
        deep_dive_dump=_json_dump(_first_non_empty_payload(llm_context.get("deep_dive_summary"), {})),
        latest_generation_feedback_dump=_json_dump(
            _first_non_empty_payload(llm_context.get("generation_feedback_summary"), {})
        ),
        revision_focus_dump=_json_dump(_first_non_empty_payload(llm_context.get("revision_focus_summary"), {})),
    )
    schema = {
        "type": "object",
        "properties": {
            "approval_blockers": {"type": "array", "items": {"type": "string"}},
            "execution_must_haves": {"type": "array", "items": {"type": "string"}},
            "risk_watchouts": {"type": "array", "items": {"type": "string"}},
            "summary": {"type": "string"},
        },
        "required": ["approval_blockers", "execution_must_haves", "risk_watchouts", "summary"],
    }
    response = await _generate_json("planning_critic_arbitration_prompt", prompt, schema, route="review")
    return {
        "approval_blockers": [str(item).strip() for item in response.get("approval_blockers", []) if str(item).strip()],
        "execution_must_haves": [
            str(item).strip() for item in response.get("execution_must_haves", []) if str(item).strip()
        ],
        "risk_watchouts": [str(item).strip() for item in response.get("risk_watchouts", []) if str(item).strip()],
        "summary": str(response.get("summary", "")).strip(),
    }


def _aggregate_quality_scores(critic_bundle: dict[str, dict[str, Any]]) -> dict[str, float]:
    selection_scores = dict((critic_bundle.get("selection") or {}).get("quality_scores") or {})
    originality_scores = dict((critic_bundle.get("originality") or {}).get("quality_scores") or {})
    production_scores = dict((critic_bundle.get("production") or {}).get("quality_scores") or {})
    hook_scores = dict((critic_bundle.get("hook") or {}).get("quality_scores") or {})
    proof_scores = dict((critic_bundle.get("proof") or {}).get("quality_scores") or {})
    cta_scores = dict((critic_bundle.get("cta") or {}).get("quality_scores") or {})
    brand_voice_scores = dict((critic_bundle.get("brand_voice") or {}).get("quality_scores") or {})
    quality_scores = {
        "selection_fidelity": _clamp_quality_score(selection_scores.get("selection_fidelity")),
        "evidence_coverage": _clamp_quality_score(selection_scores.get("evidence_coverage")),
        "persuasion_potential": _clamp_quality_score(originality_scores.get("persuasion_potential")),
        "production_feasibility": _clamp_quality_score(production_scores.get("production_feasibility")),
        "originality": _clamp_quality_score(originality_scores.get("originality")),
        "script_readiness": _clamp_quality_score(production_scores.get("script_readiness")),
        "hook_strength": _clamp_quality_score(hook_scores.get("hook_strength")),
        "proof_clarity": _clamp_quality_score(proof_scores.get("proof_clarity")),
        "cta_force": _clamp_quality_score(cta_scores.get("cta_force")),
        "brand_voice_fit": _clamp_quality_score(brand_voice_scores.get("brand_voice_fit")),
    }
    quality_scores["overall"] = round(
        sum(quality_scores[key] for key in _QUALITY_SCORE_ORDER) / len(_QUALITY_SCORE_ORDER),
        3,
    )
    return quality_scores


def _aggregate_approval_blockers(critic_bundle: dict[str, dict[str, Any]]) -> list[str]:
    blockers: list[str] = []
    for critic_name in ("selection", "originality", "production", "hook", "proof", "cta", "brand_voice"):
        critic_result = critic_bundle.get(critic_name) or {}
        for blocker in critic_result.get("approval_blockers", []) or []:
            text = str(blocker).strip()
            if text and text not in blockers:
                blockers.append(text)
    return blockers


def _build_quality_summary(
    critic_bundle: dict[str, dict[str, Any]],
    quality_scores: dict[str, float],
    approval_blockers: list[str],
    *,
    critic_arbitration: dict[str, Any] | None = None,
) -> str:
    summaries = [
        str((critic_bundle.get("selection") or {}).get("summary", "")).strip(),
        str((critic_bundle.get("originality") or {}).get("summary", "")).strip(),
        str((critic_bundle.get("production") or {}).get("summary", "")).strip(),
        str((critic_bundle.get("hook") or {}).get("summary", "")).strip(),
        str((critic_bundle.get("proof") or {}).get("summary", "")).strip(),
        str((critic_bundle.get("cta") or {}).get("summary", "")).strip(),
    ]
    arbitration_summary = str((critic_arbitration or {}).get("summary", "")).strip()
    non_empty = [summary for summary in summaries if summary]
    if approval_blockers:
        return (
            " / ".join([*non_empty[:4], arbitration_summary][:5]).strip(" /")
            or "critic bundle이 보완 지점을 감지했습니다."
        )
    return (
        " / ".join([*non_empty[:4], arbitration_summary][:5]).strip(" /")
        or f"planning quality gate 통과 가능 수준입니다. overall={quality_scores.get('overall', 0.0):.2f}"
    )


def _clamp_quality_score(value: Any) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        score = 0.0
    return round(max(0.0, min(1.0, score)), 3)


def _normalize_score_unit_interval(value: Any) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0.0
    if score > 1.0:
        score = score / 10.0 if score <= 10.0 else score / 100.0
    return round(max(0.0, min(1.0, score)), 3)


def _normalize_score_map(score_map: Any) -> dict[str, float]:
    if not isinstance(score_map, dict):
        return {}
    return {
        str(key): _normalize_score_unit_interval(value)
        for key, value in score_map.items()
        if str(key).strip()
    }


def _normalize_angle_judge_scores(angle_judge: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(angle_judge or {})
    winning_angle = dict(normalized.get("winning_angle") or {})
    if winning_angle:
        winning_angle["overall"] = _normalize_score_unit_interval(winning_angle.get("overall"))
        winning_angle["score_breakdown"] = _normalize_score_map(winning_angle.get("score_breakdown"))
        normalized["winning_angle"] = winning_angle

    normalized_scorecard: list[dict[str, Any]] = []
    for item in normalized.get("angle_scorecard", []) or []:
        if not isinstance(item, dict):
            continue
        scorecard_item = dict(item)
        scorecard_item["scores"] = _normalize_score_map(scorecard_item.get("scores"))
        scorecard_item["overall"] = _normalize_score_unit_interval(scorecard_item.get("overall"))
        normalized_scorecard.append(scorecard_item)
    normalized["angle_scorecard"] = normalized_scorecard
    return normalized


def _dedupe(values: list[str]) -> list[str]:
    ordered: list[str] = []
    for value in values:
        normalized = str(value).strip()
        if normalized and normalized not in ordered:
            ordered.append(normalized)
    return ordered


def _dedupe_candidate_angles(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, candidate in enumerate(candidates, start=1):
        title = " ".join(str(candidate.get("title") or "").split()).lower()
        summary = " ".join(str(candidate.get("summary") or "").split()).lower()
        signature = f"{title}|{summary}"
        if not title and not summary:
            continue
        if signature in seen:
            continue
        seen.add(signature)
        normalized = dict(candidate)
        normalized.setdefault("angle_id", f"angle_llm_{index}")
        normalized.setdefault("recommended", False)
        deduped.append(normalized)
    return deduped


def _format_prompt(prompt_name: str, **kwargs: str) -> str:
    prompt_data = llm_client.load_prompt(prompt_name)
    return str(prompt_data.get("prompt_template", "")).format(**kwargs)


async def _generate_json(
    prompt_name: str,
    prompt: str,
    schema: dict[str, Any],
    *,
    route: str,
) -> dict[str, Any]:
    prompt_data = llm_client.load_prompt(prompt_name)
    system_instruction = str(prompt_data.get("system_instruction", ""))
    effective_route = _effective_planning_route(route)
    return await llm_client.generate_json_structured_async(
        system_instruction=system_instruction,
        prompt=prompt,
        schema=schema,
        route=effective_route,  # type: ignore[arg-type]
        temperature=_PROMPT_TEMPERATURES.get(prompt_name, 0.22 if route == "review" else 0.3),
        prompt_name=prompt_name,
    )


def _effective_planning_route(route: str) -> str:
    if route != "review":
        return route
    configured_route = str(getattr(settings, "planning_llm_review_route", "fast") or "fast").strip().lower()
    if configured_route in {"fast", "quality", "review"}:
        return configured_route
    logger.warning(
        "[PlanningLLM] invalid planning_llm_review_route=%s; falling back to fast",
        configured_route,
    )
    return "fast"


def _json_dump(payload: Any) -> str:
    return json.dumps(sanitize_for_llm(payload), ensure_ascii=False)


def _prompt_dump(prompt_name: str, section_name: str, payload: Any) -> str:
    return budgeted_json_dump(
        prompt_name=prompt_name,
        section_name=section_name,
        payload=payload,
    )


def _llm_context(state: dict[str, Any]) -> dict[str, Any]:
    return dict(state.get("planning_llm_context") or {})


def _first_non_empty_payload(primary: Any, fallback: Any) -> Any:
    if isinstance(primary, dict) and primary:
        return primary
    if isinstance(primary, list) and primary:
        return primary
    if primary not in (None, "", [], {}):
        return primary
    return fallback


def _active_explorer_modes(state: dict[str, Any]) -> list[tuple[str, str]]:
    active_modes = list(_EXPLORER_MODES[:2])
    revision_focus = dict(state.get("revision_focus") or {})
    latest_generation_feedback = dict(state.get("latest_generation_feedback") or {})
    risk_flags = {
        str(item).strip().lower()
        for item in list((latest_generation_feedback.get("generation_quality_review") or {}).get("risk_flags") or [])
        if str(item).strip()
    }
    carryover_targets = " ".join(
        str(item).strip().lower() for item in list(revision_focus.get("carryover_targets") or []) if str(item).strip()
    )
    planning_mode = str(state.get("planning_mode") or "").strip().lower()

    if (
        planning_mode in {"revise", "refresh"}
        or "cta" in carryover_targets
        or any("cta" in item for item in risk_flags)
    ):
        active_modes.append(_EXPLORER_MODES[2])
    if "original" in carryover_targets or any("original" in item for item in risk_flags):
        active_modes.append(_EXPLORER_MODES[3])
    return active_modes


__all__ = ["is_planning_llm_available", "maybe_run_llm_planning_pipeline"]
