# Prompt Bundle Category Structure Plan

Status: implemented
Date: 2026-05-09
Scope: `src/agent/prompts`, prompt registry, prompt loader compatibility

## Problem

Prompt files were grouped only by broad runtime area. That made the current PRODUCT_PROMOTION prompts look like generic planning prompts, even though their wording, slots, readiness policy, and follow-up behavior are category-specific.

This becomes unclear when adding the eight supported frontend categories: PRODUCT_PROMOTION, INFORMATION, REVIEW, TUTORIAL, VLOG, SELF_NARRATIVE, CHALLENGE_MEME, and INTERVIEW_TALK.

## Decision

Prompt ownership is now represented by both runtime stage and category scope.

```text
src/agent/prompts/
  planning/
    categories/
      product_promotion/
        product_promotion_pt1_fast_question_prompt.yaml
        product_promotion_pt1_text_field_classifier_prompt.yaml
        product_promotion_pt2_micro_question_rewrite_prompt.yaml
        product_promotion_slot_readiness_evaluator_prompt.yaml
      information/
      tutorial/
      review/
      daily_vlog/
      self_narrative/
      challenge_meme/
      interview_talk/
    shared/
      heavy/
        planning_reference_forensics_prompt.yaml
        planning_selection_policy_prompt.yaml
        planning_angle_explorer_prompt.yaml
        planning_angle_judge_prompt.yaml
        planning_blueprint_prompt.yaml
        planning_quality_critic_prompt.yaml
        planning_execution_polish_prompt.yaml
        planning_repair_prompt.yaml
        planning_clarifying_question_prompt.yaml
  generation/
    shared/
      generation_filming_guide_prompt.yaml
```

## Category-Specific Rule

Use `planning/categories/<category_slug>/` when the prompt behavior depends on category-specific concepts.

Examples:

- PRODUCT_PROMOTION needs 홍보 대상, 전환 행동, 증명 소재, CTA 판단.
- INFORMATION needs 정보 구조, 난이도, 저장 가치, 근거 판단.
- TUTORIAL needs 완성 목표, 준비물, 단계, 실패 방지 판단.
- REVIEW would need 사용 경험, 장단점 균형, 신뢰 근거, 추천/비추천 기준.

The current PRODUCT_PROMOTION prompts are category-specific because they ask and evaluate 홍보 대상, 전환형 증명, CTA, 그리고 대상별 form label.

## Shared Rule

Use `planning/shared/` or `generation/shared/` when the prompt consumes normalized category context and does not hard-code one category's slots.

The current generation filming-guide prompt stays under `generation/shared/` because it receives category/profile context and can generate a filming guide from the normalized planning artifacts.

If generation later needs category-specific behavior, add:

```text
src/agent/prompts/generation/categories/<category_slug>/
```

## Loader Compatibility

Runtime code still calls prompts by `prompt_name`, not by path. `GeminiClient.load_prompt(prompt_name)` recursively resolves YAML files under `src/agent/prompts`.

This preserves existing call sites while allowing prompt files to be organized by ownership.

## Guardrails

- Prompt filenames must be globally unique.
- Category-specific prompt filenames must include the category slug.
- No YAML prompt should live directly under `src/agent/prompts/`.
- Do not create rule-based fallback prompts for user-visible analysis, planning, or generation output.
- If a prompt is moved, update `docs/quality/prompt-registry.md` and the layout tests.

## Validation

The structure is covered by `tests/test_prompt_bundle_layout.py`.
