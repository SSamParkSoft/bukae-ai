# LLM-Selected Transcript Chunk Boundaries Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent chunk-boundary narration fragments such as `안 / 입습니다.` from being re-emitted by choosing natural narration chunk boundaries near the configured target and passing the previous LLM-extracted narration tail into the next chunk prompt.

**Architecture:** Keep Faster Whisper as timing-only evidence. Build deterministic boundary candidates from Faster Whisper word timestamps, ask a small Gemini boundary chooser to select the best sentence-safe cut near the target, then run transcript extraction chunks with zero overlap and previous LLM narration tail context. Keep normalizer suffix dedupe as a safety net, not as the primary fix.

**Tech Stack:** Python 3.11, Gemini direct benchmark engine, Faster Whisper word timestamps, existing unittest suite.

## Global Constraints

- Scope is `bukae-ai` only.
- Do not use Faster Whisper wording as source-of-truth narration text.
- Previous chunk context text must come from the previous chunk's LLM narration extraction result, not from Faster Whisper.
- User will remove/disable fixed env overlap separately; implementation must not depend on a fixed overlap value being present.
- Chunk overlap should be `0` when LLM-selected boundary mode is active.
- Next chunk may receive previous tail context only as an exclusion guard, not as extractable content.
- Existing transcript normalizer suffix dedupe should remain as a defensive guard for model drift.
- No frontend, backend API, or DB contract changes.

---

## File Structure

- Modify: `src/platform/benchmark/engines/gemini_transcript_extraction_runner.py`
  - Owns transcript extraction runtime flow, chunk range creation, Gemini calls, and chunk trace metadata.
- Create: `src/platform/benchmark/transcript_chunk_boundaries.py`
  - Pure helpers for FW timing candidate construction, boundary-choice request payloads, chosen boundary validation, and previous-tail context extraction from LLM chunk payloads.
- Create: `src/platform/benchmark/prompts/gemini_transcript_boundary_prompt.py`
  - Prompt and response schema for selecting a sentence-safe boundary from deterministic candidates.
- Modify: `src/platform/benchmark/prompts/gemini_narration_extraction_prompt.py`
  - Add optional previous narration tail context to narration chunk prompts.
- Modify: `src/platform/benchmark/prompts/gemini_subtitle_ocr_extraction_prompt.py`
  - Add optional previous display tail context only if OCR chunking shares the same dynamic ranges.
- Modify: `src/platform/benchmark/transcript_extraction.py`
  - Add a narrow suffix-fragment safety dedupe for boundary-adjacent speech fragments that leak through despite zero-overlap chunking.
- Modify: `tests/test_benchmark_transcript_extraction.py`
  - Add unit tests for boundary candidate selection, previous-tail prompt exclusion, and final merge behavior.

---

### Task 1: Boundary Candidate Helper

**Files:**
- Create: `src/platform/benchmark/transcript_chunk_boundaries.py`
- Test: `tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes: Faster Whisper word segments with `text`, `start_time_sec`, `end_time_sec`.
- Produces:
  - `build_transcript_boundary_candidates(words, target_sec, search_window_sec=4.0) -> list[dict[str, Any]]`
  - `fallback_transcript_boundary(candidates, target_sec, hard_end_sec) -> float`

- [ ] **Step 1: Write failing tests**

Add tests that prove FW is used only for timing candidates:

```python
def test_builds_sentence_end_boundary_candidates_from_fw_timing_only(self):
    from src.platform.benchmark.transcript_chunk_boundaries import build_transcript_boundary_candidates

    words = [
        {"text": "이런", "start_time_sec": 18.4, "end_time_sec": 18.72},
        {"text": "옷", "start_time_sec": 18.72, "end_time_sec": 18.92},
        {"text": "절대", "start_time_sec": 18.92, "end_time_sec": 19.08},
        {"text": "안", "start_time_sec": 19.08, "end_time_sec": 19.32},
        {"text": "입습니다.", "start_time_sec": 19.32, "end_time_sec": 19.6},
        {"text": "여러분이", "start_time_sec": 19.9, "end_time_sec": 20.66},
    ]

    candidates = build_transcript_boundary_candidates(words, target_sec=20.0)

    self.assertEqual(candidates[0]["time_sec"], 19.6)
    self.assertEqual(candidates[0]["reason"], "speech_sentence_end")
    self.assertEqual(candidates[0]["source"], "faster_whisper_timing")
    self.assertNotIn("sentence_text", candidates[0])
```

- [ ] **Step 2: Run the focused failing test**

Run:

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction.TestBenchmarkTranscriptExtraction.test_builds_sentence_end_boundary_candidates_from_fw_timing_only
```

Expected: import failure for `transcript_chunk_boundaries`.

- [ ] **Step 3: Implement the helper**

Implement a pure module with Korean sentence-ending heuristics:

```python
from __future__ import annotations

from typing import Any

_SENTENCE_ENDINGS = ("다.", "요.", "죠.", "니다.", "습니다.", "세요.", "습니다!", "요!", "다!")


def build_transcript_boundary_candidates(
    words: list[dict[str, Any]],
    *,
    target_sec: float,
    search_window_sec: float = 4.0,
) -> list[dict[str, Any]]:
    start = float(target_sec) - float(search_window_sec)
    end = float(target_sec) + float(search_window_sec)
    candidates: list[dict[str, Any]] = []
    for word in words:
        text = str(word.get("text") or "").strip()
        word_end = _number(word.get("end_time_sec"))
        if word_end is None or word_end < start or word_end > end:
            continue
        if _is_sentence_end(text):
            candidates.append(
                {
                    "time_sec": round(word_end, 3),
                    "distance_to_target_sec": round(abs(word_end - target_sec), 3),
                    "reason": "speech_sentence_end",
                    "source": "faster_whisper_timing",
                }
            )
    candidates.sort(key=lambda item: (item["distance_to_target_sec"], item["time_sec"]))
    return candidates


def fallback_transcript_boundary(
    candidates: list[dict[str, Any]],
    *,
    target_sec: float,
    hard_end_sec: float,
) -> float:
    if candidates:
        return float(candidates[0]["time_sec"])
    return min(float(target_sec), float(hard_end_sec))


def _is_sentence_end(text: str) -> bool:
    return any(text.endswith(ending) for ending in _SENTENCE_ENDINGS)


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
```

- [ ] **Step 4: Run tests**

Run the focused test and then:

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
cd /Users/phw/bukae-ai
git add src/platform/benchmark/transcript_chunk_boundaries.py tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: 전사 청크 경계 후보 생성"
```

---

### Task 2: Boundary Chooser Prompt

**Files:**
- Create: `src/platform/benchmark/prompts/gemini_transcript_boundary_prompt.py`
- Test: `tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes deterministic candidate boundaries and short nearby context.
- Produces:
  - `build_gemini_transcript_boundary_prompt(target_sec, candidates, previous_tail, nearby_display_texts) -> str`
  - `GEMINI_TRANSCRIPT_BOUNDARY_RESPONSE_SCHEMA`

- [ ] **Step 1: Write failing prompt tests**

```python
def test_boundary_prompt_forbids_fw_wording_as_tail_source(self):
    from src.platform.benchmark.prompts.gemini_transcript_boundary_prompt import (
        build_gemini_transcript_boundary_prompt,
    )

    prompt = build_gemini_transcript_boundary_prompt(
        target_sec=20.0,
        candidates=[{"time_sec": 19.6, "reason": "speech_sentence_end"}],
        previous_tail={"text": "이런 옷 절대 안 입습니다.", "source": "previous_chunk_llm_narration"},
        nearby_display_texts=["이런 옷 절대 안 입습니다", "여러분이 생각하는 특징이"],
    )

    self.assertIn("previous_chunk_llm_narration", prompt)
    self.assertIn("Faster Whisper", prompt)
    self.assertIn("타이밍 후보", prompt)
    self.assertIn("문장 텍스트 source로 사용하지 마세요", prompt)
```

- [ ] **Step 2: Run the focused failing test**

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction.TestBenchmarkTranscriptExtraction.test_boundary_prompt_forbids_fw_wording_as_tail_source
```

Expected: import failure.

- [ ] **Step 3: Implement prompt module**

The prompt must be short and decision-only:

```python
from __future__ import annotations

from typing import Any


GEMINI_TRANSCRIPT_BOUNDARY_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "selected_boundary_sec": {"type": "number"},
        "reason": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["selected_boundary_sec", "reason", "confidence"],
}


def build_gemini_transcript_boundary_prompt(
    *,
    target_sec: float,
    candidates: list[dict[str, Any]],
    previous_tail: dict[str, Any] | None = None,
    nearby_display_texts: list[str] | None = None,
) -> str:
    return (
        "당신은 BUKAE 전사 청크 경계 선택기입니다.\n"
        "목표는 다음 전사 청크가 이전 문장의 꼬리를 반복하지 않도록, 목표 시간 근처에서 문장이 끝나는 경계를 고르는 것입니다.\n\n"
        "규칙:\n"
        "- JSON으로만 답하세요.\n"
        "- 후보 중 하나의 selected_boundary_sec만 고르세요.\n"
        "- Faster Whisper는 타이밍 후보 생성용입니다. Faster Whisper 문구를 문장 텍스트 source로 사용하지 마세요.\n"
        "- previous_tail은 이전 청크 LLM 나레이션 결과이며, 다음 청크에서 반복 배제할 문장입니다.\n"
        "- 화면 자막은 흐름 보조 근거일 뿐, 나레이션 문장을 새로 만들지 마세요.\n\n"
        f"target_sec: {target_sec:.3f}\n"
        f"candidates: {candidates}\n"
        f"previous_tail: {previous_tail or {}}\n"
        f"nearby_display_texts: {nearby_display_texts or []}\n"
    )
```

- [ ] **Step 4: Run tests**

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
cd /Users/phw/bukae-ai
git add src/platform/benchmark/prompts/gemini_transcript_boundary_prompt.py tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: 전사 청크 경계 선택 프롬프트 추가"
```

---

### Task 3: Previous LLM Tail Context In Chunk Prompts

**Files:**
- Modify: `src/platform/benchmark/prompts/gemini_narration_extraction_prompt.py`
- Modify: `src/platform/benchmark/prompts/gemini_subtitle_ocr_extraction_prompt.py` only if active OCR chunk prompt uses the same chunk ranges.
- Test: `tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes `previous_narration_tail: dict[str, Any] | None`.
- Produces prompt text instructing the LLM to exclude the previous LLM sentence and tail fragments.

- [ ] **Step 1: Write failing prompt test**

```python
def test_narration_chunk_prompt_excludes_previous_llm_tail(self):
    from src.platform.benchmark.prompts.gemini_narration_extraction_prompt import (
        build_gemini_benchmark_narration_chunk_prompt,
    )

    prompt = build_gemini_benchmark_narration_chunk_prompt(
        start_time_sec=19.6,
        end_time_sec=27.884,
        previous_narration_tail={
            "text": "이런 옷 절대 안 입습니다.",
            "source": "previous_chunk_llm_narration",
            "end_time_sec": 19.6,
        },
    )

    self.assertIn("이전 청크 LLM 나레이션", prompt)
    self.assertIn("이런 옷 절대 안 입습니다.", prompt)
    self.assertIn("꼬리 fragment", prompt)
    self.assertIn("다시 출력하지 마세요", prompt)
```

- [ ] **Step 2: Run the focused failing test**

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction.TestBenchmarkTranscriptExtraction.test_narration_chunk_prompt_excludes_previous_llm_tail
```

Expected: `previous_narration_tail` parameter error.

- [ ] **Step 3: Add optional prompt context**

Extend the active narration chunk prompt builder signature with `previous_narration_tail: dict[str, Any] | None = None`, then append:

```python
def _previous_tail_prompt_block(previous_narration_tail: dict[str, Any] | None) -> str:
    if not previous_narration_tail:
        return ""
    text = " ".join(str(previous_narration_tail.get("text") or "").split())
    if not text:
        return ""
    return (
        "\n이전 청크 LLM 나레이션 경계 context:\n"
        f"- 이전 청크는 다음 문장으로 끝났습니다: \"{text}\"\n"
        "- 이 문장 또는 이 문장의 꼬리 fragment를 이번 청크 SPEECH segment로 다시 출력하지 마세요.\n"
        "- 예: 마지막 어절, 종결어미, 짧은 반복 조각은 새 발화가 아니라 경계 context입니다.\n"
        "- 단, 이 문장 이후 새로 시작되는 발화는 정상적으로 추출하세요.\n"
    )
```

- [ ] **Step 4: Wire all narration prompt call sites**

Find every active call to `build_gemini_benchmark_narration_chunk_prompt` and pass `previous_narration_tail` when the chunk has a previous chunk result. Calls without previous chunk must pass nothing and preserve current behavior.

- [ ] **Step 5: Run tests**

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
cd /Users/phw/bukae-ai
git add src/platform/benchmark/prompts/gemini_narration_extraction_prompt.py src/platform/benchmark/prompts/gemini_subtitle_ocr_extraction_prompt.py tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: 이전 청크 나레이션 꼬리 배제"
```

---

### Task 4: Runtime Chunk Boundary Selection

**Files:**
- Modify: `src/platform/benchmark/engines/gemini_transcript_extraction_runner.py`
- Modify: `src/platform/benchmark/transcript_chunk_boundaries.py`
- Test: `tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes FW probe segments from existing `speech_probe`.
- Produces chunk ranges with zero overlap and trace metadata:
  - `boundary_mode: "llm_selected_sentence_boundary"`
  - `selected_boundary_sec`
  - `previous_tail_context_used`

- [ ] **Step 1: Write failing range test**

Use a pure helper test before touching runtime threading:

```python
def test_resolves_zero_overlap_chunk_ranges_from_selected_boundaries(self):
    from src.platform.benchmark.transcript_chunk_boundaries import build_chunk_ranges_from_boundaries

    ranges = build_chunk_ranges_from_boundaries(
        duration_sec=27.884,
        selected_boundaries=[19.6],
    )

    self.assertEqual(ranges, [(0.0, 19.6), (19.6, 27.884)])
```

- [ ] **Step 2: Implement pure range helper**

```python
def build_chunk_ranges_from_boundaries(
    *,
    duration_sec: float,
    selected_boundaries: list[float],
) -> list[tuple[float, float]]:
    boundaries = [0.0]
    boundaries.extend(float(value) for value in selected_boundaries if 0.0 < float(value) < float(duration_sec))
    boundaries.append(float(duration_sec))
    normalized = sorted(set(round(value, 3) for value in boundaries))
    return [(normalized[index], normalized[index + 1]) for index in range(len(normalized) - 1)]
```

- [ ] **Step 3: Add boundary chooser call**

In `gemini_transcript_extraction_runner.py`, before chunk extraction ranges are finalized:

1. Build candidates near each target boundary from FW word timestamps.
2. Call Gemini with `build_gemini_transcript_boundary_prompt`.
3. Validate selected boundary is one of the provided candidates or within `0.15s` of a candidate.
4. Fall back to deterministic nearest sentence-end candidate if the chooser fails.
5. Build chunk ranges from selected boundaries with no overlap.

- [ ] **Step 4: Pass previous LLM tail to next chunk**

After each narration chunk payload is normalized, extract the last complete `SPEECH` segment from that LLM payload:

```python
def previous_tail_from_chunk_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    speech_segments = [
        segment for segment in payload.get("segments") or []
        if str(segment.get("type") or "").upper() == "SPEECH" and str(segment.get("text") or "").strip()
    ]
    if not speech_segments:
        return None
    segment = speech_segments[-1]
    return {
        "text": str(segment.get("text") or "").strip(),
        "source": "previous_chunk_llm_narration",
        "start_time_sec": segment.get("start_time_sec"),
        "end_time_sec": segment.get("end_time_sec"),
    }
```

Pass this object into the next narration chunk prompt. Do not populate it from FW text.

- [ ] **Step 5: Add trace metadata**

Each chunk trace should include:

```python
"boundary_mode": "llm_selected_sentence_boundary",
"previous_narration_tail_text": previous_tail["text"] if previous_tail else "",
"previous_tail_context_used": bool(previous_tail),
```

The final `transcript_extraction` metadata should include selected boundaries for debugging.

- [ ] **Step 6: Run focused tests**

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: all tests pass.

- [ ] **Step 7: Commit**

```bash
cd /Users/phw/bukae-ai
git add src/platform/benchmark/engines/gemini_transcript_extraction_runner.py src/platform/benchmark/transcript_chunk_boundaries.py tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: LLM 선택 경계로 전사 청크 분할"
```

---

### Task 5: Boundary Fragment Safety Dedupe

**Files:**
- Modify: `src/platform/benchmark/transcript_extraction.py`
- Test: `tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes merged chunk segments.
- Produces final `benchmark_transcript.segments` without suffix replay fragments.

- [ ] **Step 1: Write regression test**

```python
def test_drops_boundary_tail_fragment_replayed_after_previous_llm_sentence(self):
    payload = merge_benchmark_transcript_chunks(
        [
            {
                "chunk_index": 1,
                "start_time_sec": 0.0,
                "end_time_sec": 19.6,
                "payload": {
                    "segments": [
                        {
                            "index": 1,
                            "start_time_sec": 18.4,
                            "end_time_sec": 19.6,
                            "type": "SPEECH",
                            "text": "이런 옷 절대 안 입습니다.",
                            "confidence": "OBSERVED",
                            "notes": "",
                        }
                    ]
                },
            },
            {
                "chunk_index": 2,
                "start_time_sec": 19.6,
                "end_time_sec": 27.884,
                "payload": {
                    "segments": [
                        {
                            "index": 1,
                            "start_time_sec": 19.6,
                            "end_time_sec": 19.8,
                            "type": "SPEECH",
                            "text": "입습니다.",
                            "confidence": "PARTIAL",
                            "notes": "",
                        },
                        {
                            "index": 2,
                            "start_time_sec": 19.9,
                            "end_time_sec": 23.34,
                            "type": "SPEECH",
                            "text": "여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.",
                            "confidence": "OBSERVED",
                            "notes": "",
                        },
                    ]
                },
            },
        ],
        duration_sec=27.884,
    )

    self.assertEqual(
        payload["full_spoken_transcript"],
        "이런 옷 절대 안 입습니다. 여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.",
    )
    self.assertEqual(payload["coverage_report"]["deduped_segment_count"], 1)
```

- [ ] **Step 2: Run failing test**

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction.TestBenchmarkTranscriptExtraction.test_drops_boundary_tail_fragment_replayed_after_previous_llm_sentence
```

Expected: duplicate `입습니다.` remains before implementation.

- [ ] **Step 3: Implement suffix-fragment dedupe**

In `_merge_chunk_segments` or the nearest existing dedupe stage, drop a later `SPEECH` segment when:

- previous kept `SPEECH` text ends with the normalized new segment text
- new segment duration is short, for example `<= 0.8s`
- new segment starts within `0.5s` of previous kept segment end
- segment type is the same

Do not dedupe true repeated speech with a non-overlap gap; keep existing `test_preserves_true_repeated_speech_lines_after_non_overlap_gap` passing.

- [ ] **Step 4: Run transcript tests**

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
cd /Users/phw/bukae-ai
git add src/platform/benchmark/transcript_extraction.py tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: 경계 꼬리 발화 중복 제거"
```

---

### Task 6: End-to-End Regression For Scene 5/6

**Files:**
- Modify: `tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes final normalized transcript and analysis scene payload.
- Produces expected scene transcript ownership:
  - scene 5 owns `이런 옷 절대 안 입습니다.`
  - scene 6 owns `여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.`

- [ ] **Step 1: Add regression test**

Create a compact payload based on the reported failure:

```python
def test_payoff_and_cta_keep_separate_llm_narration_after_boundary_merge(self):
    normalized = {
        "normalized_analysis_tabs": {
            "structure": {
                "scenes": [
                    {
                        "scene_number": 5,
                        "scene_role": "payoff",
                        "start_time_sec": 18.12,
                        "end_time_sec": 20.376,
                        "scene_transcript": {"display_unit_ids": ["d_014"]},
                    },
                    {
                        "scene_number": 6,
                        "scene_role": "cta",
                        "start_time_sec": 20.376,
                        "end_time_sec": 27.884,
                        "scene_transcript": {"display_unit_ids": ["d_015", "d_016"]},
                    },
                ]
            }
        }
    }
    transcript = normalize_benchmark_transcript_payload(
        {
            "segments": [
                {
                    "index": 1,
                    "type": "SPEECH",
                    "text": "이런 옷 절대 안 입습니다.",
                    "start_time_sec": 18.4,
                    "end_time_sec": 19.6,
                    "confidence": "OBSERVED",
                },
                {
                    "index": 2,
                    "type": "SPEECH",
                    "text": "여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.",
                    "start_time_sec": 19.9,
                    "end_time_sec": 23.34,
                    "confidence": "OBSERVED",
                },
                {
                    "index": 3,
                    "type": "ON_SCREEN_TEXT",
                    "text": "이런 옷 절대 안 입습니다",
                    "start_time_sec": 18.5,
                    "end_time_sec": 19.9,
                    "confidence": "OBSERVED",
                },
                {
                    "index": 4,
                    "type": "ON_SCREEN_TEXT",
                    "text": "여러분이 생각하는 특징이",
                    "start_time_sec": 19.5,
                    "end_time_sec": 21.9,
                    "confidence": "OBSERVED",
                },
                {
                    "index": 5,
                    "type": "ON_SCREEN_TEXT",
                    "text": "댓글로 남겨 주세요",
                    "start_time_sec": 21.5,
                    "end_time_sec": 23.9,
                    "confidence": "OBSERVED",
                },
            ]
        }
    )

    result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
    scenes = result["benchmark_scene_transcripts"]["scenes"]

    self.assertEqual(scenes[0]["spoken_transcript"], "이런 옷 절대 안 입습니다.")
    self.assertEqual(scenes[1]["spoken_transcript"], "여러분이 생각하는 특징이 또 있다면 댓글로 남겨주세요.")
    self.assertFalse(scenes[0]["spoken_transcript_inference"])
    self.assertFalse(scenes[1]["spoken_transcript_inference"])
```

- [ ] **Step 2: Run regression**

```bash
cd /Users/phw/bukae-ai && ./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction.TestBenchmarkTranscriptExtraction.test_payoff_and_cta_keep_separate_llm_narration_after_boundary_merge
```

Expected: pass after Tasks 1-5. If it fails, fix assignment by using finalized LLM sentence segments, not FW text.

- [ ] **Step 3: Run full local verification**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
./venv/bin/python -m unittest tests.test_gemini_direct_engine_repair_loop
./venv/bin/python -m ruff check src/platform/benchmark/engines/gemini_transcript_extraction_runner.py src/platform/benchmark/transcript_chunk_boundaries.py src/platform/benchmark/transcript_extraction.py tests/test_benchmark_transcript_extraction.py
./venv/bin/python scripts/check_agent_docs.py
```

Expected: all pass. Requests dependency warnings are acceptable if tests pass.

- [ ] **Step 4: Commit**

```bash
cd /Users/phw/bukae-ai
git add tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: 페이오프 CTA 나레이션 경계 회귀 테스트"
```

---

## Self-Review

**Spec coverage:** The plan keeps FW as timing-only evidence, uses previous chunk LLM narration as tail context, removes reliance on overlap, keeps suffix dedupe as a safety net, and validates the reported scene 5/6 failure.

**Placeholder scan:** No placeholder implementation steps are required for the critical behavior. The runtime wiring step intentionally references existing runner call sites because the file already owns chunk orchestration.

**Type consistency:** Boundary helpers return plain dict/list types consistent with existing benchmark code. Prompt modules use existing `dict[str, Any]` schema style.

## Execution Notes

- Env overlap removal is intentionally excluded because the user will do it.
- If the boundary chooser LLM call fails, fallback must choose the nearest FW timing sentence-end candidate and continue.
- If no FW sentence-end candidate exists near the target, keep the old target boundary with previous-tail prompt context and suffix dedupe safety.
- GPU server sync requires the `bukae-gpu` SSH alias to exist locally; current environment could not resolve it in the previous attempt.
