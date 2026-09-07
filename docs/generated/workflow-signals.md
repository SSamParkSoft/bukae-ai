# Workflow Signals

## Temporal signal names

- `submitBenchmark`
- `submitIntake`
- `submitPlanningMessage`
- `approveBrief`
- `requestBriefRevision`
- `requestGeneration`

## Reference intelligence activity lock

The current activity list below supersedes historical snake_case reference activity lists.

- `fetchReferenceMetadata` — `reference-metadata.v1`
- `analyzeIndividualReference` — `reference-individual-analysis.v2`
- `analyzeReferenceIdeation` — `reference-ideation-input.v1`
- `delete_ai_owned_reference_work_file.v1` — `reference-work-file-delete.v1`

The three active analysis activities run on `reference-intelligence-analysis` under `ReferenceIntelligenceAiWorker`. The former `analyzeCommonReference` generation activity is retired and is not registered. `generateReferencePrompt` is not registered for current V3 workflows; stale invocations receive Temporal activity-not-found behavior. The delete activity runs on `project-lifecycle` and is registered in `src/platform/temporal_worker.py::run_temporal_worker`.

Historical Common results remain readable through the closed `reference-common.v3` validator; no new Common admission or generation is scheduled. Prompt request/response is legacy-only and uses `phase=PHASE_1..PHASE_5`, `questionNumber`, `status`, and text-only `promptText`.

Reference ideation admission is exactly two ordered completed `videoSummary` values (`content`, `flow`, and three `threeLineSummary` strings). `analyzeReferenceIdeation` calls GPT-5.6 Sol with strict Structured Outputs and no web tools, then binds the two topic/style source roles system-side. It returns `reference-ideation.v1` with four ideas in the fixed 2+1+1 type order; empty provider responses have three total attempts, Korean narrative repair has three rounds, and structural/provider failures are terminal.

### HISTORICAL_SUPERSEDED: AI-owned cleanup DTO

The legacy cleanup activity and receipt below remain only for compatibility with older project flows. They are not invoked by the V2 reference path, which has engine-finally cleanup plus the namespace-only reaper described below.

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

## `submitPlanningMessage` messageType

- `slot_answer`
- `planning_workspace_entered`
- `free_text`
- `revision_note`
- `refresh_request`
- `finalize_planning`

## 사용자 경험 매핑

- `submitBenchmark`
  - URL 입력과 멀티모달 benchmark 분석 시작
  - `benchmarkSubmissionId`는 failure persistence correlation의 canonical ID이며 root/nested failure payload에 그대로 전달된다.
  - Supabase Storage가 설정된 경우 AI worker는 원본 영상 asset storage key를 benchmark analysis payload에 포함한다.
  - backend는 조회 시 해당 storage key를 fresh signed URL로 변환해 `normalized_analysis_tabs.source.video.public_url`에 노출한다.
  - 분석 완료 후 workflow는 `INTAKE_FORM` 단계로 이동
- `submitIntake`
  - payload 주요 필드
    - `faceExposurePlan`
    - `targetDurationSec`
    - `uploadPlatforms`
    - `shootEnvironment`
    - `coreMaterial`
  - category, face exposure, duration, shoot environment, core material 같은 고정 입력 저장
  - 현재 기본 경로에서는 heavy planning이 아니라 fast pt.1 질문 생성만 시작
- `submitPlanningMessage`
  - `slot_answer`
    - pt.1 질문 카드 응답 저장 / 경량 병합
    - 답변마다 heavy planning을 실행하지 않는다
  - `planning_workspace_entered`
    - pt.2 workspace 진입 기록
    - heavy planning 시작 트리거가 아니다
  - `free_text`, `revision_note`
    - pt.2 detail-gap 질문 1개를 갱신하는 경량 루프
  - `refresh_request`
    - planning refresh API가 수렴하는 message type
    - 별도 workflow signal이 아니라 planning message로 처리한다
  - `finalize_planning`
    - pt.1/pt.2에서 수집한 정보를 바탕으로 승인 가능한 brief와 generation blueprint를 만드는 1회성 heavy planning 트리거
  - pt.1 질문 LLM이 target slot 일부를 빠뜨린 경우 fallback 질문은 별도 signal이 아니라 AI activity 결과 surface에서 `source=fallback`으로 보강된다
  - pt.2 답변 payload는 `question_text`, `raw_answer`, `slot_key`, `question_id`를 포함할 수 있고, AI worker는 이를 `pt2_context_evidence`로 readiness 평가에 사용한다
- `approveBrief`
  - brief 승인과 generation 진입 준비
- `requestBriefRevision`
  - brief 수정 요청과 planning revision 복귀
- `requestGeneration`
  - 승인된 brief 기준 guide/script artifact 생성 시작
  - reference template 제작 방식이면 generation context에 `selectedCreationMode=reference_template`, `referenceTemplatePreparationId`, `referenceTemplate`, `referenceTemplateSlotValues`가 포함될 수 있다.
  - `referenceTemplate` 최상위 key는 `displayFramework`, `slots`, `sourceMappings`, `generationContext`이며 `generationContext`는 compact context만 담고 `analysisRawPayload` 원문을 포함하지 않는다.

상세 payload 의미는 `docs/architecture/temporal-workflow-spec.md`와 backend gateway 구현을 함께 본다.

## Benchmark failure persistence acknowledgement

`recordProjectFailure` benchmark callback은 `projectId`, `source=benchmark`, `benchmarkSubmissionId`를 요구한다.
AI는 Backend 응답의 `projectId`와 ID를 대조하고, `status=APPLIED`일 때
`projectStatus=FAILED`, `submissionStatus=FAILED`, `creditStatus=RELEASED|ABSENT|ALREADY_SETTLED`를 확인한
뒤에만 failure를 persisted로 기록한다. 허용되는 idempotent 상태는 `NOOP_DUPLICATE`, `NOOP_TERMINAL`,
`APPLIED_PREPARATION`이다.
