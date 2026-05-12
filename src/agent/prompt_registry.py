from __future__ import annotations

from typing import Literal

from src.domain.category_profiles import category_variant_profile

CategoryPromptPurpose = Literal[
    "pt1_text_field_classifier",
    "slot_readiness_evaluator",
    "pt1_fast_question",
    "pt1_missing_slot_repair",
    "pt2_micro_question_rewrite",
]

_CATEGORY_PROMPTS_BY_VARIANT: dict[str, dict[CategoryPromptPurpose, str]] = {
    "product_promotion": {
        "pt1_text_field_classifier": "product_promotion_pt1_text_field_classifier_prompt",
        "slot_readiness_evaluator": "product_promotion_slot_readiness_evaluator_prompt",
        "pt1_fast_question": "product_promotion_pt1_fast_question_prompt",
        "pt1_missing_slot_repair": "product_promotion_pt1_missing_slot_repair_prompt",
        "pt2_micro_question_rewrite": "product_promotion_pt2_micro_question_rewrite_prompt",
    },
    "information": {
        "pt1_text_field_classifier": "information_pt1_text_field_classifier_prompt",
        "slot_readiness_evaluator": "information_slot_readiness_evaluator_prompt",
        "pt1_fast_question": "information_pt1_fast_question_prompt",
        "pt1_missing_slot_repair": "pt1_missing_slot_repair_prompt",
        "pt2_micro_question_rewrite": "information_pt2_micro_question_rewrite_prompt",
    },
    "tutorial": {
        "pt1_text_field_classifier": "tutorial_pt1_text_field_classifier_prompt",
        "slot_readiness_evaluator": "tutorial_slot_readiness_evaluator_prompt",
        "pt1_fast_question": "tutorial_pt1_fast_question_prompt",
        "pt1_missing_slot_repair": "pt1_missing_slot_repair_prompt",
        "pt2_micro_question_rewrite": "tutorial_pt2_micro_question_rewrite_prompt",
    },
    "review": {
        "pt1_text_field_classifier": "review_pt1_text_field_classifier_prompt",
        "slot_readiness_evaluator": "review_slot_readiness_evaluator_prompt",
        "pt1_fast_question": "review_pt1_fast_question_prompt",
        "pt1_missing_slot_repair": "pt1_missing_slot_repair_prompt",
        "pt2_micro_question_rewrite": "review_pt2_micro_question_rewrite_prompt",
    },
    "daily_vlog": {
        "pt1_text_field_classifier": "daily_vlog_pt1_text_field_classifier_prompt",
        "slot_readiness_evaluator": "daily_vlog_slot_readiness_evaluator_prompt",
        "pt1_fast_question": "daily_vlog_pt1_fast_question_prompt",
        "pt1_missing_slot_repair": "pt1_missing_slot_repair_prompt",
        "pt2_micro_question_rewrite": "daily_vlog_pt2_micro_question_rewrite_prompt",
    },
    "self_narrative": {
        "pt1_text_field_classifier": "self_narrative_pt1_text_field_classifier_prompt",
        "slot_readiness_evaluator": "self_narrative_slot_readiness_evaluator_prompt",
        "pt1_fast_question": "self_narrative_pt1_fast_question_prompt",
        "pt1_missing_slot_repair": "pt1_missing_slot_repair_prompt",
        "pt2_micro_question_rewrite": "self_narrative_pt2_micro_question_rewrite_prompt",
    },
    "challenge_meme": {
        "pt1_text_field_classifier": "challenge_meme_pt1_text_field_classifier_prompt",
        "slot_readiness_evaluator": "challenge_meme_slot_readiness_evaluator_prompt",
        "pt1_fast_question": "challenge_meme_pt1_fast_question_prompt",
        "pt1_missing_slot_repair": "pt1_missing_slot_repair_prompt",
        "pt2_micro_question_rewrite": "challenge_meme_pt2_micro_question_rewrite_prompt",
    },
    "interview_talk": {
        "pt1_text_field_classifier": "interview_talk_pt1_text_field_classifier_prompt",
        "slot_readiness_evaluator": "interview_talk_slot_readiness_evaluator_prompt",
        "pt1_fast_question": "interview_talk_pt1_fast_question_prompt",
        "pt1_missing_slot_repair": "pt1_missing_slot_repair_prompt",
        "pt2_micro_question_rewrite": "interview_talk_pt2_micro_question_rewrite_prompt",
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
