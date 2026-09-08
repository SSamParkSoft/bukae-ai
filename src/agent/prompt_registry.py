from __future__ import annotations

from typing import Literal

from src.domain.category_profiles import category_variant_profile

CategoryPromptPurpose = Literal["slot_readiness_evaluator"]

_CATEGORY_PROMPTS_BY_VARIANT: dict[str, dict[CategoryPromptPurpose, str]] = {
    "product_promotion": {
        "slot_readiness_evaluator": "product_promotion_slot_readiness_evaluator_prompt",
    },
    "information": {
        "slot_readiness_evaluator": "information_slot_readiness_evaluator_prompt",
    },
    "tutorial": {
        "slot_readiness_evaluator": "tutorial_slot_readiness_evaluator_prompt",
    },
    "review": {
        "slot_readiness_evaluator": "review_slot_readiness_evaluator_prompt",
    },
    "daily_vlog": {
        "slot_readiness_evaluator": "daily_vlog_slot_readiness_evaluator_prompt",
    },
    "self_narrative": {
        "slot_readiness_evaluator": "self_narrative_slot_readiness_evaluator_prompt",
    },
    "challenge_meme": {
        "slot_readiness_evaluator": "challenge_meme_slot_readiness_evaluator_prompt",
    },
    "interview_talk": {
        "slot_readiness_evaluator": "interview_talk_slot_readiness_evaluator_prompt",
    },
}


def resolve_category_prompt_name(
    raw_category: str | None,
    purpose: CategoryPromptPurpose,
    *,
    raw_variant: str | None = None,
) -> str:
    variant_profile = category_variant_profile(raw_variant, raw_category=raw_category)
    variant = variant_profile["variant"]
    prompt_by_purpose = _CATEGORY_PROMPTS_BY_VARIANT.get(variant)
    if not prompt_by_purpose or purpose not in prompt_by_purpose:
        raise KeyError(f"No prompt registered for category_variant={variant} purpose={purpose}")
    return prompt_by_purpose[purpose]


def registered_category_prompt_names() -> dict[str, dict[str, str]]:
    return {variant: dict(prompts) for variant, prompts in _CATEGORY_PROMPTS_BY_VARIANT.items()}


__all__ = [
    "CategoryPromptPurpose",
    "registered_category_prompt_names",
    "resolve_category_prompt_name",
]
