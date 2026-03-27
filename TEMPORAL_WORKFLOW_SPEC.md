# BUKAE `ProjectWorkflow` 명세

## 1. 문서 상태

- 기준일: `2026-03-26`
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
- `NoopTemporalWorkflowGateway` fallback이 있으므로, 현재 코드가 항상 full async orchestration으로만 돈다고 가정하면 안 된다.

## 4. 식별자와 큐

- workflow name: `ProjectWorkflow`
- workflow id: `project-{project_id}`
- lifecycle queue: `project-lifecycle`
- persistence queue: `project-persistence`

## 5. Workflow start input

```json
{
  "projectId": "uuid",
  "userId": "uuid",
  "title": "string",
  "memo": "string | null",
  "testLabel": "string | null"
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
  "platformType": "YOUTUBE | INSTAGRAM | TIKTOK | FIXTURE",
  "requestedReferencePoints": ["hook_idea", "proof"]
}
```

현재 특이점:

- `fixture://...` benchmark가 정식 제출 경로에 포함돼 있다.
- 허용 fixture id는 backend validation이 맡는다.

### `submitReferenceSelection`

```json
{
  "projectId": "uuid",
  "referenceSelectionId": "uuid",
  "benchmarkAnalysisId": "uuid",
  "selectedDimensions": ["structure", "subtitle_style"],
  "selectionNotes": "..."
}
```

주의:

- signal은 최소 선택값만 운반한다.
- 더 깊은 selection semantics는 planning context 조립과 planner 쪽에서 해석한다.

### `selectCategory`

```json
{
  "projectId": "uuid",
  "category": "PRODUCT_PROMOTION"
}
```

### `submitIntake`

```json
{
  "projectId": "uuid",
  "intakeSubmissionId": "uuid",
  "category": "PRODUCT_PROMOTION",
  "normalizedPayload": {}
}
```

현재 특이점:

- 현재 지원 category는 실질적으로 `PRODUCT_PROMOTION` 하나다.
- completeness 관련 `missing_fields`, `input_quality` 계산은 backend normalization 단계가 맡는다.

### `submitPlanningMessage`

```json
{
  "projectId": "uuid",
  "planningSessionId": "uuid",
  "messageType": "free_text | refresh_request | revision_note",
  "message": "..."
}
```

현재 규칙:

- planning refresh는 별도 signal이 아니라 `refresh_request`로 수렴한다.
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
  "variantCount": 1
}
```

현재 특이점:

- generation 단계는 variant branching과 reviewer loop를 이미 사용한다.
- 대표 variant 선택 결과와 scorecard는 artifact payload로 저장된다.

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
- `handle_reference_selection`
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

나머지 activity는 상대적으로 얇거나 상태 전이 성격이 강하다.

## 9. 현재 workflow 의미 흐름

### benchmark

1. `submitBenchmark`
2. `fetchBenchmarkContext`
3. `handle_benchmark_submission`
4. `persistBenchmarkAnalysis`

### planning

1. `submitPlanningMessage` 또는 선행 단계 완료
2. `fetchPlanningContext`
3. `handle_planning_message`
4. `persistPlanningResult`

현재 planning context에는 아래가 포함될 수 있다.

- benchmark summary
- reference selection
- intake completeness
- latest brief
- latest generation feedback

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

## 10. 현재 남은 운영 작업

1. retry / timeout / heartbeat 정책 정교화
2. out-of-order signal 방어 보강
3. failure classification과 project status 반영 일관화
4. GPU 서버 기준 real benchmark E2E 검증

## 11. QA 메모

현재는 `agent-test`가 workflow 완료 기준 문서가 아니다.

실제 검증 우선순위:

1. Python / Java 테스트
2. fixture benchmark 기반 planning / generation QA
3. GPU 서버 실 benchmark 검증
