# Overlay Scope Normalization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Normalize OCR overlay segments into exclusive global/local/display scopes so persistent titles are preserved without leaking into normal captions.

**Architecture:** Keep LLM OCR fields as raw evidence and add server-derived overlay scope during transcript normalization. Apply global overlays to every scene, keep local overlays only on matched scenes, and exclude all overlays from `display_script` and display coverage.

**Tech Stack:** Python, existing benchmark transcript normalization utilities, pytest.

---

### Task 1: Add Overlay Scope Classification

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/transcript_extraction.py`
- Test: `/Users/phw/bukae-ai/tests/test_benchmark_transcript_extraction.py`

- [ ] Add tests for multi-chunk global overlay, local-only overlay, single-chunk title overlay, and exclusive global/local behavior.
- [ ] Add helpers that classify `ON_SCREEN_TEXT` into `global_overlay`, `local_overlay`, or `display_caption`.
- [ ] Use normalized text, chunk distribution, role/type, and text length to decide global eligibility.
- [ ] Ensure global normalized texts are removed from local candidates.

### Task 2: Apply Classification to Scene Transcript Assignment

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/transcript_extraction.py`
- Test: `/Users/phw/bukae-ai/tests/test_benchmark_transcript_extraction.py`

- [ ] Inject global overlay segments into every timed scene during scene assignment.
- [ ] Keep local overlays on the existing time-overlap path.
- [ ] Preserve existing `overlay_text` compatibility while adding derived scope metadata on compact units where useful.
- [ ] Keep `display_script` free of both global and local overlays.

### Task 3: Verify

**Files:**
- Test: `/Users/phw/bukae-ai/tests/test_benchmark_transcript_extraction.py`

- [ ] Run `venv/bin/python -m pytest tests/test_benchmark_transcript_extraction.py -q`.
- [ ] Confirm existing overlay tests still pass.
- [ ] Commit with `[bukae-ai] feat: 고정자막 스코프 정규화`.
