# Full Timeline Scene Script Resolution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use inline execution for this session. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build full-video narration/subtitle timelines before assigning text to existing scene buckets, preventing scene-boundary transcript drops and duplicates.

**Architecture:** Keep the existing UI/API scene schema unchanged. Add a full timeline alignment layer inside `scene_script_resolution` that treats FW words as order/time anchors and LLM text as wording, then assigns each narration/subtitle unit to exactly one existing scene bucket.

**Tech Stack:** Python, existing `scene_script_resolution` helpers, `unittest`.

---

### Task 1: Add Timeline Unit Tests

**Files:**
- Modify: `tests/test_scene_script_resolution.py`

- [ ] Add regression tests for preserving LLM wording when FW wording differs.
- [ ] Add regression tests for assigning boundary units to only one scene.
- [ ] Run focused tests and confirm they fail before implementation.

### Task 2: Add Timeline Builder

**Files:**
- Create: `src/platform/benchmark/scene_script_resolution/timeline.py`
- Modify: `src/platform/benchmark/scene_script_resolution/evidence.py`

- [ ] Build narration sentence units from `full_spoken_transcript`.
- [ ] Align narration units to `speech_confirmation_segments` by token overlap and order.
- [ ] Build subtitle units from full subtitle/on-screen evidence where timing exists.
- [ ] Assign every unit to exactly one existing scene using overlap, start-scene, midpoint fallback.

### Task 3: Apply Timeline Results

**Files:**
- Modify: `src/platform/benchmark/scene_script_resolution/resolver.py`

- [ ] Apply timeline-derived `spoken_transcript` and subtitle fields before scene-local fallback.
- [ ] Keep existing retry/validation logging and yellow-badge correction behavior.
- [ ] Preserve fallback behavior when full timeline sources are absent.

### Task 4: Verify

**Commands:**
- `./venv/bin/python -m unittest tests.test_scene_script_resolution`
- `./venv/bin/python scripts/check_agent_docs.py`

- [ ] Commit with `[bukae-ai] feat: 전체 타임라인 기반 씬 스크립트 보정`.
