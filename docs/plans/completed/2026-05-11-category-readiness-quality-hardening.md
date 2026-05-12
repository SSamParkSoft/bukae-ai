# Category Readiness Quality Hardening Plan

Status: completed on 2026-05-12  
Owner: AI / Temporal server  
Frontend scope: read-only. Do not edit `bukae_client` in this rollout.

## Current Progress

- Stage 1 implementation completed.
- Non-product `slot_readiness_evaluator` prompts were hardened to v2-level guidance.
- Prompt quality regression tests cover shared-slot coverage and selected-answer PT2 question-card contracts.
- GPU smoke passed on 2026-05-12:
  - `scripts/check_agent_docs.py`
  - `python -m unittest tests.test_category_profiles tests.test_prompt_bundle_layout tests.test_category_readiness_prompt_quality tests.test_pt1_question_engine tests.test_planning_llm_engine tests.test_planning_runtime_bridge tests.test_runtime_entrypoints tests.test_llm_client tests.test_prompt_budgeting`
  - `scripts/run_category_readiness_smoke.py --categories high-risk --out-dir temp/category_readiness_smoke/high-risk-20260512 --max-attempts 2`
  - `scripts/run_category_readiness_smoke.py --categories all --out-dir temp/category_readiness_smoke/all-20260512 --max-attempts 2`
- Runtime note: most non-product category first attempts still omitted a full `next_question` card and were corrected by the LLM repair path. This rollout is complete because the user-facing normalized result passes, but future prompt work should reduce repair dependency.

## 1. Goal

Improve PT1/PT2 planning quality for all eight content categories without changing the frontend DTO shape or replacing the current Temporal workflow contract.

The immediate goal is not to redesign the whole slot system. The immediate goal is:

- Keep the current canonical readiness slot contract stable.
- Make each category-specific readiness prompt understand the category semantics.
- Prevent malformed `planning_readiness.next_question` output.
- Make PT1/PT2 follow-up questions feel category-specific instead of product-promotion-flavored.
- Add tests so category prompts cannot silently regress back to thin generic prompts.

## 2. Current Problem

The category layer exists, but readiness quality is uneven.

Current category support:

- `src/domain/category_profiles.py` distinguishes eight canonical categories.
- `src/agent/prompt_registry.py` resolves separate prompt bundles per category variant.
- `src/platform/planning/category_context.py` passes category and variant into PT1/PT2 prompt resolution.
- All eight categories have prompt files for:
  - `pt1_text_field_classifier`
  - `slot_readiness_evaluator`
  - `pt1_fast_question`
  - `pt2_micro_question_rewrite`

Current weakness:

- `product_promotion_slot_readiness_evaluator_prompt.yaml` is mature and detailed.
- Most non-product `slot_readiness_evaluator` prompts are still thin `v1` prompts.
- `slot_readiness.py` still uses one shared readiness slot family for every category.
- The shared runtime schema expects full `planning_readiness.next_question` cards, but several category prompts do not teach the model how to produce them.

Observed production failure:

```text
SlotReadinessEvaluationError:
planning_readiness.next_question requires slot and question
```

Root cause:

- `SELF_NARRATIVE` selected its own prompt correctly.
- The prompt returned `planning_readiness` but failed the required `next_question` card shape.
- A shared output contract has since been injected in `slot_readiness.py`, but category-specific examples are still needed for output quality.

## 3. Non-Goals

- Do not modify frontend code.
- Do not introduce rule-based semantic classification.
- Do not generate fallback planning questions when the LLM output is malformed.
- Do not switch to separate category-specific slot families in this rollout.
- Do not rename existing PT1/PT2 API fields.
- Do not migrate persisted planning payloads in this rollout.

## 4. Category Inventory

| Frontend key | Canonical category | Prompt variant | Current readiness prompt state |
| --- | --- | --- | --- |
| `product-promo` | `PRODUCT_PROMOTION` | `product_promotion` | Mature baseline |
| `information` | `INFORMATION` | `information` | Closest non-product prompt, still needs reasoning uplift |
| `review` | `REVIEW` | `review` | Thin, needs review-specific proof/verdict logic |
| `vlog` | `VLOG` | `daily_vlog` | Thin, needs emotional arc and scene-flow logic |
| `self-narrative` | `SELF_NARRATIVE` | `self_narrative` | Thin, needs conflict/turning-point/change logic |
| `challenge-meme` | `CHALLENGE_MEME` | `challenge_meme` | Weakest, needs trend grammar and participation logic |
| `interview-talk` | `INTERVIEW_TALK` | `interview_talk` | Thin, needs speaker/question-flow/insight logic |
| `tutorial` | `TUTORIAL` | `tutorial` | Thin, needs step/order/failure-prevention logic |

## 5. Current Runtime Contract

The active readiness evaluator is `src/platform/planning/slot_readiness.py`.

It currently evaluates the following shared readiness slots for every category:

```text
core_subject
target_audience
viewer_problem
main_benefit
proof_source
cta_goal
benchmark_transfer_intent
production_constraints
```

Important implication:

- These slots are named for the product-promotion foundation.
- Non-product categories must currently map their category semantics onto these shared slots.
- This is acceptable as a short-term compatibility layer.
- True category-specific slot families are a larger contract migration and should be handled separately.

Required `planning_readiness` fields:

```text
level
overall_score
concept_ready
guide_ready
finalize_ready
next_action
hard_blockers
soft_gaps
strong_slots
reason
```

Required `next_question` behavior:

- `next_action=proceed`
  - `finalize_ready=true`
  - `next_question` may be empty
- `next_action=ask_one` or `blocked`
  - `next_question` must be a complete choice card
  - It must include:
    - `slot`
    - `question`
    - `response_type=single_select_with_custom`
    - `allow_custom=true`
    - `options` with 3 to 5 items
  - `question` must follow the reference-to-user template:

```text
이 레퍼런스의 성공 구조는 {reference_success_structure}입니다.
이걸 {user_subject}에 적용하려면, {slot_specific_follow_up}?
```

## 6. Design Decision

Use a two-stage rollout.

### Stage 1: Prompt Quality Hardening

Keep the existing shared readiness slot contract.

For each non-product category:

- Add category-specific interpretation for the shared slots.
- Add scoring thresholds for what counts as `usable`, `strong`, and `sufficient`.
- Add category-specific `next_question` examples.
- Add clear `proceed / ask_one / blocked` decision rules.
- Add rules that prevent asking the user to write script, copy, camera angles, or edit rhythm.

This stage is low risk because it does not change persistence, DTOs, workflow state, or frontend behavior.

### Stage 2: Category Slot Family Design

Design a real slot-family registry, but do not implement it in this rollout.

This would eventually introduce category-native slots such as:

```text
SELF_NARRATIVE:
experience_subject
conflict_moment
turning_point
changed_result
message
proof_material
audience_resonance
cta_goal
production_constraints
```

This requires coordinated changes across:

- `category_profiles.py`
- `category_context.py`
- `pt1_question_profiles.py`
- `pt1_question_engine.py`
- `slot_readiness.py`
- `planning_runtime_bridge.py`
- `pt2_detail_gap_engine.py`
- `planning_llm_engine.py`
- persisted payload compatibility
- docs and fixtures

Stage 2 should become a separate active plan after Stage 1 is stable.

## 7. Prompt Hardening Principles

Every non-product readiness prompt must include the following principles.

### 7.1 User Is Not the Planner

Do not penalize the user for not writing:

- final hook copy
- exact subtitles
- camera angle
- shot order
- edit rhythm
- emotional performance direction
- full script

The user provides facts, preferences, constraints, and available materials. The AI turns them into planning.

### 7.2 Short Answers Need Context

If the user picked a PT1/PT2 option or answered briefly, read it together with:

- the question title
- the question axis
- reference insight
- reference application
- previous PT1/PT2 answers
- benchmark analysis summary

Do not mark a short answer as vague if the question context makes it specific.

### 7.3 No Hallucinated Completeness

If a fact is missing, score it low. Do not invent:

- product details
- personal experiences
- review results
- tutorial steps
- interview quotes
- challenge mechanics
- evidence sources

### 7.4 Ask One High-Value Question

If the plan can be improved materially by one question, use `next_action=ask_one`.

The question must:

- target one slot only
- be answerable by selecting an option
- include 3 to 5 category-specific options
- include `allow_custom=true`
- not include a visible "직접 입력" option

## 8. Category-Specific Prompt Requirements

### 8.1 Information

Primary planning shape:

```text
topic -> audience knowledge level -> misconception/question -> evidence -> takeaway -> save/share/comment CTA
```

Shared slot interpretation:

| Shared slot | Information meaning |
| --- | --- |
| `core_subject` | information topic and scope |
| `target_audience` | viewer knowledge level and situation |
| `viewer_problem` | misconception, unknown, risk, confusion, or decision blocker |
| `main_benefit` | what the viewer understands or can decide after watching |
| `proof_source` | data, example, visual material, source, comparison, or case |
| `cta_goal` | save, share, comment, follow, or check more info |
| `benchmark_transfer_intent` | reference hook, explanation structure, retention device, or save trigger |
| `production_constraints` | available screen material, voice/face plan, source visuals, or filming setting |

Prompt additions:

- Add saveability rubric.
- Add source/evidence threshold.
- Add guidance against asking user to write educational script.
- Add `next_question` example for missing evidence or unclear audience level.

### 8.2 Review

Primary planning shape:

```text
review target -> use context -> evaluation criteria -> pros/cons -> evidence -> verdict -> compare/save/CTA
```

Shared slot interpretation:

| Shared slot | Review meaning |
| --- | --- |
| `core_subject` | item/service/place/content being reviewed |
| `target_audience` | viewer considering the same choice |
| `viewer_problem` | buying/visiting/trying uncertainty |
| `main_benefit` | review conclusion or decision criteria |
| `proof_source` | real use, comparison, before/after, duration, receipt, screenshots, result |
| `cta_goal` | compare, save, comment question, buy, visit, or check details |
| `benchmark_transfer_intent` | reference reaction/proof/comparison structure to borrow |
| `production_constraints` | available product, use footage, environment, screen captures, face/voice plan |

Prompt additions:

- Add two-sidedness rule: review should not become pure ad unless category context says promotion.
- Add rating/verdict threshold.
- Add trust signal threshold.
- Add `next_question` example for missing proof or unclear verdict.

### 8.3 Tutorial

Primary planning shape:

```text
desired result -> required materials -> steps -> common mistake -> proof of completion -> save/follow CTA
```

Shared slot interpretation:

| Shared slot | Tutorial meaning |
| --- | --- |
| `core_subject` | tutorial outcome and topic |
| `target_audience` | viewer skill level and situation |
| `viewer_problem` | failure point, confusion, or difficulty |
| `main_benefit` | what viewer can complete after watching |
| `proof_source` | step demo, before/after, result shot, checklist, material shot |
| `cta_goal` | save, follow, comment question, download/checklist, or try now |
| `benchmark_transfer_intent` | reference pacing, step compression, demonstration style |
| `production_constraints` | materials/tools, location, hands/face/voice, time, safety constraints |

Prompt additions:

- Add step-order rubric.
- Add failure-prevention rubric.
- Add result-proof threshold.
- Add `next_question` example for missing materials or unclear failure point.

### 8.4 Daily Vlog

Primary planning shape:

```text
day/event premise -> key moments -> emotional arc -> authentic detail -> payoff -> comment/save/follow CTA
```

Shared slot interpretation:

| Shared slot | Daily vlog meaning |
| --- | --- |
| `core_subject` | day/event/theme of the vlog |
| `target_audience` | viewers who relate to the lifestyle, place, mood, or routine |
| `viewer_problem` | curiosity, aspiration, loneliness, routine fatigue, or mood need |
| `main_benefit` | emotional payoff, discovery, comfort, inspiration, or routine idea |
| `proof_source` | real location, clips, objects, meals, schedule, moment, or reaction |
| `cta_goal` | comment, follow, save route/place/routine, or next episode |
| `benchmark_transfer_intent` | reference mood, pacing, hook, transition, or payoff |
| `production_constraints` | available locations, face exposure, filming time, ambient sound, privacy limits |

Prompt additions:

- Add emotional arc threshold.
- Add authenticity rule.
- Add privacy/face-plan interpretation.
- Add `next_question` example for missing key moment or weak payoff.

### 8.5 Self Narrative

Primary planning shape:

```text
personal premise -> conflict -> turning point -> change -> message -> resonance/CTA
```

Shared slot interpretation:

| Shared slot | Self narrative meaning |
| --- | --- |
| `core_subject` | real experience or story premise |
| `target_audience` | people who share or need the experience/message |
| `viewer_problem` | conflict, pain, contradiction, fear, or hidden tension |
| `main_benefit` | lesson, change, realization, or emotional release |
| `proof_source` | photo, record, location, work result, diary, message, object, or real scene |
| `cta_goal` | comment, follow, save, share, DM, or community resonance |
| `benchmark_transfer_intent` | reference confession, hook, contrast, reveal, or emotional payoff |
| `production_constraints` | face/voice comfort, available records, privacy limits, location, reenactment feasibility |

Prompt additions:

- Add truthfulness/privacy rule.
- Add turning-point threshold.
- Add message clarity threshold.
- Add `next_question` example for missing conflict or unclear transformation.

### 8.6 Challenge Meme

Primary planning shape:

```text
trend grammar -> user twist -> participation mechanic -> payoff/reaction -> share/duet/comment CTA
```

Shared slot interpretation:

| Shared slot | Challenge meme meaning |
| --- | --- |
| `core_subject` | challenge/meme/trend and user variation |
| `target_audience` | viewers likely to understand, imitate, duet, or share |
| `viewer_problem` | boredom, relatability, social signal, or trend curiosity |
| `main_benefit` | why it is funny, participatory, surprising, or shareable |
| `proof_source` | actual attempt, template, before/after, reaction, stitch/duet, or result |
| `cta_goal` | participate, comment, duet, share, tag, follow, or use template |
| `benchmark_transfer_intent` | reference rhythm, timing, punchline, sound, visual format, or loop |
| `production_constraints` | platform, audio, face/body exposure, props, number of participants, editing feasibility |

Prompt additions:

- Add trend grammar threshold.
- Add participation mechanic threshold.
- Add platform/rhythm feasibility rule.
- Add `next_question` example for missing twist or unclear participation.

### 8.7 Interview Talk

Primary planning shape:

```text
speaker/topic -> tension/question -> strongest insight -> question flow -> takeaway -> comment/save/follow CTA
```

Shared slot interpretation:

| Shared slot | Interview talk meaning |
| --- | --- |
| `core_subject` | speaker, topic, and conversation premise |
| `target_audience` | viewers who need the insight, perspective, or answer |
| `viewer_problem` | question, controversy, uncertainty, or curiosity |
| `main_benefit` | insight, quote, viewpoint, or decision value |
| `proof_source` | speaker credibility, real quote, clip, source, case, or exchange |
| `cta_goal` | comment question, save insight, follow series, full interview, or share |
| `benchmark_transfer_intent` | reference question hook, reaction, quote reveal, or pacing |
| `production_constraints` | available speaker, recording format, face/voice, location, rights, clip length |

Prompt additions:

- Add speaker credibility threshold.
- Add question-flow threshold.
- Add quote/insight threshold.
- Add `next_question` example for missing speaker/topic tension.

## 9. Implementation Plan

### Phase 1: Static Prompt Contract Test

Add a test that checks all non-product readiness prompts contain the minimum category contract.

Suggested file:

```text
tests/test_category_readiness_prompt_quality.py
```

Assertions:

- Every category readiness prompt has `prompt_version`.
- Every non-product readiness prompt mentions all shared readiness slots.
- Every non-product readiness prompt contains category-specific keywords.
- Every non-product readiness prompt mentions:
  - `next_action`
  - `next_question`
  - `single_select_with_custom`
  - `allow_custom`
  - `options`
  - `proceed`
  - `ask_one`
  - `blocked`
- Every category has at least one `next_question` example or explicit question pattern.

This is a fast non-LLM gate.

### Phase 2: Prompt Rewrite

Rewrite or expand these prompt files:

```text
src/agent/prompts/planning/categories/information/information_slot_readiness_evaluator_prompt.yaml
src/agent/prompts/planning/categories/review/review_slot_readiness_evaluator_prompt.yaml
src/agent/prompts/planning/categories/tutorial/tutorial_slot_readiness_evaluator_prompt.yaml
src/agent/prompts/planning/categories/daily_vlog/daily_vlog_slot_readiness_evaluator_prompt.yaml
src/agent/prompts/planning/categories/self_narrative/self_narrative_slot_readiness_evaluator_prompt.yaml
src/agent/prompts/planning/categories/challenge_meme/challenge_meme_slot_readiness_evaluator_prompt.yaml
src/agent/prompts/planning/categories/interview_talk/interview_talk_slot_readiness_evaluator_prompt.yaml
```

Do not rewrite:

```text
src/agent/prompts/planning/categories/product_promotion/product_promotion_slot_readiness_evaluator_prompt.yaml
```

Use it as the baseline.

Recommended priority:

1. `challenge_meme`
2. `self_narrative`
3. `tutorial`
4. `review`
5. `daily_vlog`
6. `interview_talk`
7. `information`

### Phase 3: PT1 Unit Coverage

Extend `tests/test_pt1_question_engine.py` or add a focused test file.

Required tests:

- `SELF_NARRATIVE` readiness prompt includes category-specific guidance.
- `CHALLENGE_MEME` readiness prompt includes trend/participation guidance.
- All variants resolve the correct `slot_readiness_evaluator` prompt.
- Common readiness output contract is appended for every variant.
- Retry instruction contains `next_question` card requirements.

### Phase 4: LLM Smoke Fixtures

Add optional smoke script or fixture runner for manual/deploy validation.

Suggested script:

```text
scripts/run_category_readiness_smoke.py
```

Inputs:

- category
- minimal filled_slots fixture
- expected behavior:
  - `proceed`
  - `ask_one`
  - `blocked`

Suggested fixtures:

```text
tests/fixtures/category_readiness/information_under_specified.json
tests/fixtures/category_readiness/review_ready.json
tests/fixtures/category_readiness/tutorial_under_specified.json
tests/fixtures/category_readiness/self_narrative_under_specified.json
tests/fixtures/category_readiness/challenge_meme_under_specified.json
tests/fixtures/category_readiness/interview_talk_under_specified.json
tests/fixtures/category_readiness/daily_vlog_under_specified.json
```

Smoke pass criteria:

- JSON structured call succeeds.
- `slot_readiness` includes all expected slots.
- `planning_readiness.next_action` is valid.
- If `next_action` is not `proceed`, `next_question` passes runtime validation.
- option count is 3 to 5.

### Phase 5: Runtime Observability

Improve logs around readiness evaluation.

Add structured log fields:

```text
category
category_variant
prompt_name
prompt_version
attempt_count
next_action
finalize_ready
blocking_slots
weak_slots
highest_value_question_slot
question_axis
option_count
```

Keep logs readable in console, but make these fields available via `extra={...}` so the new formatter prints them.

### Phase 6: Documentation

Update:

```text
docs/product/category-question-matrix.md
docs/product/categories/product-promotion-pt1.md
docs/quality/planning-eval-rubric.md
```

Add category docs later if needed:

```text
docs/product/categories/information-pt1.md
docs/product/categories/review-pt1.md
docs/product/categories/tutorial-pt1.md
docs/product/categories/daily-vlog-pt1.md
docs/product/categories/self-narrative-pt1.md
docs/product/categories/challenge-meme-pt1.md
docs/product/categories/interview-talk-pt1.md
```

For this rollout, docs should describe current shared-slot compatibility rather than claim true slot-family separation.

## 10. Test Plan

Fast local validation:

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_prompt_bundle_layout tests.test_category_profiles tests.test_pt1_question_engine
```

Prompt quality validation:

```bash
./venv/bin/python -m unittest tests.test_category_readiness_prompt_quality
```

Extended runtime validation:

```bash
./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_benchmark_runtime tests.test_benchmark_engine_resolver tests.test_gemini_frontend_analysis_normalizer tests.test_planning_llm_engine
```

Optional real LLM smoke:

```bash
./venv/bin/python scripts/run_category_readiness_smoke.py --category SELF_NARRATIVE
./venv/bin/python scripts/run_category_readiness_smoke.py --category CHALLENGE_MEME
```

## 11. Release Plan

### Step 1: Land Prompt/Test Changes

- Add prompt quality static tests.
- Expand seven non-product readiness prompts.
- Run local tests.
- Push to `main`.

### Step 2: Deploy Worker

- Pull latest `bukae-ai` on GPU server.
- Restart Temporal worker.
- Confirm startup logs:

```text
Temporal worker bootstrap 시작
Temporal worker 등록 완료
```

### Step 3: Category Smoke

Run one intake flow per high-risk category first:

1. `SELF_NARRATIVE`
2. `CHALLENGE_MEME`
3. `TUTORIAL`

Then run:

4. `REVIEW`
5. `INTERVIEW_TALK`
6. `DAILY_VLOG`
7. `INFORMATION`

### Step 4: Watch Runtime Signals

Monitor:

- `SlotReadinessEvaluationError`
- `planning_readiness.next_question requires slot and question`
- `invalid next_action`
- `next_question requires 3 to 5 options`
- repeated `attempt=3/3`

## 12. Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Prompt becomes too long | Higher latency and cost | Keep product baseline as reference but use compact category sections |
| Prompt passes static tests but poor semantic quality | PT1/PT2 still feels generic | Add real LLM smoke fixtures |
| Shared slot names remain product-shaped | Some category wording may still feel unnatural | Use category-specific interpretation tables in prompts |
| Category-specific prompt overfits examples | Questions may become repetitive | Include multiple option patterns per category |
| LLM still omits required card fields | Runtime failure | Keep shared output contract and retry instruction in `slot_readiness.py` |

## 13. Definition of Done

Stage 1 is done when:

- Seven non-product readiness prompts are expanded.
- Static prompt contract tests pass.
- PT1 readiness tests pass.
- At least three high-risk category smokes succeed:
  - `SELF_NARRATIVE`
  - `CHALLENGE_MEME`
  - `TUTORIAL`
- No prompt asks the user to write script/copy/camera direction as a required answer.
- Non-product `next_question` cards are category-specific and selectable.

Stage 2 is not part of this rollout. It should start only after Stage 1 runtime stability is confirmed.

## 14. Open Questions

- Should `target_duration_sec`, `face_plan`, and `upload_platforms` remain outside readiness scoring or become explicit readiness slots later?
- Should `viewer_problem/main_benefit/benchmark_transfer_intent` stay as compatibility aliases, or should the shared canonical slots move back to `hook_point/story_direction/core_message`?
- Should real LLM smoke tests be run only manually, or also as a nightly CI job with cost controls?
- Should prompt quality scores be persisted for analysis, or only logged during smoke?
