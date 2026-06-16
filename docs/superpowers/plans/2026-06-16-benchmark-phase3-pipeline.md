# Benchmark Phase 3 Pipeline Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 벤치마크 분석에서 앞단 OCR/나레이션 추출 결과를 메인 분석과 scene 검증에 재사용해서 중복 LLM 판단을 줄이고, transcript 품질을 해치지 않으면서 누락/과밀 scene 문제를 더 정확히 잡는다. 마지막 단계에서 관리자 SQL 조회용 LLM 사용량 측정 기반을 추가한다.

**Architecture:** 기존 `GeminiDirectBenchmarkAnalysisEngine` 흐름은 유지한다. 다만 transcript extraction 결과를 compact context로 만든 뒤 main benchmark analysis 입력에 포함하고, scene dense/refinement validation도 main LLM의 `scene_transcript`만 보지 않고 앞단 transcript payload를 함께 본다. 자막 중심 영상은 기존처럼 OCR timeline 중심 배정을 유지하고, 나레이션이 있는 영상은 나레이션 scene 배정 이후 자막 coverage를 정렬한다.

**Tech Stack:** Python, Gemini SDK, pytest, Postgres/Supabase SQL migrations, existing Bukae AI worker benchmark modules.

---

## Scope

- `gemini_transcript_extraction_prompt.py`는 삭제하지 않는다. 다만 runtime에서 사용하지 않는 legacy prompt로 명확히 표시한다.
- main benchmark analysis prompt를 무리하게 줄이지 않는다. 대신 transcript 재추출/재판단 책임을 줄이고, 이미 추출된 compact transcript context를 참고하게 만든다.
- scene_script_resolution validator의 품질 가드는 약화하지 않는다. 중복 LLM 호출과 불필요한 retry 타겟만 줄인다.
- LLM token/usage 정보는 API response payload나 프론트 UI에 넣지 않는다. 관리자만 Supabase SQL Editor에서 조회할 수 있는 DB 기록으로 둔다.

## Non-goals

- 프론트 폴링 메시지/퍼센트 재설계는 별도 phase로 둔다.
- legacy integrated transcript prompt 파일 삭제는 하지 않는다.
- signed URL/RLS/security phase와 섞지 않는다.
- 자막/나레이션 품질을 희생하는 단순 prompt 압축은 하지 않는다.

## Key Files

- `src/platform/benchmark/engines/gemini_direct_engine.py`
- `src/platform/benchmark/transcript_extraction.py`
- `src/platform/benchmark/normalizers/gemini_frontend_analysis.py`
- `src/platform/benchmark/scene_script_resolution/resolver.py`
- `src/platform/benchmark/scene_script_resolution/evidence.py`
- `src/platform/benchmark/scene_script_resolution/timeline.py`
- `src/platform/benchmark/prompts/gemini_direct_analysis_prompt.py`
- `src/platform/benchmark/prompts/gemini_subtitle_ocr_extraction_prompt.py`
- `src/platform/benchmark/prompts/gemini_narration_extraction_prompt.py`
- `src/platform/benchmark/prompts/gemini_transcript_extraction_prompt.py`

## Task 1: Runtime Route Inventory And Legacy Prompt Guard

- [x] `GeminiDirectBenchmarkAnalysisEngine._analyze_sync`의 실제 LLM 호출 순서를 주석/로그 기준으로 정리한다.
- [x] route를 최소한 아래처럼 명확히 로그로 남긴다.
  - `subtitle_dominant`: OCR extraction -> main analysis -> timeline assignment.
  - `mixed_narration_subtitle`: OCR/narration parallel extraction -> main analysis -> narration-aware scene/script resolution.
- [x] `gemini_transcript_extraction_prompt.py` 상단에 runtime-unused legacy prompt임을 명시한다.
- [x] runtime import/call 경로에 legacy integrated prompt가 남아 있으면 제거한다. 파일은 남긴다.
- [x] 초록색 workflow 로그는 기존 pretty tail에서 잡히는 logger 경로와 색상 규칙을 유지한다.

Expected validation:

```bash
rg "GEMINI_TRANSCRIPT_EXTRACTION_PROMPT|gemini_transcript_extraction_prompt" /Users/phw/bukae-ai/src /Users/phw/bukae-ai/tests
```

The only remaining runtime references should be comments, tests for legacy presence, or explicit non-runtime markers.

## Task 2: Build Compact Transcript Context From Existing Extraction Payload

- [x] `transcript_extraction.py`에 compact context builder를 추가한다.
- [x] 입력은 기존 OCR/narration extraction 결과를 그대로 사용한다.
- [x] output은 main analysis에 넣기 좋은 작은 구조로 제한한다.
  - video route guess.
  - display sentence summary with `display_sentence_id`, text, start/end, unit ids.
  - spoken sentence summary with `spoken_sentence_id`, text, start/end, unit ids.
  - unassigned/low-confidence hints.
  - repeated persistent overlay summary.
- [x] raw `segments` 전문은 main analysis prompt에 다시 넣지 않는다.
- [x] chunk 원문과 unit catalog는 debug/DB 확인용으로만 유지하고, main prompt에는 compact context만 넣는다.

Suggested function shape:

```python
def build_benchmark_transcript_context(
    transcript_payload: Mapping[str, Any],
    *,
    max_display_sentences: int = 80,
    max_spoken_sentences: int = 80,
) -> dict[str, Any]:
    ...
```

Expected tests:

```bash
pytest tests/test_benchmark_transcript_extraction.py -q
```

Add focused cases for:

- persistent overlay collapse.
- sentence ids and unit ids preserved.
- compact context excludes raw chunk payloads.
- narration-missing subtitle-dominant video still returns display context.

## Task 3: Feed Compact Transcript Context Into Main Benchmark Analysis

- [x] In `gemini_direct_engine.py`, build compact transcript context after OCR/narration extraction and before main Gemini benchmark call.
- [x] Add the compact context as a bounded text/json part next to the existing main analysis prompt.
- [x] Update `GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT` so the main model understands:
  - 앞단 transcript context는 우선 근거다.
  - scene boundary 판단에는 transcript sentence timing을 참고한다.
  - `scene_transcript` schema는 유지하되, 원문 OCR/나레이션 재추출 책임은 앞단 결과를 따르도록 한다.
  - scene당 기본은 한 완결 문장 단위이고, 너무 짧은 문장은 10초 이내에서 여러 문장을 허용한다.
- [x] Keep existing schema fields so downstream normalizer does not break.
- [x] Do not expose compact transcript context in API response unless an existing debug-only payload already stores it intentionally.

Expected tests:

```bash
pytest tests/test_gemini_frontend_analysis_normalizer.py -q
pytest tests/test_benchmark_transcript_extraction.py -q
```

Manual log validation:

- Pretty worker log should show Korean green workflow entries:
  - transcript context 생성 실행
  - 메인 벤치마크 분석 입력에 transcript context 적용
  - route별 scene/script resolution 실행

## Task 4: Transcript-Aware Dense Scene Validation

- [x] Update dense scene validation so it can use transcript context/payload, not only `scene_transcript` generated by main analysis.
- [x] Keep current scene contract validation for schema correctness.
- [x] For density checks, compute evidence from:
  - spoken sentence/unit count overlapping scene time range.
  - display sentence/unit count overlapping scene time range.
  - raw scene `scene_transcript` only as fallback.
- [x] If the main analysis produces one long scene but transcript context clearly contains multiple sentence/time groups, refinement should be triggered with explicit transcript evidence.
- [x] Do not force server-only scene splitting as the final answer. Server validation should produce evidence; LLM repair/refinement should decide scene boundaries when semantic reassignment is needed.

Expected regression cases:

- A single 60초 scene with 5 spoken/display sentence groups triggers refinement.
- A genuinely silent or empty 5초 scene does not trigger false positive.
- Subtitle-dominant video with many short captions still allows 10초 scene grouping when semantically continuous.

Expected tests:

```bash
pytest tests/test_gemini_frontend_analysis_normalizer.py -q
```

## Task 5: Repair Prompt Responsibility Cleanup

- [x] Review benchmark analysis refinement prompt/input.
- [x] Ensure refinement receives compact transcript evidence when scene_count/dense_scene/duration issues are raised.
- [x] The repair instruction should say:
  - 빠진 transcript sentence를 정확히 한 scene에는 배정한다.
  - 한 scene에 여러 문장이 들어갈 수 있다.
  - 가능한 10초 이내 scene을 유지한다.
  - 문장 중간에서 scene을 끊지 않는다.
  - display와 narration은 동일 scene timing에 맞춰 정렬하되, subtitle-dominant route에서는 display timing이 우선이다.
- [x] Avoid wording that implies "one sentence per scene".

Expected validation:

```bash
rg "one sentence|한 문장|10초|scene" /Users/phw/bukae-ai/src/platform/benchmark/prompts /Users/phw/bukae-ai/src/platform/benchmark
```

Inspect only relevant prompt lines and update ambiguous wording.

## Task 6: Scene Script Resolution Retry Audit

- [x] In `scene_script_resolution/resolver.py`, audit retry target selection.
- [x] Confirm subtitle validation failures do not unnecessarily discard valid narration outputs.
- [x] Confirm narration coverage failures can add neighboring scenes as candidates when an unassigned spoken sentence overlaps the boundary.
- [x] For mixed narration/subtitle route:
  - decide narration sentence scene assignment first through LLM repair when coverage is missing.
  - assign display units after final scene boundaries are known.
- [x] For subtitle-dominant route:
  - keep timeline/server assignment primary.
  - do not wait for narration that does not exist.
- [x] Add workflow logs around route branch, coverage validator trigger, repair target scene set, and final assignment.

Expected tests:

```bash
pytest tests/test_scene_script_resolution*.py -q
pytest tests/test_benchmark_transcript_extraction.py -q
```

If exact test filenames differ, use `rg --files /Users/phw/bukae-ai/tests | rg "scene_script|transcript|benchmark"` first.

## Task 7: Admin-Only LLM Usage Events

This is last in Phase 3 because it should not block quality fixes.

- [x] Reuse the existing backend `ai_observability_events` table instead of creating a duplicate query-only usage table.
- [x] Store one row per LLM call through the existing internal AI observability ingest endpoint.
- [x] Include:
  - project id.
  - benchmark submission id.
  - benchmark analysis id when available.
  - stage name.
  - model.
  - request started/completed timestamps.
  - input token count.
  - output token count when available.
  - thoughts token count when available.
  - total token count.
  - finish reason.
  - success/failure status.
  - error category without raw prompt/response body.
- [x] Do not add token summaries to `analysis_raw_payload`, normalized tabs, or frontend response DTOs.
- [x] Wrap all Gemini calls through one local usage recorder or a small helper so coverage is not ad hoc.
- [x] Preserve current `countTokens` behavior and expand responsibility to all project LLM calls.

Implementation note:

- Backend stores admin-queryable LLM usage in `ai_observability_events`.
- AI worker emits `thoughtsTokens` and `totalTokens` through the existing sanitized observability payload.
- Backend DTO/entity/repository now persist and aggregate thoughts/total token values.

Admin query direction:

```sql
select
  occurred_at,
  project_id,
  payload_summary ->> 'benchmark_submission_id' as benchmark_submission_id,
  stage,
  prompt_name,
  model_name,
  input_tokens,
  output_tokens,
  thoughts_tokens,
  total_tokens,
  finish_reason,
  validation_status,
  failure_category
from ai_observability_events
where project_id = '<project-id>'::uuid
order by occurred_at desc;
```

Expected admin query:

```sql
select
  project_id,
  stage,
  model_name,
  count(*) as call_count,
  sum(coalesce(input_tokens, 0)) as input_tokens,
  sum(coalesce(output_tokens, 0)) as output_tokens,
  sum(coalesce(thoughts_tokens, 0)) as thoughts_tokens,
  sum(coalesce(total_tokens, 0)) as total_tokens
from ai_observability_events
where project_id = '<project-id>'::uuid
group by project_id, stage, model_name
order by stage, model_name;
```

## Verification Plan

- [ ] Run targeted unit tests for transcript extraction/context.
- [ ] Run targeted normalizer tests for scene density/refinement evidence.
- [ ] Run targeted scene script resolution tests.
- [ ] Run a real benchmark worker smoke with one subtitle-dominant video and one mixed narration/subtitle video.
- [ ] Inspect DB/debug payload with SQL for:
  - raw OCR/narration extraction presence.
  - unit catalog.
  - sentence catalog.
  - final scene assignment.
  - unassigned sentence/unit list.
  - LLM usage event rows after Task 7.
- [ ] Read `BUKAE_LOG_COLOR=always ./scripts/tail_worker_pretty.sh` and confirm Korean green workflow logs show route and critical branch decisions.

## Rollout Order

1. Ship Tasks 1-3 first behind no external contract change.
2. Ship Task 4 with tests because it changes repair trigger behavior.
3. Ship Tasks 5-6 after validating at least one known problem project.
4. Ship Task 7 last because it adds DB persistence and should not be coupled to transcript quality changes.

## Risks

- Feeding too much transcript context back into main analysis can reintroduce MAX_TOKENS failures. Keep compact context bounded and never include raw chunk payloads.
- If dense scene validation becomes too aggressive, it may over-trigger repair on intentionally long continuous scenes. Use sentence/time group count plus duration, not text length alone.
- If display assignment is performed before final narration scene boundaries in mixed route, caption/narration mismatch can return. Keep display assignment after narration-aware repair for mixed route.
- Token usage recording must not store raw prompts, signed URLs, or model responses.

## Commit Plan

- `[bukae-ai] feat: 벤치마크 transcript context 입력 정리`
- `[bukae-ai] feat: transcript 기반 scene 검증 보강`
- `[bukae-ai] feat: scene script resolution retry 흐름 정리`
- `[bukae-ai] feat: 벤치마크 LLM 사용량 기록 추가`
