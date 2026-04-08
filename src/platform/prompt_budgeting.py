from __future__ import annotations

import json
import logging
from typing import Any

from src.agent.sanitized_context import sanitize_for_llm, sanitize_text

logger = logging.getLogger("BukaePromptBudget")


_SECTION_CHAR_BUDGETS: dict[str, dict[str, int]] = {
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
        "candidate_angles_dump": 1800,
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
        "candidate_angles_dump": 1600,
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
        "blueprint_dump": 2600,
        "critic_dump": 2200,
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
        "blueprint_dump": 2600,
        "critic_dump": 2200,
        "product_facts_dump": 1200,
        "deep_dive_dump": 1400,
        "latest_generation_feedback_dump": 900,
        "revision_focus_dump": 700,
    },
    "planning_quality_critic": {
        "reference_dimension_cards_dump": 1400,
        "selection_policy_dump": 1200,
        "candidate_angles_dump": 1400,
        "winning_angle_dump": 900,
        "brief_review_dump": 1200,
        "blueprint_dump": 2600,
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
    max_chars = (
        _SECTION_CHAR_BUDGETS.get(prompt_name, {}).get(section_name)
        or 1600
    )
    sanitized = sanitize_for_llm(payload)
    rendered = json.dumps(sanitized, ensure_ascii=False)
    if len(rendered) <= max_chars:
        return rendered

    shrink_steps = (
        {"max_string": 600, "max_list_items": 8, "max_dict_items": 16},
        {"max_string": 360, "max_list_items": 6, "max_dict_items": 12},
        {"max_string": 220, "max_list_items": 4, "max_dict_items": 8},
        {"max_string": 140, "max_list_items": 3, "max_dict_items": 6},
    )

    for step in shrink_steps:
        candidate_payload = _shrink_payload(
            sanitized,
            max_string=step["max_string"],
            max_list_items=step["max_list_items"],
            max_dict_items=step["max_dict_items"],
        )
        candidate_rendered = json.dumps(candidate_payload, ensure_ascii=False)
        if len(candidate_rendered) <= max_chars:
            logger.info(
                f"[PromptBudget] shrink applied: prompt={prompt_name} section={section_name} "
                f"from={len(rendered)} to={len(candidate_rendered)} budget={max_chars}"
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


__all__ = ["budgeted_json_dump", "estimate_json_size"]
