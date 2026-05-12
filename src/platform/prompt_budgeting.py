from __future__ import annotations

import json
import logging
from typing import Any

from src.agent.sanitized_context import sanitize_for_llm, sanitize_text

logger = logging.getLogger("BukaePromptBudget")


_SECTION_CHAR_BUDGETS: dict[str, dict[str, int]] = {
    "*_slot_readiness_evaluator_prompt": {
        "readiness_slots_dump": 800,
        "filled_slots_dump": 1800,
        "slot_status_dump": 900,
        "context_summary_dump": 4200,
        "previous_response_dump": 3600,
        "contract_error_dump": 900,
        "required_contract_dump": 1800,
    },
    "planning_reference_forensics_prompt": {
        "benchmark_profile_dump": 1200,
        "benchmark_dna_dump": 1000,
        "reference_selection_dump": 1400,
        "analysis_evidence_dump": 1200,
        "deep_dive_dump": 1800,
        "product_facts_dump": 1200,
        "current_brief_dump": 1200,
    },
    "planning_selection_policy_prompt": {
        "reference_dimension_cards_dump": 1800,
        "product_facts_dump": 1200,
        "creative_brief_dump": 1200,
        "reference_selection_dump": 1200,
        "deep_dive_dump": 1400,
        "risk_report_dump": 1000,
    },
    "planning_angle_explorer_prompt": {
        "product_facts_dump": 1200,
        "creative_brief_dump": 1200,
        "benchmark_profile_dump": 1200,
        "reference_dimension_cards_dump": 1800,
        "selection_policy_dump": 1500,
        "deep_dive_dump": 1400,
        "latest_generation_feedback_dump": 900,
        "revision_focus_dump": 700,
    },
    "planning_angle_judge_prompt": {
        "product_facts_dump": 1200,
        "creative_brief_dump": 1200,
        "candidate_angles_dump": 2400,
        "reference_dimension_cards_dump": 1600,
        "selection_policy_dump": 1400,
        "benchmark_dna_dump": 1000,
        "deep_dive_dump": 1200,
        "latest_generation_feedback_dump": 900,
        "revision_focus_dump": 700,
    },
    "planning_blueprint_prompt": {
        "product_facts_dump": 1200,
        "creative_brief_dump": 1200,
        "winning_angle_dump": 1000,
        "brief_review_dump": 1200,
        "reference_dimension_cards_dump": 1800,
        "selection_policy_dump": 1500,
        "candidate_angles_dump": 2400,
        "benchmark_breakdown_dump": 1500,
        "deep_dive_dump": 1500,
        "latest_generation_feedback_dump": 900,
        "revision_focus_dump": 700,
    },
    "planning_repair_prompt": {
        "reference_dimension_cards_dump": 1800,
        "selection_policy_dump": 1500,
        "winning_angle_dump": 1000,
        "brief_review_dump": 1200,
        "blueprint_dump": 4200,
        "critic_dump": 3200,
        "product_facts_dump": 1200,
        "deep_dive_dump": 1400,
        "latest_generation_feedback_dump": 900,
        "revision_focus_dump": 700,
    },
    "planning_execution_polish_prompt": {
        "reference_dimension_cards_dump": 1800,
        "selection_policy_dump": 1500,
        "winning_angle_dump": 1000,
        "brief_review_dump": 1200,
        "blueprint_dump": 4200,
        "critic_dump": 3200,
        "product_facts_dump": 1200,
        "deep_dive_dump": 1400,
        "latest_generation_feedback_dump": 900,
        "revision_focus_dump": 700,
    },
    "planning_clarifying_question_prompt": {
        "target_slots_dump": 500,
        "open_decisions_dump": 1200,
        "canonical_slot_state_dump": 1200,
        "product_facts_dump": 1200,
        "creative_brief_dump": 1200,
        "benchmark_summary_dump": 1200,
        "deep_dive_dump": 1200,
        "winning_angle_dump": 900,
        "blueprint_dump": 2200,
        "critic_dump": 1600,
        "execution_polish_dump": 1600,
        "reference_dimension_cards_dump": 1400,
        "selection_policy_dump": 1200,
    },
    "planning_quality_critic": {
        "reference_dimension_cards_dump": 1800,
        "selection_policy_dump": 1400,
        "candidate_angles_dump": 2200,
        "winning_angle_dump": 900,
        "brief_review_dump": 1200,
        "blueprint_dump": 4200,
        "open_decisions_dump": 700,
        "product_facts_dump": 1000,
        "benchmark_breakdown_dump": 1200,
        "analysis_evidence_dump": 1000,
        "deep_dive_dump": 1200,
        "claim_safety_report_dump": 900,
        "latest_generation_feedback_dump": 900,
        "revision_focus_dump": 700,
    },
}


def estimate_json_size(payload: Any) -> int:
    return len(json.dumps(sanitize_for_llm(payload), ensure_ascii=False))


def budgeted_json_dump(*, prompt_name: str, section_name: str, payload: Any) -> str:
    max_chars = _section_char_budget(prompt_name, section_name)
    sanitized = sanitize_for_llm(payload)
    rendered = json.dumps(sanitized, ensure_ascii=False)
    if len(rendered) <= max_chars:
        return rendered

    compacted = _strategic_compact(prompt_name=prompt_name, section_name=section_name, payload=sanitized)
    compacted_rendered = json.dumps(compacted, ensure_ascii=False)
    if compacted is not sanitized and len(compacted_rendered) <= max_chars:
        logger.info(
            f"[PromptBudget] strategic shrink applied: prompt={prompt_name} section={section_name} "
            f"from={len(rendered)} to={len(compacted_rendered)} budget={max_chars}"
        )
        return compacted_rendered

    shrink_steps = (
        {"max_string": 600, "max_list_items": 8, "max_dict_items": 16},
        {"max_string": 360, "max_list_items": 6, "max_dict_items": 12},
        {"max_string": 220, "max_list_items": 4, "max_dict_items": 8},
        {"max_string": 140, "max_list_items": 3, "max_dict_items": 6},
    )

    for step in shrink_steps:
        candidate_payload = _shrink_payload(
            compacted,
            max_string=step["max_string"],
            max_list_items=step["max_list_items"],
            max_dict_items=step["max_dict_items"],
        )
        candidate_rendered = json.dumps(candidate_payload, ensure_ascii=False)
        if len(candidate_rendered) <= max_chars:
            logger.info(
                f"[PromptBudget] shrink applied: prompt={prompt_name} section={section_name} "
                f"from={len(compacted_rendered)} to={len(candidate_rendered)} budget={max_chars}"
            )
            return candidate_rendered

    fallback_payload = {
        "truncated": True,
        "original_type": type(payload).__name__,
        "summary": sanitize_text(rendered, max_length=max(80, min(max_chars - 60, 320))),
    }
    fallback_rendered = json.dumps(fallback_payload, ensure_ascii=False)
    logger.warning(
        f"[PromptBudget] aggressive shrink applied: prompt={prompt_name} section={section_name} "
        f"from={len(rendered)} to={len(fallback_rendered)} budget={max_chars}"
    )
    return fallback_rendered


def _section_char_budget(prompt_name: str, section_name: str) -> int:
    exact = _SECTION_CHAR_BUDGETS.get(prompt_name, {}).get(section_name)
    if exact:
        return exact
    if prompt_name.endswith("_slot_readiness_evaluator_prompt"):
        wildcard = _SECTION_CHAR_BUDGETS["*_slot_readiness_evaluator_prompt"].get(section_name)
        if wildcard:
            return wildcard
    return 1600


def _shrink_payload(
    payload: Any,
    *,
    max_string: int,
    max_list_items: int,
    max_dict_items: int,
) -> Any:
    if payload is None:
        return None
    if isinstance(payload, str):
        return sanitize_text(payload, max_length=max_string)
    if isinstance(payload, dict):
        shrunk: dict[str, Any] = {}
        for index, (key, value) in enumerate(payload.items()):
            if index >= max_dict_items:
                break
            shrunk[sanitize_text(str(key), max_length=80)] = _shrink_payload(
                value,
                max_string=max_string,
                max_list_items=max_list_items,
                max_dict_items=max_dict_items,
            )
        return shrunk
    if isinstance(payload, list):
        return [
            _shrink_payload(
                item,
                max_string=max_string,
                max_list_items=max_list_items,
                max_dict_items=max_dict_items,
            )
            for item in payload[:max_list_items]
        ]
    if isinstance(payload, tuple):
        return [
            _shrink_payload(
                item,
                max_string=max_string,
                max_list_items=max_list_items,
                max_dict_items=max_dict_items,
            )
            for item in list(payload)[:max_list_items]
        ]
    return payload


def _strategic_compact(*, prompt_name: str, section_name: str, payload: Any) -> Any:
    if section_name == "reference_dimension_cards_dump":
        return _compact_reference_dimension_cards(payload)
    if section_name == "candidate_angles_dump":
        return _compact_candidate_angles(payload)
    if section_name == "latest_generation_feedback_dump":
        return _compact_generation_feedback(payload)
    if section_name == "blueprint_dump":
        return _compact_blueprint(payload)
    if section_name == "critic_dump":
        return _compact_critic(payload)
    return payload


def _compact_reference_dimension_cards(payload: Any) -> Any:
    if not isinstance(payload, list):
        return payload
    compacted: list[dict[str, Any]] = []
    for item in payload[:6]:
        if not isinstance(item, dict):
            continue
        compacted.append({
            "dimension_id": item.get("dimension_id"),
            "label": sanitize_text(str(item.get("label", "")), max_length=80),
            "action": item.get("action"),
            "priority": item.get("priority"),
            "rationale": sanitize_text(str(item.get("rationale", "")), max_length=180),
            "application_rule": sanitize_text(str(item.get("application_rule", "")), max_length=160),
            "copy_risk": sanitize_text(str(item.get("copy_risk", "")), max_length=140),
            "evidence": [sanitize_text(str(value), max_length=80) for value in list(item.get("evidence") or [])[:3]],
        })
    return compacted


def _compact_candidate_angles(payload: Any) -> Any:
    if not isinstance(payload, list):
        return payload
    compacted: list[dict[str, Any]] = []
    for item in payload[:4]:
        if not isinstance(item, dict):
            continue
        compacted.append({
            "angle_id": item.get("angle_id"),
            "title": sanitize_text(str(item.get("title", "")), max_length=60),
            "summary": sanitize_text(str(item.get("summary", "")), max_length=140),
            "recommended": bool(item.get("recommended")),
            "why_it_fits": [sanitize_text(str(value), max_length=60) for value in list(item.get("why_it_fits") or [])[:2]],
            "tradeoffs": [sanitize_text(str(value), max_length=60) for value in list(item.get("tradeoffs") or [])[:2]],
        })
    return compacted


def _compact_blueprint(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload

    storyboard = []
    for beat in list(payload.get("storyboard_rewrite_plan") or [])[:5]:
        if not isinstance(beat, dict):
            continue
        storyboard.append({
            "beat_id": beat.get("beat_id"),
            "beat_goal": sanitize_text(str(beat.get("beat_goal", "")), max_length=80),
            "visual_intent": sanitize_text(str(beat.get("visual_intent", "")), max_length=100),
            "spoken_intent": sanitize_text(str(beat.get("spoken_intent", "")), max_length=100),
            "proof_insertion": sanitize_text(str(beat.get("proof_insertion", "")), max_length=80),
            "transition_rule": sanitize_text(str(beat.get("transition_rule", "")), max_length=60),
            "reference_dimensions": list(beat.get("reference_dimensions") or [])[:3],
        })

    filming = dict(payload.get("filming_guide_blueprint") or {})
    script = dict(payload.get("script_blueprint") or {})
    return {
        "evidence_pack": [
            {
                "evidence_id": item.get("evidence_id"),
                "source": item.get("source"),
                "insight": sanitize_text(str(item.get("insight", "")), max_length=80),
                "usage_rule": sanitize_text(str(item.get("usage_rule", "")), max_length=90),
            }
            for item in list(payload.get("evidence_pack") or [])[:6]
            if isinstance(item, dict)
        ],
        "storyboard_rewrite_plan": storyboard,
        "filming_guide_blueprint": {
            "camera_energy": filming.get("camera_energy"),
            "subtitle_system": sanitize_text(str(filming.get("subtitle_system", "")), max_length=80),
            "face_exposure": sanitize_text(str(filming.get("face_exposure", "")), max_length=80),
            "must_capture_shots": [sanitize_text(str(value), max_length=70) for value in list(filming.get("must_capture_shots") or [])[:4]],
            "editing_rules": [sanitize_text(str(value), max_length=70) for value in list(filming.get("editing_rules") or [])[:4]],
            "proof_focus": sanitize_text(str(filming.get("proof_focus", "")), max_length=80),
            "reference_dimensions": list(filming.get("reference_dimensions") or [])[:3],
            "execution_contract": _shrink_payload(
                list(filming.get("execution_contract") or [])[:4],
                max_string=70,
                max_list_items=3,
                max_dict_items=5,
            ),
        },
        "script_blueprint": {
            "hook_line_candidates": [sanitize_text(str(value), max_length=90) for value in list(script.get("hook_line_candidates") or [])[:3]],
            "beat_script_outline": _shrink_payload(
                list(script.get("beat_script_outline") or [])[:5],
                max_string=80,
                max_list_items=3,
                max_dict_items=5,
            ),
            "cta_variants": [sanitize_text(str(value), max_length=80) for value in list(script.get("cta_variants") or [])[:4]],
            "message_ladder": _shrink_payload(
                script.get("message_ladder"),
                max_string=70,
                max_list_items=4,
                max_dict_items=5,
            ),
            "subtitle_keywords": [sanitize_text(str(value), max_length=40) for value in list(script.get("subtitle_keywords") or [])[:6]],
        },
    }


def _compact_generation_feedback(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload

    quality_review = dict(payload.get("generation_quality_review") or {})
    selected_variant_summary = dict(payload.get("selected_variant_summary") or {})
    variant_scorecard = list(payload.get("variant_scorecard") or payload.get("variant_scorecards") or [])

    # If payload is already summarized, normalize and return a compact copy.
    if any(key in payload for key in ("reviewer_verdict", "corrective_actions", "risk_flags", "selected_variant_focus")):
        return {
            "reviewer_verdict": sanitize_text(str(payload.get("reviewer_verdict", "")), max_length=70),
            "corrective_actions": [sanitize_text(str(item), max_length=50) for item in list(payload.get("corrective_actions") or [])[:2]],
            "risk_flags": [sanitize_text(str(item), max_length=40) for item in list(payload.get("risk_flags") or [])[:2]],
            "selected_variant_focus": sanitize_text(str(payload.get("selected_variant_focus", "")), max_length=50),
            "variant_scorecard": _shrink_payload(list(payload.get("variant_scorecard") or [])[:1], max_string=36, max_list_items=1, max_dict_items=4),
        }

    condensed_scorecard = []
    for item in variant_scorecard[:1]:
        if not isinstance(item, dict):
            continue
        condensed_scorecard.append({
            "variant_id": item.get("variant_id"),
            "overall_score": item.get("overall_score"),
            "approved": bool(item.get("approved", False)),
            "verdict": sanitize_text(str(item.get("verdict", "")), max_length=36),
            "focus": sanitize_text(str(item.get("focus", "")), max_length=30),
        })

    return {
        "reviewer_verdict": sanitize_text(str(quality_review.get("verdict", "") or payload.get("verdict", "")), max_length=70),
        "corrective_actions": [
            sanitize_text(str(item), max_length=50)
            for item in list(quality_review.get("corrective_actions") or payload.get("corrective_actions") or [])[:2]
        ],
        "risk_flags": [
            sanitize_text(str(item), max_length=40)
            for item in list(quality_review.get("risk_flags") or payload.get("risk_flags") or [])[:2]
        ],
        "selected_variant_focus": sanitize_text(
            str(selected_variant_summary.get("focus", "") or payload.get("selected_variant_focus", "")),
            max_length=50,
        ),
        "variant_scorecard": condensed_scorecard,
    }


def _compact_critic(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload
    critic_bundle = dict(payload.get("critic_bundle") or {})
    compacted_bundle: dict[str, Any] = {}
    for key, value in list(critic_bundle.items())[:8]:
        if not isinstance(value, dict):
            continue
        compacted_bundle[key] = {
            "summary": sanitize_text(str(value.get("summary", "")), max_length=180),
            "approval_blockers": [sanitize_text(str(item), max_length=100) for item in list(value.get("approval_blockers") or [])[:4]],
            "scores": {
                inner_key: inner_value
                for inner_key, inner_value in list(value.items())
                if isinstance(inner_value, (int, float))
            },
        }
    critic_arbitration = dict(payload.get("critic_arbitration") or {})
    return {
        "quality_scores": payload.get("quality_scores") or {},
        "approval_blockers": [sanitize_text(str(item), max_length=120) for item in list(payload.get("approval_blockers") or [])[:8]],
        "proposed_summary": sanitize_text(str(payload.get("proposed_summary", "")), max_length=260),
        "critic_bundle": compacted_bundle,
        "critic_arbitration": {
            "summary": sanitize_text(str(critic_arbitration.get("summary", "")), max_length=220),
            "approval_blockers": [sanitize_text(str(item), max_length=100) for item in list(critic_arbitration.get("approval_blockers") or [])[:6]],
            "execution_must_haves": [sanitize_text(str(item), max_length=100) for item in list(critic_arbitration.get("execution_must_haves") or [])[:6]],
            "risk_watchouts": [sanitize_text(str(item), max_length=100) for item in list(critic_arbitration.get("risk_watchouts") or [])[:6]],
        },
    }


__all__ = ["budgeted_json_dump", "estimate_json_size"]
