# Transcript Resume Repair Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When transcript extraction hits MAX_TOKENS, retry only the failed time range in smaller ordered subranges, merge successful results in canonical timeline order, and continue from the next range without redoing successful work.

**Architecture:** Add a small resume planner that turns one failed chunk range into stable ordered subranges with retry depth metadata. Update `GeminiBenchmarkTranscriptExtractionRunner` so MAX_TOKENS first tries subrange extraction, then falls back to compact retry for only the still-failed subrange. Keep final transcript merge deterministic by sorting by range start/end, parent chunk index, subchunk index, and segment time before downstream analysis.

**Tech Stack:** Python 3.12, `unittest`, existing Gemini benchmark transcript runner, existing `TranscriptChunkInputBuilder`, existing transcript normalization/merge helpers.

---

## File Structure

- Create `src/platform/benchmark/transcript_resume_planner.py`
  - Owns failed range splitting, retry-depth metadata, and stable ordering keys.
  - No Gemini calls and no payload normalization.
- Modify `src/platform/benchmark/engines/gemini_transcript_extraction_runner.py`
  - Uses resume planner only when a chunk fails with `max_tokens`.
  - Adds subrange retry trace fields: `parent_chunk_index`, `subchunk_index`, `retry_depth`, `parent_start_time_sec`, `parent_end_time_sec`.
  - Preserves existing compact retry as the terminal fallback.
- Modify `src/platform/benchmark/transcript_extraction.py`
  - If needed, ensure chunk/subchunk payload merge always sorts by absolute segment time and input order metadata before adjacent overlap cleanup.
- Create `tests/test_transcript_resume_planner.py`
  - Pure unit tests for range splitting and order keys.
- Modify `tests/test_benchmark_transcript_extraction.py` or create `tests/test_gemini_transcript_resume_retry.py`
  - Runner-level tests with fake Gemini responses and MAX_TOKENS failure.

---

### Task 1: Add Failed Range Resume Planner

**Files:**
- Create: `src/platform/benchmark/transcript_resume_planner.py`
- Create: `tests/test_transcript_resume_planner.py`

- [ ] **Step 1: Write planner tests**

Create `tests/test_transcript_resume_planner.py`:

```python
import unittest

from src.platform.benchmark.transcript_resume_planner import (
    TranscriptRetryRange,
    build_retry_subranges,
    order_retry_ranges,
)


class TranscriptResumePlannerTest(unittest.TestCase):
    def test_splits_failed_range_into_stable_ordered_subranges(self):
        ranges = build_retry_subranges(
            parent_chunk_index=2,
            start_time_sec=20.0,
            end_time_sec=40.0,
            retry_depth=1,
            target_subrange_seconds=8.0,
        )

        self.assertEqual(
            [
                (item.parent_chunk_index, item.subchunk_index, item.start_time_sec, item.end_time_sec, item.retry_depth)
                for item in ranges
            ],
            [
                (2, 1, 20.0, 28.0, 1),
                (2, 2, 28.0, 36.0, 1),
                (2, 3, 36.0, 40.0, 1),
            ],
        )

    def test_keeps_small_failed_range_as_single_compact_candidate(self):
        ranges = build_retry_subranges(
            parent_chunk_index=4,
            start_time_sec=12.0,
            end_time_sec=15.0,
            retry_depth=2,
            target_subrange_seconds=8.0,
        )

        self.assertEqual(len(ranges), 1)
        self.assertEqual(ranges[0].subchunk_index, 1)
        self.assertEqual(ranges[0].start_time_sec, 12.0)
        self.assertEqual(ranges[0].end_time_sec, 15.0)

    def test_order_retry_ranges_uses_time_then_parent_then_subchunk(self):
        ranges = [
            TranscriptRetryRange(2, 2, 28.0, 36.0, 1, 20.0, 40.0),
            TranscriptRetryRange(1, 1, 0.0, 8.0, 1, 0.0, 20.0),
            TranscriptRetryRange(2, 1, 20.0, 28.0, 1, 20.0, 40.0),
        ]

        ordered = order_retry_ranges(ranges)

        self.assertEqual([(item.parent_chunk_index, item.subchunk_index) for item in ordered], [(1, 1), (2, 1), (2, 2)])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
./venv/bin/python -m unittest tests.test_transcript_resume_planner
```

Expected: fail with `ModuleNotFoundError` for `transcript_resume_planner`.

- [ ] **Step 3: Implement planner**

Create `src/platform/benchmark/transcript_resume_planner.py`:

```python
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TranscriptRetryRange:
    parent_chunk_index: int
    subchunk_index: int
    start_time_sec: float
    end_time_sec: float
    retry_depth: int
    parent_start_time_sec: float
    parent_end_time_sec: float

    @property
    def duration_sec(self) -> float:
        return max(0.0, self.end_time_sec - self.start_time_sec)

    def order_key(self) -> tuple[float, float, int, int, int]:
        return (
            round(self.start_time_sec, 3),
            round(self.end_time_sec, 3),
            int(self.parent_chunk_index),
            int(self.subchunk_index),
            int(self.retry_depth),
        )


def build_retry_subranges(
    *,
    parent_chunk_index: int,
    start_time_sec: float,
    end_time_sec: float,
    retry_depth: int,
    target_subrange_seconds: float,
) -> list[TranscriptRetryRange]:
    start = round(float(start_time_sec), 3)
    end = round(max(start, float(end_time_sec)), 3)
    target = max(1.0, float(target_subrange_seconds or 0.0))
    duration = end - start
    if duration <= 0:
        return []
    if duration <= target:
        return [
            TranscriptRetryRange(
                parent_chunk_index=parent_chunk_index,
                subchunk_index=1,
                start_time_sec=start,
                end_time_sec=end,
                retry_depth=retry_depth,
                parent_start_time_sec=start,
                parent_end_time_sec=end,
            )
        ]

    result: list[TranscriptRetryRange] = []
    current = start
    subchunk_index = 1
    while current < end:
        subrange_end = round(min(end, current + target), 3)
        result.append(
            TranscriptRetryRange(
                parent_chunk_index=parent_chunk_index,
                subchunk_index=subchunk_index,
                start_time_sec=round(current, 3),
                end_time_sec=subrange_end,
                retry_depth=retry_depth,
                parent_start_time_sec=start,
                parent_end_time_sec=end,
            )
        )
        current = subrange_end
        subchunk_index += 1
    return result


def order_retry_ranges(ranges: list[TranscriptRetryRange]) -> list[TranscriptRetryRange]:
    return sorted(ranges, key=lambda item: item.order_key())
```

- [ ] **Step 4: Run planner tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_transcript_resume_planner
```

Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add src/platform/benchmark/transcript_resume_planner.py tests/test_transcript_resume_planner.py
git commit -m "[bukae-ai] feat: 전사 실패 구간 재시도 계획 추가"
```

---

### Task 2: Add Runner-Level Subrange Retry Hook

**Files:**
- Modify: `src/platform/benchmark/engines/gemini_transcript_extraction_runner.py`
- Test: `tests/test_gemini_transcript_resume_retry.py`

- [ ] **Step 1: Write runner behavior test with fake extraction**

Create `tests/test_gemini_transcript_resume_retry.py` with a small subclass/fake runner. The test should simulate:

- parent chunk `20.0-40.0` fails with `max_tokens`
- retry subranges `20.0-28.0`, `28.0-36.0`, `36.0-40.0` return success
- compact retry is not called
- returned chunk list is ordered by subrange time

Test skeleton:

```python
import unittest

from src.platform.benchmark.engines.gemini_transcript_extraction_runner import (
    GeminiBenchmarkTranscriptExtractionRunner,
)


class TranscriptResumeRetryRunnerTest(unittest.TestCase):
    def test_max_tokens_chunk_retries_failed_range_as_ordered_subchunks(self):
        self.skipTest("Enable after runner hook is introduced in Task 2 implementation.")


if __name__ == "__main__":
    unittest.main()
```

Do not leave this skipped at the end of Task 2. Replace it with executable fake-runner assertions after the hook surface is added.

- [ ] **Step 2: Add small internal method for subrange retry**

In `gemini_transcript_extraction_runner.py`, add a private method near `_try_compact_transcript_chunk_retry`:

```python
def _try_subrange_transcript_retry(
    self,
    *,
    model_name: str,
    context: BenchmarkAnalysisEngineContext,
    chunk_input: Any,
    chunk_video_part: Any,
    timeout_seconds: float,
    failure_exc: BaseException,
) -> dict[str, Any] | None:
    ...
```

Implementation rules:

- Only called after `self.is_compact_retry_eligible(exc)` returns true.
- Uses `build_retry_subranges(...)`.
- Uses target seconds from a new setting or a local constant:
  - `benchmark_transcript_extraction_retry_subrange_seconds`, default `8.0`.
- For each subrange, call `_generate_transcript_extraction_response()` with `build_gemini_benchmark_transcript_chunk_prompt(...)`.
- Preserve absolute time in prompt.
- Return `None` if every subrange fails.
- Return a dict shaped like existing compact retry return:

```python
{
    "chunks": [
        {
            "chunk_index": chunk_input.index,
            "subchunk_index": 1,
            "start_time_sec": 20.0,
            "end_time_sec": 28.0,
            "payload": transcript_payload,
            "retry_mode": "subrange",
        }
    ],
    "traces": [trace],
}
```

- [ ] **Step 3: Route MAX_TOKENS to subrange retry before compact retry**

In the existing failed chunk branch:

```python
if attempt >= retry_max_attempts:
    if self.is_compact_retry_eligible(exc):
        subrange_retry = self._try_subrange_transcript_retry(...)
        if subrange_retry is not None:
            chunks.extend(subrange_retry["chunks"])
            chunk_traces.extend(subrange_retry["traces"])
            break
        compact_chunk = self._try_compact_transcript_chunk_retry(...)
```

Expected behavior:

- Successful parent chunks remain untouched.
- Failed parent chunk is replaced by successful subchunks.
- Compact retry only runs for still-failed ranges.

- [ ] **Step 4: Replace skipped test with executable fake**

The final test must assert:

```python
self.assertEqual([chunk["subchunk_index"] for chunk in chunks], [1, 2, 3])
self.assertEqual([chunk["start_time_sec"] for chunk in chunks], [20.0, 28.0, 36.0])
self.assertFalse(fake_runner.compact_retry_called)
```

- [ ] **Step 5: Run focused tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_transcript_resume_planner tests.test_gemini_transcript_resume_retry
```

Expected: pass.

- [ ] **Step 6: Commit**

```bash
git add src/platform/benchmark/engines/gemini_transcript_extraction_runner.py tests/test_gemini_transcript_resume_retry.py
git commit -m "[bukae-ai] feat: 전사 최대 토큰 실패 구간만 재시도"
```

---

### Task 3: Preserve Canonical Order During Merge

**Files:**
- Modify: `src/platform/benchmark/transcript_extraction.py`
- Test: `tests/test_benchmark_transcript_extraction.py`

- [ ] **Step 1: Add merge order regression test**

Add a synthetic test to `tests/test_benchmark_transcript_extraction.py` using out-of-order subchunk payloads:

```python
def test_merges_retry_subchunks_by_absolute_time_not_completion_order(self):
    chunks = [
        {"chunk_index": 2, "subchunk_index": 2, "start_time_sec": 28.0, "end_time_sec": 36.0, "payload": _payload_with_segment(28.0, 30.0, "두 번째 구간")},
        {"chunk_index": 1, "start_time_sec": 0.0, "end_time_sec": 20.0, "payload": _payload_with_segment(0.0, 2.0, "첫 번째 구간")},
        {"chunk_index": 2, "subchunk_index": 1, "start_time_sec": 20.0, "end_time_sec": 28.0, "payload": _payload_with_segment(20.0, 22.0, "중간 구간")},
    ]

    merged = merge_benchmark_transcript_chunks(chunks, duration_sec=40.0)

    self.assertEqual(
        [segment["text"] for segment in merged["segments"]],
        ["첫 번째 구간", "중간 구간", "두 번째 구간"],
    )
```

Use the existing helper names in `test_benchmark_transcript_extraction.py`; if no helper exists, add a local `_payload_with_segment()` fixture near related tests.

- [ ] **Step 2: Run test and verify current behavior**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: fail if merge currently trusts completion order; pass if existing merge already sorts correctly.

- [ ] **Step 3: Ensure merge sorts by stable order**

In `transcript_extraction.py`, ensure chunk merge order uses:

```python
(
    chunk["start_time_sec"],
    chunk["end_time_sec"],
    chunk["chunk_index"],
    chunk.get("subchunk_index", 0),
)
```

And segment order uses:

```python
(
    segment["start_time_sec"],
    segment["end_time_sec"],
    segment.get("source_chunk_index", 0),
    segment.get("source_subchunk_index", 0),
    segment.get("index", 0),
)
```

- [ ] **Step 4: Run transcript tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add src/platform/benchmark/transcript_extraction.py tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: 전사 재시도 결과 순서 보존"
```

---

### Task 4: Add Trace and Observability Fields

**Files:**
- Modify: `src/platform/benchmark/engines/gemini_transcript_extraction_runner.py`
- Test: `tests/test_gemini_transcript_resume_retry.py`

- [ ] **Step 1: Extend test assertions**

In the runner retry test, assert each retry trace contains:

```python
self.assertEqual(trace["retry_mode"], "subrange")
self.assertEqual(trace["parent_chunk_index"], 2)
self.assertEqual(trace["parent_start_time_sec"], 20.0)
self.assertEqual(trace["parent_end_time_sec"], 40.0)
self.assertEqual(trace["retry_depth"], 1)
```

- [ ] **Step 2: Add fields to subrange trace**

Every subrange success trace must include:

```python
{
    "chunk_index": parent_chunk_index,
    "subchunk_index": subchunk_index,
    "retry_mode": "subrange",
    "retry_depth": retry_depth,
    "parent_chunk_index": parent_chunk_index,
    "parent_start_time_sec": parent_start_time_sec,
    "parent_end_time_sec": parent_end_time_sec,
}
```

- [ ] **Step 3: Add observability prompt name**

For subrange retries, emit `llm:call_complete` with:

```python
prompt_name="gemini_benchmark_transcript_extraction_chunk_subrange_retry"
```

Payload summary must include:

```python
{
    "mode": "gemini_benchmark_transcript_extraction_chunk_subrange_retry",
    "chunk_index": parent_chunk_index,
    "subchunk_index": subchunk_index,
    "retry_depth": retry_depth,
}
```

- [ ] **Step 4: Run focused tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_gemini_transcript_resume_retry
```

Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add src/platform/benchmark/engines/gemini_transcript_extraction_runner.py tests/test_gemini_transcript_resume_retry.py
git commit -m "[bukae-ai] feat: 전사 재시도 추적 정보 추가"
```

---

### Task 5: Final Verification and Handoff

**Files:**
- No new files unless implementation revealed a required setting.

- [ ] **Step 1: Run benchmark transcript tests**

```bash
./venv/bin/python -m unittest tests.test_transcript_resume_planner tests.test_gemini_transcript_resume_retry tests.test_benchmark_transcript_extraction tests.test_gemini_direct_engine_repair_loop
```

Expected: pass.

- [ ] **Step 2: Run existing minimum checks**

```bash
./venv/bin/python scripts/check_agent_docs.py
git diff --check
```

Expected:

- `PASS: bukae-ai agent docs and core runtime files are present`
- no diff whitespace output

- [ ] **Step 3: Inspect observability naming in code**

Run:

```bash
rg -n "subrange_retry|compact_retry|retry_mode" src/platform/benchmark/engines/gemini_transcript_extraction_runner.py
```

Expected:

- `subrange_retry` prompt name exists
- existing `compact_retry` prompt name remains
- traces include `retry_mode`

- [ ] **Step 4: Final status**

Run:

```bash
git status --short --branch
git log --oneline -4
```

Expected:

- branch shows only intended committed changes or a clean worktree
- four task commits are visible if all tasks were committed independently

---

## Self-Review

**Spec coverage:**
- MAX_TOKENS after a failed chunk is retried on smaller failed ranges only: Task 2.
- Successful earlier chunks are preserved and the workflow resumes from later chunks: Task 2.
- Order cannot be mixed in async/retry-like flows: Task 1 order keys, Task 3 canonical merge, Task 4 trace metadata.
- Compact retry remains available but is pushed behind subrange retry: Task 2.
- Default successful path is minimally touched: Task 2 routes only `max_tokens` failures.

**Non-goals for this plan:**
- Benchmark scene validator partial JSON repair is not implemented here. It should be a later plan because it changes repair response schema and merge semantics.
- Global prompt tuning is not the primary fix. It can be added later after observing subrange retry metrics.
- No frontend/backend contract change is required unless downstream storage wants to display retry traces.
