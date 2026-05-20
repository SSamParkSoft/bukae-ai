# Category Runtime Hardening Active Backlog

Status: active / legacy consolidated backlog  
Owner: AI / Temporal worker  
Frontend scope: read-only. Do not edit `bukae_client` from this backlog.  
Consolidated on: 2026-05-12

This is no longer the only active plan document. It remains active only for category-wide runtime
smoke and PT1 structural cleanup items that are not covered by newer incident-specific plans.

Newer source-of-truth documents:

- Backend shared reliability and cross-repo failure handling:
  `bukae-backend/docs/plans/active/2026-05-20-user-flow-reliability-remediation-plan.md`
- Generation duration contract:
  `docs/plans/active/2026-05-16-generation-duration-contract-hardening.md`
- Generation Korean output contract:
  `docs/plans/active/2026-05-19-generation-korean-output-contract.md`

Older active plans that were moved to `docs/plans/superseded/` should still be treated as
implementation notes, not active source of truth.

## 1. Current Decision

The previous active docs were too fragmented. They described related but overlapping work:

- eight-category server rollout
- PT1 missing-slot repair
- PT1 readiness structural cleanup
- benchmark progress persistence cleanup

Only the category/PT1 runtime work in this document is active now. Benchmark progress
temporalization is still technically valid, but it is deferred tech debt rather than active rollout
work.

## 2. Priority Backlog

### P0. Deploy And Verify PT1 Missing-Slot Repair

Status: implemented locally / deploy validation pending

Why it is needed:

- Latest production failure happened because `INFORMATION` PT1 omitted target slots and then tried to resolve `pt1_missing_slot_repair`.
- The prompt registry only had the repair prompt for `product_promotion`.
- This can affect all non-product categories whenever first-pass PT1 omits target slots.

Already implemented:

- Shared non-product repair prompt:
  - `src/agent/prompts/planning/shared/pt1_missing_slot_repair_prompt.yaml`
- `pt1_missing_slot_repair` registry mapping for all eight category variants.
- `category_profile` passed into PT1 repair prompt context.
- Non-product PT1 fast prompts include `target_slots` and explicit one-question-per-target-slot rules.
- Regression coverage:
  - `tests/test_prompt_bundle_layout.py`
  - `tests/test_pt1_question_engine.py`
  - `tests/test_failure_classification.py`

Local validation already passed:

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_prompt_bundle_layout tests.test_pt1_question_engine tests.test_failure_classification tests.test_category_readiness_prompt_quality tests.test_runtime_entrypoints
./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_planning_llm_engine
```

Remaining work:

- Commit/push the change.
- Pull/deploy on GPU server.
- Re-run the failing `INFORMATION` intake path or equivalent PT1 smoke.
- Confirm no `KeyError: No prompt registered for category_variant=information purpose=pt1_missing_slot_repair`.
- Confirm failure category is no longer `unknown` for PT1 generation failures.

Done when:

- `INFORMATION` PT1 reaches `WAITING_FOR_USER` or a clean `planning_pt1_failed`.
- No non-product category fails from missing `pt1_missing_slot_repair`.

### P1. Full Category Runtime Smoke

Status: partially validated / end-to-end smoke pending

Why it is needed:

- Server foundation and readiness smoke passed, but readiness smoke does not prove the full planning lifecycle.
- Category rollout should not be considered complete until all category values can run through the actual runtime path.

Already validated:

- Eight canonical category profiles exist.
- Prompt registry resolves all category variants.
- GPU readiness smoke passed for all eight categories.

Remaining work:

- Add or run full category smoke:
  - PT1
  - PT2 detail gap / revise path
  - finalize
  - generation
- Run at least one fixture for each category:
  - `PRODUCT_PROMOTION`
  - `INFORMATION`
  - `REVIEW`
  - `TUTORIAL`
  - `VLOG`
  - `SELF_NARRATIVE`
  - `CHALLENGE_MEME`
  - `INTERVIEW_TALK`
- Keep frontend locked unless explicitly handed off.

Done when:

- All eight category values complete PT1 -> PT2 -> finalize -> generation smoke without category routing or prompt contract failures.
- The only frontend change needed later is selecting/enabling a category value.

### P2. PT1 Readiness Structural Cleanup

Status: parked cleanup / not required for current deploy

Why it may be needed:

- PT1/readiness code still has product-promotion-shaped names and compatibility mappings:
  - `evaluate_product_promotion_readiness`
  - `build_product_promotion_slot_state`
  - product-promotion slot constants
  - readiness-to-PT1 slot alias mapping
- Category prompts are category-aware, but parts of Python plumbing are still product-promotion-shaped.

Why it is not urgent:

- Current production failure is already addressed by PT1 missing-slot repair.
- Renaming/generalizing this layer touches broad runtime code and can create regressions.
- Product-promotion-compatible slot names are still part of the current frontend/API contract.

Remaining work:

- Split category-neutral orchestration from product-promotion compatibility names.
- Keep frontend DTO stable.
- Remove semantic fallback heuristics only where they still affect user-visible meaning.
- Consolidate duplicated readiness contract text after runtime behavior is stable.

Done when:

- Category-neutral naming exists without breaking existing payloads.
- Python validates structure only and does not infer semantic readiness.
- Product promotion behavior remains stable.

## 3. Parked Tech Debt

### Benchmark Progress Temporalization

Decision: keep out of active rollout.

Why:

- Current benchmark progress still uses the short-term Spring HTTP progress DB sink.
- The long-term Temporal-only progress path is valid, but it does not block the current category/PT1 rollout.
- The change crosses workflow, activity, and persistence boundaries, so it should be handled as a separate tech-debt project.

Tracking:

- Summary remains in `docs/plans/tech-debt.md`.
- Historical details remain in `docs/plans/superseded/2026-05-05-benchmark-progress-temporalization.md`.

## 4. Content Kept vs Removed

Kept as active:

- Work that blocks category/PT1 runtime rollout.
- Concrete acceptance criteria.

Moved to superseded:

- Long incident explanations already represented in code/tests.
- Historical implementation option lists.
- Repeated prompt philosophy sections.
- Completed readiness smoke evidence.
- Deferred benchmark progress architecture details.

No longer needed as active source of truth:

- Separate category readiness quality hardening plan. It is completed.
- Separate PT1 missing-slot repair plan after P0 deploy validation completes.
- Separate server category rollout plan unless frontend unlock starts.
- Separate benchmark progress temporalization plan. It is deferred tech debt.

## 5. Validation Commands

Minimum local validation after touching this backlog:

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_prompt_bundle_layout tests.test_pt1_question_engine tests.test_failure_classification
```

Broader runtime validation:

```bash
./venv/bin/python -m unittest tests.test_category_profiles tests.test_category_readiness_prompt_quality tests.test_runtime_entrypoints tests.test_planning_runtime_bridge tests.test_planning_llm_engine
```

GPU validation after deploy:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python scripts/check_agent_docs.py'
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python -m unittest tests.test_prompt_bundle_layout tests.test_pt1_question_engine tests.test_failure_classification'
```

## 6. Superseded Source Docs

These files are historical references only:

- `docs/plans/superseded/2026-05-05-benchmark-progress-temporalization.md`
- `docs/plans/superseded/2026-05-09-server-category-rollout.md`
- `docs/plans/superseded/2026-05-12-pt1-missing-slot-repair-category-hardening.md`
- `docs/plans/superseded/2026-05-12-pt1-readiness-llm-contract-hardening.md`
