# Reference Scene-First Framework Analysis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the Reference analysis result with a complete, inspectable `scenes[]` timeline and semantic `frameworkStages[].sceneIds` while preserving the authoritative duration contract, the seven style categories, one Gemini call, and fail-closed behavior.

**Architecture:** AI owns generation, schema, and canonical validation. Backend owns the existing `reference-analysis-response.v1` envelope, JSONB persistence, terminal lifecycle, and public mapping. The v1 envelope explicitly carries either a legacy `reference_analysis.v1` result or a new `reference_analysis.v2` result; consumers branch on the nested result version and never synthesize v2 from v1. Frontend owns strict dual parsing, mapping, display, report, and PDF behavior. History remains its existing duration-free nine-field DTO.

**Tech Stack:** Python 3.11 `unittest`, Gemini structured JSON response schema, Temporal activities; Java/Spring/Gradle, JSONB, PostgreSQL/Testcontainers; TypeScript, Zod, Vitest, pnpm, Next.js.

## Global Constraints

- The approved design is `/Users/phw/bukae-ai/docs/superpowers/specs/2026-08-18-reference-scene-first-framework-analysis-design.md` at commit `b5bd23030dc8b8cfceb497214104a34c4fa94461`.
- The nested result version is exactly `reference_analysis.v2`. It retains `videoSummary`, `transcriptSegments`, `frameworkStages`, `overallStyle`, and `exportPrompt`, and adds required `scenes` plus required `frameworkStages[].sceneIds`.
- Each scene has exactly these fields: `id`, `startSec`, `endSec`, `subject`, `action`, `camera`, `framing`, `composition`, `captionSignals`, `audioSignals`, `visibleContent`, `narrativeFunction`. `captionSignals` and `audioSignals` are string arrays and may be empty.
- Every non-empty style observation in each of `camera`, `composition`, `editing`, `caption`, `bgm`, `soundEffects`, and `emotion` has exactly `startSec`, `endSec`, `sceneIds`, `choice`, `pattern`, `effect`, `role`, and `intensity`. Every category array is present, including an empty array.
- The public detail envelope remains `reference-analysis-response.v1` and keeps the already-approved top-level-only `durationSec` location and status nullability. `result.schemaVersion` is the explicit v1/v2 discriminator. A v1 result is read only through its v1 mapper; it is never reinterpreted as v2.
- `ReferenceFailure.ANALYSIS_FAILED` maps to public `failure.code=INTERNAL`, `retryable=false`, on the existing HTTP-200 terminal envelope for invalid v2 shape/linkage. `DURATION_CONTRACT_INVALID` continues to map to `REFERENCE_DURATION_CONTRACT_INVALID`, `retryable=false`.
- History remains exactly `referenceAnalysisId`, `sourceId`, nullable `title`, `platform`, `platformVideoId`, `status`, `createdAt`, `updatedAt`, `categoryIds`; it contains no result, scenes, framework stages, or duration.
- `PreparedBenchmarkSource.duration_sec` remains `float | None` for ordinary benchmark consumers. Only the existing Reference boundary derives `canonical_reference_duration_sec: Decimal` once using `normalize_duration_sec`, then uses that value for prompt, AI validation, and numeric JSON activity metadata.
- The source-specific duration policy is unchanged: YouTube metadata-only/direct Gemini input; Instagram/TikTok exact downloaded media with ffprobe. No downloader, provider, scene detector, frame materializer, or ffprobe policy change is part of this plan.
- Every transcript segment, scene, stage, and style observation satisfies `0 <= startSec < endSec <= durationSec`. Scenes begin at `0`, end at exact `durationSec`, and are contiguous. A scene belongs to exactly one stage; stage IDs are ordered contiguous scene ranges. Transcript IDs referenced by a stage must resolve, but transcript references are not required to form a union because transcript and visual-scene timelines are distinct.
- Invalid coverage, ownership, evidence, version, or timestamp output is a terminal contract failure. It cannot complete, persist as canonical, display as canonical, produce a report, or produce a PDF Blob. No clamp, scale, truncate, drop, redistribute, UI concealment, keyword ban list, regex semantic classifier, chain-of-thought, second Gemini call, or new generation retry policy is allowed.
- Execution order is AI contract/validator, Backend transport/persistence/failure gate, Frontend parser/mapper/render/report/PDF, then cross-repo fixtures. Rollout mechanism is an explicit operational gate: release Backend v1/v2 reader and persistence first, release Frontend dual parser second, run the shared fixture smoke test, then separately authorize AI v2 enablement; keep v1 read compatibility and monitor both versions before any separately approved v1 retirement.
- Do not add a SQL migration, requestHash/409 behavior, production backfill, deployment, push, or data mutation.

## Peer Evidence and Frozen Contract

The following advisor-context files are the peer evidence for this plan:

- AI: `/Users/phw/bukae-ai/.bukae-memory/cache/20260818141917-e37810/advisor-context.md` (AI checkout `b5bd23030dc8b8cfceb497214104a34c4fa94461`).
- Backend: `/Users/phw/bukae-backend/.bukae-memory/cache/20260818141917-e37810/advisor-context.md` (canonical `6eb879c9caba23e0a2845ec3fc4bc5c1a098f173`, SHA256 `94d8a6412ac2f24ff45f40c3f45d28842a4dcbc76219464bfe716b866f5a6811`). Its headings `현재 구조`, `관련 symbol`, `계약`, and `검증` establish JSONB `ReferenceAnalysis.resultPayload`, `reference-analysis-persist.v2`, existing detail `reference-analysis-response.v1`, retained transcript/stage transcript IDs plus added scene IDs, exact nine-field history, exact eight-field style observations, ID-resolution-only transcript links, the ordered rollout, and `ANALYSIS_FAILED -> INTERNAL`.
- Frontend: `/Users/phw/bukae_client/apps/bukae_analyze/.bukae-memory/cache/20260818141917-e37810/advisor-context.md` (canonical `550938c994b29812ec60ec54eecfd9ada379a40b`, SHA256 `a2d4314d9adf1bdcb1e93562fc0296f7ed08e5dcce39c1d43461d8aa9367be60`). Its headings `현재 구조`, `관련 symbol`, `계약`, and `검증` establish the strict Zod/parser/mapper/report/PDF boundaries, retained transcript/stage transcript IDs, added scene IDs and exact eight-field style evidence, ID-resolution-only transcript links, nested v1/v2 result parsing in the v1 public envelope, nine-field history, and focused Vitest/TypeScript/Next gates.

The approved spec is authoritative where an advisor summary was abbreviated: `scenes[]` retains all twelve fields above, `transcriptSegments` remains present, and style evidence includes scene IDs plus choice/pattern/effect. Both peer artifacts now record the same nested v2/public-v1 envelope, exact scene fields, legacy read compatibility, and `INTERNAL` terminal failure mapping.

---

## Task 1 — AI prompt and structured response schema (TDD, 2–5 minutes per step)

**Files:** `src/platform/benchmark/prompts/reference_analysis_prompt.py:7-84`; `tests/test_reference_analysis_single_call.py:29-46,48-58,129-156`.

- [ ] Add failing prompt tests asserting the ordered Korean-facing instruction sections: observable JSON-only analysis; authoritative duration and strict interval; first enumerate every ordinary and high-salience visual scene/shot transition; then group contiguous scenes semantically; preserve unified transcript; derive all seven style categories from scene IDs with choice/pattern/effect; provide three Korean summary lines; never expose chain-of-thought, provider evidence, or keyword-ban reasoning.

  Run:

  ```bash
  ./venv/bin/python -m unittest tests.test_reference_analysis_single_call.ReferenceAnalysisContractTest.test_scene_first_prompt_names_all_required_fields
  ```

  Expected failure before implementation: `AttributeError` for the new test or assertion that `scenes[]` and `sceneIds` are absent from the current prompt.

- [ ] Add failing schema assertions for `schemaVersion` enum `reference_analysis.v2`, required `scenes`, required `frameworkStages[].sceneIds`, the twelve scene properties, and seven style arrays whose item schema requires `sceneIds`, `choice`, `pattern`, `effect`, `role`, and `intensity`. Assert no `chainOfThought` or keyword-ban property exists.

  ```python
  self.assertEqual(schema["properties"]["schemaVersion"]["enum"], ["reference_analysis.v2"])
  self.assertEqual(set(schema["properties"]["scenes"]["items"]["required"]), {
      "id", "startSec", "endSec", "subject", "action", "camera", "framing",
      "composition", "captionSignals", "audioSignals", "visibleContent",
      "narrativeFunction",
  })
  self.assertIn("sceneIds", schema["properties"]["frameworkStages"]["items"]["required"])
  ```

  Expected failure before implementation: current enum is `reference_analysis.v1`, and `scenes` is not a property.

- [ ] Replace only the AI prompt constant and Gemini response schema with the v2 fields. Keep `build_reference_analysis_prompt(*, duration_sec: Decimal) -> str` and its scale-three checks unchanged. The prompt’s decisive structure must be equivalent to:

  ```python
  REFERENCE_ANALYSIS_PROMPT = """
  제공된 원본 숏폼 영상을 BUKAE 레퍼런스로 분석한다.
  JSON만 반환하고 영상에서 관찰한 내용만 사용한다.
  먼저 모든 시각적 장면/샷 전환을 scenes[]에 원본 순서로 기록한다.
  평범하거나 덜 두드러지는 장면도 생략하지 않는다.
  각 장면은 id,startSec,endSec,subject,action,camera,framing,composition,
  captionSignals,audioSignals,visibleContent,narrativeFunction을 가진다.
  그 다음 연속된 장면을 의미가 같은 frameworkStages로 묶고 sceneIds를 기록한다.
  샷 수만큼 stage를 만들지 않으며 모든 scene은 정확히 하나의 stage에 속한다.
  transcriptSegments는 하나의 시간순 통합 transcript로 만든다.
  camera,composition,editing,caption,bgm,soundEffects,emotion의 모든 style 배열을 만든다.
  각 관찰은 sceneIds와 구체적인 choice, 반복 pattern, effect를 포함한다.
  생각 과정, 키워드 금지 목록, provider 증거는 출력하지 않는다.
  """.strip()
  ```

- [ ] Run the AI prompt/schema focused gate and inspect the diff; commit only AI prompt/schema files and their tests in the AI repo as `feat: define scene-first reference response contract`. Passing expectation: all new key/absence assertions pass and the old v1 fixture tests remain the intentionally failing compatibility tests until Task 2 updates their explicit fixtures.

  ```bash
  ./venv/bin/python -m unittest tests.test_reference_analysis_single_call
  git diff --check
  git add src/platform/benchmark/prompts/reference_analysis_prompt.py tests/test_reference_analysis_single_call.py
  git commit -m "feat: define scene-first reference response contract"
  ```

## Task 2 — AI canonical scene/stage/style validator (TDD, 2–5 minutes per step)

**Files:** `src/platform/reference_intelligence/contracts.py:14-20,519-640`; `tests/test_reference_analysis_single_call.py:29-128`; `tests/test_reference_intelligence.py` fixtures near its current v1 result builder.

- [ ] Convert the test fixture to a minimal multi-shot v2 result with ordinary scenes and fewer semantic stages. Use a three-scene, two-stage fixture with exact duration `3.000`: `scene-001` and `scene-002` in `stage-hook`, `scene-003` in `stage-proof`; include one grounded observation in each style category. Assert the stage grouping explicitly rather than inferring stage count from scene count.

- [ ] Add table-driven failing tests for: first scene start `0`; final scene end exact duration; adjacent boundary equality; gap; overlap; out-of-order scene; duplicate scene ID; unknown scene ID; duplicate scene ownership; skipped scene; non-contiguous stage IDs; stage boundary not equal to its first/last scene; zero-length interval; negative interval; `durationSec + 0.001`; unknown transcript ID; missing `startSec`/`endSec`/`sceneIds`/`choice`/`pattern`/`effect`/`role`/`intensity`; missing scene evidence; and each of the seven style categories. Expected pre-implementation failure: v2 fixtures are rejected by `expected reference_analysis.v1` or the missing `scenes`/`sceneIds` contract.

- [ ] Implement explicit helpers without changing the public builder signature:

  ```python
  REFERENCE_ANALYSIS_RESULT_VERSION = "reference_analysis.v2"

  def build_reference_analysis_result(
      stored_result: dict[str, Any], *, reference_analysis_id: str,
      source_id: str, duration_sec: Decimal,
  ) -> dict[str, Any]:
      """Return only a canonical v2 result or raise the contract error."""

  def _canonical_scenes(value: Any, *, duration_sec: Decimal) -> list[dict[str, Any]]: ...
  def _canonical_framework_stages(
      value: Any, *, scenes: list[dict[str, Any]], transcript_by_id: dict[str, dict[str, Any]],
      duration_sec: Decimal,
  ) -> list[dict[str, Any]]: ...
  def _canonical_style(value: Any, field: str, *, scene_by_id: dict[str, dict[str, Any]], duration_sec: Decimal) -> dict[str, list[dict[str, Any]]]: ...
  ```

  `_canonical_scenes` must preserve all twelve fields, validate nonblank text and string arrays, and return float JSON timestamps only after Decimal range checks. `_canonical_framework_stages` must compare stage boundaries to the referenced scene boundaries and count each scene ID exactly once. `_canonical_observations` must resolve every `sceneIds` entry and retain all eight fields (`startSec`, `endSec`, `sceneIds`, `choice`, `pattern`, `effect`, `role`, `intensity`) without semantic keyword logic.

- [ ] Add an explicit v1 branch only at callers that need legacy read compatibility; `build_reference_analysis_result` itself accepts v2 for the new AI generation path and never upgrades v1. A v1 payload crossing the v2 generation boundary raises `ReferenceIntelligenceContractError`. The validator proves structure, IDs, ranges, contiguity, and ownership; it does not claim to infer an unobserved shot transition or semantic grouping from JSON alone.

- [ ] Run the focused validator gate. Passing expectation: valid multi-shot v2 fixture passes; every negative case fails before an activity payload can be formed; all seven category cases are covered.

  ```bash
  ./venv/bin/python -m unittest \
    tests.test_reference_analysis_single_call \
    tests.test_reference_intelligence
  git diff --check
  git add src/platform/reference_intelligence/contracts.py tests/test_reference_analysis_single_call.py tests/test_reference_intelligence.py
  git commit -m "feat: validate reference scene coverage and stage ownership"
  ```

## Task 3 — AI one-call runtime and activity boundary (TDD, 2–5 minutes per step)

**Files:** `src/platform/benchmark/engines/gemini_direct_engine.py:227-386`; `src/platform/benchmark/engines/base.py:13-80`; `src/platform/activities/reference_intelligence_activities.py`; `tests/test_reference_analysis_single_call.py:95-156`; `tests/test_benchmark_runtime.py`.

- [ ] Add a failing runtime test that patches the Gemini client and returns one v2 payload containing both `scenes` and `frameworkStages`; assert `generate_content.call_count == 1` for the successful application, the prompt contains the canonical Decimal duration, `durationSec` is only the top-level runtime payload field, and the nested result has no `durationSec`. Add a separate failure test proving invalid v2 output raises the existing terminal contract error and does not return a partial result.

- [ ] Keep `GeminiDirectBenchmarkAnalysisEngine._run_reference_single_call(...)` as the single provider boundary. It must continue to call `normalize_duration_sec(prepared_source.duration_sec)` exactly once, pass that Decimal to `build_reference_analysis_prompt` and `build_reference_analysis_result`, and use the existing JSON-number equality guard in `BenchmarkAnalysisEngineResult.to_runtime_payload`. Do not change shared `PreparedBenchmarkSource.duration_sec` or ordinary benchmark paths.

- [ ] Update `analysis_version` to the explicit v2 result version only where the Reference result version is reported; preserve the existing top-level activity `durationSec`, thumbnail, and application-attempt fields. Do not add a scene-analysis call or a correctness retry. Existing generic retry behavior remains outside this contract.

- [ ] Add the ordinary benchmark regression: a non-Reference `PreparedBenchmarkSource(duration_sec=84.1239)` still serializes using its current float behavior, while the Reference path emits canonical numeric `84.123`. Add the Decimal-to-JSON equality cases `84.123` and `180.000`.

- [ ] Run and commit the AI runtime slice:

  ```bash
  ./venv/bin/python -m unittest \
    tests.test_reference_analysis_single_call \
    tests.test_reference_intelligence \
    tests.test_benchmark_runtime \
    tests.test_benchmark_source_materializer
  ./venv/bin/python scripts/check_agent_docs.py
  git diff --check
  git add src/platform/benchmark/engines/gemini_direct_engine.py src/platform/benchmark/engines/base.py src/platform/activities/reference_intelligence_activities.py tests/test_reference_analysis_single_call.py tests/test_reference_intelligence.py tests/test_benchmark_runtime.py tests/test_benchmark_source_materializer.py
  git commit -m "feat: emit validated scene-first reference activity results"
  ```

  Expected pass: current source-specific acquisition tests remain green; the new v2 activity fixture crosses only after all canonical checks.

## Task 4 — Backend persistence, completion fence, and public detail (TDD, 2–5 minutes per step)

**Owner:** Backend Lead. **Evidence:** `/Users/phw/bukae-backend/.bukae-memory/cache/20260818141917-e37810/advisor-context.md`, headings `현재 구조`, `관련 symbol`, `계약`, `검증`.

**Files:**

- `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/service/ReferenceAnalysisCanonicalResultValidator.java`
- `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/entity/ReferenceAnalysis.java`
- `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisTemporalActivitiesImpl.java`
- `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisResponse.java`
- `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisHistoryItemResponse.java`
- `/Users/phw/bukae-backend/api-server/src/main/java/com/java/bukae/project/service/ReferenceGuideTemplateAssembler.java`
- Corresponding `ReferenceFailure.java`, service/controller tests, and `ReferenceIntelligenceMigrationPostgresTest` named in the Backend advisor-context.

- [ ] Add failing Backend fixture tests for the exact v2 JSON shape, including all twelve scene fields, retained transcript/stage transcript IDs, stage `sceneIds`, all seven style categories, and the exact eight style-observation fields. Add a v1 fixture that still validates and is returned unchanged through the legacy path. Expected failure before implementation: current validator rejects v2 schema or lacks scene ownership checks.

- [ ] Extend the canonical validator with explicit version dispatch. For v2, validate the authoritative duration without re-rounding; verify every transcript, scene, stage, and style interval, scene full coverage, contiguous stage ownership, stage boundary equality, scene/style ID resolution, and no partial output. Keep the existing v1 validator behavior unchanged.

- [ ] Persist v2 unchanged in the existing `ReferenceAnalysis.resultPayload` JSONB field through `reference-analysis-persist.v2`; do not add a migration or a new duration column. Add a Postgres/Testcontainers read-back assertion that the twelve scene fields, decimal timestamps, stage `sceneIds`, and seven style evidence arrays are unchanged.

- [ ] Preserve `reference-analysis-response.v1` detail envelope and top-level-only `durationSec`. On `COMPLETED`, return the v2 nested result; on non-terminal statuses, keep result null according to the existing status contract. Keep history exactly nine fields and never attach scenes/result/duration. Invalid v2 shape/linkage maps `ReferenceFailure.ANALYSIS_FAILED` to `failure.code=INTERNAL`, `retryable=false`, HTTP 200 terminal envelope, no partial persistence. Existing duration failure mapping remains exact.

- [ ] Add controller, Temporal completion, history, and persistence tests before implementation. Run the exact focused commands and commit only Backend files:

  ```bash
  cd /Users/phw/bukae-backend/api-server
  GRADLE_USER_HOME=/private/tmp/bukae-gradle-20260818141917 ./gradlew test --no-daemon \
    --tests com.java.bukae.project.service.ReferenceAnalysisCanonicalResultValidatorTest \
    --tests com.java.bukae.project.service.ReferenceGuideTemplateAssemblerTest \
    --tests com.java.bukae.project.service.ReferenceIntelligenceServiceTest \
    --tests com.java.bukae.project.workflow.ReferenceTemporalActivitiesTest \
    --tests com.java.bukae.project.controller.ReferenceIntelligenceControllerTest
  GRADLE_USER_HOME=/private/tmp/bukae-gradle-20260818141917 ./gradlew postgresTest --no-daemon \
    --tests com.java.bukae.project.persistence.ReferenceIntelligenceMigrationPostgresTest
  cd /Users/phw/bukae-backend
  python3 scripts/check_agent_docs.py
  git diff --check
  git add api-server/src/main/java/com/java/bukae/project/service/ReferenceAnalysisCanonicalResultValidator.java api-server/src/main/java/com/java/bukae/project/entity/ReferenceAnalysis.java api-server/src/main/java/com/java/bukae/project/workflow/reference/ReferenceAnalysisTemporalActivitiesImpl.java api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisResponse.java api-server/src/main/java/com/java/bukae/project/dto/response/ReferenceAnalysisHistoryItemResponse.java api-server/src/main/java/com/java/bukae/project/service/ReferenceGuideTemplateAssembler.java api-server/src/main/java/com/java/bukae/project/service/ReferenceFailure.java api-server/src/test/java/com/java/bukae/project/service/ReferenceAnalysisCanonicalResultValidatorTest.java api-server/src/test/java/com/java/bukae/project/service/ReferenceGuideTemplateAssemblerTest.java api-server/src/test/java/com/java/bukae/project/service/ReferenceIntelligenceServiceTest.java api-server/src/test/java/com/java/bukae/project/workflow/ReferenceTemporalActivitiesTest.java api-server/src/test/java/com/java/bukae/project/controller/ReferenceIntelligenceControllerTest.java api-server/src/test/java/com/java/bukae/project/persistence/ReferenceIntelligenceMigrationPostgresTest.java
  git commit -m "feat: persist and validate scene-first reference results"
  ```

  The Postgres command requires Docker; if unavailable, record BLOCKED rather than claiming pass. No SQL migration is expected.

## Task 5 — Frontend dual parser, mapper, UI, report, and PDF (TDD, 2–5 minutes per step)

**Owner:** Frontend Lead. **Evidence:** `/Users/phw/bukae_client/apps/bukae_analyze/.bukae-memory/cache/20260818141917-e37810/advisor-context.md`, headings `현재 구조`, `관련 symbol`, `계약`, `검증`.

**Files/symbols:**

- `lib/types/api/referenceIntelligence.ts`: `ReferenceAnalysisResultSchema`, `ReferenceAnalysisResponseSchema`, `ReferenceHistoryItemSchema`.
- `lib/services/referenceIntelligence.ts`: `getReferenceAnalysis`.
- `lib/services/mappers/referenceIntelligenceMapper.ts`: `mapIndividualReferenceResult`, `mapReferenceAnalysis`.
- `features/referenceIntelligence/hooks/useReferenceIntelligence.ts`.
- `features/referenceIntelligence/ui/ReferenceIntelligencePage.tsx`, `ReferenceIndividualView.tsx`, and `ReferenceActionSidebar.tsx`.
- `features/referenceIntelligence/lib/referenceReport.ts`: `buildReferenceReportSections`, `validateReferenceReportInput`.
- `features/referenceIntelligence/lib/referenceReportPdf.tsx`: `createReferenceReportBlob`.
- `features/referenceIntelligence/ui/ReferenceReportDocument.tsx` and the focused tests named in the Frontend advisor-context.

- [ ] Add failing strict Zod fixtures for a v2 nested result with all twelve scene fields, complete scenes, stage `sceneIds`, seven style categories, and all eight style-observation fields. Add a v1 fixture asserting the existing result remains parseable. Assert history parses only the exact nine fields and rejects result/scenes/duration/schemaVersion/sourceUrl/memo/failure additions.

- [ ] Extend the existing detail parser with an explicit nested result v1/v2 union while keeping the public envelope v1 and top-level `durationSec`. Do not map v1 `transcriptSegmentIds` to `sceneIds`, and do not map v1 style `description` to v2 choice/pattern/effect. Unknown versions, unresolved scene IDs, missing duration, invalid ranges, missing evidence, or invalid status/failure are explicit invalid state.

- [ ] Add mapper/UI tests that render all scene fields, resolve every `frameworkStages[].sceneIds` in order, preserve ordinary scenes, and expose grounded style `choice`, `pattern`, `effect`, `role`, and `intensity`. Add report/PDF tests that carry all eight style evidence fields and refuse to create a Blob when any v2 contract check fails. No browser-side timestamp repair or fallback is permitted.

- [ ] Run the Frontend focused gate and commit only Frontend files:

  ```bash
  cd /Users/phw/bukae_client/apps/bukae_analyze
  pnpm vitest run --reporter dot \
    lib/services/referenceIntelligence.test.ts \
    lib/services/mappers/referenceIntelligenceMapper.test.ts \
    features/referenceIntelligence/lib/referenceTimestampValidation.test.ts \
    features/referenceIntelligence/lib/referenceReport.test.ts \
    features/referenceIntelligence/lib/referenceReportPdf.test.tsx \
    features/referenceIntelligence/ui/ReferenceIndividualView.test.ts \
    features/referenceIntelligence/ui/ReferenceIntelligencePage.test.ts \
    features/referenceIntelligence/ui/ReferenceActionSidebar.test.tsx
  pnpm exec tsc --noEmit
  pnpm lint
  pnpm exec next build --webpack
  git diff --check
  git add lib/types/api/referenceIntelligence.ts lib/services/referenceIntelligence.ts lib/services/mappers/referenceIntelligenceMapper.ts lib/services/referenceIntelligence.test.ts lib/services/mappers/referenceIntelligenceMapper.test.ts features/referenceIntelligence/hooks/useReferenceIntelligence.ts features/referenceIntelligence/ui/ReferenceIntelligencePage.tsx features/referenceIntelligence/ui/ReferenceIndividualView.tsx features/referenceIntelligence/ui/ReferenceActionSidebar.tsx features/referenceIntelligence/ui/ReferenceReportDocument.tsx features/referenceIntelligence/lib/referenceReport.ts features/referenceIntelligence/lib/referenceReportPdf.tsx features/referenceIntelligence/lib/referenceTimestampValidation.test.ts features/referenceIntelligence/lib/referenceReport.test.ts features/referenceIntelligence/lib/referenceReportPdf.test.tsx features/referenceIntelligence/ui/ReferenceIndividualView.test.ts features/referenceIntelligence/ui/ReferenceIntelligencePage.test.ts features/referenceIntelligence/ui/ReferenceActionSidebar.test.tsx
  git commit -m "feat: render scene-first reference analysis"
  ```

  A missing Node/pnpm/Next prerequisite is a BLOCKED verification, not a failed contract conclusion.

## Task 6 — Cross-repo fixture and final contract gate (2–5 minutes per step)

- [ ] Create one AI-only review golden fixture (under the AI test fixture location, not production data) with `durationSec=84.500`, three contiguous scenes including an ordinary scene, two semantically reviewed stages, every scene exactly once, transcript references, and one evidence-backed observation in each of the seven categories. The expected scene/stage grouping is a human-authored model-output contract fixture. Copy only this already-valid canonical payload into Backend/Frontend integration fixtures; their tests verify transport, persistence, parsing, mapping, and rendering, not semantic discovery.

- [ ] Create structural negative fixtures for a one-millisecond scene overflow, a scene gap, a duplicated/unknown stage scene ID, a style observation with no scene ID, and a v1 payload presented to a v2-only AI generation boundary. Assert these structural cases fail closed consistently: AI raises its contract error, Backend returns HTTP-200 `INTERNAL` terminal failure with no canonical persistence, and Frontend renders invalid state with no report/PDF Blob. Keep a separate AI-only golden semantic mismatch test; it is a generation-quality/evaluation failure and is not sent to Backend/Frontend as a structurally invalid fixture.

- [ ] Run the exact repo gates in dependency-safe verification order (this is not deployment rollout): AI focused unittest plus `check_agent_docs.py`; Backend Gradle focused tests plus Postgres test if Docker is available; Frontend Vitest, TypeScript, lint, Next build, and `git diff --check`. Compare fixture JSON keys and decimal numeric values byte-for-byte at each boundary except the deliberate JSON number representation of Decimal scale-three duration. The separately frozen rollout remains Backend dual reader/persistence -> Frontend dual parser/UI -> shared fixture smoke -> separately authorized AI v2 enablement -> monitoring -> separate v1 retirement.

- [ ] Record each repo commit, test output, prerequisite blockers, and residual risks in the Task Owner RAM checkpoint. Do not claim deployment readiness: coordinated deployment and v1 retirement require a separate approval because strict clients can reject an uncoordinated result version.

## Self-review checklist before Main review

- [ ] Spec coverage: all ordinary scenes, twelve scene fields, retained transcript/stage transcript IDs, added scene IDs, semantic contiguous stages, exact one-stage ownership, all seven categories, exact eight-field style observations including role/intensity, choice/pattern/effect, one Gemini call, no CoT/keyword ban, and unchanged duration invariants are present.
- [ ] Contract consistency: `reference_analysis.v2` is nested; `reference-analysis-response.v1` remains the public envelope; top-level duration appears once; history is exactly nine fields; v1 is explicit legacy parsing, never v2 synthesis; `ANALYSIS_FAILED -> INTERNAL` is closed and non-retryable.
- [ ] Type consistency: AI uses Decimal only at its Reference boundary and numeric JSON equality; Backend uses the existing JSONB/decimal contract without re-rounding; Frontend uses numeric `durationSec` and strict Zod fields.
- [ ] Scope: no shared non-Reference type change, no source acquisition change, no new provider/download, no migration, no repair/fallback/retry policy, no product changes during planning, no push/deploy/data mutation.
- [ ] Placeholder scan: construct the marker search term from `PLACE` + `HOLDER` and search the plan; it returns no matches. `git diff --check` is clean. Every command has an expected failure/pass and every implementation step has an exact file/symbol target.
