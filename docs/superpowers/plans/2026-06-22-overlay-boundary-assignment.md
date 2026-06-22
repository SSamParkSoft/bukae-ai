# Overlay Boundary Assignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** OCR 프롬프트가 overlay 지속 시간 판단을 더 엄격히 하도록 만들고, 후처리는 LLM이 준 overlay 후보를 보존한 채 scene 경계 겹침과 global 승격 오염만 최소 보정한다.

**Architecture:** OCR 단계는 `persistent_title`/`is_overlay`의 관측 기준과 `start_time_sec`/`end_time_sec` 반환 의무를 강화한다. Python 후처리는 overlay 개수나 텍스트를 임의로 줄이지 않고, `persistent_title`을 chunk 반복만으로 전체 scene에 복사하지 않으며, overlay 구간과 scene 구간의 포함/경계 겹침 관계에 따라 배정만 정리한다.

**Tech Stack:** Python 3, `unittest`, existing Bukae benchmark transcript normalizer, Gemini subtitle OCR prompt.

## Global Constraints

- 후처리는 LLM이 판단한 overlay 후보의 존재 여부와 개수를 임의로 뒤집지 않는다.
- 진짜 overlay가 여러 개일 수 있으므로 scene당 overlay 1개 제한을 두지 않는다.
- 후처리에서 관측되지 않은 지속 시간을 새로 추론해 늘리지 않는다.
- `persistent_title`은 chunk 2개 이상에서 반복됐다는 이유만으로 full-video `global_overlay`로 승격하지 않는다.
- `brand_or_source` 같은 워터마크성 텍스트만 full-video global 후보로 유지한다.
- OCR 프롬프트는 overlay 판정 시 같은 높이/위치 지속, 짧게 사라지지 않음, 실제 관측된 시작/종료 시간 반환을 요구한다.
- Bukae AI repo commit convention: `[bukae-ai] feat: Korean commit message`.

---

## File Structure

- Modify: `src/platform/benchmark/prompts/gemini_subtitle_ocr_extraction_prompt.py`
  - OCR overlay 판정 기준을 강화한다.
  - `persistent_title`이면 실제 관측된 전체 노출 구간을 반환하도록 명시한다.

- Modify: `src/platform/benchmark/transcript_extraction.py`
  - `persistent_title`의 `global_overlay` 승격 정책을 줄인다.
  - overlay scene 배정에서 포함 관계와 경계 겹침 관계를 구분하는 helper를 추가한다.

- Modify: `tests/test_benchmark_transcript_extraction.py`
  - 기존 `persistent_title` 반복 global 기대값을 새 정책에 맞게 바꾼다.
  - 사용자 JSON 케이스와 유사한 `T가...`/`아닐 때...` 회귀 테스트를 추가한다.
  - `0~12 + 1~6` 복수 overlay 보존 테스트를 추가한다.
  - `0~12 + 11~21`, `0~12 + 11~13` 경계 겹침 테스트를 추가한다.

---

### Task 1: OCR Overlay Prompt Tightening

**Files:**
- Modify: `src/platform/benchmark/prompts/gemini_subtitle_ocr_extraction_prompt.py`

**Interfaces:**
- Consumes: existing prompt text under `overlay 검수:`
- Produces: stricter prompt rules used by Gemini subtitle OCR extraction

- [ ] **Step 1: Update prompt wording**

Replace the existing `overlay 검수:` bullet block with wording equivalent to:

```text
overlay 검수:
- role을 먼저 분류한 뒤, 마지막에 overlay 여부를 별도로 다시 판별하세요.
- role과 overlay는 서로 배타적이지 않습니다.
- overlay는 화면에서 같은 높이/위치에 유지되거나 반복 고정되어 보이는 텍스트입니다.
- 짧게 한 번 나타났다가 사라지는 텍스트는 overlay가 아닙니다. 이런 경우 is_overlay=false로 두세요.
- 발화 내용에 맞춰 계속 바뀌는 일반 자막은 speech_caption이며, 같은 위치에 나타나더라도 is_overlay=false입니다.
- persistent_title로 판단하려면 제목/주제 텍스트가 짧게 사라지지 않고 같은 높이/위치에서 유지되어야 합니다.
- persistent_title 또는 is_overlay=true로 판단한 segment는 실제 영상에서 관측한 전체 노출 구간을 start_time_sec와 end_time_sec에 반드시 반영하세요.
- overlay인지 애매하거나 지속 시간을 확인할 수 없으면 is_overlay=false 또는 subtitle_role=unknown/content_caption으로 낮추세요.
- 브랜드 계정명, 워터마크, 출처가 계속 떠 있으면 role=brand_or_source, is_overlay=true입니다.
```

- [ ] **Step 2: Run prompt-adjacent unit tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: tests may still fail before Task 2/3 because existing post-processing expectations still encode old global behavior.

- [ ] **Step 3: Commit prompt-only change if isolated**

```bash
git add src/platform/benchmark/prompts/gemini_subtitle_ocr_extraction_prompt.py
git commit -m "[bukae-ai] feat: 고정자막 OCR 판정 기준 강화"
```

---

### Task 2: Persistent Title Global Promotion Policy

**Files:**
- Modify: `src/platform/benchmark/transcript_extraction.py`
- Test: `tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes: `_global_overlay_normalized_texts(segments: list[dict[str, Any]]) -> set[str]`
- Produces: policy where `brand_or_source` can remain global, but `persistent_title` is not promoted to all scenes solely due to chunk repetition

- [ ] **Step 1: Replace old repeated persistent global test**

Rename `test_repeated_persistent_overlay_across_chunks_is_global_for_every_scene` to:

```python
def test_repeated_persistent_title_across_chunks_stays_timed_not_global(self):
```

Change expected assertions to:

```python
self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["여자친구 삐졌을 때 대처법"])
self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], [])
self.assertEqual(scenes[2]["scene_transcript"]["overlay_text"], [])
self.assertEqual(scenes[3]["scene_transcript"]["overlay_text"], [])
self.assertEqual(scenes[4]["scene_transcript"]["overlay_text"], ["여자친구 삐졌을 때 대처법"])
self.assertEqual(scenes[1]["scene_transcript"]["display_script"], "장면 자막")
```

This asserts that repeated `persistent_title` chunks are assigned by their observed time ranges, not copied to every scene.

- [ ] **Step 2: Keep brand/source global behavior protected**

Add a new test:

```python
def test_repeated_brand_overlay_across_chunks_remains_global_for_every_scene(self):
    normalized = {
        "normalized_analysis_tabs": {
            "structure": {
                "scenes": [
                    {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 5.0, "scene_transcript": {}},
                    {"scene_number": 2, "start_time_sec": 5.0, "end_time_sec": 10.0, "scene_transcript": {}},
                ]
            }
        }
    }
    transcript = merge_benchmark_transcript_chunks(
        [
            {
                "chunk_index": 1,
                "start_time_sec": 0.0,
                "end_time_sec": 5.0,
                "payload": {
                    "segments": [
                        {
                            "type": "ON_SCREEN_TEXT",
                            "start_time_sec": 0.0,
                            "end_time_sec": 5.0,
                            "text": "@bukae",
                            "confidence": "OBSERVED",
                            "subtitle_role": "brand_or_source",
                            "is_overlay": True,
                            "overlay_type": "persistent",
                        }
                    ]
                },
            },
            {
                "chunk_index": 2,
                "start_time_sec": 5.0,
                "end_time_sec": 10.0,
                "payload": {
                    "segments": [
                        {
                            "type": "ON_SCREEN_TEXT",
                            "start_time_sec": 0.0,
                            "end_time_sec": 5.0,
                            "text": "@bukae",
                            "confidence": "OBSERVED",
                            "subtitle_role": "brand_or_source",
                            "is_overlay": True,
                            "overlay_type": "persistent",
                        }
                    ]
                },
            },
        ],
        duration_sec=10.0,
    )

    result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
    scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

    self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["@bukae"])
    self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["@bukae"])
```

- [ ] **Step 3: Run failing tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction.BenchmarkTranscriptExtractionTest.test_repeated_persistent_title_across_chunks_stays_timed_not_global tests.test_benchmark_transcript_extraction.BenchmarkTranscriptExtractionTest.test_repeated_brand_overlay_across_chunks_remains_global_for_every_scene
```

Expected: first test fails until `_global_overlay_normalized_texts` stops promoting repeated `persistent_title` globally.

- [ ] **Step 4: Change global promotion implementation**

In `_global_overlay_normalized_texts`, when `chunk_count > 1`, only return repeated candidates whose grouped segments include `subtitle_role == "brand_or_source"`.

Implementation shape:

```python
if chunk_count > 1:
    return {
        normalized
        for normalized, grouped in candidates.items()
        if len({_overlay_chunk_key(segment) for segment in grouped}) >= 2
        and any(_string(segment.get("subtitle_role")) == "brand_or_source" for segment in grouped)
    }
```

Keep the single-chunk branch conservative: `brand_texts` can stay global; `persistent_title` should only be treated globally when there is a single title and existing behavior is intentionally retained. If this conflicts with Task 3 boundary tests, prefer observed timed assignment over global title copying.

- [ ] **Step 5: Run targeted tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction.BenchmarkTranscriptExtractionTest.test_repeated_persistent_title_across_chunks_stays_timed_not_global tests.test_benchmark_transcript_extraction.BenchmarkTranscriptExtractionTest.test_repeated_brand_overlay_across_chunks_remains_global_for_every_scene
```

Expected: PASS.

- [ ] **Step 6: Commit policy change**

```bash
git add src/platform/benchmark/transcript_extraction.py tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: 고정자막 글로벌 승격 정책 조정"
```

---

### Task 3: Overlay Boundary Scene Assignment

**Files:**
- Modify: `src/platform/benchmark/transcript_extraction.py`
- Test: `tests/test_benchmark_transcript_extraction.py`

**Interfaces:**
- Consumes: `_assign_segments_to_best_analysis_scene(scenes, segments) -> dict[int, list[dict[str, Any]]]`
- Produces: overlay assignment that preserves multiple overlays but avoids boundary bleed

- [ ] **Step 1: Add regression test for user JSON shape**

Add:

```python
def test_persistent_titles_from_user_case_assign_by_observed_ranges(self):
    normalized = {
        "normalized_analysis_tabs": {
            "structure": {
                "scenes": [
                    {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 2.0, "scene_transcript": {}},
                    {"scene_number": 2, "start_time_sec": 2.0, "end_time_sec": 12.0, "scene_transcript": {}},
                    {"scene_number": 3, "start_time_sec": 12.0, "end_time_sec": 21.0, "scene_transcript": {}},
                ]
            }
        }
    }
    transcript = normalize_benchmark_transcript_payload(
        {
            "segments": [
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 0.0,
                    "end_time_sec": 12.5,
                    "text": "T가 관계를 이어가고 싶을 때 :",
                    "confidence": "OBSERVED",
                    "subtitle_role": "persistent_title",
                    "is_overlay": True,
                    "overlay_type": "persistent",
                },
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 12.5,
                    "end_time_sec": 21.2,
                    "text": "아닐 때 :",
                    "confidence": "OBSERVED",
                    "subtitle_role": "persistent_title",
                    "is_overlay": True,
                    "overlay_type": "persistent",
                },
            ]
        }
    )

    result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
    scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

    self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["T가 관계를 이어가고 싶을 때 :"])
    self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["T가 관계를 이어가고 싶을 때 :"])
    self.assertEqual(scenes[2]["scene_transcript"]["overlay_text"], ["아닐 때 :"])
```

- [ ] **Step 2: Add containment test where both overlays must remain**

Add:

```python
def test_contained_overlay_range_keeps_both_overlays_in_scene(self):
    normalized = {
        "normalized_analysis_tabs": {
            "structure": {
                "scenes": [
                    {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 12.0, "scene_transcript": {}},
                ]
            }
        }
    }
    transcript = normalize_benchmark_transcript_payload(
        {
            "segments": [
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 0.0,
                    "end_time_sec": 12.0,
                    "text": "큰 고정자막",
                    "confidence": "OBSERVED",
                    "subtitle_role": "persistent_title",
                    "is_overlay": True,
                    "overlay_type": "persistent",
                },
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 1.0,
                    "end_time_sec": 6.0,
                    "text": "보조 고정자막",
                    "confidence": "OBSERVED",
                    "subtitle_role": "content_caption",
                    "is_overlay": True,
                    "overlay_type": "persistent",
                },
            ]
        }
    )

    result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
    scene = result["normalized_analysis_tabs"]["structure"]["scenes"][0]

    self.assertEqual(scene["scene_transcript"]["overlay_text"], ["큰 고정자막", "보조 고정자막"])
```

- [ ] **Step 3: Add boundary overlap test for 0~12 and 11~21**

Add:

```python
def test_boundary_overlapping_titles_assign_to_respective_scenes(self):
    normalized = {
        "normalized_analysis_tabs": {
            "structure": {
                "scenes": [
                    {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 12.0, "scene_transcript": {}},
                    {"scene_number": 2, "start_time_sec": 12.0, "end_time_sec": 21.0, "scene_transcript": {}},
                ]
            }
        }
    }
    transcript = normalize_benchmark_transcript_payload(
        {
            "segments": [
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 0.0,
                    "end_time_sec": 12.0,
                    "text": "앞 오버레이",
                    "confidence": "OBSERVED",
                    "subtitle_role": "persistent_title",
                    "is_overlay": True,
                    "overlay_type": "persistent",
                },
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 11.0,
                    "end_time_sec": 21.0,
                    "text": "뒤 오버레이",
                    "confidence": "OBSERVED",
                    "subtitle_role": "persistent_title",
                    "is_overlay": True,
                    "overlay_type": "persistent",
                },
            ]
        }
    )

    result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
    scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

    self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["앞 오버레이"])
    self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["뒤 오버레이"])
```

- [ ] **Step 4: Add short trailing boundary test for 0~12 and 11~13**

Add:

```python
def test_short_boundary_overlay_goes_to_later_scene_only(self):
    normalized = {
        "normalized_analysis_tabs": {
            "structure": {
                "scenes": [
                    {"scene_number": 1, "start_time_sec": 0.0, "end_time_sec": 12.0, "scene_transcript": {}},
                    {"scene_number": 2, "start_time_sec": 12.0, "end_time_sec": 21.0, "scene_transcript": {}},
                ]
            }
        }
    }
    transcript = normalize_benchmark_transcript_payload(
        {
            "segments": [
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 0.0,
                    "end_time_sec": 12.0,
                    "text": "앞 오버레이",
                    "confidence": "OBSERVED",
                    "subtitle_role": "persistent_title",
                    "is_overlay": True,
                    "overlay_type": "persistent",
                },
                {
                    "type": "ON_SCREEN_TEXT",
                    "start_time_sec": 11.0,
                    "end_time_sec": 13.0,
                    "text": "짧은 뒤 오버레이",
                    "confidence": "OBSERVED",
                    "subtitle_role": "persistent_title",
                    "is_overlay": True,
                    "overlay_type": "persistent",
                },
            ]
        }
    )

    result = apply_transcript_payload_to_normalized_analysis(normalized, transcript)
    scenes = result["normalized_analysis_tabs"]["structure"]["scenes"]

    self.assertEqual(scenes[0]["scene_transcript"]["overlay_text"], ["앞 오버레이"])
    self.assertEqual(scenes[1]["scene_transcript"]["overlay_text"], ["짧은 뒤 오버레이"])
```

- [ ] **Step 5: Run tests to verify current behavior fails**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: new boundary assignment tests fail until overlay assignment logic is added.

- [ ] **Step 6: Implement boundary helper**

Add helpers near `_scene_indices_overlapping_segment`:

```python
_OVERLAY_BOUNDARY_OVERLAP_MAX_SEC = 1.25
_OVERLAY_BOUNDARY_OVERLAP_MAX_RATIO = 0.25


def _is_boundary_overlap_between_overlays(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_start = _number(left.get("start_time_sec"))
    left_end = _number(left.get("end_time_sec"))
    right_start = _number(right.get("start_time_sec"))
    right_end = _number(right.get("end_time_sec"))
    if left_start is None or left_end is None or right_start is None or right_end is None:
        return False
    if left_start > right_start:
        left_start, left_end, right_start, right_end = right_start, right_end, left_start, left_end
    overlap = min(left_end, right_end) - max(left_start, right_start)
    if overlap <= 0:
        return False
    left_duration = max(0.1, left_end - left_start)
    right_duration = max(0.1, right_end - right_start)
    contained = (left_start <= right_start and right_end <= left_end) or (
        right_start <= left_start and left_end <= right_end
    )
    if contained:
        return False
    return (
        overlap <= _OVERLAY_BOUNDARY_OVERLAP_MAX_SEC
        or overlap / min(left_duration, right_duration) <= _OVERLAY_BOUNDARY_OVERLAP_MAX_RATIO
    )
```

- [ ] **Step 7: Apply boundary filtering only among overlay assignments**

After candidate scene indices are found for overlay segments, filter boundary bleed using other overlay segments:

```python
def _overlay_scene_indices_with_boundary_filter(
    timed_scenes: list[tuple[int, float, float]],
    segment: dict[str, Any],
    segments: list[dict[str, Any]],
    scene_indices: list[int],
) -> list[int]:
    if not scene_indices or not bool(segment.get("is_overlay")):
        return scene_indices
    filtered = list(scene_indices)
    for other in segments:
        if other is segment or not bool(other.get("is_overlay")):
            continue
        if _normalized_compare_text(other.get("text")) == _normalized_compare_text(segment.get("text")):
            continue
        if not _is_boundary_overlap_between_overlays(segment, other):
            continue
        segment_start = _number(segment.get("start_time_sec"))
        other_start = _number(other.get("start_time_sec"))
        if segment_start is None or other_start is None:
            continue
        if segment_start > other_start:
            filtered = [
                scene_index
                for scene_index in filtered
                if _scene_starts_at_or_after_segment_start(timed_scenes, scene_index, segment_start)
            ]
    return filtered or scene_indices
```

Add the supporting helper:

```python
def _scene_starts_at_or_after_segment_start(
    timed_scenes: list[tuple[int, float, float]],
    scene_index: int,
    segment_start: float,
) -> bool:
    for index, scene_start, _scene_end in timed_scenes:
        if index == scene_index:
            return scene_start >= segment_start or scene_start <= segment_start <= _scene_end
    return False
```

Use the helper only in the overlay branch of `_assign_segments_to_best_analysis_scene`, after `_scene_indices_overlapping_segment` and fallback resolution.

- [ ] **Step 8: Run targeted overlay tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction.BenchmarkTranscriptExtractionTest.test_persistent_titles_from_user_case_assign_by_observed_ranges tests.test_benchmark_transcript_extraction.BenchmarkTranscriptExtractionTest.test_contained_overlay_range_keeps_both_overlays_in_scene tests.test_benchmark_transcript_extraction.BenchmarkTranscriptExtractionTest.test_boundary_overlapping_titles_assign_to_respective_scenes tests.test_benchmark_transcript_extraction.BenchmarkTranscriptExtractionTest.test_short_boundary_overlay_goes_to_later_scene_only
```

Expected: PASS.

- [ ] **Step 9: Run full transcript extraction tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: PASS.

- [ ] **Step 10: Commit boundary assignment change**

```bash
git add src/platform/benchmark/transcript_extraction.py tests/test_benchmark_transcript_extraction.py
git commit -m "[bukae-ai] feat: 고정자막 씬 경계 배정 보정"
```

---

### Task 4: Final Verification

**Files:**
- No code changes unless verification exposes a regression.

**Interfaces:**
- Consumes: Tasks 1-3 commits
- Produces: verified branch ready for user review

- [ ] **Step 1: Run focused unit tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_benchmark_transcript_extraction
```

Expected: PASS.

- [ ] **Step 2: Run related Gemini direct engine tests**

Run:

```bash
./venv/bin/python -m unittest tests.test_gemini_direct_engine_repair_loop
```

Expected: PASS.

- [ ] **Step 3: Run agent docs check**

Run:

```bash
./venv/bin/python scripts/check_agent_docs.py
```

Expected: PASS.

- [ ] **Step 4: Inspect final diff**

Run:

```bash
git diff --stat origin/feat/speech-probe-route-density...HEAD
git diff origin/feat/speech-probe-route-density...HEAD -- src/platform/benchmark/prompts/gemini_subtitle_ocr_extraction_prompt.py src/platform/benchmark/transcript_extraction.py tests/test_benchmark_transcript_extraction.py
```

Expected: diff only contains prompt tightening, global promotion policy, overlay boundary assignment tests/implementation.

---

## Self-Review

- Spec coverage: OCR prompt tightening is Task 1; global promotion restriction is Task 2; user-specified overlap cases are Task 3; verification is Task 4.
- Placeholder scan: no TBD/TODO placeholders are present.
- Type consistency: all referenced functions live in `transcript_extraction.py`; all tests use existing public helpers already imported by `tests/test_benchmark_transcript_extraction.py`.
- Scope guard: no second-pass OCR, no inferred overlay duration extension, no scene당 overlay 1개 제한.

