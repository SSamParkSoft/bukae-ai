# Transcript Unit Coverage Retry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Detect narration and subtitle units that were extracted but not assigned to any scene, then repair assignment with route-aware rules so final scene transcripts contain every required narration sentence and subtitle unit once and only once.

**Architecture:** Keep the current evidence validator focused on “is the selected scene text supported by evidence,” and keep unit coverage focused on “did every required source unit/sentence get assigned exactly once.” `mixed_narration_subtitle` first stabilizes spoken scene assignment, then runs subtitle/display coverage against that spoken scene flow without changing spoken text. `subtitle_dominant` uses subtitle/display coverage as the primary scene assignment path. Important workflow decision points emit green `[BenchmarkWorkflow]` logs through the existing pretty tail command.

**Tech Stack:** Python `bukae-ai` scene script resolution modules and pytest; Java Spring `bukae-backend` persistence with PostgreSQL JSONB; existing benchmark analysis payload contract.

---

## Current Code Policy To Preserve

The existing pipeline has two practical transcript routes:

- `mixed_narration_subtitle`
  - Subtitle OCR and narration extraction both run when narration extraction conditions pass.
  - Spoken/narration sentences are the primary scene assignment axis.
  - Display/subtitle sentence assignment should be aligned after spoken scene assignment is stable.

- `subtitle_dominant`
  - Subtitle OCR is the primary transcript source.
  - Narration is not waited on for scene assignment.
  - Display/subtitle sentences remain the primary scene assignment axis.

Do not introduce a third “mixed policy” branch for scene assignment. The route may still be named `mixed_narration_subtitle`, but the assignment policy is one of the two above.

## Route Workflows To Implement

### `mixed_narration_subtitle`

1. Extract source material.
2. Extract speech/FW evidence and OCR/display evidence.
3. Build raw units:
   - speech units: `s_001`, `s_002`, ...
   - display units: `d_001`, `d_002`, ...
4. Build sentence units:
   - spoken sentences: `ss_001`, `ss_002`, ...
   - display sentences: `ds_001`, `ds_002`, ...
5. Ask LLM for initial scene transcript assignment.
6. Run evidence validator.
7. Run spoken sentence coverage.
   - Missing/duplicate spoken sentence failure may trigger existing sentence assignment retry.
   - This establishes final spoken scene assignment.
8. Run display raw-unit coverage for every non-overlay display unit.
   - This runs regardless of route.
   - It must inspect `display_unit_ids`, not only `display_sentence_ids`.
   - It must find missing and duplicate `d_###` units.
9. Repair display assignment without LLM when possible.
   - Build missing display phrases from missing raw units and their surrounding display sentence.
   - Candidate scenes come from unit order/time plus adjacent scenes.
   - Final scene selection prefers normalized text match against finalized `spoken_transcript`.
   - Fallback only then uses display order/time.
   - Rebuild only `display_script`, `on_screen_text`, `display_unit_ids`, and `display_sentence_ids`.
   - Never mutate `spoken_transcript`, `spoken_unit_ids`, or `spoken_sentence_ids`.
10. Re-run display raw-unit coverage.
11. Persist compact transcript unit trace.
12. Emit workflow logs for route decision, spoken coverage, display coverage, repair, and final coverage result.

### `subtitle_dominant`

1. Extract source material.
2. Extract OCR/display evidence.
3. Build display raw units and display sentence units.
4. Ask LLM for initial scene transcript assignment or use subtitle timeline assignment, depending on existing route behavior.
5. Run evidence validator where applicable.
6. Run display raw-unit coverage.
   - Same coverage logic as mixed route.
   - Missing/duplicate `d_###` units are failures.
7. Repair display assignment.
   - Because there is no stable spoken axis, scene choice uses display sentence order, unit order, sentence boundary, and time as fallback.
   - If deterministic repair cannot resolve a conflict without duplicate or unstable scene ordering, use the existing sentence assignment retry path with display as primary.
8. Re-run display raw-unit coverage.
9. Persist compact transcript unit trace.
10. Emit workflow logs for route decision, display coverage, repair/retry, and final coverage result.

## Workflow Logging Requirements

All logs below must use `log_benchmark_workflow()` so they appear green when read with:

```bash
BUKAE_LOG_COLOR=always ./scripts/tail_worker_pretty.sh
```

Required Korean messages:

- `analysis_start`: `벤치마크 분석 workflow 실행`
- `route_decision`: `나레이션 영상으로 판단` or `자막 중심 영상으로 판단`
- `spoken_coverage_start`: `나레이션 문장 coverage 실행`
- `spoken_coverage_retry_start`: `나레이션 문장 누락 발견, 재배정 retry 실행`
- `spoken_coverage_complete`: `나레이션 문장 coverage 완료`
- `display_coverage_start`: `자막 유닛 coverage 실행`
- `display_coverage_missing`: `자막 유닛 누락 발견, 배정 보정 실행`
- `display_coverage_repair_complete`: `자막 유닛 배정 보정 완료`
- `display_coverage_complete`: `자막 유닛 coverage 완료`
- `trace_persist_ready`: `자막/나레이션 유닛 trace 저장 준비`
- `analysis_complete`: `벤치마크 분석 workflow 완료`

## Non-Goals

- Do not change polling messages or progress percentages in this implementation. That remains a later phase.
- Do not add a new role-label policy. Persistent/repeating overlay display units can be ignored as coverage noise; non-persistent role labels are normal display units.
- Do not make display repair depend on exact scene timestamps. Time is a candidate signal only.
- Do not let display repair move or rewrite spoken scene assignment in `mixed_narration_subtitle`.
- Do not apply a generic “target 밖이면 수정” patch. Missing display units must generate affected scenes through coverage, candidate expansion, and route-specific assignment rules.

## File Structure

### AI Worker: `/Users/phw/bukae-ai`

- Rename: `src/platform/benchmark/scene_script_resolution/validator.py` -> `scene_evidence_validator.py`
  - Responsibility: validate that selected scene `spoken_transcript` / `display_script` is supported by the corresponding evidence.

- Create: `src/platform/benchmark/scene_script_resolution/sentence_units.py`
  - Builds sentence-level units from raw `s_###` and `d_###` units.
  - Produces `ss_###` for spoken sentences and `ds_###` for display sentences.

- Create: `src/platform/benchmark/scene_script_resolution/unit_coverage_validator.py`
  - Detects required sentence units that are unassigned or assigned more than once.
  - Builds route-aware retry assignment problems.

- Modify: `src/platform/benchmark/scene_script_resolution/unit_coverage_validator.py`
  - Add display raw-unit coverage.
  - Return missing/duplicate `d_###` units and affected display sentences.
  - Return candidate scene numbers for each missing display phrase.

- Create or Modify: `src/platform/benchmark/scene_script_resolution/display_coverage_repair.py`
  - Deterministically repairs display assignment from display coverage failures.
  - In mixed route, aligns missing display phrases to finalized spoken scenes by normalized text matching.
  - In subtitle-dominant route, aligns missing display phrases by display order, sentence boundary, and time.
  - Rebuilds only display fields.

- Modify: `src/platform/benchmark/scene_script_resolution/resolver.py`
  - Imports renamed evidence validator.
  - Builds sentence units.
  - Runs coverage validation after scene assignment.
  - For coverage failures, retries with candidate scenes + current sentences + unassigned sentences.
  - Reassembles final scene transcript text from assigned sentence IDs.
  - Runs display raw-unit coverage after spoken coverage.
  - Applies display-only repair and revalidates display raw-unit coverage.
  - Emits green workflow logs at route and coverage boundaries.

- Modify: `src/platform/benchmark/scene_script_resolution/prompt.py`
  - Adds retry prompt section for sentence redistribution.
  - Separates instructions for `mixed_narration_subtitle` and `subtitle_dominant`.

- Modify: `src/platform/benchmark/scene_script_resolution/schema.py`
  - Adds sentence assignment fields if needed:
    - `spoken_sentence_ids`
    - `display_sentence_ids`

- Modify: `src/platform/benchmark/normalizers/gemini_frontend_analysis.py`
  - Keeps public scene transcript output stable.
  - Removes bulky temporary transcript debug keys once compact trace is persisted.

- Modify: `src/platform/benchmark/engines/gemini_direct_engine.py`
  - Emits compact transcript unit trace only when sentence/unit tracing is available.
  - Emits green workflow logs for end-to-end route execution.

- Modify: `src/platform/benchmark/workflow_logging.py`
  - Keep `[BenchmarkWorkflow]` structured logging stable.

- Modify: `scripts/pretty_json_log_stream.py`
  - Keep `[BenchmarkWorkflow]` lines green.

- Modify: `scripts/tail_worker_pretty.sh`
  - Keep venv Python fallback for local pretty log reading.

- Tests:
  - `tests/test_scene_script_resolution.py`
  - `tests/test_benchmark_transcript_extraction.py`
  - `tests/test_benchmark_source_materializer.py`
  - `tests/test_gemini_frontend_analysis_normalizer.py`

### Backend: `/Users/phw/bukae-backend`

- Create: `api-server/src/main/java/com/java/bukae/project/entity/BenchmarkTranscriptUnitTrace.java`
- Create: `api-server/src/main/java/com/java/bukae/project/repository/BenchmarkTranscriptUnitTraceRepository.java`
- Modify: `api-server/src/main/java/com/java/bukae/project/runtime/ProjectRuntimeInternalService.java`
  - Extracts `benchmark_transcript_unit_trace`.
  - Saves it to a dedicated table.
  - Removes bulky transcript debug keys from `BenchmarkAnalysis.analysisRawPayload`.
- Add schema compatibility runner following the project’s existing schema runner pattern.
- Tests:
  - `api-server/src/test/java/com/java/bukae/project/runtime/ProjectRuntimeInternalServiceTest.java`

---

## Data Contract

AI worker emits compact trace under `analysisRawPayload.benchmark_transcript_unit_trace`.

```json
{
  "version": "benchmark_transcript_unit_trace.v1",
  "route": "mixed_narration_subtitle",
  "primary_field": "spoken",
  "raw_units": {
    "speech": [
      {
        "unit_id": "s_011",
        "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
        "start_time_sec": 58.78,
        "end_time_sec": 70.79
      }
    ],
    "display": [
      {
        "unit_id": "d_071",
        "text": "혈행",
        "start_time_sec": 62.5,
        "end_time_sec": 63.0,
        "is_overlay": false
      }
    ]
  },
  "sentence_units": {
    "spoken": [
      {
        "sentence_id": "ss_011",
        "unit_ids": ["s_011"],
        "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
        "start_time_sec": 58.78,
        "end_time_sec": 70.79
      }
    ],
    "display": [
      {
        "sentence_id": "ds_018",
        "unit_ids": ["d_071", "d_072", "d_073", "d_074"],
        "text": "혈행 활력 컨디션 회복감을",
        "start_time_sec": 62.5,
        "end_time_sec": 65.0
      }
    ]
  },
  "scene_assignments": [
    {
      "scene_number": 7,
      "time_range": "00:55 - 01:05",
      "spoken_sentence_ids": ["ss_010"],
      "display_sentence_ids": ["ds_016"]
    },
    {
      "scene_number": 8,
      "time_range": "01:05 - 01:10",
      "spoken_sentence_ids": [],
      "display_sentence_ids": []
    }
  ],
  "unassigned_sentences": [
    {
      "field": "spoken",
      "sentence_id": "ss_011",
      "unit_ids": ["s_011"],
      "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
      "candidate_scene_numbers": [7, 8, 9],
      "primary_scene_number": null
    }
  ],
  "retry_inputs": [],
  "retry_outputs": []
}
```

Backend stores this in `benchmark_transcript_unit_traces` with queryable JSONB columns:

```sql
create table if not exists benchmark_transcript_unit_traces (
    benchmark_transcript_unit_trace_id uuid primary key,
    benchmark_analysis_id uuid not null unique,
    benchmark_submission_id uuid not null,
    project_id uuid not null,
    trace_version varchar(64) not null,
    route varchar(64) not null,
    primary_field varchar(32) not null,
    raw_units jsonb not null default '{}'::jsonb,
    sentence_units jsonb not null default '{}'::jsonb,
    scene_assignments jsonb not null default '[]'::jsonb,
    unassigned_sentences jsonb not null default '[]'::jsonb,
    retry_inputs jsonb not null default '[]'::jsonb,
    retry_outputs jsonb not null default '[]'::jsonb,
    created_at timestamp without time zone not null,
    updated_at timestamp without time zone not null
);

create index if not exists idx_benchmark_transcript_unit_traces_project_id
    on benchmark_transcript_unit_traces (project_id);

create index if not exists idx_benchmark_transcript_unit_traces_submission_id
    on benchmark_transcript_unit_traces (benchmark_submission_id);
```

---

## Task 1: Rename Existing Validator To Evidence Validator

**Files:**
- Rename: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/validator.py`
- Create by rename: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/scene_evidence_validator.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/resolver.py`
- Modify: `/Users/phw/bukae-ai/tests/test_scene_script_resolution.py`

- [ ] **Step 1: Rename the validator file**

Run:

```bash
git -C /Users/phw/bukae-ai mv \
  src/platform/benchmark/scene_script_resolution/validator.py \
  src/platform/benchmark/scene_script_resolution/scene_evidence_validator.py
```

- [ ] **Step 2: Update imports**

Replace:

```python
from src.platform.benchmark.scene_script_resolution.validator import (
    validate_scene_script_resolutions,
)
```

With:

```python
from src.platform.benchmark.scene_script_resolution.scene_evidence_validator import (
    validate_scene_script_resolutions,
)
```

- [ ] **Step 3: Run tests**

Run:

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest tests/test_scene_script_resolution.py -q
```

Expected: existing tests still pass.

- [ ] **Step 4: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/scene_evidence_validator.py \
  src/platform/benchmark/scene_script_resolution/resolver.py \
  tests/test_scene_script_resolution.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 씬 근거 검증기 이름 명확화"
```

---

## Task 2: Add Sentence Unit Builder

**Files:**
- Create: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/sentence_units.py`
- Modify: `/Users/phw/bukae-ai/tests/test_scene_script_resolution.py`

- [ ] **Step 1: Add tests for spoken sentence units**

Add:

```python
from src.platform.benchmark.scene_script_resolution.sentence_units import build_sentence_units


def test_build_sentence_units_preserves_spoken_unit_as_sentence():
    result = build_sentence_units(
        speech_units=[
            {
                "unit_id": "s_011",
                "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
                "start_time_sec": 58.78,
                "end_time_sec": 70.79,
            }
        ],
        display_units=[],
    )

    assert result["spoken"] == [
        {
            "sentence_id": "ss_001",
            "unit_ids": ["s_011"],
            "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
            "start_time_sec": 58.78,
            "end_time_sec": 70.79,
        }
    ]
```

- [ ] **Step 2: Add tests for display sentence grouping**

Add:

```python
def test_build_sentence_units_groups_display_units_until_sentence_boundary():
    result = build_sentence_units(
        speech_units=[],
        display_units=[
            {"unit_id": "d_011", "text": "필수 연출로는", "start_time_sec": 10.0, "end_time_sec": 11.0, "is_overlay": False},
            {"unit_id": "d_012", "text": "모든 선수들이", "start_time_sec": 11.0, "end_time_sec": 12.0, "is_overlay": False},
            {"unit_id": "d_013", "text": "심각한 표정으로", "start_time_sec": 12.0, "end_time_sec": 13.0, "is_overlay": False},
            {"unit_id": "d_014", "text": "다 모여 있을 때", "start_time_sec": 13.0, "end_time_sec": 14.0, "is_overlay": False},
            {"unit_id": "d_015", "text": "자석은 한 번이 아니라", "start_time_sec": 14.0, "end_time_sec": 16.0, "is_overlay": False},
            {"unit_id": "d_016", "text": "여러 번 옮겨야 하고", "start_time_sec": 16.0, "end_time_sec": 17.5, "is_overlay": False},
            {"unit_id": "d_017", "text": "검지 손가락은", "start_time_sec": 17.5, "end_time_sec": 18.5, "is_overlay": False},
            {"unit_id": "d_018", "text": "과장해서 사용합니다.", "start_time_sec": 18.5, "end_time_sec": 20.3, "is_overlay": False},
        ],
    )

    assert result["display"][0]["sentence_id"] == "ds_001"
    assert result["display"][0]["unit_ids"] == [
        "d_011",
        "d_012",
        "d_013",
        "d_014",
        "d_015",
        "d_016",
        "d_017",
        "d_018",
    ]
    assert result["display"][0]["text"].endswith("과장해서 사용합니다.")
```

- [ ] **Step 3: Implement builder**

Create `sentence_units.py` with deterministic helpers:

```python
from __future__ import annotations

from typing import Any


_SENTENCE_ENDINGS = (".", "?", "!", "다.", "요.", "니다.", "습니다.")


def build_sentence_units(
    *,
    speech_units: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    return {
        "spoken": _spoken_sentence_units(speech_units),
        "display": _display_sentence_units(display_units),
    }


def _spoken_sentence_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences: list[dict[str, Any]] = []
    for index, unit in enumerate(units, start=1):
        text = _text(unit)
        if not text:
            continue
        sentences.append(
            {
                "sentence_id": f"ss_{index:03d}",
                "unit_ids": [_text(unit.get("unit_id"))],
                "text": text,
                "start_time_sec": _number(unit.get("start_time_sec")),
                "end_time_sec": _number(unit.get("end_time_sec")),
            }
        )
    return sentences


def _display_sentence_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    for unit in units:
        text = _text(unit)
        if not text:
            continue
        current.append(unit)
        if _ends_sentence(text):
            sentences.append(_build_display_sentence(len(sentences) + 1, current))
            current = []
    if current:
        sentences.append(_build_display_sentence(len(sentences) + 1, current))
    return sentences


def _build_display_sentence(index: int, units: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "sentence_id": f"ds_{index:03d}",
        "unit_ids": [_text(unit.get("unit_id")) for unit in units if _text(unit.get("unit_id"))],
        "text": " ".join(_text(unit) for unit in units if _text(unit)),
        "start_time_sec": _number(units[0].get("start_time_sec")),
        "end_time_sec": _number(units[-1].get("end_time_sec")),
    }


def _ends_sentence(text: str) -> bool:
    stripped = text.strip()
    return any(stripped.endswith(ending) for ending in _SENTENCE_ENDINGS)


def _text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("text") or "").strip()
    return str(value or "").strip()


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
```

- [ ] **Step 4: Run tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest tests/test_scene_script_resolution.py -q
```

- [ ] **Step 5: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/sentence_units.py \
  tests/test_scene_script_resolution.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 자막 나레이션 문장 유닛 생성"
```

---

## Task 3: Add Route-Aware Unit Coverage Validator

**Files:**
- Create: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/unit_coverage_validator.py`
- Modify: `/Users/phw/bukae-ai/tests/test_scene_script_resolution.py`

- [ ] **Step 1: Add mixed route missing spoken test**

Add:

```python
from src.platform.benchmark.scene_script_resolution.unit_coverage_validator import (
    validate_unit_coverage,
)


def test_unit_coverage_mixed_route_reports_unassigned_spoken_sentence_with_candidate_scenes():
    result = validate_unit_coverage(
        route="mixed_narration_subtitle",
        scenes=[
            {
                "scene_number": 7,
                "time_range": "00:55 - 01:05",
                "start_time_sec": 55.0,
                "end_time_sec": 65.0,
                "spoken_sentence_ids": ["ss_010"],
                "display_sentence_ids": [],
            },
            {
                "scene_number": 8,
                "time_range": "01:05 - 01:10",
                "start_time_sec": 65.0,
                "end_time_sec": 70.0,
                "spoken_sentence_ids": [],
                "display_sentence_ids": [],
            },
            {
                "scene_number": 9,
                "time_range": "01:10 - 01:16",
                "start_time_sec": 70.0,
                "end_time_sec": 76.0,
                "spoken_sentence_ids": ["ss_012"],
                "display_sentence_ids": [],
            },
        ],
        sentence_units={
            "spoken": [
                {"sentence_id": "ss_010", "text": "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요.", "start_time_sec": 51.0, "end_time_sec": 59.0},
                {"sentence_id": "ss_011", "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.", "start_time_sec": 58.78, "end_time_sec": 70.79},
                {"sentence_id": "ss_012", "text": "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다.", "start_time_sec": 70.95, "end_time_sec": 75.87},
            ],
            "display": [],
        },
    )

    assert result["primary_field"] == "spoken"
    assert result["unassigned_sentences"][0]["sentence_id"] == "ss_011"
    assert result["unassigned_sentences"][0]["candidate_scene_numbers"] == [7, 8, 9]
```

- [ ] **Step 2: Add subtitle dominant primary display test**

Add:

```python
def test_unit_coverage_subtitle_dominant_reports_display_not_spoken_as_primary():
    result = validate_unit_coverage(
        route="subtitle_dominant",
        scenes=[
            {
                "scene_number": 1,
                "time_range": "00:00 - 00:05",
                "start_time_sec": 0.0,
                "end_time_sec": 5.0,
                "spoken_sentence_ids": [],
                "display_sentence_ids": [],
            }
        ],
        sentence_units={
            "spoken": [
                {"sentence_id": "ss_001", "text": "짧은 소리", "start_time_sec": 0.5, "end_time_sec": 1.0}
            ],
            "display": [
                {"sentence_id": "ds_001", "text": "자막으로 진행되는 영상입니다.", "start_time_sec": 0.0, "end_time_sec": 4.0}
            ],
        },
    )

    assert result["primary_field"] == "display"
    assert [item["sentence_id"] for item in result["unassigned_sentences"]] == ["ds_001"]
```

- [ ] **Step 3: Implement coverage validator**

Create `unit_coverage_validator.py`:

```python
from __future__ import annotations

from collections import Counter
from typing import Any


def validate_unit_coverage(
    *,
    route: str,
    scenes: list[dict[str, Any]],
    sentence_units: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    primary_field = "display" if route == "subtitle_dominant" else "spoken"
    sentence_key = f"{primary_field}_sentence_ids"
    expected = list(sentence_units.get(primary_field) or [])
    assigned_ids = [
        str(sentence_id)
        for scene in scenes
        for sentence_id in (scene.get(sentence_key) or [])
        if str(sentence_id).strip()
    ]
    counts = Counter(assigned_ids)
    unassigned = [
        _failure(primary_field, sentence, scenes)
        for sentence in expected
        if counts.get(str(sentence.get("sentence_id"))) == 0
    ]
    duplicates = [
        {
            "field": primary_field,
            "sentence_id": sentence_id,
            "reason": "duplicate_sentence_assignment",
            "use_count": count,
        }
        for sentence_id, count in counts.items()
        if count > 1
    ]
    return {
        "route": route,
        "primary_field": primary_field,
        "unassigned_sentences": unassigned,
        "duplicate_sentences": duplicates,
        "has_failures": bool(unassigned or duplicates),
    }


def _failure(field: str, sentence: dict[str, Any], scenes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "field": field,
        "sentence_id": str(sentence.get("sentence_id") or ""),
        "unit_ids": list(sentence.get("unit_ids") or []),
        "text": str(sentence.get("text") or ""),
        "start_time_sec": sentence.get("start_time_sec"),
        "end_time_sec": sentence.get("end_time_sec"),
        "candidate_scene_numbers": _candidate_scene_numbers(sentence, scenes),
        "primary_scene_number": None,
    }


def _candidate_scene_numbers(sentence: dict[str, Any], scenes: list[dict[str, Any]]) -> list[int]:
    start = _number(sentence.get("start_time_sec"))
    end = _number(sentence.get("end_time_sec"))
    if start is None or end is None:
        return [int(scene["scene_number"]) for scene in scenes if "scene_number" in scene][:3]
    candidates: list[int] = []
    for scene in scenes:
        scene_start = _number(scene.get("start_time_sec"))
        scene_end = _number(scene.get("end_time_sec"))
        scene_number = scene.get("scene_number")
        if scene_start is None or scene_end is None or scene_number is None:
            continue
        overlaps = min(end, scene_end) >= max(start, scene_start)
        near = abs(start - scene_end) <= 3.0 or abs(end - scene_start) <= 3.0
        if overlaps or near:
            candidates.append(int(scene_number))
    return candidates or [int(scene["scene_number"]) for scene in scenes if "scene_number" in scene][:3]


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
```

- [ ] **Step 4: Run tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest tests/test_scene_script_resolution.py -q
```

- [ ] **Step 5: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/unit_coverage_validator.py \
  tests/test_scene_script_resolution.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 문장 유닛 누락 검증 추가"
```

---

## Task 4: Build Route-Aware Retry Assignment Input

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/unit_coverage_validator.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/prompt.py`
- Modify: `/Users/phw/bukae-ai/tests/test_scene_script_resolution.py`

- [ ] **Step 1: Add retry input test**

Add:

```python
from src.platform.benchmark.scene_script_resolution.unit_coverage_validator import (
    build_sentence_assignment_retry_input,
)


def test_build_sentence_assignment_retry_input_includes_current_and_unassigned_sentences():
    retry_input = build_sentence_assignment_retry_input(
        route="mixed_narration_subtitle",
        primary_field="spoken",
        scenes=[
            {"scene_number": 7, "time_range": "00:55 - 01:05", "spoken_sentence_ids": ["ss_010"]},
            {"scene_number": 8, "time_range": "01:05 - 01:10", "spoken_sentence_ids": []},
            {"scene_number": 9, "time_range": "01:10 - 01:16", "spoken_sentence_ids": ["ss_012"]},
        ],
        sentence_units={
            "spoken": [
                {"sentence_id": "ss_010", "text": "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요."},
                {"sentence_id": "ss_011", "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다."},
                {"sentence_id": "ss_012", "text": "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다."},
            ],
            "display": [],
        },
        unassigned_sentences=[
            {"field": "spoken", "sentence_id": "ss_011", "candidate_scene_numbers": [7, 8, 9]}
        ],
    )

    assert retry_input["route"] == "mixed_narration_subtitle"
    assert retry_input["primary_field"] == "spoken"
    assert [scene["scene_number"] for scene in retry_input["candidate_scenes"]] == [7, 8, 9]
    assert retry_input["candidate_scenes"][1]["current_sentences"] == []
    assert retry_input["unassigned_sentences"][0]["sentence_id"] == "ss_011"
```

- [ ] **Step 2: Implement retry input builder**

Add:

```python
def build_sentence_assignment_retry_input(
    *,
    route: str,
    primary_field: str,
    scenes: list[dict[str, Any]],
    sentence_units: dict[str, list[dict[str, Any]]],
    unassigned_sentences: list[dict[str, Any]],
) -> dict[str, Any]:
    candidate_numbers = sorted(
        {
            number
            for item in unassigned_sentences
            for number in item.get("candidate_scene_numbers", [])
            if isinstance(number, int)
        }
    )
    sentence_key = f"{primary_field}_sentence_ids"
    sentence_by_id = {
        str(sentence.get("sentence_id")): sentence
        for sentence in sentence_units.get(primary_field, [])
    }
    candidate_scenes = []
    for scene in scenes:
        if int(scene.get("scene_number") or -1) not in candidate_numbers:
            continue
        current_sentences = [
            {
                "sentence_id": sentence_id,
                "text": str(sentence_by_id.get(str(sentence_id), {}).get("text") or ""),
            }
            for sentence_id in scene.get(sentence_key, [])
        ]
        candidate_scenes.append(
            {
                "scene_number": scene.get("scene_number"),
                "time_range": scene.get("time_range"),
                "current_sentences": current_sentences,
            }
        )
    return {
        "route": route,
        "primary_field": primary_field,
        "candidate_scenes": candidate_scenes,
        "unassigned_sentences": unassigned_sentences,
        "rules": [
            "Use every provided current and unassigned sentence/phrase unless it is explicitly marked ignored.",
            "A scene may contain multiple sentences/phrases.",
            "Each sentence_id must appear at most once in the returned assignment.",
            "Prefer scene boundaries at sentence boundaries.",
            "Keep each scene around 10 seconds unless the original scene range already differs.",
        ],
    }
```

- [ ] **Step 3: Update prompt wording**

In `prompt.py`, include retry input JSON and route-specific guidance:

```text
If route is mixed_narration_subtitle:
- Reassign spoken sentence_ids across candidate_scenes first.
- Return each spoken sentence_id in no more than one scene.
- A scene can contain multiple spoken sentence_ids.
- After spoken assignment is stable, align display sentence_ids to the chosen spoken scene timing.

If route is subtitle_dominant:
- Reassign display sentence_ids across candidate_scenes.
- Do not wait for narration and do not use spoken as the primary assignment axis.
- Return each display sentence_id in no more than one scene.
- A scene can contain multiple display sentence_ids.
```

- [ ] **Step 4: Run tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest tests/test_scene_script_resolution.py -q
```

- [ ] **Step 5: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/unit_coverage_validator.py \
  src/platform/benchmark/scene_script_resolution/prompt.py \
  tests/test_scene_script_resolution.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 누락 문장 재배정 입력 생성"
```

---

## Task 5: Integrate Coverage Retry Into Resolver

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/resolver.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/schema.py`
- Modify: `/Users/phw/bukae-ai/tests/test_scene_script_resolution.py`

- [ ] **Step 1: Add regression test for missing spoken sentence**

Add a test that recreates the observed failure shape:

```python
def test_mixed_route_coverage_retry_assigns_unassigned_spoken_sentence_to_one_scene():
    normalized_payload = _normalized_payload(
        [
            _scene(7, 55.0, 65.0, "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요."),
            _scene(8, 65.0, 70.0, ""),
            _scene(9, 70.0, 76.0, "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다."),
        ],
        include_api=True,
    )
    transcript_payload = {
        "pipeline_route": "mixed_narration_subtitle",
        "segments": [
            {
                "type": "SPEECH",
                "unit_id": "s_010",
                "text": "자신감 저하가 된다면 기선제압을 하기가 쉽지 않을텐데요.",
                "start_time_sec": 51.0,
                "end_time_sec": 59.0,
            },
            {
                "type": "SPEECH",
                "unit_id": "s_011",
                "text": "알파 스위치로 일상속 세포에너지 밸런스를 관리해주면 혈행 활력 컨디션, 회복감을 높여주어 운동 퍼포먼스를 높일 수 있어 에너지 있는 모습으로 기선제압을 할 수 있습니다.",
                "start_time_sec": 58.78,
                "end_time_sec": 70.79,
            },
            {
                "type": "SPEECH",
                "unit_id": "s_012",
                "text": "포지션 분배를 잘 하셔서 기선제압과 승리 모두 다 가져가시기 바라겠습니다.",
                "start_time_sec": 70.95,
                "end_time_sec": 75.87,
            },
        ],
    }

    def generate_resolution(evidence):
        return {
            "version": "scene_script_resolution.v1",
            "scenes": [
                {
                    "scene_number": 7,
                    "spoken_sentence_ids": ["ss_010"],
                    "display_sentence_ids": [],
                },
                {
                    "scene_number": 8,
                    "spoken_sentence_ids": ["ss_011"],
                    "display_sentence_ids": [],
                },
                {
                    "scene_number": 9,
                    "spoken_sentence_ids": ["ss_012"],
                    "display_sentence_ids": [],
                },
            ],
        }

    resolved = resolve_scene_display_scripts_from_transcript_evidence(
        normalized_payload=normalized_payload,
        transcript_payload=transcript_payload,
        model_name="gemini-test",
        generate_resolution=generate_resolution,
    )

    scenes = resolved["benchmark_scene_transcripts"]["scenes"]
    assert scenes[7]["spoken_unit_ids"] == ["s_011"]
    assert "알파 스위치로" in scenes[7]["spoken_transcript"]
```

- [ ] **Step 2: Integrate sentence assignment**

Resolver flow:

```python
sentence_units = build_sentence_units(
    speech_units=evidence.get("speech_units", []),
    display_units=evidence.get("display_units", []),
)

coverage = validate_unit_coverage(
    route=evidence.get("pipeline_route") or "",
    scenes=scenes,
    sentence_units=sentence_units,
)

if coverage["has_failures"]:
    retry_input = build_sentence_assignment_retry_input(
        route=coverage["route"],
        primary_field=coverage["primary_field"],
        scenes=scenes,
        sentence_units=sentence_units,
        unassigned_sentences=coverage["unassigned_sentences"],
    )
    retry_response = generate_resolution({...evidence, "sentence_assignment_retry": retry_input})
    scenes = apply_sentence_assignment_retry(
        scenes=scenes,
        retry_response=retry_response,
        sentence_units=sentence_units,
        primary_field=coverage["primary_field"],
    )
```

- [ ] **Step 3: Reassemble text from sentence ids**

When sentence ids are present, final text is assembled from the sentence catalog:

```python
spoken_transcript = " ".join(sentence_by_id[sid]["text"] for sid in spoken_sentence_ids)
display_script = " ".join(sentence_by_id[sid]["text"] for sid in display_sentence_ids)
spoken_unit_ids = [unit_id for sid in spoken_sentence_ids for unit_id in sentence_by_id[sid].get("unit_ids", [])]
display_unit_ids = [unit_id for sid in display_sentence_ids for unit_id in sentence_by_id[sid].get("unit_ids", [])]
```

- [ ] **Step 4: Add duplicate guard**

If retry response assigns the same `sentence_id` to multiple scenes, reject the retry result and keep prior scene assignment. Record failure in trace.

- [ ] **Step 5: Run tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest tests/test_scene_script_resolution.py -q
```

- [ ] **Step 6: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/resolver.py \
  src/platform/benchmark/scene_script_resolution/schema.py \
  tests/test_scene_script_resolution.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 누락 문장 기준 재배정 적용"
```

---

## Task 6: Align Display Assignment Route Rules

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/resolver.py`
- Modify: `/Users/phw/bukae-ai/tests/test_scene_script_resolution.py`

- [ ] **Step 1: Add mixed route display alignment test**

Test rule:

- In `mixed_narration_subtitle`, spoken assignment is primary.
- Display sentence with overlapping time should be assigned to the spoken scene after spoken assignment is stable.

- [ ] **Step 2: Add subtitle dominant preservation test**

Test rule:

- In `subtitle_dominant`, display assignment is primary.
- The resolver must not wait for spoken assignment or use sparse speech as scene assignment axis.

- [ ] **Step 3: Implement route-specific display behavior**

Implementation behavior:

```python
if route == "subtitle_dominant":
    primary_field = "display"
    # Display coverage/retry drives scene sentence assignment.
else:
    primary_field = "spoken"
    # Spoken coverage/retry drives scene sentence assignment.
    # Display sentence ids are aligned after spoken scene assignment using time overlap first.
```

- [ ] **Step 4: Run route tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest \
  tests/test_scene_script_resolution.py::SceneScriptResolutionTest::test_subtitle_dominant_uses_subtitle_timeline_without_spoken_inference \
  tests/test_scene_script_resolution.py::SceneScriptResolutionTest::test_mixed_pipeline_route_does_not_fall_back_to_subtitle_dominant \
  -q
```

- [ ] **Step 5: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/resolver.py \
  tests/test_scene_script_resolution.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 경로별 자막 문장 배정 정렬"
```

---

## Task 7: Emit Compact Transcript Unit Trace

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/resolver.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/engines/gemini_direct_engine.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/normalizers/gemini_frontend_analysis.py`
- Modify: `/Users/phw/bukae-ai/tests/test_benchmark_source_materializer.py`
- Modify: `/Users/phw/bukae-ai/tests/test_gemini_frontend_analysis_normalizer.py`

- [ ] **Step 1: Add trace preservation test**

Assert `analysis_raw_payload["benchmark_transcript_unit_trace"]` includes:

- `raw_units`
- `sentence_units`
- `scene_assignments`
- `unassigned_sentences`
- `retry_inputs`
- `retry_outputs`

- [ ] **Step 2: Add debug cleanup test**

Assert nonessential bulky keys are absent from final persisted payload after compact trace exists:

- `scene_script_resolution_debug`
- `benchmark_subtitle_ocr_raw_payload`

- [ ] **Step 3: Implement trace builder**

Add resolver output key:

```python
"benchmark_transcript_unit_trace": {
    "version": "benchmark_transcript_unit_trace.v1",
    "route": route,
    "primary_field": primary_field,
    "raw_units": raw_units,
    "sentence_units": sentence_units,
    "scene_assignments": scene_assignments,
    "unassigned_sentences": coverage.get("unassigned_sentences", []),
    "retry_inputs": retry_inputs,
    "retry_outputs": retry_outputs,
}
```

- [ ] **Step 4: Run tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest \
  tests/test_scene_script_resolution.py \
  tests/test_benchmark_source_materializer.py \
  tests/test_gemini_frontend_analysis_normalizer.py \
  -q
```

- [ ] **Step 5: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/resolver.py \
  src/platform/benchmark/engines/gemini_direct_engine.py \
  src/platform/benchmark/normalizers/gemini_frontend_analysis.py \
  tests/test_benchmark_source_materializer.py \
  tests/test_gemini_frontend_analysis_normalizer.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 문장 유닛 추적 정보 정리"
```

---

## Task 8: Persist Trace In Backend Table

**Files:**
- Create: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/entity/BenchmarkTranscriptUnitTrace.java`
- Create: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/repository/BenchmarkTranscriptUnitTraceRepository.java`
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/runtime/ProjectRuntimeInternalService.java`
- Create or modify schema compatibility runner.
- Modify: `/Users/phw/bukae-backend/api-server/src/test/java/com/java/bukae/project/runtime/ProjectRuntimeInternalServiceTest.java`

- [ ] **Step 1: Add persistence test**

Create a test payload containing `analysisRawPayload.benchmark_transcript_unit_trace`.

Expected:

- `BenchmarkAnalysis.analysisRawPayload` no longer contains bulky transcript debug keys.
- `BenchmarkTranscriptUnitTrace` row is saved with matching `projectId`, `benchmarkSubmissionId`, and trace JSON.

- [ ] **Step 2: Add entity**

Fields:

- `benchmarkTranscriptUnitTraceId`
- `benchmarkAnalysis`
- `benchmarkSubmissionId`
- `projectId`
- `traceVersion`
- `route`
- `primaryField`
- `rawUnits`
- `sentenceUnits`
- `sceneAssignments`
- `unassignedSentences`
- `retryInputs`
- `retryOutputs`
- timestamps

- [ ] **Step 3: Add repository**

```java
public interface BenchmarkTranscriptUnitTraceRepository
        extends JpaRepository<BenchmarkTranscriptUnitTrace, UUID> {
    Optional<BenchmarkTranscriptUnitTrace> findByBenchmarkAnalysis_BenchmarkAnalysisId(UUID benchmarkAnalysisId);
}
```

- [ ] **Step 4: Wire persistence**

In `ProjectRuntimeInternalService`, extract the trace before saving analysis raw payload, save it after the benchmark analysis entity exists, and strip bulky keys from `analysisRawPayload`.

- [ ] **Step 5: Run backend tests**

```bash
cd /Users/phw/bukae-backend
./gradlew test --tests '*ProjectRuntimeInternalServiceTest'
```

Expected: passes on Java 21.

- [ ] **Step 6: Commit**

```bash
git -C /Users/phw/bukae-backend add -- \
  api-server/src/main/java/com/java/bukae/project/entity/BenchmarkTranscriptUnitTrace.java \
  api-server/src/main/java/com/java/bukae/project/repository/BenchmarkTranscriptUnitTraceRepository.java \
  api-server/src/main/java/com/java/bukae/project/runtime/ProjectRuntimeInternalService.java \
  api-server/src/test/java/com/java/bukae/project/runtime/ProjectRuntimeInternalServiceTest.java
git -C /Users/phw/bukae-backend commit -m "[bukae-backend] feat: 벤치마크 문장 유닛 추적 저장"
```

---

## Task 9: Verification Queries

**Files:**
- Create: `/Users/phw/bukae-ai/docs/superpowers/plans/sql/2026-06-15-transcript-unit-trace-check.sql`

- [ ] **Step 1: Add query file**

```sql
with latest_trace as (
    select *
    from benchmark_transcript_unit_traces
    where project_id = :project_id::uuid
    order by created_at desc
    limit 1
),
scene_assignments as (
    select
        (scene.value ->> 'scene_number')::int as scene_number,
        scene.value ->> 'time_range' as time_range,
        scene.value -> 'spoken_sentence_ids' as spoken_sentence_ids,
        scene.value -> 'display_sentence_ids' as display_sentence_ids
    from latest_trace t
    cross join lateral jsonb_array_elements(t.scene_assignments) scene(value)
),
spoken_sentences as (
    select
        sentence.value ->> 'sentence_id' as sentence_id,
        sentence.value ->> 'text' as text,
        sentence.value -> 'unit_ids' as unit_ids
    from latest_trace t
    cross join lateral jsonb_array_elements(t.sentence_units -> 'spoken') sentence(value)
),
display_sentences as (
    select
        sentence.value ->> 'sentence_id' as sentence_id,
        sentence.value ->> 'text' as text,
        sentence.value -> 'unit_ids' as unit_ids
    from latest_trace t
    cross join lateral jsonb_array_elements(t.sentence_units -> 'display') sentence(value)
),
unassigned as (
    select
        item.value ->> 'field' as field,
        item.value ->> 'sentence_id' as sentence_id,
        item.value ->> 'text' as text,
        item.value -> 'candidate_scene_numbers' as candidate_scene_numbers
    from latest_trace t
    cross join lateral jsonb_array_elements(t.unassigned_sentences) item(value)
)
select
    'trace_header' as row_type,
    null::int as scene_number,
    t.route as field,
    t.primary_field as sentence_id,
    null::jsonb as ids,
    null::text as text
from latest_trace t

union all

select
    'scene_assignment',
    scene_number,
    time_range,
    'spoken',
    spoken_sentence_ids,
    null
from scene_assignments

union all

select
    'scene_assignment',
    scene_number,
    time_range,
    'display',
    display_sentence_ids,
    null
from scene_assignments

union all

select
    'unassigned',
    null,
    field,
    sentence_id,
    candidate_scene_numbers,
    text
from unassigned

order by row_type, scene_number nulls last, sentence_id;
```

- [ ] **Step 2: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  docs/superpowers/plans/sql/2026-06-15-transcript-unit-trace-check.sql
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 문장 유닛 추적 확인 쿼리 추가"
```

---

## Task 10: Display Raw Unit Coverage Validator

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/unit_coverage_validator.py`
- Modify: `/Users/phw/bukae-ai/tests/test_scene_script_resolution.py`

- [x] **Step 1: Add failing tests for mixed route display missing units**

Add tests proving display coverage runs even when route is `mixed_narration_subtitle`.

```python
def test_validate_display_unit_coverage_finds_missing_units_in_mixed_route(self):
    scenes = [
        {
            "scene_number": 2,
            "time_range": "00:05 - 00:15",
            "start_time_sec": 5.0,
            "end_time_sec": 15.0,
            "display_unit_ids": ["d_007", "d_008", "d_009", "d_010"],
            "spoken_transcript": "연출 담당 전술 자석판을 꺼내 펼쳐서 행동으로 기선제압하는 담당입니다.",
        },
        {
            "scene_number": 3,
            "time_range": "00:15 - 00:25",
            "start_time_sec": 15.0,
            "end_time_sec": 25.0,
            "display_unit_ids": ["d_015"],
            "spoken_transcript": "필수 연출로는 모든 선수들이 심각한 표정으로 다 모여있을 때 자석은 한 번이 아니라 여러 번 옮겨야 하고",
        },
    ]
    display_units = [
        {"unit_id": "d_007", "text": "연출 담당", "start_time_sec": 5.0, "end_time_sec": 6.0},
        {"unit_id": "d_008", "text": "전술 자석판을 꺼내 펼쳐서", "start_time_sec": 6.0, "end_time_sec": 7.5},
        {"unit_id": "d_009", "text": "행동으로 기선 제압하는", "start_time_sec": 7.5, "end_time_sec": 9.0},
        {"unit_id": "d_010", "text": "담당입니다.", "start_time_sec": 9.0, "end_time_sec": 10.0},
        {"unit_id": "d_011", "text": "필수 연출로는", "start_time_sec": 10.0, "end_time_sec": 11.0},
        {"unit_id": "d_012", "text": "모든 선수들이", "start_time_sec": 11.0, "end_time_sec": 12.0},
        {"unit_id": "d_013", "text": "심각한 표정으로", "start_time_sec": 12.0, "end_time_sec": 13.0},
        {"unit_id": "d_014", "text": "다 모여 있을 때", "start_time_sec": 13.0, "end_time_sec": 14.0},
        {"unit_id": "d_015", "text": "자석은 한 번이 아니라", "start_time_sec": 14.0, "end_time_sec": 16.0},
    ]

    coverage = validate_display_unit_coverage(
        route="mixed_narration_subtitle",
        scenes=scenes,
        display_units=display_units,
        display_sentence_units=[
            {
                "sentence_id": "ds_002",
                "unit_ids": ["d_011", "d_012", "d_013", "d_014", "d_015"],
                "text": "필수 연출로는 모든 선수들이 심각한 표정으로 다 모여 있을 때 자석은 한 번이 아니라",
                "start_time_sec": 10.0,
                "end_time_sec": 16.0,
            }
        ],
    )

    self.assertTrue(coverage["has_failures"])
    self.assertEqual(
        [item["unit_id"] for item in coverage["missing_units"]],
        ["d_011", "d_012", "d_013", "d_014"],
    )
    self.assertEqual(coverage["affected_scene_numbers"], [2, 3])
```

- [x] **Step 2: Add display raw coverage implementation**

Add `validate_display_unit_coverage()` in `unit_coverage_validator.py`.

Implementation requirements:

```python
def validate_display_unit_coverage(
    *,
    route: str,
    scenes: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
    display_sentence_units: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate every non-overlay display raw unit is assigned exactly once."""
```

The function must:

- ignore units where `is_overlay` is true.
- count usage from all scene `display_unit_ids`.
- return `missing_units` with `unit_id`, `text`, `start_time_sec`, `end_time_sec`, `sentence_id`, `sentence_text`, `candidate_scene_numbers`.
- return `duplicate_units` with `unit_id`, `use_count`, and assigned scene numbers.
- return `affected_scene_numbers` as sorted unique scene candidates from all missing/duplicate units.
- set `has_failures` to true when either missing or duplicates exist.

- [x] **Step 3: Run focused tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest tests/test_scene_script_resolution.py -q
```

Expected: pass.

- [x] **Step 4: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/unit_coverage_validator.py \
  tests/test_scene_script_resolution.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 자막 원문 유닛 coverage 검증 추가"
```

---

## Task 11: Display Coverage Repair Without LLM

**Files:**
- Create: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/display_coverage_repair.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/resolver.py`
- Modify: `/Users/phw/bukae-ai/tests/test_scene_script_resolution.py`

- [x] **Step 1: Add failing mixed-route repair test**

Add a regression test showing `d_011~d_014` are assigned to scene 3 because scene 3 spoken text matches the phrase, even though their raw times overlap scene 2.

```python
def test_display_coverage_repair_aligns_missing_units_to_spoken_scene(self):
    scenes = [
        {
            "scene_number": 2,
            "time_range": "00:05 - 00:15",
            "start_time_sec": 5.0,
            "end_time_sec": 15.0,
            "spoken_transcript": "연출 담당 전술 자석판을 꺼내 펼쳐서 행동으로 기선제압하는 담당입니다.",
            "display_unit_ids": ["d_007", "d_008", "d_009", "d_010"],
            "display_script": "연출 담당 전술 자석판을 꺼내 펼쳐서 행동으로 기선 제압하는 담당입니다.",
        },
        {
            "scene_number": 3,
            "time_range": "00:15 - 00:25",
            "start_time_sec": 15.0,
            "end_time_sec": 25.0,
            "spoken_transcript": "필수 연출로는 모든 선수들이 심각한 표정으로 다 모여있을 때 자석은 한 번이 아니라 여러 번 옮겨야 하고",
            "display_unit_ids": ["d_015"],
            "display_script": "자석은 한 번이 아니라",
        },
    ]
    display_units = [
        {"unit_id": "d_011", "text": "필수 연출로는", "start_time_sec": 10.0, "end_time_sec": 11.0},
        {"unit_id": "d_012", "text": "모든 선수들이", "start_time_sec": 11.0, "end_time_sec": 12.0},
        {"unit_id": "d_013", "text": "심각한 표정으로", "start_time_sec": 12.0, "end_time_sec": 13.0},
        {"unit_id": "d_014", "text": "다 모여 있을 때", "start_time_sec": 13.0, "end_time_sec": 14.0},
        {"unit_id": "d_015", "text": "자석은 한 번이 아니라", "start_time_sec": 14.0, "end_time_sec": 16.0},
    ]

    repaired = repair_display_coverage(
        route="mixed_narration_subtitle",
        scenes=scenes,
        display_units=display_units,
        display_sentence_units=[
            {
                "sentence_id": "ds_002",
                "unit_ids": ["d_011", "d_012", "d_013", "d_014", "d_015"],
                "text": "필수 연출로는 모든 선수들이 심각한 표정으로 다 모여 있을 때 자석은 한 번이 아니라",
                "start_time_sec": 10.0,
                "end_time_sec": 16.0,
            }
        ],
        coverage={
            "missing_units": [
                {"unit_id": "d_011"},
                {"unit_id": "d_012"},
                {"unit_id": "d_013"},
                {"unit_id": "d_014"},
            ],
            "affected_scene_numbers": [2, 3],
        },
    )

    scene_2 = next(scene for scene in repaired if scene["scene_number"] == 2)
    scene_3 = next(scene for scene in repaired if scene["scene_number"] == 3)
    self.assertEqual(scene_2["display_unit_ids"], ["d_007", "d_008", "d_009", "d_010"])
    self.assertEqual(scene_3["display_unit_ids"], ["d_011", "d_012", "d_013", "d_014", "d_015"])
```

- [x] **Step 2: Implement repair module**

Create `display_coverage_repair.py` with:

```python
def repair_display_coverage(
    *,
    route: str,
    scenes: list[dict[str, Any]],
    display_units: list[dict[str, Any]],
    display_sentence_units: list[dict[str, Any]],
    coverage: dict[str, Any],
) -> list[dict[str, Any]]:
    """Repair display assignment without changing spoken fields."""
```

Rules:

- For `mixed_narration_subtitle`, choose the target scene by normalized text match between missing display sentence text and candidate scenes' finalized `spoken_transcript`.
- Include adjacent candidate scenes, not only the raw timestamp owner.
- If no spoken match is strong enough, fall back to display order/time.
- For `subtitle_dominant`, choose by display order, sentence boundary, and time because no spoken axis exists.
- Rebuild display fields for affected scenes from ordered display units only:
  - `display_unit_ids`
  - `display_sentence_ids`
  - `on_screen_text`
  - `display_script`
- Preserve all spoken fields exactly.

- [x] **Step 3: Wire repair into resolver**

In `_retry_sentence_coverage_if_needed()` or the caller directly after spoken coverage:

```python
display_coverage = validate_display_unit_coverage(
    route=route,
    scenes=_coverage_scenes(evidence=evidence, resolutions=resolutions),
    display_units=list(evidence.get("display_units") or []),
    display_sentence_units=sentence_units.get("display") or [],
)
if display_coverage.get("has_failures"):
    resolutions = _apply_display_repair_to_resolutions(...)
```

The implementation must run display coverage for both routes:

```python
run_spoken_coverage = route != "subtitle_dominant"
run_display_coverage = True
```

- [x] **Step 4: Revalidate after repair**

After repair, run `validate_display_unit_coverage()` again. If duplicate units remain, keep the pre-repair result and log a rejected repair. If missing units remain, persist that in trace but do not call LLM in this task.

- [x] **Step 5: Run focused tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest tests/test_scene_script_resolution.py -q
```

Expected: pass.

- [x] **Step 6: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/scene_script_resolution/display_coverage_repair.py \
  src/platform/benchmark/scene_script_resolution/resolver.py \
  tests/test_scene_script_resolution.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 자막 누락 유닛 씬 배정 보정"
```

---

## Task 12: Route Workflow Green Logs

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/engines/gemini_direct_engine.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/engines/gemini_transcript_extraction_runner.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/scene_script_resolution/resolver.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/workflow_logging.py`
- Modify: `/Users/phw/bukae-ai/scripts/pretty_json_log_stream.py`
- Modify: `/Users/phw/bukae-ai/scripts/tail_worker_pretty.sh`
- Modify: `/Users/phw/bukae-ai/tests/test_logging_config.py`

- [x] **Step 1: Add log tests**

Add tests that a `[BenchmarkWorkflow]` line with `benchmark_workflow=true` is rendered with green ANSI when `BUKAE_LOG_COLOR=always`.

- [x] **Step 2: Add route workflow logs**

Use `log_benchmark_workflow()` for every route branch:

```python
log_benchmark_workflow(
    logger,
    "나레이션 영상으로 판단",
    step="route_decision",
    project_id=project_id,
    benchmark_submission_id=benchmark_submission_id,
    route="mixed_narration_subtitle",
)
```

and:

```python
log_benchmark_workflow(
    logger,
    "자막 중심 영상으로 판단",
    step="route_decision",
    project_id=project_id,
    benchmark_submission_id=benchmark_submission_id,
    route="subtitle_dominant",
)
```

- [x] **Step 3: Add coverage workflow logs**

In resolver, log:

```python
"나레이션 문장 coverage 실행"
"나레이션 문장 coverage 완료"
"자막 유닛 coverage 실행"
"자막 유닛 누락 발견, 배정 보정 실행"
"자막 유닛 배정 보정 완료"
"자막 유닛 coverage 완료"
```

Each log must include:

- `pipeline_route`
- `primary_field`
- `missing_count`
- `duplicate_count`
- `affected_scene_numbers`

- [x] **Step 4: Verify pretty tail color locally**

Run a synthetic line through the pretty printer and verify green ANSI appears.

```bash
cd /Users/phw/bukae-ai
printf '%s\n' '{"timestamp":"2026-06-15T00:00:00","level":"INFO","logger":"test","message":"[BenchmarkWorkflow] 자막 유닛 coverage 실행","benchmark_workflow":true,"benchmark_step":"display_coverage_start"}' \
  | BUKAE_LOG_COLOR=always ./venv/bin/python scripts/pretty_json_log_stream.py
```

Expected output contains `\033[1;32m`.

- [x] **Step 5: Run logging tests**

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest tests/test_logging_config.py -q
```

Expected: pass.

- [x] **Step 6: Commit**

```bash
git -C /Users/phw/bukae-ai add -- \
  src/platform/benchmark/engines/gemini_direct_engine.py \
  src/platform/benchmark/engines/gemini_transcript_extraction_runner.py \
  src/platform/benchmark/scene_script_resolution/resolver.py \
  src/platform/benchmark/workflow_logging.py \
  scripts/pretty_json_log_stream.py \
  scripts/tail_worker_pretty.sh \
  tests/test_logging_config.py
git -C /Users/phw/bukae-ai commit -m "[bukae-ai] feat: 벤치마크 라우트 workflow 로그 추가"
```

---

## Phase 2C: Spoken Sentence Layout Repair

Use this when mixed narration results pass coverage but still leave an empty scene because multiple spoken sentences were attached to the previous scene.

- [x] Split spoken raw units into sentence units at sentence boundaries when one `s_###` contains multiple complete sentences.
- [x] Preserve the raw `s_###` trace while exposing separate `ss_###` sentence IDs.
- [x] In mixed route, keep spoken as the primary layout basis.
- [x] Prefer one spoken sentence per scene.
- [x] Allow multiple spoken sentences in one scene only when they are short and the merged span stays within 10 seconds.
- [x] Trigger deterministic spoken layout repair only when a non-short multi-sentence scene is followed by an empty spoken scene.
- [x] Run display coverage after spoken layout repair so missing display units are aligned against the repaired spoken scene text.
- [x] Emit green workflow logs for spoken layout validation and repair.

---

## Final Verification

Run AI worker checks:

```bash
cd /Users/phw/bukae-ai
./venv/bin/python -m pytest \
  tests/test_scene_script_resolution.py \
  tests/test_benchmark_transcript_extraction.py \
  tests/test_benchmark_source_materializer.py \
  tests/test_gemini_frontend_analysis_normalizer.py \
  -q
./venv/bin/python -m ruff check --ignore E501 \
  src/platform/benchmark/scene_script_resolution \
  src/platform/benchmark/engines/gemini_direct_engine.py \
  src/platform/benchmark/engines/gemini_transcript_extraction_runner.py \
  src/platform/benchmark/workflow_logging.py \
  scripts/pretty_json_log_stream.py \
  src/platform/benchmark/normalizers/gemini_frontend_analysis.py \
  tests/test_logging_config.py \
  tests/test_scene_script_resolution.py \
  tests/test_benchmark_transcript_extraction.py \
  tests/test_benchmark_source_materializer.py \
  tests/test_gemini_frontend_analysis_normalizer.py
```

Run backend checks:

```bash
cd /Users/phw/bukae-backend
./gradlew test --tests '*ProjectRuntimeInternalServiceTest'
```

Manual DB verification after a new benchmark run:

1. Query `benchmark_transcript_unit_traces` by `project_id`.
2. Confirm `sentence_units.spoken` or `sentence_units.display` contains the previously missing sentence.
3. Confirm `scene_assignments` references that sentence once.
4. Confirm display raw units have no missing non-overlay `d_###`.
5. Confirm `unassigned_sentences` is empty for successful output.
6. Confirm `benchmark_analyses.analysis_raw_payload` no longer contains bulky transcript debug payloads.

---

## Retrospective Checklist

- What went well: raw unit and sentence traces made the missing unit visible.
- What took too long: retry target semantics were scene-number based, which hid the real missing-sentence problem.
- What should not repeat: do not infer a new mixed policy branch without checking route code first.
- Standing rule: spoken coverage and display coverage are separate checks; display coverage must run for every route, while route only changes how missing display units are assigned.
