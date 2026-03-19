# BUKAE Temporal Python Worker 구현 체크리스트

## 1. 문서 목적

이 문서는 `Project` MVP를 끝까지 동작시키기 위해 남은 Temporal / Python worker 작업을 체크리스트 형태로 정리한다.

이 문서는 아키텍처 설명 문서가 아니다.
상위 기준은 [PLATFORM_REDESIGN_ARCHITECTURE.md](/Users/sehyeon/bukae/bukae-ai/PLATFORM_REDESIGN_ARCHITECTURE.md)를 따른다.

## 2. 고정 전제

현재 구현 전제는 아래로 고정한다.

- Spring API는 Temporal client 역할을 맡는다.
- Spring API는 `project-persistence` task queue를 소비하는 persistence worker를 함께 가진다.
- `bukae-ai` Python runtime은 `ProjectWorkflow`와 AI activity 실행을 맡는다.
- worker와 backend 사이 데이터 교환은 Temporal payload로만 수행한다.
- Planning Agent canonical 계약은 `snake_case`, workflow boundary payload는 현재 코드 기준 `camelCase`로 본다.

## 3. 이번 문서 범위

포함:

- `project` Temporal workflow
- Python benchmark / planning / generation activity
- Spring persistence activity 연계

제외:

- `studio` API
- `bukae-backend/worker` Celery 파이프라인
- `studio` 전용 MQ topology

즉, `studio`는 이번 구현 정리 대상이 아니다.

## 4. 현재 코드 기준 완료된 것

### 4.1 Spring 쪽

- [완료] `TemporalWorkflowGateway` 추가
- [완료] 프로젝트 생성 시 workflow start 연결
- [완료] user action별 signal 발행 경로 추가
- [완료] `Project.active_workflow_id`, `active_run_id` 저장
- [완료] `ProjectTemporalActivities`와 persistence worker 추가

### 4.2 Python 쪽

- [완료] `src/platform/temporal_worker.py` 추가
- [완료] `src/platform/workflows/project_workflow.py` 추가
- [완료] benchmark / planning / generation activity entrypoint 추가
- [완료] benchmark activity가 실제 분석 파이프라인을 재사용하도록 연결
- [완료] planning activity가 planning schema bridge payload를 생성하도록 연결
- [완료] planning schema bridge가 내부 `snake_case` 의미 계약을 boundary payload로 변환하도록 연결
- [완료] generation activity가 guide / script 생성 및 validation을 수행하도록 연결

### 4.3 경계 정리

- [완료] Python worker -> Spring direct HTTP callback 제거
- [완료] context fetch / persistence를 Spring persistence activity로 이동
- [완료] `project` 전용 legacy interview consumer 제거

## 5. 현재 MVP에서 남은 핵심 작업

### 5.1 실행 안정성

- [진행 중] activity retry 정책 구체화
- [진행 중] 긴 benchmark / generation activity timeout 상향 및 heartbeat 설계
- [예정] workflow-level failure classification
- [예정] 실패 시 project / projection 에러 반영 일관화

### 5.2 상태 일관성

- [진행 중] API 레이어 선반영 상태와 workflow 후속 반영 관계 문서화
- [예정] workflow start / signal과 DB 변경 사이 더 안전한 dispatch 구조 검토
- [예정] out-of-order signal 방어 강화
- [완료] planning refresh API와 내부 `submitPlanningMessage(refresh_request)` 수렴 규칙 문서화
- [완료] benchmark URL canonical ownership을 `benchmark_submissions` 기준으로 문서화

### 5.3 planning / generation 품질

- [진행 중] planning result와 brief version 매핑 안정화
- [예정] generation reviewer loop
- [예정] similarity / policy review 고도화

### 5.4 저장 구조

- [진행 중] generation artifact의 object storage publication 정리
- [예정] benchmark 파생 artifact 저장 위치 정리

## 6. 현재 task queue 구조

고정:

- `project-lifecycle`
  - Python worker 소비
  - `ProjectWorkflow`와 AI activity 실행

- `project-persistence`
  - Spring persistence worker 소비
  - context fetch / result persistence

현재 MVP에서는 이 2-queue 구조를 유지한다.
지금 단계에서는 queue 세분화보다 경계 명확화가 더 중요하다.

## 7. 현재 구현상의 주의점

1. Temporal disabled fallback이 존재한다.
2. workflow 구현은 최소 vertical slice 수준이다.
3. benchmark / planning / generation은 동작 경로가 들어와 있지만, production-hardening은 아직 끝나지 않았다.
4. 문서에 “완전한 production runtime”처럼 쓰면 안 된다.
5. planning canonical schema와 transport payload는 의미는 같아도 키 표기가 다를 수 있다.

## 8. E2E 완료 기준

아래가 `Project` MVP의 최소 완료 기준이다.

1. 프로젝트 생성
2. benchmark 제출
3. benchmark 분석 완료
4. reference selection
5. category / intake 제출
6. planning 결과 조회
7. brief 승인
8. generation 요청
9. guide / script 결과 확인

이 전 과정이 [agent-test.html](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test.html)에서 검증 가능해야 한다.

## 9. 지금 당장 우선순위

현재 우선순위는 아래 순서가 맞다.

1. Temporal 경로가 실제로 끊기지 않게 유지
2. benchmark -> planning -> generation 최소 vertical slice 안정화
3. 실패 시 상태 반영과 로그 개선
4. artifact 저장 구조 정리
5. 그 다음에 production-hardening 항목 확장

## 10. 이번 단계에서 하지 않을 것

- `studio` Celery worker 제거
- `studio` MQ topology 변경
- `project`와 `studio` 통합
- child workflow 대규모 분해
- generation 그래프 전면 재설계

## 11. 최종 메모

현재 이 문서의 핵심은 단순하다.

- `Project` MVP를 끝까지 돌아가게 만든다.
- `studio`는 건드리지 않는다.
- Temporal 경계를 더 명확히 하고, 실패 처리와 저장 구조를 먼저 다듬는다.
