# BUKAE `ProjectWorkflow` 명세

## 1. 문서 목적

이 문서는 현재 MVP 기준 `ProjectWorkflow`의 실제 실행 계약을 정리한다.

대상:

- workflow start input
- signal 계약
- activity 경계
- task queue
- 현재 구현 상태

이 문서는 `project` 플로우만 다룬다.
`studio` Celery 파이프라인은 범위에 포함하지 않는다.

## 2. 현재 구조 요약

현재 `ProjectWorkflow` 구조는 아래와 같다.

- Spring API가 workflow를 시작하고 signal을 보낸다.
- Python Temporal worker가 `ProjectWorkflow`를 실행한다.
- Spring persistence activity worker가 context fetch / result persistence를 수행한다.
- UI는 workflow history를 직접 읽지 않고 projection을 조회한다.

## 3. 현재 운영 전제

### 3.1 production 경로

- Spring API -> Temporal start / signal
- Python worker -> benchmark / planning / generation activity 실행
- Spring persistence worker -> context fetch / persistence

### 3.2 비운영 fallback

현재 코드에는 Temporal 비활성화 시 `NoopTemporalWorkflowGateway`가 존재한다.

즉:

- workflow start가 생략될 수 있다
- signal이 실제로 전달되지 않을 수 있다

이 fallback은 개발 편의용이며, production 아키텍처의 기준으로 간주하지 않는다.

## 4. Workflow 식별자와 큐

현재 기준:

- workflow name: `ProjectWorkflow`
- workflow id: `project-{project_id}`
- lifecycle task queue: `project-lifecycle`
- persistence task queue: `project-persistence`

## 5. Workflow start input

현재 start input 계약은 아래다.

```json
{
  "projectId": "uuid",
  "userId": "uuid",
  "title": "string",
  "memo": "string | null",
  "testLabel": "string | null"
}
```

주의:

- benchmark URL은 start input에 포함되지 않는다.
- benchmark는 start 이후 signal로만 들어간다.
- benchmark URL의 canonical 제출 기록은 DB에서 `benchmark_submissions`가 맡고, workflow는 그 signal payload를 소비한다.

## 6. 계약 표현 규칙

이 문서는 workflow boundary 계약을 적는다.

고정:

- Temporal signal / activity payload 예시는 현재 코드 기준 `camelCase`로 적는다.
- Planning Agent 내부 canonical 계약은 별도 문서에서 `snake_case`로 관리한다.
- 둘 사이의 변환은 planning schema bridge / persistence mapper가 맡는다.

예:

- Planning Agent 출력 `ready_for_approval` -> workflow persistence payload `readyForApproval`
- Planning Agent 메시지 필드 `message_type` -> workflow/API boundary `messageType`

## 7. Signal 계약

현재 구현은 모두 Temporal signal 기준으로 동작한다.
문서상 `Update` 개념은 아직 현재 코드 기준 계약이 아니다.

### 7.1 `submitBenchmark`

```json
{
  "projectId": "uuid",
  "benchmarkSubmissionId": "uuid",
  "sourceUrl": "https://...",
  "normalizedSourceUrl": "https://...",
  "platformType": "YOUTUBE | INSTAGRAM | TIKTOK",
  "requestedReferencePoints": ["hook_idea", "subtitle_style"]
}
```

### 7.2 `submitReferenceSelection`

```json
{
  "projectId": "uuid",
  "referenceSelectionId": "uuid",
  "benchmarkAnalysisId": "uuid",
  "selectedDimensions": ["structure", "subtitle_style"],
  "selectionNotes": "..."
}
```

### 7.3 `selectCategory`

```json
{
  "projectId": "uuid",
  "category": "PRODUCT_PROMOTION"
}
```

### 7.4 `submitIntake`

```json
{
  "projectId": "uuid",
  "intakeSubmissionId": "uuid",
  "category": "PRODUCT_PROMOTION",
  "normalizedPayload": {}
}
```

### 7.5 `submitPlanningMessage`

```json
{
  "projectId": "uuid",
  "planningSessionId": "uuid",
  "messageType": "free_text | refresh_request | revision_note",
  "message": "..."
}
```

주의:

- 현재 `refresh planning options`는 별도 signal이 아니라 `submitPlanningMessage`의 `messageType=refresh_request`로 처리된다.
- 외부 API에 `POST /planning/refresh-options`가 있더라도 내부 workflow 경계에서는 이 signal 하나로 수렴한다고 본다.

### 7.6 `approveBrief`

```json
{
  "projectId": "uuid",
  "briefVersionId": "uuid",
  "approvedByUserId": "uuid"
}
```

### 7.7 `requestBriefRevision`

```json
{
  "projectId": "uuid",
  "briefVersionId": "uuid",
  "revisionNote": "..."
}
```

### 7.8 `requestGeneration`

```json
{
  "projectId": "uuid",
  "generationRequestId": "uuid",
  "briefVersionId": "uuid",
  "generationMode": "single",
  "variantCount": 1
}
```

## 8. Activity 경계

### 8.1 Spring persistence activities

현재 이름:

- `fetchBenchmarkContext`
- `persistBenchmarkAnalysis`
- `fetchPlanningContext`
- `persistPlanningResult`
- `fetchGenerationContext`
- `persistGenerationResult`

책임:

- Postgres에서 실행 context 읽기
- AI 결과를 제품 상태 / projection으로 반영

### 8.2 Python AI activities

현재 이름:

- `handle_benchmark_submission`
- `handle_reference_selection`
- `handle_category_selection`
- `handle_intake_submission`
- `handle_planning_message`
- `handle_brief_approval`
- `handle_brief_revision_request`
- `handle_generation_request`

주의:

- `handle_reference_selection`, `handle_category_selection`, `handle_brief_approval`는 현재는 최소 placeholder 성격이다.
- benchmark / planning / generation activity가 실제 AI 로직을 가진다.

## 9. 현재 workflow 처리 순서

### 9.1 benchmark

1. `submitBenchmark` signal 수신
2. `fetchBenchmarkContext`
3. `handle_benchmark_submission`
4. `persistBenchmarkAnalysis`
5. workflow 내부 상태를 `REFERENCE_SELECTION_READY`로 갱신

### 9.2 reference selection

1. `submitReferenceSelection`
2. `handle_reference_selection`
3. workflow 내부 상태를 `INTAKE_READY`로 갱신

주의:

- 현재 제품 상태 반영은 API 서비스 레이어에서 먼저 수행되고 있다.

### 9.3 category

1. `selectCategory`
2. `handle_category_selection`
3. workflow 내부 상태를 `INTAKE_READY / INTAKE_FORM`으로 갱신

### 9.4 intake -> planning

1. `submitIntake`
2. `fetchPlanningContext`
3. `handle_intake_submission`
4. `persistPlanningResult`
5. `readyForApproval` 여부에 따라 planning / brief review 상태 결정

주의:

- 이 값은 Planning Agent 내부 canonical 출력 `ready_for_approval`가 boundary에서 변환된 결과로 본다.

### 9.5 planning message / refresh / revision

1. `submitPlanningMessage` 또는 `requestBriefRevision`
2. `fetchPlanningContext`
3. planning activity 실행
4. `persistPlanningResult`
5. `readyForApproval` 여부에 따라 상태 결정

주의:

- refresh endpoint, free-text message, revision 요청은 workflow 내부에서 모두 planning 재실행 경로로 수렴한다.

### 9.6 generation

1. `requestGeneration`
2. `fetchGenerationContext`
3. `handle_generation_request`
4. `persistGenerationResult`
5. workflow 내부 상태를 `COMPLETED`로 갱신

## 10. 현재 상태 관리 원칙

현재 구현에서는 아래가 동시에 존재한다.

1. API 서비스 레이어가 일부 제품 상태를 먼저 바꾼다.
2. workflow가 persistence activity 결과를 통해 후속 상태를 반영한다.

즉 현재는 “완전한 workflow-centric 상태 관리”가 아니라, API command + workflow orchestration 혼합 단계다.

문서에는 이 상태를 숨기지 않는다.

## 11. 현재 구현의 한계

현재 workflow 구현은 MVP 기준 최소 vertical slice에 가깝다.

아직 미완성인 것:

- activity별 retry policy 세분화
- heartbeat
- workflow-level failure classification
- compensation
- out-of-order signal 강한 차단
- `PROJECT_FAILED` 전이 자동화
- 완료 후 workflow 종료 정책 정리

따라서 이 문서는 “production-ready 완성형 명세”가 아니라 “현재 동작 계약 + 남은 보강 포인트” 문서다.

## 12. MVP에서 꼭 지킬 것

1. signal 이름과 payload는 현재 코드와 맞춰 유지한다.
2. `BriefVersion` 승인 없이 generation을 시작하지 않는다.
3. workflow history가 아니라 projection을 UI 기준 조회 경로로 유지한다.
4. `studio` Celery 파이프라인과 큐 이름을 여기 문서에 섞지 않는다.
5. planning 내부 canonical schema와 workflow boundary payload의 키 표기를 혼동하지 않는다.
6. benchmark URL의 기준 제출 기록을 workflow start input이 아니라 `submitBenchmark` + `benchmark_submissions` 축으로 유지한다.

## 13. 다음 작업

현재 우선순위는 아래다.

1. benchmark -> planning -> generation 경로의 실패 처리 보강
2. retry / timeout / heartbeat 정책을 실제 코드에 반영
3. workflow와 API 상태 전이 책임을 더 명확히 정리
4. `agent-test.html` 기준 E2E 검증 안정화
