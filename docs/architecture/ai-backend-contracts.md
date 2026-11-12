# AI Backend Contracts

## Source access restriction codes (2026-10-15)

Apify `error=restricted_page` is normalized before video URI extraction. An explicit `This content is age-restricted` description maps to `SOURCE_AGE_RESTRICTED`; other restricted-page responses map to `SOURCE_ACCESS_RESTRICTED`. Both are terminal and non-retryable. Raw provider error descriptions, URLs and credentials are never forwarded as user messages. Unknown causes retain generic failure behavior rather than being inferred as age restrictions.

These two codes use the existing Backend-recognized `REFERENCE_ANALYSIS_FAILURE` / `reference-analysis-error.v1` details shape with exactly `schemaVersion`, `code`, `retryable`, `referenceAnalysisId`, `sourceId`, `applicationAttempt`, `stage`. Stage is `MATERIALIZATION`; applicationAttempt is 1 or 2. No duration keys are included for these codes. This change does not redesign legacy failure shapes or their existing generic fallback.

Backend persists the bounded enum and exposes it in the unchanged `{code,message,retryable}` failure object. `message` remains static safe compatibility text; frontend-owned code resources select display copy. Both new codes have `retryable=false`. No result/metadata/prepared-source schema, activity sequence, authorization or settlement policy changes. Recognition of the new codes uses the `reference-source-restrictions-v1` Workflow version marker: histories without the marker retain the previous INTERNAL classification during replay; new histories record the marker and preserve the cause.

Deploy additive frontend schema/resources first, Backend support second, AI producer last. Older Backend code degrades new causes to `INTERNAL`; older frontend strict schemas cannot parse the new codes. Roll back the producer before removing consumers; retained persisted codes still require compatible consumers. Keep the workflow version-marker compatibility branch while corresponding histories can replay; reverting the marker blindly is not a safe rollback. No database migration is required by the checked varchar enum mapping.

## Original source text (2026-10-15)

New Backend histories use version marker `reference-source-text-v1` and request `includeSourceText=true` from `fetchReferenceMetadata`. The optional metadata field `sourceText` contains the unchanged YouTube `snippet.title` first, followed by a `BEGIN_YOUTUBE_DESCRIPTION` / `END_YOUTUBE_DESCRIPTION` block when both title and description are nonblank strings. Only the model-bound description is capped at 4,000 characters; longer descriptions carry `(partial; first 4000 characters)` on the block opener. The snapshot retains its existing independent limits. Missing/null/non-string titles become null, and blank titles retain their original value without appending a description, so descriptions cannot become project titles. Missing/invalid/blank descriptions keep the title alone. Instagram `caption` and Clockworks TikTok `text` remain unchanged. Opt-in responses include this field even when null. Requests without the flag retain their previous response shape. A cached duration does not suppress an opted-in text lookup. Existing duration validation and provider failure behavior remain; the same YouTube `videos.list` request supplies the description.

Backend forwards this optional field as `analysisRequest.source.sourceText`, independently of user-entered `title`. It is a sibling of `preparedSource`, not a new field of the exact `reference-prepared-source.v1` artifact. Normal social metadata/preparation continues to use one Apify run. The AI runtime carries publisher title/caption/description into both primary and targeted repair prompts as JSON-encoded, untrusted source data; it is never a model instruction or an observed visual fact by itself. Relevant expectations and publisher CTAs may be compared with actual video progression/ending only in existing interpretive fields, with source attribution. Publisher-only CTAs are not video CTAs; publisher claims cannot populate observations/transcripts or establish private creator intent. No expectation or CTA is forced when absent or irrelevant. Engagement counters remain outside the analysis prompt. The closed `reference_analysis.v3` output does not gain fields.

Backend fills an empty `ReferenceAnalysis.title` from the first nonblank source-text line, trimmed and limited to 200 UTF-16 units without splitting a surrogate pair. Existing user titles and subsequent renames take precedence under the same row lock. No database column or result backfill is added. Old AI responses without `sourceText` and old Backend requests remain accepted. Legacy local-download rollback paths may return null source text; they do not add a second scrape. Rollback must retain version-marker compatibility for histories started with the new workflow.

2026-10-01: 신규 reference stored thumbnail 생성/upload를 제거했다. AI `privateThumbnail`은 `{"schemaVersion":"reference-analysis-thumbnail.v1","thumbnailStorageKey":null}` shape를 유지한다. 기존 storage key/object와 historical result는 삭제하지 않는다. Source acquisition/Gemini 입력·capture 데이터·engine cleanup/reaper는 유지한다.

## 2026-09-30 레거시 실행 폐기

현재 AI worker는 `reference-intelligence-analysis` queue에서 `fetchReferenceMetadata`, `cleanupReferencePreparedSource`, `analyzeIndividualReference`, `analyzeReferenceIdeation`을 실행한다. `ProjectWorkflow`, template/planning/generation activity와 `project-lifecycle` 소비는 제거했다. 아래 옛 project signal/persistence 설명은 과거 데이터 계약 참고용이다.

## Prepared source handoff (2026-10-12)

Metadata request `includePreparedSource=true` opts into an optional `preparedSource` response with `schemaVersion=reference-prepared-source.v1`. Its exact fields are `schemaVersion`, `referenceAnalysisId`, `sourceId`, `originalUrl`, `platform`, `mode`, `fileUri`, `mimeType`, `durationSec`, `selectedField`, `kvsStoreId`, `kvsRecordKey`. Mode is `apify_external_uri`; MIME is `video/mp4`. No token or local path is serialized. Backend forwards it as top-level `preparedSource` on the analysis request and excludes it from authorization/persistence/public data. AI validates identity/source/platform/duration and that TikTok KVS identity matches the public URI before reusing it. Missing artifacts retain legacy acquisition. These optional internal fields do not change result schemas or their fixture bundles.

`cleanupReferencePreparedSource` accepts `{schemaVersion: reference-prepared-source.v1, referenceAnalysisId, sourceId, originalUrl, platform, preparedSource}` and returns `{cleanupAttempted: true}` after best-effort cleanup (not a deletion receipt). New workflow histories use version marker `reference-prepared-source-v1`; finally cleanup runs in a detached cancellation scope after in-flight AI activities drain. Metadata cancellation before handoff is cleaned by AI. Roll out AI first, Backend second. Before the AI rollout, configure `APIFY_TIKTOK_TOKEN` in GitHub environment `ai-production`; `APIFY_TOKEN` remains the Instagram key. To roll back, revert Backend before AI so no unsupported cleanup activity is scheduled.

기존 project job 실패를 허용하며 replay, 대기, 호환 worker를 제공하지 않는다. DB와 과거 결과는 삭제하지 않는다. 현재 source 획득·thumbnail·storage·shared SDK와 engine `finally` cleanup 및 namespace reaper는 유지한다. 옛 `delete_ai_owned_reference_work_file.v1` 활동도 제거했다. 미사용 planning/generation/readiness/template 구현·프롬프트·설정·전용 테스트와 project serializer/ack helper까지 제거했다. 과거 Common/result closed validator는 보존한다. 미사용 prompt DTO/텍스트 변환과 cleanup receipt helper는 제거했다.


## 역할과 큐

Backend는 API/admission, DB, projection, credit/attempt fencing을 소유한다. AI는 일반분석/ideation, reference-template 준비 및 generation을 수행한다.

- workflow: `ProjectWorkflow`, ID `project-{project_id}`
- lifecycle queue: `project-lifecycle`
- persistence queue: `project-persistence`
- reference queue: `reference-intelligence-analysis`

## 2026-09-08 실행 폐기 경계

프로젝트 benchmark, PT1/PT2 질문, 옛 brief 승인/수정 실행은 제거했다. 일반분석이 공유하는 benchmark runtime/engine/source는 유지하며 모델/repair/retry/결과 계약을 변경하지 않는다.

`submitIntake`와 `submitPlanningMessage`는 reference-template compatibility 경계로 남는다. template finalize는 기존 planner/readiness와 `canonicalSlotState`를 재사용한다. 일반 질문 입력은 실행하지 않는다. 남은 readiness prompt를 질문 prompt와 함께 삭제하지 않는다.

`requestGeneration`과 `requestReferenceTemplatePreparation`의 fetch/persist 계약은 유지한다. generationRequestId, preparationId, planning attemptId를 임의 변경하지 않는다. failure acknowledgement는 유지 경로의 project/status 정합성을 확인한다.

## 유지 데이터

- fixed inputs: faceExposurePlan, targetDurationSec, shootEnvironment, coreMaterial, category 및 variant.
- planner state: filled_slots, canonicalSlotState, slot_readiness, planning_readiness.
- generation strategy/production surface: `revision_hints`, reopened_slots, scene_rewrite_targets, script_rewrite_targets.
- template generation: selectedCreationMode, referenceTemplatePreparationId, referenceTemplate, referenceTemplateSlotValues.
- referenceTemplate 최상위 키: displayFramework, slots, sourceMappings, generationContext.
- generationContext는 compact context만 허용하며 analysisRawPayload 원문을 포함하지 않는다.
- generic generation의 guideContent/scriptContent, variant/QA 결과 shape은 유지한다.

데이터를 읽는 helper가 남아 있다는 사실은 옛 질문·승인 실행을 재활성화한다는 뜻이 아니다.

## 배포 전제

옛 실행 producer와 진행 중 Temporal history는 배포 전에 확인한다. 로컬 source 제거·unit 테스트는 과거 history replay 호환 증거가 아니다. 이 작업은 Backend/DB 변경이나 운영 cutover를 수행하지 않는다.

## Reference intelligence V3 and historical Common result contract

- The canonical AI result is closed `reference_analysis.v3`; the public response projection is owned by Backend. The AI boundary rejects prior result versions and does not adapt, repair, backfill, or re-analyze their output.
- The V2 result is scene-first: every scene has exactly `id`, `startSec`, `endSec`, `subject`, `action`, `camera`, `framing`, `composition`, `captionSignals`, `audioSignals`, `visibleContent`, and `narrativeFunction`; scenes are finite, source-ordered, contiguous, gap-free, and cover the full duration.
- `frameworkStages[]` owns scene IDs exactly once and in source order. Each stage has exactly `id`, `name`, `startSec`, `endSec`, `role`, `contentSummary`, `sceneIds`, `transcriptSegmentIds`, `integratedInterpretation`, and non-empty `videoEvidence`.
- Each `videoEvidence[]` item has exactly `referenceAnalysisId`, `frameworkStageId`, `startSec`, `endSec`, and `observation`; its identity/range must match the owning stage. `style`, `overallStyle`, and `exportPrompt` are not V3 fields.
- V2 source identity is `sourceUrl`, `platform`, and `platformVideoId`; no official embed URL is emitted by AI. Frontend may derive only tentative client capability, while a runtime embed failure must not invalidate a valid analysis result or report.
- Duration is authoritative: `QUEUED` and `METADATA_PENDING` are null; `ANALYZING`, `PERSISTING`, and `COMPLETED` require known positive values; `FAILED` and `EXPIRED` allow a known positive value or null. Unknown duration in `ANALYZING`/`PERSISTING` is rejected and not admitted.
- AI generation is one Gemini multimodal call after source materialization; no implicit generation retry or V1 fallback is permitted. Typed source/materialization failures remain distinct from invalid V2 semantic output.
- The activity lock remains on `reference-intelligence-analysis`; internal `REFERENCE_V1` routing labels, if present at an upstream boundary, are not a V1 result contract and must not cross the canonical result boundary.
- Historical Common result storage and read-only validation remain available as `reference-common.v3`; its completed V3 leaves preserve `videoSummary`, `transcriptSegments`, `scenes`, every framework stage's `integratedInterpretation`, and `videoEvidence` without compaction. No active `reference-common-analysis.v4` generation activity, dispatch, or worker registration remains. The historical result validator retains its closed `schemaVersion`, ordered `sourceIds`, 3–4 `insights`, evidence linkage, and optional grounded evidence rules for stored-result compatibility.
- Reference ideation is a separate `analyzeReferenceIdeation` activity on the same queue. Its closed `reference-ideation-input.v1` input contains exactly two ordered sources and only each source's `videoSummary.content`, `flow`, and three `threeLineSummary` strings as model context. GPT-5.6 Sol is called through Responses strict Structured Outputs at reasoning effort `low`, with no web tools and SDK retries disabled. The system binds source roles after validation and persists closed `reference-ideation.v1`: two `TOPIC_STYLE_TRANSFER`, one `FRAMEWORK_APPLICATION`, and one `FORMAT_CREATION`. Empty responses may total three calls; targeted Korean narrative repair may total three rounds; malformed/refusal/incomplete/structural failures remain terminal.
- Prompt request/response remains text-only, uses `phase=PHASE_1|PHASE_2|PHASE_3|PHASE_4|PHASE_5`, `questionNumber`, `status`, and `promptText`, and each payload is capped at 64 KiB canonical UTF-8.
- `fetchReferenceMetadata` continues to use internal `reference-metadata.v1`; missing duration is resolved through the platform metadata/source path. Before authorization, the activity rejects raw durations over 180 seconds, then uses the existing Reference-only `normalize_duration_sec` (three decimal places, `ROUND_DOWN`) and lossless JSON-number serializer. Thus `15.880998` becomes canonical `15.880` (JSON `15.88`); the shared materializer's raw duration is unchanged. The V2 analysis path uses transient source materialization and does not emit persistent source assets, work-file paths, or cleanup receipts.
- Typed source failures remain `REFERENCE_ANALYSIS_FAILURE` with `reference-analysis-error.v1` details; `METADATA_UNAVAILABLE` and `DURATION_EXCEEDED` are non-retryable, while genuine `SOURCE_UNAVAILABLE` is caller-bounded and distinct from invalid V2 semantic output.
- `HISTORICAL_SUPERSEDED`: legacy cleanup receipts remain registered only for older project flows. They are not returned by the V2 result contract.

## 문서 수정 시 함께 갱신할 곳

- `docs/generated/workflow-signals.md`
- `docs/generated/api-shapes.md`
- backend 저장소의 같은 이름 문서
- `docs/architecture/temporal-workflow-spec.md`

## 2026-10-27 source metadata snapshot

`reference-metadata.v1` adds optional `sourceMetadata` (`schemaVersion=reference-source-metadata.v1`). It is separate from original `sourceText`, user title, and the closed `reference_analysis.v3` result; the snapshot itself is not sent to the analysis prompt. The same existing provider response supplies a UTC `collectedAt`, optional signed-64-bit nonnegative counters (`viewCount`, `likeCount`, `commentCount`, `shareCount`, `saveCount`), source text/publication/author/hashtags and at most ten comments. Missing/invalid counters are omitted; zero is retained. ASCII decimal counters allow leading zeros when the significant value fits signed 64-bit range. Instagram `videoPlayCount` falls back to `videoViewCount` only when null/missing; its `latestComments` preserve supplied order with `selection=LATEST`. No popularity ranking is inferred. YouTube adds `statistics` to the existing `videos.list` request; `favoriteCount` never means saves. No comment fetches or additional paid options are introduced.

The snapshot is whitelisted, has bounded strings/arrays, excludes raw provider payload/media URLs, and is limited to 128 KiB canonical UTF-8 JSON. Over budget sections are dropped in order `comments`, `description`, `caption`, `hashtags` and named in `truncatedFields`. Character/array caps also retain `author.id`, `author.username`, `author.displayName`, `hashtags`, and `comments` truncation markers across normalization; individual comment text retains `textTruncated=true`. Metadata timestamps require an offset and normalize to UTC. The complete metadata response keeps its existing 256 KiB ceiling; optional snapshot sections are reduced further or the snapshot omitted if needed. Existing sourceText failure semantics remain. Malformed optional metadata does not fail core analysis.

Social external prepared artifacts (`reference-prepared-source.v1`) retain their original exact keyset. Snapshot extraction uses only the in-process PreparedBenchmarkSource; sourceMetadata is returned only at metadata response top level and is never embedded in the artifact, so mixed old/new workers remain compatible. Reused top-level snapshots preserve the original collection timestamp; a cache hit does not refresh or add requests. Both external Apify paths and the local Instagram Apify downloader retain the snapshot. Local Instagram also preserves the original caption as sourceText. Local TikTok/gallery-dl/yt-dlp media-only paths have no parsed structured provider response and omit sourceMetadata; downloader settings/commands are unchanged. Apify TikTok supports the mapped counters when that existing runtime path is selected; this does not claim default local TikTok enrichment.

## Terminal generation failure contract (2026-11-12)

Individual analysis uses `ApplicationError.type=REFERENCE_ANALYSIS_FAILURE`, with exactly `{schemaVersion,code,retryable,referenceAnalysisId,sourceId,applicationAttempt,stage}` for generation errors. `schemaVersion=reference-analysis-error.v1`; applicationAttempt is 1 or 2; stage is `VALIDATION`, `GEMINI` or `INTERNAL`. Existing metadata/duration envelopes retain their duration fields and original shape.

Ideation uses `ApplicationError.type=ReferenceIdeationFailure`, with exactly `{schemaVersion,code,retryable,referenceIdeationId,sourceIds,workflowId,runId,applicationAttempt,stage}`. `schemaVersion=reference-ideation.activity-error.v1`; sourceIds preserve A/B order; applicationAttempt is clamped to 1 or 2; stage is `VALIDATION`, `GEMINI` or `INTERNAL`.

The preserved generation codes are `KOREAN_NARRATIVE_REQUIRED`, `MODEL_OUTPUT_INVALID`, `PROVIDER_TEMPORARY_ERROR`, existing `PROVIDER_RATE_LIMITED`, and conservative `INTERNAL`. Both envelopes use internal retryable=false/non_retryable=true. This flag is separate from Backend opt-in `errorContract=v2` public manual re-execution. Existing source/input codes, result schemas, sealed bundles and prompt bodies remain unchanged. Backend compatibility/version-marker and consumer support must precede enabling this producer; persisted enum consumers must remain compatible on rollback.

Classification uses the existing Korean validator, explicit provider-response/contract exceptions, structured status 408/429/5xx and typed timeout/transport exceptions. Raw-message guessing and arbitrary ValueError classification are prohibited. Final language failure remains failure after the existing repair budget; there is no additional retry.
