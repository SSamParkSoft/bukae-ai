# Workflow Signals

2026-10-15: source access restriction adds terminal `SOURCE_AGE_RESTRICTED` / `SOURCE_ACCESS_RESTRICTED` codes to the existing typed failure path. Exact new-code details are `{schemaVersion,code,retryable,referenceAnalysisId,sourceId,applicationAttempt,stage}` with `stage=MATERIALIZATION`, `retryable=false`; no new activity/signal or result schema. Backend uses the `reference-source-restrictions-v1` version marker to preserve previous INTERNAL classification on older histories; retain marker compatibility on rollback. Raw provider descriptions are not public messages. See `docs/architecture/ai-backend-contracts.md`.

2026-10-15: `reference-source-text-v1` workflow version opts into metadata `includeSourceText=true`. The additive optional `sourceText:string|null` metadata field carries original YouTube title / Instagram caption / Clockworks text, then reaches analysis as `source.sourceText`. It is separate from user `title` and the unchanged exact `reference-prepared-source.v1` artifact. Missing fields remain compatible; legacy histories keep old metadata inputs. Primary/repair prompts treat source text as data, and closed analysis result schemas remain unchanged.

2026-10-01: 신규 reference stored thumbnail 생성/upload를 제거했다. AI `privateThumbnail`은 `{"schemaVersion":"reference-analysis-thumbnail.v1","thumbnailStorageKey":null}` shape를 유지한다. 기존 storage key/object와 historical result는 삭제하지 않는다. Source acquisition/Gemini 입력·capture 데이터·engine cleanup/reaper는 유지한다.

## 2026-09-30 레거시 실행 폐기

현재 AI worker는 `reference-intelligence-analysis` queue에서 `fetchReferenceMetadata`, `cleanupReferencePreparedSource`, `analyzeIndividualReference`, `analyzeReferenceIdeation`을 실행한다. `ProjectWorkflow`, template/planning/generation activity와 `project-lifecycle` 소비는 제거했다. 아래 옛 project signal/persistence 설명은 과거 데이터 계약 참고용이다.

2026-10-12: 새 workflow의 metadata 요청은 `includePreparedSource=true`; 응답의 선택적 `preparedSource` (`reference-prepared-source.v1`)를 본분석 top-level input으로 전달한다. URI·duration·KVS identity를 재사용하며 token은 전달하지 않는다. Authorization/persist/public에는 artifact를 제외한다. Workflow finally는 AI queue의 `cleanupReferencePreparedSource`를 detached scope에서 실행한다. Legacy history는 version marker로 기존 activity 순서를 유지한다.

기존 project job 실패를 허용하며 replay, 대기, 호환 worker를 제공하지 않는다. DB와 과거 결과는 삭제하지 않는다. 현재 source 획득·thumbnail·storage·shared SDK와 engine `finally` cleanup 및 namespace reaper는 유지한다. 옛 `delete_ai_owned_reference_work_file.v1` 활동도 제거했다. 미사용 planning/generation/readiness/template 구현·프롬프트·설정·전용 테스트와 project serializer/ack helper까지 제거했다. 과거 Common/result closed validator는 보존한다. 미사용 prompt DTO/텍스트 변환과 cleanup receipt helper는 제거했다.


## Temporal signal names

- `submitIntake`
- `submitPlanningMessage`
- `requestGeneration`
- `requestReferenceTemplatePreparation`

## Reference intelligence activity lock

The current activity list below supersedes historical snake_case reference activity lists.

- `fetchReferenceMetadata` — `reference-metadata.v1`
- `analyzeIndividualReference` — `reference-individual-analysis.v2`
- `analyzeReferenceIdeation` — `reference-ideation-input.v1`

The three active analysis activities run on `reference-intelligence-analysis` under `ReferenceIntelligenceAiWorker`. The former `analyzeCommonReference` generation activity is retired and is not registered. `generateReferencePrompt` is not registered for current V3 workflows; stale invocations receive Temporal activity-not-found behavior. The former delete activity is retired; engine-finally cleanup and the namespace reaper remain.

Historical Common results remain readable through the closed `reference-common.v3` validator; no new Common admission or generation is scheduled. Prompt request/response is legacy-only and uses `phase=PHASE_1..PHASE_5`, `questionNumber`, `status`, and text-only `promptText`.

Reference ideation admission is exactly two ordered completed `videoSummary` values (`content`, `flow`, and three `threeLineSummary` strings). `analyzeReferenceIdeation` calls GPT-5.6 Sol with strict Structured Outputs and no web tools, then binds the two topic/style source roles system-side. It returns `reference-ideation.v1` with four ideas in the fixed 2+1+1 type order; empty provider responses have three total attempts, Korean narrative repair has three rounds, and structural/provider failures are terminal.

### HISTORICAL_SUPERSEDED: AI-owned cleanup DTO

The legacy cleanup DTO and receipt below document historical data only; the activity is removed. They are not invoked by the V2 reference path, which has engine-finally cleanup plus the namespace-only reaper described below.

`record_cleanup_receipt.v1` receives exactly:

```json
{
  "receiptVersion": "reference_cleanup_receipt.v1",
  "sourceId": "UUID",
  "workFileId": "UUID",
  "cleanupStatus": "DELETED|FAILED_RETRYABLE|EXPIRED",
  "idempotencyKey": "string",
  "deadlineAt": "timestamp",
  "recordedAt": "timestamp",
  "attempt": "integer",
  "deletedAt": "null|timestamp",
  "error": "null|string"
}
```

Successful results use `persistence_ack` after persistence acknowledgement. Failed/interrupted work uses `failure_expiry` without an acknowledgement, then `durable_expiry` after `FAILED_RETRYABLE`; Backend performs the bounded final deadline attempt and records `EXPIRED` when needed.

### Reference V2 runtime boundary

- `fetchReferenceMetadata` requires internal `referenceAnalysisId` in `reference-metadata.v1`. Missing duration is resolved by a metadata-only direct probe; it does not create a local work directory.
- `analyzeIndividualReference` receives the internal `analysisContext.referenceMode=REFERENCE_V1` routing label and runs in `reference-{referenceAnalysisId}/reference-{referenceAnalysisId}` runtime namespaces. It emits only nested `reference_analysis.v3`; prior result payloads do not cross the AI boundary. YouTube Shorts, Instagram Reels, and TikTok videos up to 180 seconds may be transiently materialized locally or passed inline.
- `REFERENCE_V1` is an internal routing label only. It skips only the complete persistent source-video and thumbnail asset-builder calls. No Supabase/public asset key, work-file path, cleanup receipt, V1 adapter, or fallback result is returned.
- The V3 result has the exact closed keys `schemaVersion`, `videoSummary`, `transcriptSegments`, `scenes`, and `frameworkStages`; each stage has `integratedInterpretation` and linked `videoEvidence`. Scene/stage/evidence key sets and linkage are validated before persistence.
- Typed activity failures use `ApplicationError.type=REFERENCE_ANALYSIS_FAILURE` and details schema `reference-analysis-error.v1`. `METADATA_UNAVAILABLE` and `DURATION_EXCEEDED` are non-retryable; genuine `SOURCE_UNAVAILABLE` is retryable and caller-bounded to three attempts. Backend maps malformed/unknown details to `INTERNAL` and owns credit settlement.
- Normal success/failure/cancellation cleanup is engine-`finally` cleanup. Crash fallback is the hourly `reference_source_reaper_loop` over only `benchmark_sources` and `benchmark_thumbnails`, deleting a namespace only when its newest entry mtime is `< now-86400s`; it never deletes Supabase/public assets and logs aggregate counts without raw paths.

## Template compatibility signals

- `submitIntake` remains for reference-template context only. `faceExposurePlan`, `targetDurationSec`, `uploadPlatforms`, `shootEnvironment` and `coreMaterial` may remain in retained input data; they no longer start PT1 questions.
- `submitPlanningMessage` accepts template slot values (`reference_template_slot_values`) and template `finalize_planning`. It preserves the planner/readiness/state chain used by template finalization.
- Non-template `slot_answer`, `free_text`, `revision_note`, `refresh_request` and PT2 workspace/question execution are retired.
- `submitBenchmark`, `approveBrief`, `requestBriefRevision` are rejection-only legacy signal names, not executable routes. They must not schedule AI or persistence activities.
- Unknown signal policy fails closed.

## Generation signals

- `requestGeneration` retains the existing brief-based generation contract.
- Template generation may carry `selectedCreationMode=reference_template`, `referenceTemplatePreparationId`, `referenceTemplate`, and `referenceTemplateSlotValues`.
- `referenceTemplate` has `displayFramework`, `slots`, `sourceMappings`, `generationContext`. The compact generationContext must not contain raw analysisRawPayload.
- `requestReferenceTemplatePreparation` carries projectId, preparationId, benchmarkAnalysisId and scriptSourceChoice; the benchmark ID here identifies retained stored data, not permission to restart project benchmark analysis.

## Retirement and deployment

Project benchmark execution, persistent source-video production, PT1/PT2 questions and old brief approval/revision activities are removed. Reference source acquisition, single-call analysis, same-URI Files fallback, validation repair are preserved. New stored thumbnail generation/upload is retired; the nullable completion field remains.

Unsupported legacy project jobs may fail after retirement. Waiting, draining histories, replay migration and compatibility workers are not required. Backend historical rows and read-only contracts are not deleted.

## 2026-10-27 source metadata snapshot

`reference-metadata.v1` adds optional `sourceMetadata` (`schemaVersion=reference-source-metadata.v1`). It is separate from original `sourceText`, user title, and the closed `reference_analysis.v3` result; no analysis prompt changes. The same existing provider response supplies a UTC `collectedAt`, optional signed-64-bit nonnegative counters (`viewCount`, `likeCount`, `commentCount`, `shareCount`, `saveCount`), source text/publication/author/hashtags and at most ten comments. Missing/invalid counters are omitted; zero is retained. ASCII decimal counters allow leading zeros when the significant value fits signed 64-bit range. Instagram `videoPlayCount` falls back to `videoViewCount` only when null/missing; its `latestComments` preserve supplied order with `selection=LATEST`. No popularity ranking is inferred. YouTube adds `statistics` to the existing `videos.list` request; `favoriteCount` never means saves. No comment fetches or additional paid options are introduced.

The snapshot is whitelisted, has bounded strings/arrays, excludes raw provider payload/media URLs, and is limited to 128 KiB canonical UTF-8 JSON. Over budget sections are dropped in order `comments`, `description`, `caption`, `hashtags` and named in `truncatedFields`. Character/array caps also retain `author.id`, `author.username`, `author.displayName`, `hashtags`, and `comments` truncation markers across normalization; individual comment text retains `textTruncated=true`. Metadata timestamps require an offset and normalize to UTC. The complete metadata response keeps its existing 256 KiB ceiling; optional snapshot sections are reduced further or the snapshot omitted if needed. Existing sourceText failure semantics remain. Malformed optional metadata does not fail core analysis.

Social external prepared artifacts (`reference-prepared-source.v1`) retain their original exact keyset. Snapshot extraction uses only the in-process PreparedBenchmarkSource; sourceMetadata is returned only at metadata response top level and is never embedded in the artifact, so mixed old/new workers remain compatible. Reused top-level snapshots preserve the original collection timestamp; a cache hit does not refresh or add requests. Both external Apify paths and the local Instagram Apify downloader retain the snapshot. Local Instagram also preserves the original caption as sourceText. Local TikTok/gallery-dl/yt-dlp media-only paths have no parsed structured provider response and omit sourceMetadata; downloader settings/commands are unchanged. Apify TikTok supports the mapped counters when that existing runtime path is selected; this does not claim default local TikTok enrichment.

## Terminal generation failure contract (2026-11-12)

Individual analysis uses `ApplicationError.type=REFERENCE_ANALYSIS_FAILURE`, with exactly `{schemaVersion,code,retryable,referenceAnalysisId,sourceId,applicationAttempt,stage}` for generation errors. `schemaVersion=reference-analysis-error.v1`; applicationAttempt is 1 or 2; stage is `VALIDATION`, `GEMINI` or `INTERNAL`. Existing metadata/duration envelopes retain their duration fields and original shape.

Ideation uses `ApplicationError.type=ReferenceIdeationFailure`, with exactly `{schemaVersion,code,retryable,referenceIdeationId,sourceIds,workflowId,runId,applicationAttempt,stage}`. `schemaVersion=reference-ideation.activity-error.v1`; sourceIds preserve A/B order; applicationAttempt is clamped to 1 or 2; stage is `VALIDATION`, `GEMINI` or `INTERNAL`.

The preserved generation codes are `KOREAN_NARRATIVE_REQUIRED`, `MODEL_OUTPUT_INVALID`, `PROVIDER_TEMPORARY_ERROR`, existing `PROVIDER_RATE_LIMITED`, and conservative `INTERNAL`. Both envelopes use internal retryable=false/non_retryable=true. This flag is separate from Backend opt-in `errorContract=v2` public manual re-execution. Existing source/input codes, result schemas, sealed bundles and prompt bodies remain unchanged. Backend compatibility/version-marker and consumer support must precede enabling this producer; persisted enum consumers must remain compatible on rollback.

Classification uses the existing Korean validator, explicit provider-response/contract exceptions, structured status 408/429/5xx and typed timeout/transport exceptions. Raw-message guessing and arbitrary ValueError classification are prohibited. Final language failure remains failure after the existing repair budget; there is no additional retry.
