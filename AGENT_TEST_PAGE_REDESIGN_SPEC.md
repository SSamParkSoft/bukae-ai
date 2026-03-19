# BUKAE `agent-test.html` MVP 검증 기준서

## 1. 문서 목적

이 문서는 [agent-test.html](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test.html)을 `Project` 플로우의 공식 MVP 검증 하네스로 유지하기 위한 기준을 정리한다.

이 문서의 질문은 하나다.

- `agent-test.html`이 현재 MVP에서 무엇을 반드시 검증할 수 있어야 하는가

## 2. 범위

포함:

- `Project` API
- benchmark -> planning -> brief -> generation 흐름
- request / response 확인
- 상태 전이 확인

제외:

- `studio` API
- `test-studio.html`
- 정식 프론트 디자인 시스템

## 3. 현재 위치

`agent-test.html`은 더 이상 임시 디버그 페이지가 아니다.

현재 역할:

- `Project` 플로우 수동 E2E 검증
- API 계약 검증
- projection 확인
- 실패 시나리오 확인

즉, MVP 완료 기준에는 이 페이지에서의 검증 가능 상태가 포함된다.

## 4. 반드시 지원해야 하는 플로우

현재 MVP에서 아래 흐름은 반드시 지원해야 한다.

1. 프로젝트 생성
2. benchmark URL 제출
3. 분석 상태 확인
4. 분석 결과 확인
5. reference selection 저장
6. category 선택
7. intake 제출
8. planning 조회 / 메시지 제출 / refresh
9. brief 조회 / 승인 / 수정 요청
10. generation 실행
11. generation 결과 확인

## 5. 화면의 최소 책임

### 5.1 프로젝트 헤더

반드시 보여야 하는 값:

- `project_id`
- project status
- current step
- active workflow id
- 마지막 동기화 시각

### 5.2 단계 패널

최소 단계:

1. 프로젝트 생성
2. benchmark
3. reference selection
4. category / intake
5. planning
6. brief
7. generation
8. result

### 5.3 메인 작업 패널

현재 선택한 단계의 입력 UI와 결과 UI를 보여줘야 한다.

### 5.4 상태 / 로그 패널

반드시 보여야 하는 것:

- 최근 API 호출
- request body
- response body
- status code
- 오류 메시지

### 5.5 하단 요약 패널

최소 탭:

- 프로젝트 요약
- benchmark 요약
- brief 요약
- generation 결과

## 6. 단계별 최소 검증 포인트

### 6.1 프로젝트 생성

검증:

- `POST /api/v1/projects`
- 초기 상태가 `CREATED`인지

### 6.2 benchmark 제출

검증:

- URL validation
- platform detection
- 분석 중 상태 전이

주의:

- 화면에서 최신 benchmark URL을 헤더나 요약에 보여줄 수는 있지만, 제출 이력의 기준은 `benchmark_submissions` 축이라고 본다.

### 6.3 분석 결과

검증:

- 훅 요약
- 편집 리듬
- 자막 / 나레이션 요약
- 참고 가능 요소
- 복제 위험 요소

중요:

- 이 화면은 단순 raw JSON이 아니라 “다음 단계 선택에 필요한 정보”를 보여줘야 한다.

### 6.4 reference selection

검증:

- 선택값 저장
- 이후 planning에 연결되는지

### 6.5 category / intake

검증:

- category 전환
- 필수값 validation
- fact sheet 기반 다음 단계 진입

### 6.6 planning

검증:

- `candidate_angles`
- `decision_cards`
- `clarifying_questions`
- planning message / refresh 반영
- `ready_for_approval` 여부

주의:

- 이 페이지가 보는 API 응답 키는 `camelCase`일 수 있지만, Planning Agent 내부 canonical 계약은 `snake_case`일 수 있다.
- 중요한 것은 같은 의미가 유지되는지이며, 페이지는 boundary payload 기준으로 검증한다.

### 6.7 brief

검증:

- brief 목록 / 상세 조회
- 승인 가능 상태 차단
- 수정 요청 반영

### 6.8 generation

검증:

- 승인된 brief만 generation 가능
- `generation_request_id` 생성
- 결과 artifact 조회 가능

## 7. API 매핑

현재 MVP에서 이 페이지가 사용하는 API는 아래를 기준으로 한다.

### 7.1 Project

- `POST /api/v1/projects`
- `GET /api/v1/projects/{projectId}`
- `GET /api/v1/projects/{projectId}/timeline`

### 7.2 Benchmark

- `POST /api/v1/projects/{projectId}/benchmark`
- `GET /api/v1/projects/{projectId}/benchmark-analysis`
- `POST /api/v1/projects/{projectId}/reference-selection`

### 7.3 Intake

- `POST /api/v1/projects/{projectId}/category`
- `POST /api/v1/projects/{projectId}/intake`
- `GET /api/v1/projects/{projectId}/intake`

### 7.4 Planning

- `GET /api/v1/projects/{projectId}/planning`
- `POST /api/v1/projects/{projectId}/planning/messages`
- `POST /api/v1/projects/{projectId}/planning/refresh-options`

매핑 규칙:

- `POST /planning/refresh-options`는 외부 API convenience route다.
- 내부 workflow 경계에서는 별도 refresh signal을 두지 않고 `submitPlanningMessage` + `messageType=refresh_request`로 수렴한다고 본다.

### 7.5 Brief

- `GET /api/v1/projects/{projectId}/briefs`
- `GET /api/v1/projects/{projectId}/briefs/{briefVersionId}`
- `POST /api/v1/projects/{projectId}/briefs/{briefVersionId}/approve`
- `POST /api/v1/projects/{projectId}/briefs/{briefVersionId}/revise`

### 7.6 Generation

- `POST /api/v1/projects/{projectId}/generations`
- `GET /api/v1/projects/{projectId}/generations/{generationRequestId}`

## 8. 상태 동기화 기준

현재 MVP에서는 아래 원칙만 지키면 된다.

1. 상태를 재조회할 수 있어야 한다.
2. 마지막 동기화 시각을 보여줘야 한다.
3. stale 상태를 사용자가 인지할 수 있어야 한다.
4. 수동 새로고침이 가능해야 한다.

SSE는 있으면 좋지만, MVP 완료 조건은 “실시간 스트리밍”보다 “상태를 확실히 확인 가능”에 둔다.

## 9. 실패 시나리오

최소 아래는 계속 검증 가능해야 한다.

1. 잘못된 URL 제출
2. benchmark 분석 미완료 상태에서 reference selection 시도
3. intake 필수값 누락
4. brief 승인 없이 generation 시도
5. generation 실패 후 상태 확인

## 10. 현재 구현 메모

현재 이 페이지는 이미 `Project` 플로우 중심 하네스로 바뀌어 있다.

따라서 이 문서의 목적은 “새 화면 설계 제안”이 아니라 “MVP 검증 기준 유지”다.

추가로 이 페이지는 아래를 함께 검증해야 한다.

- 외부 API route와 내부 workflow signal이 항상 1:1 이름 대응일 필요는 없다.
- benchmark 최신 표시 필드와 benchmark canonical submission 기록을 혼동하지 않는다.

## 11. 이번 MVP에서 하지 않을 것

- `studio` 테스트 기능 통합
- 멀티 프로젝트 관리 콘솔
- 복잡한 diff 비교기
- 정식 프론트 수준의 고급 UX polish

## 12. 완료 기준

`agent-test.html` MVP 완료 기준은 아래다.

1. `Project` 플로우 전 단계가 수동으로 끝까지 돈다.
2. 단계별 request / response를 확인할 수 있다.
3. planning / brief / generation 결과를 눈으로 확인할 수 있다.
4. 실패 시나리오를 최소한 수동 검증할 수 있다.
5. `studio`와 헷갈리지 않는 분리된 검증 화면으로 유지된다.
