# Benchmark Analysis Repair Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent long benchmark videos from saving incomplete or over-compressed scene analysis by validating coverage and asking Gemini for a targeted repair.

**Architecture:** The normalizer owns deterministic scene validation and produces structured failure reasons. The Gemini direct engine owns the repair call, merges repaired scenes into the original analysis payload, and normalizes again before returning a result.

**Tech Stack:** Python 3.12, Gemini `google-genai`, existing unittest suite.

---

### Task 1: Scene Validation Contract

**Files:**
- Modify: `src/platform/benchmark/normalizers/gemini_frontend_analysis.py`
- Test: `tests/test_gemini_frontend_analysis_normalizer.py`

- [ ] Add a public validation helper that checks source duration coverage with a 2 second tolerance.
- [ ] Add a density check that flags one scene carrying too many sentence-like transcript fragments.
- [ ] Keep truly short/simple 2-scene videos valid, but reject 20초+ over-compressed timelines.
- [ ] Treat middle timeline gaps as a separate repair issue from tail coverage gaps.

### Task 2: Gemini Repair Loop

**Files:**
- Modify: `src/platform/benchmark/engines/gemini_direct_engine.py`
- Modify: `src/platform/benchmark/prompts/gemini_direct_analysis_prompt.py`
- Test: `tests/test_gemini_frontend_analysis_normalizer.py`

- [ ] After parsing the first Gemini response, validate normalized scene coverage.
- [ ] If validation fails, send the same video plus a targeted Korean repair prompt.
- [ ] Merge repaired `structure.scenes` into the original payload, then validate and normalize again.
- [ ] Allow one repair attempt to avoid runaway cost.

### Task 3: Verification

**Files:**
- Test: `tests/test_gemini_frontend_analysis_normalizer.py`

- [ ] Run the focused normalizer tests.
- [ ] Run benchmark transcript extraction tests to protect prior overlap fixes.
- [ ] Run the full test suite if the environment allows it.
- [ ] Commit and push to `main`.
