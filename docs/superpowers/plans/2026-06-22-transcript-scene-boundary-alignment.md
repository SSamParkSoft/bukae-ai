# Transcript Scene Boundary Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make benchmark scene time ranges cover the transcript units already assigned to each scene, so sentence tails are not cut by visual-only boundaries.

**Architecture:** Keep Gemini direct analysis as the source of scene meaning and visual summaries. Treat transcript extraction timing as the stronger source for sentence/unit completeness after scene assignment, and adjust only contradictory scene boundaries. No API, DB, or frontend contract changes.

**Tech Stack:** Python 3.11, unittest, existing `src/platform/benchmark/transcript_extraction.py` normalization pipeline.

## Global Constraints

- AI worker only; do not change backend, frontend, API schemas, or DB schemas.
- Do not globally rebuild scenes from transcript timing.
- Only adjust scene boundaries when a scene already owns a spoken/display unit whose observed time range falls outside that scene.
- Ignore global overlays for boundary expansion.
- Preserve contiguous scene timelines by moving the next scene start when a previous scene end is extended.

---

### Task 1: Regression Test

**Files:**
- Modify: `/Users/phw/bukae-ai/tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes: `apply_transcript_payload_to_normalized_analysis(normalized_payload, transcript_payload)`
- Produces: a failing regression proving scene2 `2.78~6.58` expands to cover `아우라가 있습니다` through `8.5`.

- [ ] Add a unittest fixture with scene2 owning `d_006` and `ss_003`, while its `end_time_sec` is too early.
- [ ] Assert normalized scene2 and benchmark breakdown scene2 end at `8.5`.
- [ ] Assert scene3 starts at `8.5`.
- [ ] Assert scene2 `spoken_transcript` includes `아우라가 있습니다`.

### Task 2: Boundary Alignment Implementation

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/transcript_extraction.py`

**Interfaces:**
- Consumes: normalized scenes plus transcript segments.
- Produces: aligned scenes where owned segment timing is reflected in `start_time_sec`, `end_time_sec`, `duration_sec`, and `time_range`.

- [ ] Build segment lookup from transcript segments by stable ids when present and by existing assigned segment grouping otherwise.
- [ ] After `_merge_analysis_scene_transcripts`, compute each scene's owned non-overlay segment range.
- [ ] Expand scene start/end to cover owned ranges.
- [ ] Preserve contiguous boundaries by setting the next scene start to the previous scene end when the previous end crosses it.
- [ ] Update `duration_sec` and `time_range` for adjusted scenes.
- [ ] Apply the same aligned scene list to `normalized_analysis_tabs.structure.scenes`, `benchmark_breakdown.scenes`, and `benchmark_scene_transcripts`.

### Task 3: Verification

**Files:**
- Test: `/Users/phw/bukae-ai/tests/test_benchmark_transcript_extraction.py`

- [ ] Run `./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction`.
- [ ] Run `./venv/bin/python scripts/check_agent_docs.py`.
- [ ] Review `git diff` to ensure no frontend/backend/API contract changes.
