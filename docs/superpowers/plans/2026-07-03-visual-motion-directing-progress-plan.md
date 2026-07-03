# Visual Motion Directing & Benchmark Progress Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Step1 `benchmark-analysis`에서 레퍼런스 영상의 표정/시선/손동작/몸 방향/움직임 신호를 추출하고, Step4 `generation`의 AI 촬영감독 코멘트를 현장 연출 팁 중심으로 개선하며, benchmark polling progress 역행 문제를 제거한다.

**Architecture:** AI worker가 benchmark source materialization 이후 representative frame 기반 `visual_motion_analysis`를 생성해 `analysisRawPayload`에 저장한다. Backend는 기존 `analysisRawPayload` 전달 경로를 유지하되 progress 저장 시 percent 단조 증가를 보장한다. Frontend는 서버 progress를 표시할 때 project 단위로 displayed percent 단조 증가를 보장한다.

**Tech Stack:** Python 3.11, OpenCV headless, MediaPipe, PySceneDetect, Gemini, Spring Boot/Java 21, Next.js 16.2.6, TanStack Query, Vitest.

## Global Constraints

- Step4에서 영상 재분석을 하지 않는다.
- 과거 프로젝트 fallback, 영상 파일 만료 fallback, step4 재분석 fallback은 구현하지 않는다.
- 중복 유사도 검사, 중복이면 숨김, `director_note` 빈 값 처리, 강한 “중복 금지” 문구는 구현하지 않는다.
- `director_note`는 자연스럽게 현장 연출 팁 중심으로 유도한다.
- `analysisRawPayload`에 raw landmark 전체를 저장하지 않고 scene별 compact summary만 저장한다.
- Bukae AI worker는 기존 Python 모듈 경계와 prompt/validator/test 구조를 따른다.
- Backend tests require Java 21.
- Frontend production verification, if needed, uses Webpack path.

---

## Codebase Findings

### AI worker

- Benchmark runtime entry: `src/platform/benchmark/benchmark_runtime.py`
- Gemini benchmark engine: `src/platform/benchmark/engines/gemini_direct_engine.py`
- Transcript progress route: `src/platform/benchmark/engines/gemini_transcript_extraction_runner.py`
- Benchmark normalized raw payload builder: `src/platform/benchmark/normalizers/gemini_frontend_analysis.py`
- Source local video model: `src/platform/benchmark/source_materializer.py::PreparedBenchmarkSource`
- Uploaded source video model: `src/platform/benchmark/source_video_assets.py::BenchmarkSourceVideoAsset`
- Generation context build: `src/platform/generation/generation_runtime.py`
- General LLM guide context/prompt: `src/platform/generation/generation_llm_guide.py`
- Reference-template guide/prompt: `src/platform/generation/reference_template_filming_guide_builder.py`
- Shared generation prompt YAML: `src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml`

### Backend

- Progress ingest: `api-server/src/main/java/com/java/bukae/project/runtime/ProjectRuntimeInternalService.java::updateBenchmarkProgress`
- Progress entity storage: `api-server/src/main/java/com/java/bukae/project/entity/BenchmarkSubmission.java`
- Benchmark response: `api-server/src/main/java/com/java/bukae/project/dto/response/BenchmarkAnalysisResponse.java`
- Generation context assembler already passes `BenchmarkAnalysis.analysisRawPayload` as `analysisRawPayload`: `api-server/src/main/java/com/java/bukae/project/runtime/GenerationExecutionContextAssembler.java`

### Frontend

- Analysis polling hook: `apps/bukae_analyze/features/analysisPage/hooks/state/useAnalysisResource.ts`
- Analysis resource derivation: `apps/bukae_analyze/lib/utils/analysisResource.ts`
- Progress mapper: `apps/bukae_analyze/lib/services/mappers/benchmarkAnalysisMapper.ts`
- Loading UI: `apps/bukae_analyze/components/loading/AnalysisLoadingOverlay.tsx`
- Analysis page content: `apps/bukae_analyze/features/analysisPage/ui/AnalysisPageContent.tsx`

---

## Current Progress Problems

The current worker can emit decreasing progress in real routes:

```text
mixed narration + subtitle:
42% pipeline_routing
48% transcript_parallel_extraction
58% transcript_parallel_extracted
45% gemini_token_count

subtitle-only / narration chunk routes:
64~78% transcript extraction
45% gemini_token_count
```

Also, backend default `BenchmarkSubmission.BENCHMARK_PROGRESS_STAGE_TOTAL` is `16`, while AI worker emits `stageTotal: 9`.

---

## Task 1: Add visual motion dependencies

**Files:**
- Modify: `/Users/phw/bukae-ai/requirements.txt`

**Interfaces:**
- Produces Python packages for the extractor:
  - `opencv-python-headless`
  - `mediapipe`
  - `scenedetect[opencv]`

- [ ] Add dependencies to `requirements.txt`.
- [ ] Run dependency installation in the AI worker environment if available.
- [ ] If installation cannot run locally, record the exact missing prerequisite.

**Verify:**

```bash
cd /Users/phw/bukae-ai
python - <<'PY'
import cv2
import mediapipe
import scenedetect
print("visual motion deps ok")
PY
```

---

## Task 2: Implement visual motion extractor

**Files:**
- Create: `/Users/phw/bukae-ai/src/platform/benchmark/visual_motion_analysis.py`
- Test: `/Users/phw/bukae-ai/tests/test_benchmark_visual_motion_analysis.py`

**Interfaces:**
- Produces:
  - `build_visual_motion_analysis(local_video_path: Path | None, scenes: list[dict[str, Any]], duration_sec: float | None) -> dict[str, Any]`
- Output contract:

```json
{
  "version": "visual_motion_analysis.v1",
  "scenes": [
    {
      "scene_number": 1,
      "start_time_sec": 0.0,
      "end_time_sec": 3.0,
      "sampled_frame_count": 3,
      "composition": "상반신 바스트샷",
      "face_direction": "오른쪽을 향함",
      "body_pose": "팔짱을 끼고 상반신 고정",
      "hand_activity": "낮음",
      "expression_hint": "무표정에 가까운 긴장감",
      "motion_level": "낮음"
    }
  ]
}
```

**Implementation details:**
- Sample frames per scene at 20%, 50%, 80%.
- Long scenes may sample up to 5 frames.
- Add a global sampled frame cap.
- Store compact labels only; do not store raw landmarks.
- If a signal cannot be confidently inferred, return a neutral compact label such as `관찰 제한`.

**Verify:**

```bash
cd /Users/phw/bukae-ai
pytest tests/test_benchmark_visual_motion_analysis.py -q
```

---

## Task 3: Run visual motion analysis inside benchmark-analysis

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/engines/gemini_direct_engine.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/normalizers/gemini_frontend_analysis.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/benchmark_runtime.py`
- Modify: `/Users/phw/bukae-ai/src/platform/activities/benchmark_activities.py`
- Test: `/Users/phw/bukae-ai/tests/test_benchmark_runtime.py`
- Test: `/Users/phw/bukae-ai/tests/test_gemini_frontend_analysis_normalizer.py`

**Interfaces:**
- Consumes:
  - `PreparedBenchmarkSource.local_path`
  - `BenchmarkSourceVideoAsset.local_path`
  - normalized scenes from `normalized_analysis_tabs.structure.scenes`
- Produces:
  - `analysisRawPayload.visual_motion_analysis`
  - optional summary count in `analysisRawPayload.skeleton_data.vision_metrics.visual_motion_scene_count`

**Implementation details:**
- Run visual motion after normalized scenes are available and before final runtime payload is returned.
- Prefer local asset path if available.
- Use normalized scene timings as scene ranges.
- Add stage timing metadata for visual motion analysis into `benchmark_stage_timings`.
- Add activity summary fields:
  - `visual_motion_scene_count`
  - `visual_motion_sampled_frame_count`

**Verify:**

```bash
cd /Users/phw/bukae-ai
pytest tests/test_benchmark_runtime.py tests/test_gemini_frontend_analysis_normalizer.py -q
```

---

## Task 4: Redesign AI worker benchmark progress windows

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/benchmark_runtime.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/engines/gemini_direct_engine.py`
- Modify: `/Users/phw/bukae-ai/src/platform/benchmark/engines/gemini_transcript_extraction_runner.py`
- Test: `/Users/phw/bukae-ai/tests/test_benchmark_progress.py` or extend existing benchmark engine tests.

**Interfaces:**
- Produces route-safe benchmark progress events with non-decreasing percent.
- Unifies emitted `stageTotal` with backend default `16`, unless backend constant is intentionally changed in the same PR.

**Target window:**

```text
0~10%    queued/source preparing
10~25%   source materialization, upload, thumbnail
25~45%   speech probe and transcript extraction
45~58%   visual_motion_analysis
58~70%   Gemini token count and main analysis
70~88%   response postprocess and repair
88~96%   normalization/final packaging
100%     completed
```

**Required routes to test:**
- mixed narration + subtitle
- subtitle-only
- narration
- Gemini input retry
- failure
- cached analysis reuse where applicable

**New visual motion messages:**

```text
대표 장면을 추출하고 있습니다.
인물의 표정과 손동작을 분석하고 있습니다.
영상의 행동 흐름을 촬영가이드용으로 정리하고 있습니다.
```

**Verify:**

```bash
cd /Users/phw/bukae-ai
pytest tests/test_benchmark_progress.py tests/test_benchmark_transcript_extraction.py -q
```

---

## Task 5: Ensure backend progress percent is monotonic

**Files:**
- Modify: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/runtime/ProjectRuntimeInternalService.java`
- Modify if needed: `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/entity/BenchmarkSubmission.java`
- Test: `/Users/phw/bukae-backend/api-server/src/test/java/com/java/bukae/project/runtime/ProjectRuntimeInternalServiceTest.java`

**Interfaces:**
- Consumes incoming progress map from AI worker.
- Produces persisted progress detail where `percent` never decreases relative to current `BenchmarkSubmission.progressDetail.percent`.

**Policy:**
- If incoming percent is lower than stored percent, keep stored percent.
- Allow latest `stage`, `stageLabel`, `stageIndex`, `updatedAt`, metadata to update.
- Preserve failure messages and current error behavior.

**Verify:**

```bash
cd /Users/phw/bukae-backend/api-server
./gradlew test --tests "com.java.bukae.project.runtime.ProjectRuntimeInternalServiceTest"
```

---

## Task 6: Ensure frontend displayed progress percent is monotonic

**Files:**
- Modify: `/Users/phw/bukae_client/apps/bukae_analyze/features/analysisPage/hooks/state/useAnalysisResource.ts`
- Modify if needed: `/Users/phw/bukae_client/apps/bukae_analyze/lib/utils/analysisResource.ts`
- Test: `/Users/phw/bukae_client/apps/bukae_analyze/lib/utils/analysisResource.test.ts`
- Optional Test: add a focused hook test under `features/analysisPage/hooks/state`.

**Interfaces:**
- Consumes `AnalysisProgressState`.
- Produces UI state where `progress.percent` does not decrease for the same `projectId`.

**Policy:**
- Track max displayed percent by `projectId`.
- Reset when `projectId` changes.
- If status is ready/completed, loading overlay disappears; no need to force display of 100.
- Failure screen behavior remains unchanged.

**Verify:**

```bash
cd /Users/phw/bukae_client/apps/bukae_analyze
pnpm vitest run lib/utils/analysisResource.test.ts
pnpm typecheck
pnpm lint --quiet
```

---

## Task 7: Add visual motion beats to generation context

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/generation/generation_runtime.py`
- Modify: `/Users/phw/bukae-ai/src/platform/generation/generation_llm_guide.py`
- Modify: `/Users/phw/bukae-ai/src/platform/generation/generation_context_compactor.py`
- Test: `/Users/phw/bukae-ai/tests/test_generation_llm_guide.py`
- Test: `/Users/phw/bukae-ai/tests/test_generation_context_compactor.py`

**Interfaces:**
- Consumes:
  - `context["analysisRawPayload"]["visual_motion_analysis"]`
- Produces compact prompt context:

```json
{
  "visual_motion_beats": [
    {
      "scene_number": 1,
      "time_range": "0.0-3.0",
      "composition": "상반신 바스트샷",
      "face_direction": "오른쪽을 향함",
      "body_pose": "팔짱",
      "hand_activity": "낮음",
      "expression_hint": "긴장감",
      "motion_level": "낮음"
    }
  ]
}
```

**Implementation details:**
- Put this under `reference_video_pack`.
- Keep compact limits; do not embed raw `analysisRawPayload`.
- Add compacting support to context compactor if the final pack uses it.

**Verify:**

```bash
cd /Users/phw/bukae-ai
pytest tests/test_generation_llm_guide.py tests/test_generation_context_compactor.py -q
```

---

## Task 8: Add visual motion signals to reference-template director prompt

**Files:**
- Modify: `/Users/phw/bukae-ai/src/platform/generation/generation_runtime.py`
- Modify: `/Users/phw/bukae-ai/src/platform/generation/reference_template_filming_guide_builder.py`
- Test: `/Users/phw/bukae-ai/tests/test_reference_template.py`

**Why:** Reference-template generation uses a separate path:

```text
generation_runtime.py
→ _build_reference_template_filming_guide()
→ _enrich_reference_template_director_comments_async()
→ _reference_template_director_comment_prompt()
```

It does not rely only on `generation_llm_guide.py`.

**Implementation details:**
- Add `strategy_context["visual_motion_analysis"]` from `analysisRawPayload.visual_motion_analysis`.
- Add scene-aligned `visualMotionSignals` to `_reference_template_director_comment_prompt()` payload.
- Use scene number and time range matching; keep compact.

**Verify:**

```bash
cd /Users/phw/bukae-ai
pytest tests/test_reference_template.py -q
```

---

## Task 9: Adjust director_note prompt wording softly

**Files:**
- Modify: `/Users/phw/bukae-ai/src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml`
- Modify: `/Users/phw/bukae-ai/src/platform/generation/generation_llm_guide.py`
- Modify: `/Users/phw/bukae-ai/src/platform/generation/reference_template_filming_guide_builder.py`
- Test: `/Users/phw/bukae-ai/tests/test_generation_llm_guide.py`
- Test: `/Users/phw/bukae-ai/tests/test_reference_template.py`

**Current risky wording examples:**
- `director_note에는 아래 요소 중 최소 5개를 포함하세요.`
- `각 directorNote는 피사체, 구도, 손동작/표정, 자막 위치, 컷 길이, 전환 감각 중 최소 3가지를 포함하세요.`

**New direction:**

```text
director_note는 촬영자가 현장에서 참고할 연출 코멘트입니다.
장면의 기본 화면 구성보다 표정 변화, 시선 처리, 손동작, 몸의 방향,
리액션 타이밍, 감정 톤, 컷 안에서 살려야 할 미세한 행동 포인트를 중심으로 작성하세요.
```

**Do not add:**
- 중복 금지
- 중복이면 숨김
- 중복 유사도 검사
- `director_note` 빈 값 처리

**Verify:**

```bash
cd /Users/phw/bukae-ai
pytest tests/test_generation_llm_guide.py tests/test_reference_template.py -q
```

---

## Task 10: Cross-repo integration verification

**AI worker commands:**

```bash
cd /Users/phw/bukae-ai
pytest tests/test_benchmark_visual_motion_analysis.py \
  tests/test_benchmark_runtime.py \
  tests/test_benchmark_progress.py \
  tests/test_generation_llm_guide.py \
  tests/test_reference_template.py \
  tests/test_generation_context_compactor.py -q
```

**Backend commands:**

```bash
cd /Users/phw/bukae-backend/api-server
./gradlew test --tests "com.java.bukae.project.runtime.ProjectRuntimeInternalServiceTest" \
  --tests "com.java.bukae.project.service.ProjectBenchmarkServiceTest"
```

**Frontend commands:**

```bash
cd /Users/phw/bukae_client/apps/bukae_analyze
pnpm vitest run lib/utils/analysisResource.test.ts lib/services/mappers/benchmarkAnalysisMapper.test.ts
pnpm typecheck
pnpm lint --quiet
```

**Human-relevant smoke:**
- Start a new project from a benchmark URL.
- Confirm Step1 progress percent never decreases.
- Confirm visual motion stage message appears.
- Complete Step4 generation.
- Confirm AI 촬영감독 코멘트 feels more like on-set direction, not a restatement of the left guide.

---

## Explicit Non-goals

- No Step4 video re-analysis.
- No fallback for old projects.
- No fallback for expired video files.
- No duplicate similarity scoring.
- No duplicate hiding.
- No empty `director_note` fallback.
- No strong “do not repeat left guide” prompt line.
- No Qwen3-VL.
- No MMPose / RTMPose.
- No SAM2 / ByteTrack / GroundingDINO.
- No MMAction2 / VideoMAE.

---

## Implementation Order

1. AI worker dependency and extractor.
2. AI worker benchmark integration and raw payload storage.
3. AI worker progress window/stageTotal cleanup.
4. Backend monotonic progress persistence.
5. Frontend monotonic progress display.
6. General generation visual motion context injection.
7. Reference-template visual motion context injection.
8. Soft director prompt wording updates.
9. Cross-repo tests and smoke.

