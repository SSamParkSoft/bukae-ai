# Server Category Rollout Plan

Status: superseded by `docs/plans/active/2026-05-12-runtime-hardening-backlog.md`
Owner: AI / Temporal server
Frontend scope: read-only. `bukae_client` is locked to `product-promo` for current testing and must not be edited in this rollout.

## 1. Goal

Make the server ready for all eight planning setup categories currently defined by the frontend, while preserving the existing Product Promotion flow.

The immediate production behavior remains:

- Frontend only enables `product-promo`.
- Spring can submit one of the eight canonical category values.
- Python Temporal worker must resolve the same category into the matching planning prompt bundle.

The rollout prepares the server so the other frontend categories can be opened later by changing only the category value sent from the frontend/Spring path.

## 2. Category Inventory

Source observed: `bukae_client/apps/bukae_analyze/app/(shell)/planning-setup/_components/CategoryQuestion.tsx`

| Frontend value | UI label | Current UI status | Spring/Python canonical category | Prompt variant |
| --- | --- | --- | --- | --- |
| `product-promo` | 상품 홍보형 | enabled | `PRODUCT_PROMOTION` | `product_promotion` |
| `information` | 정보 전달형 | disabled | `INFORMATION` | `information` |
| `review` | 후기/리뷰형 | disabled | `REVIEW` | `review` |
| `vlog` | 브이로그형 | disabled | `VLOG` | `daily_vlog` |
| `self-narrative` | 자기서사형 | disabled | `SELF_NARRATIVE` | `self_narrative` |
| `challenge-meme` | 챌린지/밈 활용형 | disabled | `CHALLENGE_MEME` | `challenge_meme` |
| `interview-talk` | 인터뷰/토크형 | disabled | `INTERVIEW_TALK` | `interview_talk` |
| `tutorial` | 튜토리얼형 | disabled | `TUTORIAL` | `tutorial` |

Important server decision:

- Legacy broad categories are removed from the active contract.
- `INFORMATION` and `TUTORIAL` are separate canonical categories.
- `SELF_NARRATIVE` and `INTERVIEW_TALK` are separate canonical categories.
- Prompt variant still exists because filenames and prompt bundle directories use lower snake case.

## 3. Non-Goals

- Do not modify `bukae_client`.
- Do not infer category from arbitrary user text.
- Do not introduce rule-based content classification fallback for user-facing planning quality.
- Do not silently generate low-quality fallback PT1/PT2 questions when structured LLM output is malformed.

## 4. Current Server Shape

Relevant files:

- `src/domain/category_profiles.py`
  - Defines the eight canonical categories, labels, required slots, priority slots, QA focus, frontend keys, and prompt variants.
- `src/platform/planning/category_context.py`
  - Extracts category and optional variant keys from Temporal context payloads.
- `src/agent/prompt_registry.py`
  - Resolves planning prompts by category variant.
- `src/platform/planning/pt1_question_engine.py`
  - Uses the resolved prompt variant for PT1 text classifier and PT1 question generation.
- `src/platform/planning/slot_readiness.py`
  - Uses the resolved prompt variant for readiness evaluation.
- `src/platform/planning/pt2_question_rewriter.py`
  - Uses the resolved prompt variant for PT2 micro-question rewrite.
- `src/platform/generation/generation_llm_guide.py`
  - Uses a shared generation prompt that consumes normalized category/profile context.

## 5. Target Architecture

### 5.1 Category Identity Layers

Use two aligned server identities plus one filename-level prompt key.

| Layer | Example | Purpose |
| --- | --- | --- |
| Frontend key | `interview-talk` | Exact UI option selected by user |
| Canonical category | `INTERVIEW_TALK` | Spring/Python state, analytics, workflow context |
| Prompt variant | `interview_talk` | AI prompt bundle selection and prompt filenames |

### 5.2 Variant Resolution

Python resolves category context in this order:

1. Explicit variant-like payload field:
   - `categoryVariant`
   - `frontendCategoryKey`
   - `planningCategoryKey`
   - `videoCategory`
   - `categoryKey`
2. Canonical category:
   - `PRODUCT_PROMOTION` -> `product_promotion`
   - `INFORMATION` -> `information`
   - `TUTORIAL` -> `tutorial`
   - `VLOG` -> `daily_vlog`
   - `SELF_NARRATIVE` -> `self_narrative`
   - `CHALLENGE_MEME` -> `challenge_meme`
   - `INTERVIEW_TALK` -> `interview_talk`
3. Default only when category data is empty:
   - `product_promotion`

This avoids guessing from arbitrary text while keeping the current Product Promotion MVP stable.

### 5.3 Prompt Bundle Layout

```text
src/agent/prompts/planning/categories/product_promotion/
src/agent/prompts/planning/categories/information/
src/agent/prompts/planning/categories/tutorial/
src/agent/prompts/planning/categories/review/
src/agent/prompts/planning/categories/daily_vlog/
src/agent/prompts/planning/categories/self_narrative/
src/agent/prompts/planning/categories/challenge_meme/
src/agent/prompts/planning/categories/interview_talk/
```

Each variant owns four planning prompt purposes:

- `pt1_text_field_classifier`
- `slot_readiness_evaluator`
- `pt1_fast_question`
- `pt2_micro_question_rewrite`

Generation remains shared for now:

```text
src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml
```

## 6. Category Prompt Philosophy

Each category differs by planning intent, not keyword matching.

| Variant | PT1 should collect | PT2 should clarify |
| --- | --- | --- |
| `product_promotion` | target to promote, audience, hook, proof, message, reaction, CTA | weak proof, vague target, weak CTA, missing visual evidence |
| `information` | topic, target knowledge level, promise, structure, evidence/source, takeaway, CTA | unclear claim, missing audience level, unsupported information |
| `tutorial` | target outcome, prerequisites, steps, tools/materials, failure points, proof of completion, CTA | vague steps, missing before/after, missing constraints |
| `review` | reviewed target, usage context, criteria, pros/cons, evidence, verdict, CTA | missing real-use proof, one-sided evaluation, unclear recommendation |
| `daily_vlog` | day/event theme, emotional arc, key moments, persona/tone, visual rhythm, takeaway | weak story arc, missing moment, unclear emotional payoff |
| `self_narrative` | personal premise, conflict, turning point, lesson, audience resonance, CTA | generic lesson, missing concrete episode, unclear transformation |
| `challenge_meme` | trend/meme format, twist, participation hook, rhythm, payoff, CTA | unclear trend grammar, weak twist, no participatory action |
| `interview_talk` | guest/topic, key tension, question arc, strongest quote, audience takeaway, CTA | weak question sequence, no quote moment, unclear insight |

## 7. Implementation Status

### Completed

- Spring category enum now uses the same eight category values.
- Spring intake payload now forwards category metadata:
  - `category`
  - `frontendCategoryKey`
  - `frontend_category_key`
  - `categoryVariant`
  - `category_variant`
- Python prompt bundles exist for all eight variants.
- Python prompt registry resolves all four planning prompt purposes for every variant.
- Python category profile now uses the same eight canonical categories as Spring.
- Product Promotion remains the default only when category data is empty.
- Frontend code remains untouched.

### In Progress

- Category-specific smoke coverage for non-product categories.
- Live Temporal smoke after deployment.

## 8. Validation

Minimum local validation:

```bash
./venv/bin/python -m py_compile src/domain/category_profiles.py src/platform/planning/category_context.py src/agent/prompt_registry.py
./venv/bin/python -m unittest tests.test_category_profiles tests.test_prompt_bundle_layout tests.test_llm_client
```

Recommended extended validation:

```bash
./venv/bin/python -m unittest tests.test_planning_llm_engine tests.test_planning_runtime_bridge
./venv/bin/python scripts/check_agent_docs.py
```

Server foundation confidence was refreshed on 2026-05-12:

- GPU unit/regression suite passed:
  - `scripts/check_agent_docs.py`
  - `python -m unittest tests.test_category_profiles tests.test_prompt_bundle_layout tests.test_category_readiness_prompt_quality tests.test_pt1_question_engine tests.test_planning_llm_engine tests.test_planning_runtime_bridge tests.test_runtime_entrypoints tests.test_llm_client tests.test_prompt_budgeting`
- GPU live readiness smoke passed for all eight canonical categories:
  - `scripts/run_category_readiness_smoke.py --categories all --out-dir temp/category_readiness_smoke/all-20260512 --max-attempts 2`

Full rollout confidence still requires deployed PT1 -> PT2 -> finalize -> generation smoke per category once Spring can submit non-product categories end to end.

## 9. Remaining Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Category prompt bundles are syntactically present but behavior quality is untested | PT1/PT2 may feel generic outside Product Promotion | Add one smoke fixture per category |
| Frontend unlock happens before Spring deployment | Category values may not reach Temporal consistently | Deploy Spring and AI worker before frontend unlock |
| Unknown category value defaults to Product Promotion in empty/legacy paths | Wrong prompt could be selected if payload is malformed | Add stricter request validation at Spring boundary |

## 10. Definition of Done

Server foundation is done when:

- Active design doc is current.
- Spring and Python use the same eight canonical categories.
- Prompt registry can resolve all eight prompt variants.
- Product Promotion tests remain green.
- Frontend remains untouched.

Full category rollout is done when:

- All eight frontend category values run PT1 -> PT2 -> finalize -> generation smoke.
- Frontend unlock only changes the selected category value, not the DTO shape.
