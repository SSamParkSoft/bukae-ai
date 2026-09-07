# BUKAE `ProjectWorkflow` 명세

## 1. 문서 상태

- 기준일: `2026-05-11`
- 역할: `ProjectWorkflow`의 start / signal / activity 계약 정리

## 2. 현재 구조 요약

현재 `ProjectWorkflow`는 아래 구조를 따른다.

1. Spring API가 workflow를 시작하고 signal을 보낸다.
2. Python worker가 `ProjectWorkflow`와 AI activity를 실행한다.
3. Spring persistence worker가 context fetch / result persistence를 담당한다.
4. UI는 workflow history가 아니라 projection/API를 조회한다.

## 3. 현재 운영 전제

### 목표 경로

- Spring API -> Temporal start / signal
- Python worker -> benchmark / planning / generation activity
- Spring persistence worker -> fetch / persist activity

### 현재 제약

- `TEMPORAL_ENABLED=false` 기본값이 존재한다.
- `api-server`에서 Temporal 비활성화 상태의 project workflow 호출은 fail-fast 설정 오류로 처리되므로, 운영 기준에서는 Temporal runtime이 항상 준비돼 있어야 한다.

## 4. 식별자와 큐

- workflow name: `ProjectWorkflow`
- workflow id: `project-{project_id}`
- lifecycle queue: `project-lifecycle`
- persistence queue: `project-persistence`

Reference intelligence activities use the dedicated `reference-intelligence-analysis` queue. The active AI activities are metadata, individual analysis, and `analyzeReferenceIdeation`; the former Common generation activity is retired. `analyzeReferenceIdeation` consumes exactly two ordered completed `videoSummary` records and emits the closed `reference-ideation-activity-result.v1` envelope. Its model call is summary-only, strict Structured Outputs, no web tools; source role metadata is bound by the activity after model validation. Historical Common result parsing/read-only prompt conversion remains separate from active activity registration.

## 5. Workflow start input

```json
{
  "projectId": "uuid",
  "userId": "uuid",
  "title": "string",
  "memo": "string | null"
}
```

중요:

- benchmark URL은 start input에 포함되지 않는다.
- benchmark 제출은 별도 signal과 `benchmark_submissions` write model을 통해 들어온다.

## 6. 표현 규칙

이 문서는 workflow boundary payload를 적는다.

- workflow / API / persistence payload 예시는 `camelCase`
- planner canonical schema는 별도 문서에서 `snake_case`
- 큰 payload는 signal에 과적재하지 않고 `fetch*Context` activity에서 읽는다

## 7. Signal 계약

### `submitBenchmark`

```json
{
  "projectId": "uuid",
  "benchmarkSubmissionId": "uuid",
  "sourceUrl": "https://... | fixture://...",
  "normalizedSourceUrl": "https://... | fixture://...",
  "platformType": "YOUTUBE | INSTAGRAM | TIKTOK | FIXTURE"
}
```

현재 특이점:

- `fixture://...` benchmark가 정식 제출 경로에 포함돼 있다.
- 허용 fixture id는 backend validation이 맡는다.
- benchmark 분석이 완료되면 workflow는 별도 중간 selection signal 없이 바로 `INTAKE_FORM` 단계로 이동한다.

### `submitIntake`

```json
{
  "projectId": "uuid",
  "intakeSubmissionId": "uuid",
  "category": "PRODUCT_PROMOTION | INFORMATION | REVIEW | TUTORIAL | VLOG | SELF_NARRATIVE | CHALLENGE_MEME | INTERVIEW_TALK",
  "normalizedPayload": {}
}
```

현재 특이점:

- category baseline은 프론트 8개 카테고리를 각각 보존한다.
- Spring은 category를 canonical enum으로 보존하고, AI runtime은 이를 prompt variant로 변환한다.
- prompt variant는 `product_promotion`, `information`, `review`, `tutorial`, `daily_vlog`, `self_narrative`, `challenge_meme`, `interview_talk`이다.
- category context에는 `categoryVariant`, `category_variant`, `frontendCategoryKey`, `frontend_category_key`, `planningCategoryKey`, `videoCategory`, `categoryKey` 같은 variant-like field가 함께 실릴 수 있고, Python은 이 값을 우선 사용해 prompt bundle을 고른다.
- completeness 관련 `missing_fields`, `input_quality` 계산은 backend normalization 단계가 맡는다.
- MVP에서 `submitIntake`는 heavy planning engine을 바로 실행하지 않는다.
- `submitIntake` 이후 AI worker는 category별 fast pt.1 질문 생성 결과를 `planningStatus=WAITING_FOR_USER`로 저장한다.
- fast pt.1 질문 생성은 LLM 1회를 목표로 하며, 전체 benchmark raw payload 대신 compact context만 사용한다.
- PT1 retry는 일반 duplicate intake submit이 아니라 backend가 발급한 retry marker를 가진 `submitIntake`로 표현한다.
- retry marker는 `normalizedPayload.__retryReason=planning_retry`와 `normalizedPayload.__retryAttemptId`다.
- workflow는 `PLANNING` 단계에서도 이 retry marker가 있는 `submitIntake`만 허용한다.
- planning result/failure persistence payload는 `attemptId`를 포함해 backend stale callback fencing에 사용한다.

### `submitPlanningMessage`

```json
{
  "projectId": "uuid",
  "planningSessionId": "uuid",
  "messageType": "free_text | refresh_request | revision_note | slot_answer | planning_workspace_entered | finalize_planning",
  "message": "..."
}
```

현재 규칙:

- planning refresh는 별도 signal이 아니라 `refresh_request`로 수렴한다.
- pt.1 질문 카드 응답은 `slot_answer` message로 들어온다.
- `slot_answer`는 pt.1 슬롯 저장 / 경량 병합 대상으로 보고, 답변마다 blueprint / critic / repair pipeline을 실행하지 않는다.
- pt.2 진입은 `planning_workspace_entered` message로 들어오며, detail interview mode 진입 기록이다.
- pt.2의 `free_text` / `revision_note`는 detail-gap 질문 1개를 갱신하는 경량 루프만 실행한다.
- heavy planning engine은 `finalize_planning` message에서만 최종 브리프/blueprint 생성 트리거로 1회 실행한다. guide/script artifact는 이후 `requestGeneration`에서 생성한다.
- revision planning에서는 최신 generation feedback이 planning context에 함께 실린다.

### `approveBrief`

```json
{
  "projectId": "uuid",
  "briefVersionId": "uuid",
  "approvedByUserId": "uuid"
}
```

### `requestBriefRevision`

```json
{
  "projectId": "uuid",
  "briefVersionId": "uuid",
  "revisionNote": "..."
}
```

### `requestGeneration`

```json
{
  "projectId": "uuid",
  "generationRequestId": "uuid",
  "briefVersionId": "uuid",
  "generationMode": "single | explore | hook_push | proof_push | cta_push",
  "variantCount": 1,
  "selectedCreationMode": "reference_template",
  "referenceTemplatePreparationId": "uuid",
  "referenceTemplate": {
    "displayFramework": {},
    "slots": [],
    "sourceMappings": [],
    "generationContext": {}
  },
  "referenceTemplateSlotValues": {}
}
```

현재 특이점:

- generation 단계는 variant branching과 reviewer loop를 이미 사용한다.
- 대표 variant 선택 결과와 scorecard는 artifact payload로 저장된다.
- reference template 제작 방식에서는 `referenceTemplate.generationContext`가 compact context만 담아야 하며 `analysisRawPayload` 원문을 포함하지 않는다.

## 8. Activity 경계

### Spring persistence activities

- `fetchBenchmarkContext`
- `persistBenchmarkAnalysis`
- `fetchPlanningContext`
- `persistPlanningResult`
- `fetchGenerationContext`
- `persistGenerationResult`

현재 중요한 역할:

1. planning context에 `latestGenerationFeedback` 조립
2. planning result의 `planningArtifacts` 저장
3. generation artifact의 metadata / preview / QA payload 조립

### Python AI activities

- `handle_benchmark_submission`
- `handle_category_selection`
- `handle_intake_submission`
- `handle_planning_message`
- `handle_brief_approval`
- `handle_brief_revision_request`
- `handle_generation_request`

현재 실제 무게 중심:

- benchmark
- planning
- generation

category는 별도 selection activity가 아니라 intake payload의 일부로 들어온다.

## 9. 현재 workflow 의미 흐름

### benchmark

1. `submitBenchmark`
2. `fetchBenchmarkContext`
3. `handle_benchmark_submission`
4. `persistBenchmarkAnalysis`
5. workflow state -> `INTAKE_FORM`

### planning

1. `submitPlanningMessage` 또는 선행 단계 완료
2. `fetchPlanningContext`
3. `handle_planning_message`
4. `persistPlanningResult`

MVP 단계 분리:

- `submitIntake` 경로의 `handle_intake_submission`은 fast pt.1 질문 생성만 수행한다.
- `slot_answer` planning message는 pt.1 답변을 누적하고, heavy planning을 실행하지 않는다.
- `planning_workspace_entered`, `free_text`, `revision_note`, `refresh_request`는 pt.2 대화형 planning 경로로 처리한다.

현재 planning context에는 아래가 포함될 수 있다.

- benchmark summary
- benchmark-derived reference cues
- intake completeness
- `categoryProfile`
- `category_variant`
- latest brief
- latest generation feedback
- `evaluationTrace.evaluationPolicyVersion`
- `evaluationTrace.evaluationSummary`

### generation

1. `requestGeneration`
2. `fetchGenerationContext`
3. `handle_generation_request`
4. `persistGenerationResult`

현재 generation 결과에는 아래 QA payload가 포함될 수 있다.

- `generation_quality_review`
- `variant_bundle`
- `script_payload`
- `generation_scorecard`
- `evaluationTrace.evaluationPolicyVersion`
- `evaluationTrace.evaluationSummary`
- `qaSurface.evaluation_summary`

## 10. 현재 hardening 상태

이미 반영된 baseline:

1. activity timeout 분리
2. lifecycle activity / persistence activity retry baseline
3. out-of-order signal step guard
4. failure classification 기반 signal failure context 기록
5. planning signal dispatch helper 정리

아직 남은 운영 작업:

1. heartbeat 도입
2. failure context의 projection / API 노출 정책 정리
3. retry 정책의 activity별 세분화
4. GPU 서버 기준 real benchmark E2E 검증

## 11. QA 메모

현재는 `agent-test`가 workflow 완료 기준 문서가 아니다.

실제 검증 우선순위:

1. Python / Java 테스트
2. fixture benchmark 기반 planning / generation QA
3. GPU 서버 실 benchmark 검증
