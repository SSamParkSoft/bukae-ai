# Prompt Bundle Layout

Prompt files are grouped by runtime stage and ownership. `GeminiClient.load_prompt(prompt_name)` resolves YAML files recursively by filename, so every prompt filename must be globally unique under this directory.

## Directories

- `planning/categories/<category_slug>/`
  - Category-specific planning prompts.
  - Use this when wording, required context, slot evaluation, or follow-up behavior depends on a product category.
  - Example: `planning/categories/product_promotion/product_promotion_slot_readiness_evaluator_prompt.yaml`.
  - PT1/PT2 question-generation prompts were retired; category registry now resolves readiness only.

- `planning/shared/`
  - Planning prompts that are intentionally category-agnostic.
  - `planning/shared/heavy/` contains the opt-in heavy planning chain.

- `generation/shared/`
  - Generation prompts that consume the normalized category/profile context and work across categories.

- `generation/categories/<category_slug>/`
  - Reserved for future generation prompts that need category-specific scripts or filming-guide behavior.

## Category Slugs

Category slugs must match the prompt variant keys returned by `src/domain/category_profiles.py`.
The Spring canonical category remains one of the eight frontend categories, while prompt variants stay lower snake case for filenames.

Current examples:

- `PRODUCT_PROMOTION` -> `product_promotion`
- `INFORMATION` -> `information`
- `REVIEW` -> `review`
- `TUTORIAL` -> `tutorial`
- `VLOG` -> `daily_vlog`
- `SELF_NARRATIVE` -> `self_narrative`
- `CHALLENGE_MEME` -> `challenge_meme`
- `INTERVIEW_TALK` -> `interview_talk`

## Rules

- Category-specific prompts must include the category slug in the filename.
- Shared prompts must not contain product-promotion-only assumptions in the system instruction.
- Do not add YAML files directly under `src/agent/prompts/`.
- Do not add fallback prompts that synthesize user-visible analysis, planning, or generation output when structured LLM output fails.
