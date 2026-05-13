# PT1 Missing Slot Repair Category Hardening Plan

Status: superseded by `docs/plans/active/2026-05-12-runtime-hardening-backlog.md`
Owner: AI / Temporal worker
Frontend scope: read-only. Do not edit `bukae_client` in this rollout.
Related plan: `docs/plans/superseded/2026-05-12-pt1-readiness-llm-contract-hardening.md`

## 1. Incident Summary

Implementation note:

- Shared non-product PT1 missing-slot repair prompt added.
- Prompt registry now resolves `pt1_missing_slot_repair` for all eight variants.
- Non-product fast PT1 prompts now include `target_slots` in prompt context and explicit one-question-per-target-slot rules.
- Local regression tests passed for prompt bundle layout, PT1 question generation, and failure classification.
- Local validation passed:
  - `./venv/bin/python scripts/check_agent_docs.py`
  - `./venv/bin/python -m unittest tests.test_prompt_bundle_layout tests.test_pt1_question_engine tests.test_failure_classification tests.test_category_readiness_prompt_quality tests.test_runtime_entrypoints`
  - `./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_planning_llm_engine`

Production failure:

```text
FastPT1 question generation omitted target slots: core_subject, target_audience, cta_goal
KeyError: 'No prompt registered for category_variant=information purpose=pt1_missing_slot_repair'
FastPt1QuestionGenerationError: PT1 question generation omitted target slots after retry: core_subject, target_audience, cta_goal
```

Observed category:

```text
category=INFORMATION
prompt=information_pt1_fast_question_prompt
missing_target_slots=core_subject,target_audience,cta_goal
```

The readiness stage recovered through `slot_readiness_repair_prompt`.
The failure happened later in PT1 question generation.

## 2. Root Cause

The failure is not a Gemini malformed JSON issue and not a token-limit issue.
It is a PT1 retry design gap.

Current flow:

1. `build_fast_pt1_question_result()` resolves category context.
2. `information_pt1_text_field_classifier_prompt` runs successfully.
3. `information_slot_readiness_evaluator_prompt` runs.
4. If readiness output is malformed, `slot_readiness_repair_prompt` can repair it.
5. `information_pt1_fast_question_prompt` runs.
6. The LLM returns valid JSON, but omits some required `target_slots`.
7. `generate_pt1_questions_once()` tries `_repair_missing_llm_questions()`.
8. `_repair_missing_llm_questions()` requests `purpose="pt1_missing_slot_repair"`.
9. `prompt_registry.py` only registers `pt1_missing_slot_repair` for `product_promotion`.
10. `resolve_category_prompt_name()` raises `KeyError` for `information`.

Code evidence:

```text
src/platform/planning/pt1_question_engine.py
- generate_pt1_questions_once()
- _repair_missing_llm_questions()

src/agent/prompt_registry.py
- CategoryPromptPurpose includes pt1_missing_slot_repair
- only product_promotion maps pt1_missing_slot_repair

src/agent/prompts/planning/categories/product_promotion/
- product_promotion_pt1_missing_slot_repair_prompt.yaml exists

src/agent/prompts/planning/categories/information/
- information_pt1_missing_slot_repair_prompt.yaml does not exist
```

Test evidence:

```text
tests/test_prompt_bundle_layout.py
- currently expects pt1_missing_slot_repair only for product_promotion

tests/test_pt1_question_engine.py
- product_promotion retry path is covered
- non-product retry path is not covered
```

## 3. Impact

Any non-product category can fail the same way when `*_pt1_fast_question_prompt` omits one or more target slots.

Affected variants:

- `information`
- `review`
- `tutorial`
- `daily_vlog`
- `self_narrative`
- `challenge_meme`
- `interview_talk`

Unaffected only when:

- first PT1 fast question call returns every target slot, or
- category is `product_promotion`.

This is why earlier readiness smoke can pass while real intake still fails.
The smoke validated readiness cards, not PT1 missing-slot repair.

## 4. Product / UX Policy

The user must receive selectable PT1 questions.

Rules:

- Do not return blank free-text questions.
- Do not generate Python template fallback questions.
- Do not ask the user to write scripts, copy, or camera directions.
- If a target slot is missing, the LLM must repair by generating exactly one question for that slot.
- If repair also fails, activity should fail explicitly with `planning_pt1_failed`, not `unknown`.

## 5. Design Decision

Use a shared category-aware PT1 missing-slot repair prompt, not seven copied prompt files.

Chosen design:

```text
src/agent/prompts/planning/shared/pt1_missing_slot_repair_prompt.yaml
```

Then update the registry to route `pt1_missing_slot_repair` to the shared prompt for all variants.

Reason:

- Repair behavior is structurally identical across categories.
- The prompt can receive `category_profile`, `user_intake`, `slot_state`, `benchmark_compact`, and `missing_target_slots`.
- Duplicating seven YAML files creates drift risk.
- Existing `slot_readiness_repair_prompt` already proves shared repair prompts are acceptable for contract repair.

Important distinction:

- This is not a low-quality fallback.
- It is an LLM repair call with category context and the same structured JSON schema.
- Python still only validates structure and required slots.

## 6. Target Architecture

### Current

```text
category prompt registry
  product_promotion
    pt1_fast_question
    pt1_missing_slot_repair
  information
    pt1_fast_question
    no repair prompt
```

### Target

```text
category prompt registry
  product_promotion
    pt1_fast_question
    pt1_missing_slot_repair -> product-specific or shared
  information
    pt1_fast_question
    pt1_missing_slot_repair -> shared_pt1_missing_slot_repair
  review
    pt1_fast_question
    pt1_missing_slot_repair -> shared_pt1_missing_slot_repair
  ...
```

Preferred implementation:

- Keep `product_promotion_pt1_missing_slot_repair_prompt` if its quality is better and tests depend on the exact prompt name.
- Register the shared prompt for the seven non-product variants.
- Optionally migrate product promotion to the shared prompt in a later cleanup once parity is proven.

This minimizes risk.

## 7. Implementation Plan

### Phase 1. Add Shared Repair Prompt

Add:

```text
src/agent/prompts/planning/shared/pt1_missing_slot_repair_prompt.yaml
```

Prompt requirements:

- Accept:
  - `category_profile_dump`
  - `missing_target_slots_dump`
  - `generated_slots_dump`
  - `user_intake_dump`
  - `slot_state_dump`
  - `benchmark_compact_dump`
- Generate exactly one question per missing target slot.
- Use only slots in `missing_target_slots`.
- Do not regenerate `already_generated_slots`.
- Preserve shared frontend slot namespace:
  - `core_subject`
  - `target_audience`
  - `hook_point`
  - `story_direction`
  - `core_message`
  - `target_reaction`
  - `proof_source`
  - `cta_goal`
  - `production_constraints`
- For `core_subject`, allow `response_type=form` when category needs multiple facts.
- For non-`core_subject`, prefer `response_type=single_select_with_custom`.
- Include 3 to 5 selectable options when using options.
- Include:
  - `reference_insight`
  - `question_axis`
  - `reference_application`
  - `reason_why_asked`
- Use category-specific language through `category_profile`, not product-promotion wording.
- Return JSON only.

Question wording policy:

```text
이 레퍼런스의 성공 구조는 ...입니다.
이걸 [사용자 아이디어/주제]에 적용하려면 ...
```

### Phase 2. Update Prompt Registry

Edit:

```text
src/agent/prompt_registry.py
```

Add:

```python
"pt1_missing_slot_repair": "pt1_missing_slot_repair_prompt"
```

for:

- `information`
- `tutorial`
- `review`
- `daily_vlog`
- `self_narrative`
- `challenge_meme`
- `interview_talk`

Do not change frontend category values.
Do not change prompt variant names.

### Phase 3. Pass Category Profile Into Repair Prompt

Edit:

```text
src/platform/planning/pt1_question_engine.py
```

Current `_repair_missing_llm_questions()` prompt input does not include `category_profile`.

Add:

```python
profile_dump=_json_dump(category_context["profile"])
```

to the prompt format context.

Also update the shared prompt template to use this profile.

### Phase 4. Tighten Fast PT1 Prompt Contract

Update all category `*_pt1_fast_question_prompt.yaml` prompts:

```text
src/agent/prompts/planning/categories/*/*_pt1_fast_question_prompt.yaml
```

Add a compact common rule:

```text
[target_slots 절대 규칙]
- target_slots가 비어 있지 않으면 questions 길이는 target_slots 길이와 같아야 한다.
- target_slots의 각 slot마다 정확히 1개 질문을 만든다.
- target_slots에 없는 slot 질문은 만들지 않는다.
- 이미 정보가 있어 보여도 target_slots에 있으면 질문을 만든다.
- 질문을 병합하거나 다른 slot으로 대체하지 않는다.
```

Rationale:

- Repair should be rare.
- First-pass prompt should stop omitting target slots.

### Phase 5. Improve Error Surface

Edit failure classification if needed:

```text
src/platform/workflows/failure_classification.py
src/platform/activities/planning_activities.py
```

Goal:

- `FastPt1QuestionGenerationError` should classify as `planning_pt1_failed`.
- Registry `KeyError` should not escape as `unknown` after this fix.
- If a future prompt registration bug happens, logs should say missing prompt registry entry clearly.

Expected final failure:

```text
failure_category=planning_pt1_failed
summary=PT1 질문 생성 중 오류가 발생했습니다.
```

Not:

```text
failure_category=unknown
summary=unknown:ActivityError:Activity task failed
```

### Phase 6. Regression Tests

Update:

```text
tests/test_prompt_bundle_layout.py
```

Add assertions:

- All eight variants have `pt1_missing_slot_repair`.
- All registered prompt names resolve to existing YAML files.
- Non-product variants resolve repair prompt to shared prompt.
- Product promotion keeps its existing prompt, unless deliberately migrated.

Update:

```text
tests/test_pt1_question_engine.py
```

Add tests:

1. `INFORMATION` first pass omits `core_subject`, `target_audience`, `cta_goal`.
2. Retry uses `pt1_missing_slot_repair_prompt`.
3. Final normalized questions include all missing target slots.
4. Repair prompt receives `category_profile`.
5. If repair omits a slot, engine raises `FastPt1QuestionGenerationError`.
6. No Python-generated fallback questions appear.

Suggested test shape:

```python
async_mock = AsyncMock(side_effect=[
    {"questions": [{"slot_key": "proof_source", ...}]},
    {"questions": [
        {"slot_key": "core_subject", ...},
        {"slot_key": "target_audience", ...},
        {"slot_key": "cta_goal", ...},
    ]},
])
```

Update:

```text
tests/test_category_readiness_prompt_quality.py
```

Only if adding shared PT1 prompt quality checks there is natural.
Otherwise keep PT1 repair checks in `test_prompt_bundle_layout.py`.

### Phase 7. Smoke Test

Add or extend smoke script:

```text
scripts/run_category_readiness_smoke.py
```

or add a new script:

```text
scripts/run_category_pt1_smoke.py
```

Recommended new script:

- Run `build_fast_pt1_question_result()` for all eight categories.
- Use fixture intake with intentionally incomplete slots.
- Assert:
  - no `KeyError`
  - `clarifyingQuestions` is non-empty
  - missing target slots are covered
  - question cards are selectable or valid form cards
  - output includes category profile

GPU command:

```bash
cd /home/bukae/bukae-ai
/home/bukae/miniconda3/envs/bukae-ai/bin/python scripts/run_category_pt1_smoke.py --categories all --max-attempts 2
```

### Phase 8. Documentation

Update:

```text
docs/product/planning-pt1-question-inventory.md
docs/quality/prompt-registry.md
docs/plans/superseded/2026-05-12-pt1-readiness-llm-contract-hardening.md
```

Document:

- `pt1_missing_slot_repair` is now a shared repair prompt for non-product categories.
- PT1 first pass and repair both preserve shared frontend DTO shape.
- Repair is LLM-led and not a Python fallback.
- Category semantics come from `category_profile`.

## 8. Acceptance Criteria

Code-level:

- `resolve_category_prompt_name("INFORMATION", "pt1_missing_slot_repair", raw_variant="information")` succeeds.
- Same for all seven non-product variants.
- Product promotion still resolves.
- `GeminiClient.load_prompt()` finds the shared prompt file.

Runtime-level:

- INFORMATION intake no longer fails with `KeyError`.
- If first-pass PT1 omits target slots, repair call runs.
- If repair succeeds, project proceeds to `WAITING_FOR_USER`.
- If repair fails, project fails as `planning_pt1_failed`, not `unknown`.

Quality-level:

- Repaired questions use category-specific language.
- Repaired questions use reference-to-user phrasing.
- Repaired questions are selectable by default.
- No category asks users to write scripts or camera directions as required answers.

Validation:

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_prompt_bundle_layout tests.test_pt1_question_engine
./venv/bin/python -m unittest tests.test_category_readiness_prompt_quality tests.test_runtime_entrypoints
```

GPU validation:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python scripts/check_agent_docs.py'
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python -m unittest tests.test_prompt_bundle_layout tests.test_pt1_question_engine'
```

## 9. Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Shared repair prompt becomes too generic | Category questions feel bland | Require `category_profile_dump` and category-specific wording checks |
| Product promotion behavior regresses | Existing main flow breaks | Keep product-specific repair prompt for now |
| First-pass prompts still omit target slots often | Higher latency and cost | Add strict target_slots rules to all fast prompts |
| Repair prompt outputs wrong slot names | Missing slots still fail | Normalize only allowed target slots and test omission failure |
| Unknown failure category remains | Frontend gets vague failure | Add failure classification coverage |

## 10. Recommended Sequence

1. Add shared prompt.
2. Register non-product variants.
3. Pass `profile_dump` into repair call.
4. Add prompt registry tests.
5. Add INFORMATION retry regression test.
6. Tighten all fast PT1 prompts.
7. Run local tests.
8. Push to GPU and run PT1 smoke.
9. Update docs with final evidence.

## 11. Non-Goals

- Do not redesign PT1 slot taxonomy in this rollout.
- Do not remove product-promotion-specific repair prompt yet.
- Do not add Python semantic question fallback.
- Do not modify frontend code.
- Do not change API DTO shape.
