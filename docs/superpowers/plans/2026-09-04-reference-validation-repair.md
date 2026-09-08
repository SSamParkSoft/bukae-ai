# Reference Validation Repair Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement task by task. Steps use checkbox syntax.

**Goal:** Send each repairable Reference V3 validation failure to its existing field repair schema, up to three rounds.

**Architecture:** `contracts.py` creates typed diagnostics. Existing Gemini engine consumes path and rule, then keeps current three-round targeted repair loop.

**Tech Stack:** Python 3.12, `unittest`, Gemini structured output.

## Global Constraints

- Keep V3 rules and `_REFERENCE_VALIDATION_REPAIR_MAX_ROUNDS = 3`.
- No generic retry, fallback, prompt/schema, Backend, or DB change.
- Diagnostics never contain model or user content.

---

### Task 1: Label direct V3 validation failures

**Files:**
- Modify: `src/platform/reference_intelligence/contracts.py:153-244,365,871-980`
- Test: `tests/test_reference_analysis_single_call.py:820-950`

**Interfaces:**
- Consumes: `_contract_error(message, field, rule, value, actual_count)`.
- Produces: `ReferenceIntelligenceContractError.diagnostic` with typed field and rule.

- [ ] **Step 1: Write failing direct-validator tests**

Use a payload with `frameworkStages[0].videoEvidence = []`. Assert `validation_path` is `frameworkStages[0].videoEvidence`, rule is not `UNLABELED_CONTRACT_BRANCH`, and test sentinel content is absent from diagnostic. Add matching direct scene, transcript, string-list, and size cases.

- [ ] **Step 2: Verify failure**

Run `./venv/bin/python -m unittest tests.test_reference_analysis_single_call.ReferenceAnalysisContractTest`. Expected: raw branch reports `UNLABELED_CONTRACT_BRANCH`.

- [ ] **Step 3: Implement minimum labeling**

Replace every direct V3 `ReferenceIntelligenceContractError` raise with `_contract_error`. Each gets actual V3 field path and existing rule vocabulary. Version, size, duration, and structural shape use explicit terminal rules. Do not parse exception text.

- [ ] **Step 4: Prioritize nested evidence repair**

In `reference_validation_repair_family`, map paths containing `.videoEvidence` to `videoEvidence` before generic `frameworkStages` routing.

- [ ] **Step 5: Verify and commit**

Run `./venv/bin/python -m unittest tests.test_reference_analysis_single_call.ReferenceAnalysisContractTest`; expected exit 0. Commit changed contracts and tests with `fix(reference): label repairable validation failures`.

### Task 2: Cover targeted video-evidence repair

**Files:**
- Modify: `tests/test_reference_analysis_single_call.py:948-1120`
- Verify: `src/platform/benchmark/engines/gemini_direct_engine.py:402-481`

**Interfaces:**
- Consumes: `reference_validation_repair_family()` and `_merge_reference_validation_repair()`.
- Produces: valid V3 result after one `videoEvidence` replacement request.

- [ ] **Step 1: Replace obsolete terminal-evidence test**

First mocked Gemini result has empty stage video evidence. Second mocked result is only `{"videoEvidence": valid_evidence}`. Assert canonical V3 result and two total Gemini calls. Assert second request schema exposes only `videoEvidence`.

- [ ] **Step 2: Run focused engine test**

Run `./venv/bin/python -m unittest tests.test_reference_analysis_single_call.ReferenceAnalysisContractTest`. Expected: repairable evidence succeeds through targeted repair; terminal version and shape remain terminal.

- [ ] **Step 3: Commit**

Commit changed test with `test(reference): cover bounded evidence repair`.

### Task 3: Final verification

**Files:**
- Verify: `src/platform/reference_intelligence/contracts.py`
- Verify: `tests/test_reference_analysis_single_call.py`

- [ ] **Step 1: Check docs**

Run `./venv/bin/python scripts/check_agent_docs.py`; expected exit 0.

- [ ] **Step 2: Run regression tests**

Run `./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_benchmark_engine_resolver`; expected exit 0.

- [ ] **Step 3: Inspect scope**

Run `git diff origin/main -- src/platform/reference_intelligence/contracts.py tests/test_reference_analysis_single_call.py`; expected only typed diagnostics, evidence routing, and tests.
