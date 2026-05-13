# PT1 Readiness LLM Contract Hardening Plan

Status: superseded by `docs/plans/active/2026-05-12-runtime-hardening-backlog.md`
Owner: AI / Temporal worker
Frontend scope: read-only. Do not edit `bukae_client` in this rollout.
Related plan: `docs/plans/completed/2026-05-11-category-readiness-quality-hardening.md`

## 1. Summary

The latest production failure is in the PT1 readiness evaluator path, not in Spring auth, frontend polling, or Temporal signal routing.

Observed failure:

```text
prompt=self_narrative_slot_readiness_evaluator_prompt
max_output_tokens=4096
timeout_seconds=60.0

attempt=1
root_keys=slot_readiness,planning_readiness
detail=planning_readiness.next_question requires 3 to 5 options

attempt=2
root_keys=slot_readiness
output_tokens=4080
max_output_tokens=4096
detail=readiness response must include slot_readiness and planning_readiness objects
```

Interpretation:

- Attempt 1 produced both root objects, but the LLM-produced `next_question` card was not renderable because normalized `options` count was outside the required 3 to 5 range.
- Attempt 2 almost hit the 4096 output token cap and returned only `slot_readiness`, so `planning_readiness` was omitted.
- The retry path currently resends the same large prompt plus a short retry instruction with the same output cap. That can make the second attempt more likely to be clipped.

This plan has two tracks:

- Immediate reliability hardening so PT1 readiness stops failing on malformed question cards or clipped `planning_readiness`.
- Structural cleanup so PT1/readiness no longer relies on product-promotion-shaped local heuristics for semantic decisions.

## 2. Non-Negotiable Rules

These rules come from `AGENTS.md` and must guide the implementation.

- Do not create rule-based fallback content.
- Do not make Python infer semantic meaning from keywords, string length, regexes, or fixed label lists.
- LLM owns meaning decisions: slot readiness, enough/not enough, next question target, option wording, category interpretation.
- Python may validate only contract-level facts:
  - JSON object presence
  - required fields
  - field types
  - enum values
  - numeric ranges
  - allowed DTO keys
  - persistence/workflow contract
- If LLM output cannot be repaired by an LLM-led repair step, fail explicitly.
- Keep the frontend DTO shape stable in this rollout.

## 3. Current Runtime Path

Primary entrypoint:

```text
src/platform/activities/planning_activities.py
  -> handle_intake_submission
  -> build_fast_pt1_question_result

src/platform/planning/pt1_question_engine.py
  -> classify_direct_text_fields_once
  -> build_product_promotion_slot_state
  -> evaluate_product_promotion_readiness
  -> generate_pt1_questions_once or _questions_from_readiness_next_question

src/platform/planning/slot_readiness.py
  -> evaluate_product_promotion_readiness
  -> llm_client.generate_json_structured_async
  -> _normalize_readiness_response
  -> _validate_next_question_card
```

Prompt resolution is category-aware:

```text
src/platform/planning/category_context.py
src/agent/prompt_registry.py
src/agent/prompts/planning/categories/self_narrative/self_narrative_slot_readiness_evaluator_prompt.yaml
```

But the runtime is still product-promotion-shaped in several places:

```text
src/platform/planning/pt1_question_engine.py
  build_product_promotion_slot_state
  PRODUCT_PROMOTION_PT1_COLLECTION_SLOTS
  PRODUCT_PROMOTION_PRIORITY_SLOTS
  _READINESS_TO_PT1_SLOT_MAP
  _slot_quality
  _readiness_level

src/platform/planning/slot_readiness.py
  PRODUCT_PROMOTION_READINESS_SLOTS
  evaluate_product_promotion_readiness

src/platform/planning/planning_runtime_bridge.py
  canonical slot construction has product-promotion special casing
```

## 4. Failure Analysis

### 4.1 Attempt 1: invalid next_question card

The first readiness call returned:

```text
root_keys=slot_readiness,planning_readiness
```

Then `_validate_next_question_card()` rejected it:

```text
planning_readiness.next_question requires 3 to 5 options
```

Relevant validator:

```text
src/platform/planning/slot_readiness.py
  _validate_next_question_card
```

This is structural validation. It does not decide whether the answer is good, persuasive, or category-appropriate. It only enforces that a user-visible card can be rendered.

However, the current schema does not fully express the same card contract:

- `next_question.options` has no schema-level `minItems=3`.
- `next_question.options` has no schema-level `maxItems=5`.
- `next_question` has no schema-level required list for `slot`, `question`, `response_type`, `allow_custom`, `options`.
- Text fields have no `maxLength`, so the model can overspend tokens on reasons/options.

Result: Gemini can produce JSON that passes API-level structured output but fails runtime contract validation.

### 4.2 Attempt 2: truncated or overlong readiness response

The second readiness call returned:

```text
root_keys=slot_readiness
output_tokens=4080
max_output_tokens=4096
```

This strongly indicates output-budget pressure. The model spent almost the full response budget before emitting `planning_readiness`.

Contributing factors:

- `slot_readiness.py` uses raw JSON dumps for `filled_slots`, `slot_status`, and `context_summary`.
- The broader planning chain already has prompt budgeting helpers, but readiness does not use them.
- The shared output contract is appended to every readiness prompt, including examples and a full JSON skeleton.
- The retry appends more text but keeps the same token cap.
- The Gemini client logs usage, but does not currently expose `finish_reason` for structured JSON calls.

Relevant files:

```text
src/platform/planning/slot_readiness.py
src/platform/prompt_budgeting.py
src/agent/llm_client.py
src/utils/settings.py
```

## 5. Design Direction

### 5.1 Keep readiness semantic judgment in LLM

The readiness evaluator should continue to decide:

- slot score
- slot level
- whether a slot needs follow-up
- `concept_ready`
- `guide_ready`
- `finalize_ready`
- `next_action`
- blockers and soft gaps
- highest-value next question target
- actual question/options text

Python should only reject outputs that cannot be trusted as a machine contract.

### 5.2 Make repair LLM-led, not Python-led

When an LLM response is structurally incomplete or card-invalid, Python should not fill in missing options, scores, blockers, or question text.

Instead:

1. Preserve the parsed raw LLM response.
2. Identify contract failures as paths, not semantic judgments.
3. Call a narrow repair prompt.
4. Ask the LLM to preserve valid fields and fix only missing/invalid contract fields.
5. Validate again.
6. If repair fails, return explicit failure.

This is still LLM-owned because Python is not deciding the content. Python is only saying which JSON paths violate the contract.

### 5.3 Separate "readiness evaluation" from "question-card repair"

The first call can remain a full readiness evaluation.

The repair call should be narrower:

```text
input:
  - category profile
  - readiness slots
  - original user/context compact
  - previous parsed response
  - failed contract paths
  - required output schema

output:
  - full slot_readiness
  - full planning_readiness
```

Repair must return the full object, not a patch, to keep persistence simple and deterministic.

### 5.4 Keep frontend contract unchanged

No frontend edits in this rollout.

The backend/worker must keep returning:

```text
planningStatus
clarifyingQuestions
canonicalSlotState
planningSurface
planningArtifacts
sourceType
readyForApproval
```

Question DTO shape remains:

```text
slotKey
question
responseType
allowCustom
options
fields
```

If a frontend change becomes necessary, document it separately and hand it off. Do not edit `bukae_client`.

## 6. Target Architecture

### 6.1 Current shape

```text
PT1 engine
  -> local slot extraction
  -> local slot_status/readiness_level heuristics
  -> LLM readiness
  -> maybe local readiness-to-PT1 slot remap
  -> PT1 question output
```

### 6.2 Target shape

```text
PT1 engine
  -> structural evidence extraction only
  -> LLM text classification where needed
  -> LLM readiness evaluation
  -> LLM-led readiness repair if contract-invalid
  -> LLM PT1 question generation or LLM-provided next_question
  -> contract normalization only
```

Meaning decisions move out of local helpers:

```text
remove or neutralize:
  _slot_quality
  _readiness_level
  deterministic_blocking_slots
  keyword/list-based vague checks
  readiness-to-PT1 semantic remapping
```

Allowed local work:

```text
allowed:
  collect raw field values
  merge known payload locations
  normalize key names
  preserve source evidence
  validate JSON shape
  check enum membership
  check option count
  check numeric ranges
```

## 7. Implementation Plan

### Phase 0. Contract Freeze Tests

Goal: protect current frontend-facing shape before internal refactor.

Files:

```text
tests/test_pt1_question_engine.py
tests/test_runtime_entrypoints.py
tests/test_planning_runtime_bridge.py
tests/test_category_readiness_prompt_quality.py
```

Add tests:

- `SELF_NARRATIVE` PT1 returns the same top-level planning result keys.
- `SELF_NARRATIVE` question cards use the same `clarifyingQuestions` DTO shape.
- Non-product categories preserve `canonicalSlotState` and `planningSurface`.
- Existing product-promotion happy paths still pass.
- No frontend-only field rename is introduced.

Acceptance:

- Tests prove that internal category-aware work does not require frontend code changes.
- Tests fail if `clarifyingQuestions`, `slotKey`, `responseType`, `allowCustom`, or `options` shape changes.

### Phase 1. Readiness Output Budget Hardening

Goal: stop clipped `planning_readiness` responses.

Files:

```text
src/platform/planning/slot_readiness.py
src/platform/prompt_budgeting.py
src/utils/settings.py
.env.example
```

Changes:

- Raise default `slot_readiness_max_output_tokens`.
  - Recommended default: `8192`.
  - Keep env override.
- Raise default `slot_readiness_timeout_seconds`.
  - Recommended default: `90.0`.
  - Keep env override.
- Add prompt-budget entries for readiness prompts:
  - `*_slot_readiness_evaluator_prompt`
  - `filled_slots_dump`
  - `slot_status_dump`
  - `context_summary_dump`
- Replace raw `_json_dump` usage in readiness prompt construction with `budgeted_json_dump`.
- Compact `benchmark_compact` and `analysisRawPayload` summaries before readiness prompt injection.
- Avoid duplicating long examples in both category prompt and shared output contract.

Implementation detail:

```text
slot_readiness.py
  _prompt_dump(prompt_name, section_name, payload)
    -> budgeted_json_dump(...)
```

Acceptance:

- The readiness prompt logs prompt length and section compaction.
- A response near output cap is visible in logs.
- `planning_readiness` omission due to token cap is materially less likely.

### Phase 2. Schema-Level Contract Tightening

Goal: make Gemini structured output follow the same shape that Python later validates.

Files:

```text
src/platform/planning/slot_readiness.py
tests/test_pt1_question_engine.py
tests/test_category_readiness_prompt_quality.py
```

Changes:

- Add `required` to `next_question_schema`:
  - `slot`
  - `question`
  - `response_type`
  - `options`
  - `allow_custom`
- Add `minItems: 3` and `maxItems: 5` to `next_question.options`.
- Add enum constraints where supported:
  - `planning_readiness.next_action`: `proceed`, `ask_one`, `blocked`
  - `next_question.response_type`: `single_select_with_custom`
- Add `maxLength` to high-risk fields:
  - slot `reason`
  - `follow_up_goal`
  - `planning_readiness.reason`
  - `next_question.question`
  - `reference_insight`
  - `reference_application`
  - `reason_why_asked`
  - option `description`
  - option `value`

Important:

- Keep Python validation even after schema tightening.
- Schema guides model output; Python remains the final contract gate.
- Do not let schema defaults create content.

Acceptance:

- Unit tests inspect schema and confirm option bounds are present.
- Invalid next_question cards still fail explicitly.
- Valid 3-option cards pass.

### Phase 3. LLM-Led Repair Path

Goal: replace full blind retry with targeted LLM repair.

Files:

```text
src/platform/planning/slot_readiness.py
src/agent/prompts/planning/shared/ or src/agent/prompts/planning/categories/*/
tests/test_pt1_question_engine.py
tests/test_llm_client.py
```

New prompt candidate:

```text
slot_readiness_repair_prompt.yaml
```

Repair trigger conditions:

- missing `slot_readiness`
- missing `planning_readiness`
- omitted readiness slot
- missing `planning_readiness.next_question`
- invalid option count
- invalid enum
- likely truncation signal

Repair input:

```json
{
  "category_context": {},
  "readiness_slots": [],
  "compact_original_context": {},
  "previous_response": {},
  "contract_errors": [
    {
      "path": "planning_readiness.next_question.options",
      "message": "requires 3 to 5 options"
    }
  ],
  "required_contract": {}
}
```

Repair output:

```json
{
  "slot_readiness": {},
  "planning_readiness": {}
}
```

Implementation detail:

- First call remains the normal readiness evaluator.
- If normalization fails, capture:
  - parsed response
  - validation error
  - prompt name
  - token/output diagnostics if available
- Call repair once with temperature `0.0`.
- Validate repaired full object.
- If repair fails, raise `SlotReadinessEvaluationError`.

Do not:

- Add options in Python.
- Pick the next slot in Python.
- Convert a failed readiness result into a fake question.
- Mark planning ready without LLM saying so.

Acceptance:

- Test: invalid 2-option `next_question` is repaired by mocked LLM into 3 options.
- Test: `slot_readiness` only response is repaired into full root object.
- Test: repair failure raises explicit `SlotReadinessEvaluationError`.
- Test: Python does not synthesize option labels or values.

### Phase 4. Structured Observability

Goal: make future failures diagnosable from logs and persisted traces.

Files:

```text
src/agent/llm_client.py
src/platform/planning/slot_readiness.py
src/platform/activities/planning_activities.py
src/platform/runtime_entrypoints.py
```

Add diagnostics:

- prompt name
- prompt version
- category
- category variant
- attempt count
- repair attempt count
- max output tokens
- timeout seconds
- response length
- root keys
- output token count
- finish reason if available
- contract error path
- whether repair was used

Gemini client addition:

- Add a small helper to extract `finish_reason` from structured responses, similar to benchmark engine diagnostics.

Do not log:

- full raw user content
- full LLM response
- access tokens
- cookies
- private source URLs beyond existing safe project identifiers

Acceptance:

- A future `planning_readiness` omission can be distinguished from an ordinary card-shape error.
- Slow/truncated/repair-used calls are visible without reading raw response bodies.

### Phase 5. Remove Local Semantic Readiness Fallback

Goal: remove product-promotion-shaped local semantic judgment from PT1.

Files:

```text
src/platform/planning/pt1_question_engine.py
src/domain/category_profiles.py
tests/test_pt1_question_engine.py
```

Current risky helpers:

```text
_slot_quality
_readiness_level
deterministic_blocking_slots
PRODUCT_PROMOTION_REQUIRED_SLOTS usage for all categories
PRODUCT_PROMOTION_PRIORITY_SLOTS usage for all categories
_READINESS_TO_PT1_SLOT_MAP
```

Target:

- Keep local extraction as evidence collection.
- Remove local judgments like:
  - `missing`
  - `vague`
  - `usable`
  - `BLOCKED`
  - `INSUFFICIENT`
  - `DRAFTABLE`
  - `ACTIONABLE`
- Let LLM readiness decide those.
- If hints are needed, pass structural evidence only:
  - field exists or not
  - source field names
  - user answer text
  - question context
  - selected option metadata

Example allowed structural hint:

```json
{
  "slot": "proof_source",
  "present": true,
  "source_keys": ["normalizedPayload.fixed_inputs.proof_source"],
  "value_preview": "..."
}
```

Example forbidden semantic hint:

```json
{
  "slot": "proof_source",
  "quality": "vague",
  "blocking": true
}
```

Acceptance:

- Tests prove PT1 no longer blocks because of `_slot_quality` or `_readiness_level`.
- Readiness decision comes from mocked LLM readiness output.
- If LLM says `next_action=ask_one`, PT1 asks.
- If LLM says `next_action=proceed`, PT1 proceeds when contract permits.

### Phase 6. Category Profile-Driven PT1 Runtime

Goal: stop leaking product-promotion assumptions into non-product categories while keeping frontend DTO stable.

Files:

```text
src/domain/category_profiles.py
src/platform/planning/category_context.py
src/platform/planning/pt1_question_engine.py
src/platform/planning/planning_runtime_bridge.py
src/agent/prompt_registry.py
tests/test_planning_runtime_bridge.py
tests/test_runtime_entrypoints.py
```

Work:

- Make category profiles the single source of:
  - required PT1 slots
  - priority PT1 slots
  - question focus
  - category variant
  - prompt category
- Keep the shared frontend slot namespace where required by DTOs.
- Treat compatibility aliases as bridge-only, not as semantic truth.
- Ensure `SELF_NARRATIVE` uses conflict/change/turning-point framing in prompts, not product problem/benefit framing.

Design rule:

- If slot translation is needed, LLM should emit the target `slotKey` or `ui_slot_key`.
- Python may validate that the emitted key is in the allowed key set.
- Python must not infer that `viewer_problem` means `hook_point` by semantic mapping.

Acceptance:

- `SELF_NARRATIVE` PT1 is not product-promotion-flavored.
- Product promotion keeps existing behavior.
- Other category prompt bundles still resolve correctly.
- Frontend contract remains stable.

### Phase 7. Prompt Bundle Cleanup

Goal: reduce duplicate contract text and product-specific leakage.

Files:

```text
src/agent/prompts/planning/categories/*/*_slot_readiness_evaluator_prompt.yaml
src/agent/prompts/planning/categories/*/*_pt1_fast_question_prompt.yaml
src/agent/prompts/planning/shared/heavy/*.yaml
src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml
src/agent/prompts/README.md
tests/test_category_readiness_prompt_quality.py
tests/test_prompt_bundle_layout.py
```

Work:

- Keep category-specific meaning in category prompts.
- Keep shared JSON contract in one compact shared block.
- Remove repeated long examples where schema and compact contract are enough.
- Add prompt tests that reject product-promotion-only wording in shared prompts unless explicitly scoped.

Acceptance:

- Prompt length drops.
- Contract terms remain present.
- Shared prompts do not assume every project is product promotion.

### Phase 8. Failure Classification Review

Goal: make retryability match actual failure class.

Files:

```text
src/platform/workflows/failure_classification.py
src/platform/workflows/project_workflow.py
src/platform/workflows/persistence_payloads.py
docs/product/failure-surfaces.md
tests/test_project_workflow*.py or existing workflow/failure tests
```

Policy:

- Network timeout and provider transient errors can remain retryable.
- Contract-invalid LLM output should be repaired inside the activity first.
- If repair fails, fail explicitly.
- Do not make Temporal repeatedly retry the same deterministic malformed prompt without changing inputs.

Possible split:

```text
SlotReadinessContractRepairError
  retryable=false

SlotReadinessProviderTimeoutError
  retryable=true
```

Only add new exception classes if tests show current classification is too coarse.

## 8. Environment Plan

Update defaults:

```text
SLOT_READINESS_MAX_OUTPUT_TOKENS=8192
SLOT_READINESS_TIMEOUT_SECONDS=90
SLOT_READINESS_RETRY_MAX_ATTEMPTS=2
```

Notes:

- `RETRY_MAX_ATTEMPTS=2` should mean first full call plus one repair-style attempt after refactor.
- Do not simply increase attempts without changing retry behavior.
- Increasing tokens alone is a hotfix, not the final fix.

## 9. Test Plan

Run focused tests after implementation:

```bash
./venv/bin/python -m unittest tests.test_llm_client
./venv/bin/python -m unittest tests.test_pt1_question_engine
./venv/bin/python -m unittest tests.test_category_readiness_prompt_quality
./venv/bin/python -m unittest tests.test_runtime_entrypoints
./venv/bin/python -m unittest tests.test_planning_runtime_bridge
```

Run documentation and broader planning checks:

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_prompt_budgeting tests.test_planning_llm_engine
```

Add regression cases:

- malformed next question with 2 options
- malformed next question with 6 options
- missing `planning_readiness`
- missing readiness slot
- max-token-like partial response
- repair success
- repair failure
- no Python-generated fallback question
- non-product category PT1 contract stability

## 10. Smoke Plan

Use a known benchmark and at least these categories:

```text
PRODUCT_PROMOTION
SELF_NARRATIVE
INFORMATION
TUTORIAL
```

For each:

1. Submit benchmark.
2. Submit intake.
3. Confirm PT1 readiness completes or returns user questions.
4. Confirm `clarifyingQuestions` has renderable choice cards.
5. Confirm logs show:
   - prompt name
   - category
   - max output tokens
   - root keys
   - repair usage
6. Confirm no planning project fails with:
   - `planning_readiness.next_question requires 3 to 5 options`
   - `readiness response must include slot_readiness and planning_readiness objects`

## 10.1 Phase 1 Implementation

Implemented in this rollout:

- Readiness prompt inputs now use `budgeted_json_dump()` instead of raw JSON dumps.
- Slot readiness default output budget is now `8192` tokens and timeout is now `90` seconds.
- GPU server `/home/bukae/bukae-ai/.env` was updated to `SLOT_READINESS_MAX_OUTPUT_TOKENS=8192` and `SLOT_READINESS_TIMEOUT_SECONDS=90`.
- `planning_readiness` is ordered before `slot_readiness` in the schema and shared contract to reduce root-object truncation risk.
- `next_question` schema now constrains `response_type`, `options` count, required card fields, score ranges, and high-risk text fields.
- Blind second attempts are replaced with an LLM-led repair prompt when the first parsed response fails contract validation.
- Repair receives the previous response plus structured contract error paths such as `planning_readiness.next_question.options`.
- The normalizer no longer fabricates missing `response_type`, `allow_custom`, option `value`, or option `description`; invalid cards must be repaired by the LLM.
- Text caps are aligned across prompt, schema, and validator: reasons/reference fields `120`, option descriptions `80`.
- Structured Gemini logs now include `finish_reason` where available.
- Category readiness prompts now require renderable `single_select_with_custom` cards with `3~5개 options` and `allow_custom=true`.
- `proceed` outputs now omit `next_question` instead of emitting an invalid empty object.

References used:

- Google Gemini Structured outputs: https://ai.google.dev/gemini-api/docs/structured-output
- Google Gemini Prompt design strategies: https://ai.google.dev/gemini-api/docs/prompting-strategies

Verification completed:

```bash
./venv/bin/python -m unittest tests.test_pt1_question_engine tests.test_category_readiness_prompt_quality tests.test_llm_client tests.test_prompt_budgeting tests.test_prompt_bundle_layout
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -c "from google.genai import types; from src.platform.planning.slot_readiness import _readiness_schema; types.GenerateContentConfig(response_mime_type='application/json', response_schema=_readiness_schema()); print('schema config ok')"
./venv/bin/python -m unittest tests.test_benchmark_runtime tests.test_benchmark_engine_resolver tests.test_gemini_frontend_analysis_normalizer tests.test_planning_llm_engine tests.test_runtime_entrypoints tests.test_planning_runtime_bridge
./venv/bin/python -m compileall -q src/platform/planning src/platform/prompt_budgeting.py src/agent/llm_client.py
```

## 11. Rollout Order

Recommended order:

1. Add contract freeze tests.
2. Raise readiness token/timeout defaults.
3. Add prompt budgeting to readiness input.
4. Add schema constraints.
5. Add structured diagnostics.
6. Replace blind retry with LLM repair.
7. Remove local semantic readiness heuristics.
8. Make PT1/category bridge profile-driven.
9. Clean prompt bundles.
10. Update architecture/product docs.
11. Run GPU smoke.
12. Deploy worker.

Do not deploy Phase 5 or Phase 6 without tests from Phase 0. Those phases touch category behavior and can silently change frontend-visible planning surfaces.

## 12. File-Level Checklist

### `src/platform/planning/slot_readiness.py`

- [ ] Rename public function eventually from `evaluate_product_promotion_readiness` to category-neutral name.
- [ ] Keep backward-compatible import wrapper if needed.
- [x] Use prompt budgeting for readiness inputs.
- [x] Add schema bounds for next question.
- [x] Capture parsed response before normalization.
- [x] Add LLM-led repair call.
- [x] Return `attempt_count` and `repair_attempt_count` in evaluation metadata.
- [ ] Add broader caller-visible prompt diagnostics if product needs it.

### `src/agent/llm_client.py`

- [x] Add structured response finish reason extraction.
- [x] Include finish reason in structured JSON success logs.
- [ ] Preserve usage metadata in a way callers can inspect if needed.

### `src/platform/planning/pt1_question_engine.py`

- [ ] Stop using local semantic `slot_status` as readiness truth.
- [ ] Remove or neutralize `_slot_quality`.
- [ ] Remove or neutralize `_readiness_level`.
- [ ] Remove deterministic blocking from final readiness decisions.
- [ ] Avoid `_READINESS_TO_PT1_SLOT_MAP` semantic remapping.
- [ ] Keep raw evidence and LLM decisions separate in `canonicalSlotState`.

### `src/domain/category_profiles.py`

- [ ] Expose category PT1 slot metadata as the source of truth.
- [ ] Keep frontend slot keys stable.
- [ ] Mark compatibility aliases separately from user-facing slot keys.

### `src/platform/planning/planning_runtime_bridge.py`

- [ ] Replace product-promotion special casing with profile-driven construction.
- [ ] Preserve existing response DTO shape.
- [ ] Add self-narrative bridge tests.

### Prompt files

- [x] Keep category semantics in category prompt bundles.
- [x] Keep shared contract compact for phase 1 repair flow.
- [ ] Remove duplicate full examples where they cause token pressure.
- [x] Add prompt quality tests for contract terms and category-specific terms.

### Docs

- [ ] Update `docs/architecture/ai-backend-contracts.md` if payload metadata changes.
- [ ] Update `docs/architecture/workflow-lifecycle.md` if failure classification changes.
- [ ] Update `docs/product/failure-surfaces.md` if new failure categories are introduced.
- [ ] Update `docs/product/category-question-matrix.md` after profile-driven PT1 lands.

## 13. Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Raising tokens hides prompt bloat | Cost and latency increase | Add budgeting and prompt cleanup in same rollout |
| Schema constraints unsupported by Gemini subset | Structured output still drifts | Keep Python contract validation and repair |
| Repair prompt repeats the same failure | Activity still fails | Narrow repair input, temperature 0, compact schema |
| Removing local heuristics changes PT1 skip behavior | User sees more or fewer PT1 questions | Freeze contract tests and use LLM readiness as source of truth |
| Category profile changes affect persisted payloads | Backend/frontend confusion | Keep DTO stable and avoid persisted key migration in this rollout |
| Too much diagnostic payload leaks user content | Privacy/logging issue | Log metadata and contract paths, not full prompt/response |

## 14. Acceptance Criteria

The rollout is acceptable when:

- `SELF_NARRATIVE` intake no longer fails with missing `planning_readiness`.
- `planning_readiness.next_question` card failures trigger LLM repair once.
- Python never creates fallback questions/options/scores.
- Product-promotion paths still pass existing tests.
- Non-product category PT1 output remains frontend-compatible.
- Logs identify token pressure vs contract-card failure.
- `SLOT_READINESS_MAX_OUTPUT_TOKENS=8192` and timeout settings are documented.
- Active docs and architecture docs match the implemented behavior.

## 15. Implementation Priority

If we need the fastest safe production fix:

1. Raise `SLOT_READINESS_MAX_OUTPUT_TOKENS` to `8192`.
2. Budget readiness prompt inputs.
3. Add schema-level option bounds.
4. Add LLM-led repair for invalid `next_question` and missing `planning_readiness`.

Then proceed with the deeper cleanup:

5. Remove local semantic readiness helpers.
6. Make PT1/category bridge profile-driven.
7. Clean shared prompt product-promotion leakage.

This sequencing avoids conflating an urgent reliability issue with the larger category architecture cleanup.
