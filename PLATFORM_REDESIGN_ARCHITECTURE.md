# BUKAE MVP 아키텍처 기준서

## 1. 문서 목적

이 문서는 현재 BUKAE MVP 개발에서 가장 먼저 참고해야 하는 상위 기준 문서다.

이 문서가 답해야 하는 질문은 아래 세 가지다.

1. 지금 어떤 플로우를 만들고 있는가
2. 각 런타임과 저장소의 책임은 무엇인가
3. 이번 MVP에서 건드리지 말아야 하는 경계는 무엇인가

이 문서는 미래형 이상 아키텍처보다 현재 코드 기준의 확정 경계를 우선한다.

## 2. 현재 작업 범위

현재 MVP의 주 대상은 `Project` 플로우다.

포함:

- 프로젝트 생성
- benchmark 제출 / 분석
- reference selection
- category / intake
- planning
- brief approval / revision
- generation
- `agent-test.html` 기반 E2E 검증

제외:

- `studio` API
- `StudioJob`
- `bukae-backend/worker`의 Celery 기반 영상 생성/편집 파이프라인
- `test-studio.html`

즉, `studio`는 살아 있는 별도 bounded context이며, 이번 MVP 문서 정리/제거 대상이 아니다.

## 3. 현재 기준 한 줄 정의

`Project` 기반 숏폼 제작 플로우를 Spring API + Temporal + bukae-ai Python worker 조합으로 안정화하고, benchmark -> planning -> brief -> generation 흐름을 end-to-end로 검증 가능한 상태로 만드는 것이 현재 MVP 목표다.

## 4. 확정된 런타임 경계

### 4.1 Spring API

역할:

- 인증 / 권한 확인
- `Project` 관련 command / query API
- 입력 validation
- Temporal workflow start / signal 호출
- 외부 API payload를 내부 workflow signal payload로 매핑
- projection 조회
- Spring Temporal persistence activity worker 실행

비역할:

- benchmark / planning / generation AI 로직 직접 실행
- Python worker에 direct HTTP callback을 강제하는 경로

### 4.2 Temporal

역할:

- `ProjectWorkflow` 실행 보장
- signal 기반 재개
- 장기 실행 history 보존
- activity 실행 경계 제공

주의:

- 현재 문서상 목표는 production runtime이지만, 실제 코드에는 `Temporal disabled` fallback이 존재한다.
- 따라서 “현재 구현이 완전히 production-ready”라고 문서에 쓰면 안 된다.

### 4.3 `bukae-ai` Python runtime

역할:

- `ProjectWorkflow` 실행
- benchmark / planning / generation AI activity 실행
- 기존 Python 분석 / planning / generation 자산 재사용
- Planning Agent canonical 계약 생성 및 boundary payload 변환

현재 기준 주요 위치:

- `src/platform/workflows/`
- `src/platform/activities/`
- `src/platform/runtime_logic.py`

### 4.4 Spring persistence activity worker

역할:

- benchmark context fetch
- planning context fetch
- generation context fetch
- benchmark 결과 저장
- planning 결과 저장
- generation 결과 저장
- projection 갱신

### 4.5 Postgres

역할:

- 제품 상태의 source of truth
- `Project`, `BriefVersion`, `GenerationRequest` 등 write model 저장
- `project_views`, `planning_views` 등 read model 저장

원칙:

- Temporal history는 실행 이력이다.
- 제품 조회의 메인 source로 쓰지 않는다.
- benchmark URL의 canonical 제출 기록은 `benchmark_submissions`에 둔다.
- `projects.benchmark_url`은 최신 benchmark 표시를 위한 snapshot / convenience 필드로 본다.

### 4.6 Object Storage

MVP 목표 역할:

- benchmark 파생 아티팩트
- guide / script 등 생성 산출물

현재 구현 주의:

- 일부 generation 결과는 아직 DB artifact metadata에 직접 들어간다.
- 따라서 문서에는 “목표 저장소 구조”와 “현재 저장 방식”을 함께 적는다.

### 4.7 `studio` Celery 파이프라인

역할:

- 별도 `studio` bounded context의 실제 영상 생성/편집 job 처리

중요:

- `bukae-backend/worker`는 현재 운영 경로이며 수정/제거 대상이 아니다.
- `project` 문서와 섞어 쓰지 않는다.

### 4.8 계약 표현 규칙

현재 MVP 문서에서는 레이어별 계약 표현을 아래처럼 고정한다.

- Planning Agent 내부 canonical JSON 계약은 `snake_case`
- API / Temporal signal / persistence boundary payload는 현재 코드 기준 `camelCase`
- 둘 사이의 차이는 bridge / mapper가 흡수하며, 문서에는 이 매핑을 숨기지 않는다.

중요:

- “의미 계약이 같다”와 “직렬화 키가 완전히 같다”는 같은 말이 아니다.
- 문서가 레이어 간 payload 키를 섞어 쓰면 구현자가 잘못된 직렬화를 만들 가능성이 높다.

## 5. 현재 권장 배치

- Spring API = Temporal client + project API + persistence activity worker
- `bukae-ai` Python = Temporal workflow + AI activities
- Postgres = 제품 상태 / projection
- Temporal = durable execution
- `agent-test.html` = `Project` 플로우 공식 테스트 하네스

이 조합을 유지하는 이유는 단순하다.

1. AI 실행 자산이 Python에 이미 모여 있다.
2. `Project` API와 projection은 Spring 쪽에 이미 존재한다.
3. worker -> API direct HTTP callback 없이도 context/result를 교환할 수 있다.

추가로 이 배치는 아래 매핑을 전제로 한다.

- 외부 planning refresh API는 내부적으로 `submitPlanningMessage(messageType=refresh_request)`로 수렴한다.
- Planning Agent 출력의 `ready_for_approval`는 workflow / persistence 경계에서 `readyForApproval`로 변환될 수 있다.
- benchmark URL의 제출 이력은 `benchmark_submissions`가 기준이며, `projects.benchmark_url`은 최신 표시용 포인터 성격이다.

## 6. MVP 유저 플로우

유저가 체감해야 하는 상위 단계는 아래 4개면 충분하다.

1. benchmark 넣기
2. 분석 결과 확인하고 참고 요소 고르기
3. 제작 정보 입력하기
4. planning 확인 후 생성하기

내부적으로는 아래 순서를 따른다.

1. `Project` 생성
2. benchmark 제출
3. benchmark 분석
4. reference selection
5. category 선택
6. intake 제출
7. planning
8. brief review / approval
9. generation
10. result 확인

## 7. 핵심 제품 엔터티

현재 MVP 기준 핵심 엔터티는 아래다.

- `Project`
- `BenchmarkSubmission`
- `BenchmarkAnalysis`
- `ReferenceSelection`
- `IntakeSubmission`
- `ProductFactSheet`
- `PlanningSession`
- `PlanningMessage`
- `BriefVersion`
- `GenerationRequest`
- `GeneratedArtifact`

중요한 계약은 두 가지다.

1. `Project`가 제품 루트다.
2. 생성은 승인된 `BriefVersion`에서만 시작한다.

## 8. 현재 구현 상태 요약

### 8.1 반영된 것

- `Project` API와 주요 엔터티 / projection 테이블
- `ProjectWorkflow` start / signal gateway
- Spring persistence activity worker
- Python Temporal worker / workflow / activity 골격
- benchmark activity의 실제 분석 파이프라인 재사용
- planning 결과의 `BriefVersion` / projection 반영
- generation request / artifact 최소 흐름
- [agent-test.html](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test.html) 기반 새 플로우 검증 화면

### 8.2 아직 미완성인 것

- Temporal retry / heartbeat / failure classification 고도화
- workflow와 DB 변경 사이의 stronger atomicity 보강
- generation review loop / similarity review
- object storage 기반 artifact publication 정리
- production 운영 기준 observability / alerting 완성

### 8.3 문서상 주의할 점

- 현재 구현은 “목표 아키텍처로 가는 MVP 단계”다.
- 문서에 현재 상태를 쓸 때 “production-ready 완료”처럼 표현하지 않는다.

## 9. 이번 MVP에서 꼭 지킬 것

1. `studio`와 `project`를 섞지 않는다.
2. `Project`가 최상위 제품 단위다.
3. benchmark 결과는 유저가 보는 단계로 유지한다.
4. 구조화 가능한 값은 intake form으로 받는다.
5. Planning Agent는 기획 보조에 집중한다.
6. 승인된 `BriefVersion` 없이 generation을 시작하지 않는다.
7. UI는 workflow history가 아니라 projection을 읽는다.
8. `agent-test.html`에서 end-to-end 검증 가능해야 한다.

## 10. 이번 MVP에서 일부러 안 하는 것

- `studio` Celery 파이프라인 정리
- `studio`와 `project` 통합
- 모든 카테고리 지원
- planning을 긴 인터뷰형 챗봇으로 다시 확장
- generation 고급 review loop 완성
- 대규모 variant / 밈 / 트렌드 부스터 기능

## 11. 문서 역할 분담

이 문서는 상위 기준 문서다.

하위 문서 역할은 아래와 같다.

- [TEMPORAL_WORKFLOW_SPEC.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_WORKFLOW_SPEC.md)
  `ProjectWorkflow`의 실제 signal / activity / 상태 계약
- [PROJECT_DATABASE_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PROJECT_DATABASE_SCHEMA_SPEC.md)
  `Project` 플로우의 DB / projection 기준
- [PLANNING_AGENT_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PLANNING_AGENT_SCHEMA_SPEC.md)
  Planning Agent 입출력 계약
- [AGENT_TEST_PAGE_REDESIGN_SPEC.md](/Users/sehyeon/bukae/bukae-ai/AGENT_TEST_PAGE_REDESIGN_SPEC.md)
  MVP 검증 하네스 기준
- [TEMPORAL_PYTHON_WORKER_IMPLEMENTATION_PLAN.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_PYTHON_WORKER_IMPLEMENTATION_PLAN.md)
  남은 구현 작업 체크리스트
- [DEVELOPMENT_WORKING_RULES.md](/Users/sehyeon/bukae/bukae-ai/DEVELOPMENT_WORKING_RULES.md)
  MVP 개발 규칙

## 12. 다음 작업 기준

현재 아키텍처 기준에서 우선순위는 아래다.

1. benchmark -> planning -> brief -> generation이 실제로 끝까지 동작하게 유지
2. `agent-test.html` 기준 수동 E2E 검증 안정화
3. Temporal 경로의 실패 처리와 상태 동기화 보강
4. 문서와 현재 코드 상태를 계속 일치시킴

## 13. 최종 결론

현재 BUKAE MVP의 핵심은 “새로운 완벽한 플랫폼 설계”가 아니다.

현재 핵심은 아래다.

- `Project` 플로우를 기준 경계로 고정한다.
- `studio`는 별도 운영 경계로 남겨둔다.
- Spring / Temporal / Python 역할을 섞지 않는다.
- 문서에는 현재 구현과 맞는 사실만 남긴다.
- end-to-end로 실제로 돌아가는 흐름을 우선 완성한다.
