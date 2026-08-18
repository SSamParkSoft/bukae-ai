# Reference Scene-First Framework Analysis Design

Status: approved V2-only design revision for task `20260818144759-ab669f` (`BUKAE_SPEC_REVISION_APPROVED`)

This document defines a document-only design for richer Reference framework analysis. It does not modify product code, database state, API deployments, or runtime configuration.

## Decision summary

Reference V2 generation uses one Gemini call with an explicit, inspectable intermediate `scenes[]` timeline. The model must first enumerate every visual scene or shot transition in source order, then group those scenes into semantic framework stages. The output is rejected unless scene coverage, stage ownership, timestamp bounds, and evidence-backed style observations are all verifiable.

The seven existing style categories remain mandatory:

```text
camera, composition, editing, caption, bgm, soundEffects, emotion
```

Ordinary or low-salience scenes are not omitted. A shot transition creates a scene even when it does not form a notable framework beat. Framework stages are semantic groupings of contiguous scenes; a stage is never created merely for each shot, and stage count must not increase as a consequence of scene count.

The model receives one prompt and returns one structured response. The intermediate `scenes[]` array is part of that response, not a hidden chain-of-thought trace. Only observable, concise scene evidence is exposed. No private reasoning, chain-of-thought, keyword ban list, or keyword-based semantic classifier is part of this design.

## Current baseline and cutover target

The current Reference prompt and schema are:

- `src/platform/benchmark/prompts/reference_analysis_prompt.py::REFERENCE_ANALYSIS_PROMPT`
- `src/platform/benchmark/prompts/reference_analysis_prompt.py::build_reference_analysis_prompt`
- `src/platform/benchmark/prompts/reference_analysis_prompt.py::REFERENCE_ANALYSIS_RESPONSE_SCHEMA`
- `src/platform/benchmark/engines/gemini_direct_engine.py::GeminiDirectBenchmarkAnalysisEngine._run_reference_single_call`
- `src/platform/reference_intelligence/contracts.py::build_reference_analysis_result`

The current implementation baseline is V1 and contains `transcriptSegments`, `frameworkStages`, `overallStyle`, and `exportPrompt`, but no complete visual-scene timeline. This design replaces that result and public envelope with V2 at coordinated cutover. V1 is not a supported read or write format after cutover: V1 persisted rows are unavailable and are never displayed, adapted, rewritten, backfilled, or reanalyzed.

The existing authoritative duration contract remains unchanged:

```text
0 <= startSec < endSec <= durationSec
```

`durationSec` is acquired from the exact source path, normalized once at the AI Reference boundary, included in the prompt, and propagated without replacement. Scene and stage intervals use that same value.

## Goals and non-goals

### Goals

- Enumerate every visual scene or shot transition in source order.
- Preserve ordinary scenes so the timeline is complete rather than highlight-only.
- Make scene coverage and stage ownership mechanically verifiable.
- Group contiguous scenes into a small number of semantic framework stages.
- Ground all seven style categories in concrete scene evidence.
- Explain each style observation as a specific choice, recurring pattern, and effect.
- Keep the one-call Gemini runtime and make the intermediate scene layer explicit in its JSON output.
- Preserve the authoritative duration and strict timestamp invariant.

### Non-goals

- Exposing model chain-of-thought or hidden deliberation.
- Adding a keyword ban list or keyword-based meaning classifier.
- Creating one framework stage per shot.
- Omitting ordinary scenes because they are not “important.”
- Adding a second provider call, scene detector service, downloader, or frame materializer.
- Repairing invalid timestamps by clamping, scaling, truncating, dropping, redistributing, or UI concealment.
- Changing the current duration acquisition policy.
- Implementing product code, database DDL, deployment, or production data changes in this document-only task.

## V2-only response contract

The only supported model contract is `reference_analysis.v2`. The only supported public detail envelope is `reference-analysis-response.v2`. The only supported persisted canonical result is V2. There is no nested V1/V2 union, V1 adapter, legacy display path, fallback, or version inference.

The public detail envelope retains the existing detail fields and status semantics, changes its version to `reference-analysis-response.v2`, and contains a V2 result only when the status is `COMPLETED`:

```json
{
  "schemaVersion": "reference-analysis-response.v2",
  "referenceAnalysisId": "uuid",
  "sourceId": "uuid",
  "sourceUrl": "string",
  "platform": "YOUTUBE|INSTAGRAM|TIKTOK",
  "platformVideoId": "string",
  "durationSec": 84.500,
  "title": "string|null",
  "memo": "string|null",
  "status": "QUEUED|RUNNING|COMPLETED|FAILED|EXPIRED",
  "failure": null,
  "createdAt": "ISO-8601",
  "updatedAt": "ISO-8601",
  "result": { "schemaVersion": "reference_analysis.v2" }
}
```

For non-completed statuses, `result` is null according to the existing lifecycle contract. A requested V1 persisted row returns the same V2 envelope with terminal `FAILED`, `result: null`, and `failure.code: "REFERENCE_ANALYSIS_VERSION_UNSUPPORTED"`, `retryable: false`; it is not converted into V2.

The v2 result has these top-level fields:

```json
{
  "schemaVersion": "reference_analysis.v2",
  "videoSummary": {
    "content": "string",
    "flow": "string",
    "threeLineSummary": ["한국어 한 줄", "한국어 한 줄", "한국어 한 줄"]
  },
  "transcriptSegments": [],
  "scenes": [],
  "frameworkStages": [],
  "overallStyle": {},
  "exportPrompt": "string"
}
```

### Transcript segments

`transcriptSegments` retains the current structure and remains a single chronological unified transcript:

```json
{
  "id": "t1",
  "startSec": 0.0,
  "endSec": 1.250,
  "text": "관찰된 통합 대사 또는 자막"
}
```

Captions and spoken words are not split into competing transcript lanes. Transcript text must contain only observed content, not model explanation.

### Complete visual scenes

`scenes` is required, non-empty, source-ordered, and contains one record for every visual scene or shot transition:

```json
{
  "id": "scene-001",
  "startSec": 0.000,
  "endSec": 1.250,
  "subject": "손과 제품",
  "action": "제품을 화면 중앙으로 들어 올림",
  "camera": "close-up, eye-level",
  "framing": "single-subject close framing",
  "composition": "제품이 중앙, 배경은 흐림",
  "captionSignals": ["화면 하단 흰색 자막"],
  "audioSignals": ["짧은 효과음"],
  "visibleContent": "손이 제품을 들어 올리고 제품 표면이 보임",
  "narrativeFunction": "문제 해결 대상과 주의를 제시"
}
```

Field contract:

- `id`: nonblank and unique within `scenes`.
- `startSec`, `endSec`: finite seconds satisfying the authoritative interval invariant.
- `subject`, `action`, `visibleContent`, `narrativeFunction`: concise nonblank observations grounded in visible content and editorial role.
- `camera`, `framing`, `composition`: concrete visual descriptions, not generic stage labels.
- `captionSignals`, `audioSignals`: arrays of observed signals; an empty array is valid when no such signal is present.
- No field may contain chain-of-thought, hidden reasoning, provider evidence, or a keyword-ban explanation.

The timeline must cover the full analyzed video interval. For a source with duration `D`, the first scene starts at `0` and the final scene ends at `D`; consecutive scenes are contiguous at shot boundaries:

```text
scenes[0].startSec == 0
scenes[i].endSec == scenes[i + 1].startSec
scenes[last].endSec == durationSec
```

This is a coverage contract, not permission to invent scenes. If the model cannot ground a boundary or scene in the supplied video, the result is invalid and must fail closed.

### Framework stages

`frameworkStages` groups contiguous scenes into semantic editorial units:

```json
{
  "id": "stage-001",
  "name": "문제 제시",
  "startSec": 0.000,
  "endSec": 3.500,
  "role": "hook",
  "contentSummary": "문제 상황을 보여주고 해결 대상을 제시",
  "sceneIds": ["scene-001", "scene-002", "scene-003"],
  "transcriptSegmentIds": ["t1"],
  "style": {
    "camera": [],
    "composition": [],
    "editing": [],
    "caption": [],
    "bgm": [],
    "soundEffects": [],
    "emotion": []
  }
}
```

Stage rules:

- Every `scene.id` appears in exactly one stage's `sceneIds`.
- `sceneIds` preserve scene order and contain only contiguous ranges; a stage cannot skip a scene or reorder scenes.
- Stage `startSec` equals its first scene start and `endSec` equals its last scene end.
- Adjacent stages meet at a scene boundary and preserve the full scene timeline.
- A stage is a semantic grouping, not a shot counter. Adding ordinary shots must not mechanically increase the number of stages.
- Stage count is bounded by semantic transitions and remains a product-level configuration; no fixed “one stage per scene” rule exists.
- `transcriptSegmentIds` may be empty only when no transcript segment is grounded in the stage; every referenced ID must exist.

### Style observations

Each of the seven style arrays is required, including when empty. Every non-empty observation has exactly `startSec`, `endSec`, `sceneIds`, `choice`, `pattern`, `effect`, `role`, and `intensity`. Observations must derive from one or more scene IDs and explain a concrete choice, a pattern, and an effect:

```json
{
  "startSec": 0.000,
  "endSec": 1.250,
  "sceneIds": ["scene-001"],
  "choice": "제품을 중앙 close-up으로 잡음",
  "pattern": "핵심 대상이 화면 중앙에 반복 배치됨",
  "effect": "시선이 제품에 즉시 고정됨",
  "role": "attention",
  "intensity": "medium"
}
```

The observation schema must reject coarse stage-wide labels that lack scene evidence. It must not infer meaning from a banned-word list or regex. The model supplies the semantic interpretation; deterministic code verifies structure, IDs, types, and ranges.

## Prompt design

The one-call prompt is organized into explicit instructions, in this order:

1. Analyze the supplied original short-form video as a BUKAE reference.
2. Return JSON only and use only observable evidence from the video.
3. Establish the authoritative duration and the strict timestamp invariant.
4. First enumerate every visual scene/shot transition into `scenes[]`, including ordinary scenes, with the complete field set.
5. Then group contiguous `scenes[]` records into semantic `frameworkStages`; never create a stage solely because a shot exists.
6. Produce one chronological unified transcript and preserve transcript references.
7. Derive all seven style categories from scene IDs and require the exact eight-field observation object, including choice/pattern/effect explanations, role, and intensity.
8. Produce the three nonblank Korean summary lines and remaining export fields.
9. Do not expose chain-of-thought, provider evidence, keyword-ban lists, or ungrounded claims.

The prompt must name the exact required JSON keys and the scene-to-stage ownership rule. It must not ask the model to “think step by step” or request hidden analysis. `scenes[]` is the only intermediate representation and is returned as inspectable evidence.

## Data flow

1. Source acquisition produces the existing authoritative `durationSec`.
2. The Reference engine builds one duration-bound prompt and sends one Gemini request with the v2 response schema.
3. Gemini returns `videoSummary`, `transcriptSegments`, complete `scenes[]`, `frameworkStages`, `overallStyle`, and `exportPrompt` in one JSON response.
4. AI canonical validation verifies duration bounds, scene coverage, scene/stage ownership, contiguity, references, all seven style categories, and required evidence fields.
5. Only a fully valid v2 result crosses the AI activity boundary. `durationSec` remains top-level activity metadata and is not duplicated inside the nested result.
6. Backend validates and persists only the V2 result without changing duration or scene timestamps. A non-V2 persisted payload is terminally unsupported and cannot complete.
7. Frontend parses only `reference-analysis-response.v2`, maps and displays the scene timeline, stage grouping, and evidence-backed style observations. A V1 response or V1 persisted record is an unavailable invalid state and cannot produce a report/PDF.

## Boundary invariants and failure behavior

Every scene, stage, transcript segment, and style observation must satisfy:

```text
0 <= startSec < endSec <= durationSec
```

Additional invariants:

- `scenes[]` starts at zero and ends exactly at `durationSec`.
- Scene intervals are ordered, contiguous, and non-overlapping.
- Every scene belongs to exactly one framework stage.
- Stage scene IDs are ordered, contiguous, and collectively cover all scenes.
- Every style observation references at least one existing scene ID.
- All IDs are unique within their respective collections.
- No unresolved scene, transcript, or stage reference may cross the activity boundary.

Any violation is a terminal canonical contract failure. The result is not completed, persisted as canonical, displayed as canonical, or rendered as a report/PDF. No clamp, scale, truncation, dropping, redistribution, UI concealment, or keyword-based repair is permitted. This design adds no generation retry policy; existing generic runtime behavior must not be treated as a correctness mechanism.

## V2-only cutover and rollout

V2 is a replacement cutover:

1. Backend deploys the V2-only persistence validator and `reference-analysis-response.v2` DTO/mapper. It accepts and serves only canonical V2 results; a V1 result payload is terminally unsupported.
2. Frontend deploys the strict V2 response schema, mapper, UI, report, and PDF behavior. It does not contain a V1 parser, adapter, fallback, or legacy display branch.
3. A shared V2 fixture smoke test verifies exact fields, ranges, scene ownership, style evidence, and the V2 public envelope across all three repositories.
4. Only after the first three gates pass is AI V2 analysis traffic enabled. This document does not authorize production deployment or enablement.

Existing V1 completed analyses are intentionally unavailable after cutover. A direct detail request for a V1 row returns the V2 envelope with `status=FAILED`, `result=null`, `failure.code=REFERENCE_ANALYSIS_VERSION_UNSUPPORTED`, and `retryable=false`. The row is not displayed as a completed analysis, is not included as a completed history item, and cannot produce a report or PDF. The history response retains exactly its existing nine fields and adds no version field; Backend filters unavailable V1 analyses from completed history results.

No V1-to-V2 conversion, reanalysis, backfill, data migration, legacy adapter, fallback, or timestamp reconstruction is permitted. V2-only consumers must fail closed if any V1 payload or envelope is received.

## Error taxonomy

- Missing or invalid source duration: existing source/duration contract failure before Gemini.
- Gemini response is malformed or missing required v2 fields: AI result contract failure.
- Scene coverage gap, overlap, non-contiguous boundary, or end mismatch: AI result contract failure.
- Scene appears in zero or multiple stages: AI result contract failure.
- Stage references unknown scene or transcript ID: AI result contract failure.
- Style observation lacks evidence, required explanation, or valid range: AI result contract failure.
- Backend receives a V1 payload where V2 is required: terminal `REFERENCE_ANALYSIS_VERSION_UNSUPPORTED`, `retryable=false`, HTTP-200 V2 envelope, no persistence completion.
- Frontend receives a V1 envelope/result or any result it cannot validate: explicit unavailable/invalid state; no canonical display, report, or PDF Blob.

No error path converts an invalid result into a plausible successful result.

## Testing design

### Prompt and schema tests

- Assert the prompt names `scenes[]`, all required scene fields, `frameworkStages[].sceneIds`, all seven style categories, choice/pattern/effect, ordinary-scene coverage, and no chain-of-thought request.
- Assert the response schema requires `schemaVersion=reference_analysis.v2`, `scenes`, and `sceneIds`.
- Assert no keyword-ban list field or hidden-reasoning field exists in the schema.

### Timeline coverage tests

- A multi-shot fixture with ordinary and high-salience scenes produces one scene per visual transition.
- First scene starts at `0`; final scene ends at exact `durationSec`.
- Adjacent scene boundaries are equal and no scene overlaps or leaves a gap.
- A missing ordinary scene, gap, overlap, or final endpoint mismatch fails validation.

### Stage ownership tests

- Multiple contiguous scenes group into fewer semantic stages.
- Every scene appears exactly once across `sceneIds`.
- Reordered, duplicated, skipped, or unknown scene IDs fail.
- For a fixture whose adjacent scenes have one semantic role, the expected stage grouping is asserted explicitly; a one-shot-per-stage output for that fixture fails the expected `sceneIds` grouping. Scene count alone must never create stages.

### Style evidence tests

- All seven category arrays are present.
- Each non-empty observation references existing scene IDs and includes concrete choice, pattern, and effect.
- A coarse stage-wide label without scene evidence fails.
- A table-driven test covers each of camera, composition, editing, caption, bgm, soundEffects, and emotion.

### Duration, V1 rejection, and integration tests

- Exact boundary passes and `durationSec + 0.001` fails for scenes, stages, transcript, and all style categories.
- Zero-length and negative intervals fail.
- One Gemini call returns both `scenes[]` and `frameworkStages` in the same parsed response; no secondary scene-analysis call occurs.
- Invalid v2 output cannot cross the AI activity boundary.
- AI rejects a V1 payload at the V2 activity boundary without adaptation or persistence.
- Backend rejects a V1 persisted/result payload with `REFERENCE_ANALYSIS_VERSION_UNSUPPORTED`, `retryable=false`, no completion, and no rewritten row; the V1 row is absent from completed history.
- Frontend rejects a V1 envelope/result with its strict V2 schema, shows unavailable/invalid state, and creates no report/PDF Blob.
- The shared V2 fixture passes through AI, Backend, and Frontend with the public `reference-analysis-response.v2` envelope and no V1 union.

## Scope and exclusions

In scope: AI Reference prompt/schema design, V2-only scene-first response contract, scene coverage and stage ownership invariants, seven style evidence contract, duration-bound validation, one-call response flow, V1 rejection/cutover behavior, and focused test requirements.

Excluded: product-code changes, Backend/Frontend implementation, database DDL or migration, V1 backfill, V1 reanalysis, new provider or downloader, YouTube acquisition changes, legacy adapters, fallback, keyword ban lists, chain-of-thought exposure, automatic repair, deployment, push, and production mutation.

## Self-review

- No placeholders, TODO markers, unresolved alternatives, or “TBD” decisions remain.
- All seven style categories are named consistently in prompt, schema, data flow, invariants, and tests.
- Ordinary scenes are explicitly covered and cannot be silently omitted.
- Scene-first ordering is unambiguous: complete `scenes[]` first, semantic contiguous grouping second, one Gemini call total.
- Stage count is not coupled to shot count; every scene still belongs to exactly one stage.
- Style observations require the exact eight fields, scene evidence, and choice/pattern/effect explanations without keyword heuristics or chain-of-thought.
- Duration and timestamp invariants remain identical to the approved Reference contract.
- V2-only cutover, V1 rejection, history filtering without a version field, and coordinated Backend/Frontend/AI rollout are explicit; no V1 display, adapter, fallback, backfill, migration, or reanalysis path remains.
- V1 rejection tests cover AI, Backend, and Frontend independently and the shared V2 fixture uses one exact public envelope.
- V1 appears only in the baseline, explicit rejection, and cutover rules; no V1 support path or obsolete version-support promise remains.
- This commit contains only this design document.
