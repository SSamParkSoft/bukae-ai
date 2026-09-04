# Reference Empty Response Retry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Retry transient empty Gemini Reference responses up to three total requests and log safe provider diagnostics.

**Architecture:** Keep retry logic inside Reference primary generation so it reuses the already-prepared video input. The parser emits three allowlisted provider diagnostic fields before throwing a retryable empty-response error; validation repair and source fallback remain unchanged.

**Tech Stack:** Python, `google-genai`, `unittest`.

## Global Constraints

- No response text, prompt, source URL, or video content in logs.
- Three total primary generation attempts for an empty response.
- Do not retry malformed JSON or contract validation failures.

---

### Task 1: Empty-response diagnostics and retry

**Files:**
- Modify: `src/platform/benchmark/engines/gemini_direct_engine.py`
- Test: `tests/test_reference_analysis_single_call.py`

**Interfaces:**
- Produces: retryable `GeminiDirectAnalysisResponseError` for an empty response.
- Produces: `reference_empty_response` and `reference_empty_response_retry` workflow log markers.

- [ ] **Step 1: Write failing tests**

Add tests with `SimpleNamespace` Gemini responses that assert a valid second response succeeds after one empty first response, and three empty responses fail after exactly three calls. Assert log marker fields are limited to finish reason, prompt feedback, safety ratings, and retry counters.

- [ ] **Step 2: Run focused tests**

Run: `./venv/bin/python -m unittest tests.test_reference_analysis_single_call`

Expected: new tests fail because empty responses are terminal after one call.

- [ ] **Step 3: Implement minimal retry path**

Add an empty-response retry flag, a three-attempt loop around primary generation plus parsing, and allowlisted response diagnostic extraction. Retry only this typed error with existing delay setting.

- [ ] **Step 4: Run focused tests**

Run: `./venv/bin/python -m unittest tests.test_reference_analysis_single_call`

Expected: all tests pass.

- [ ] **Step 5: Run repository checks**

Run: `./venv/bin/python scripts/check_agent_docs.py && ./venv/bin/python -m unittest tests.test_reference_analysis_single_call tests.test_benchmark_engine_resolver`

Expected: both commands pass.
