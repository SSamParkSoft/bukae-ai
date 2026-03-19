# BUKAE MVP 개발 작업 규칙

## 1. 이 문서의 목적

이 문서는 현재 BUKAE의 MVP 개발 단계에서 팀이 공통으로 따라야 하는 최소 작업 규칙을 정리한다.

목표는 단순하다.

- 기능이 실제로 끝까지 동작하게 만든다.
- 문서와 코드의 기준점을 헷갈리지 않게 유지한다.
- `project` 플로우와 `studio` 플로우를 섞지 않는다.

## 2. 현재 작업 범위

현재 문서와 구현 정리의 기준 범위는 `Project` 플로우다.

포함:

- benchmark
- reference selection
- intake
- planning
- brief
- generation
- Temporal 기반 `project` workflow
- [agent-test.html](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test.html)

제외:

- `bukae-backend/worker`의 Celery 기반 `studio` 영상 생성/편집 파이프라인
- `studio` API / `StudioJob`
- `test-studio.html`

즉, `studio`는 별도 bounded context로 보고 이번 MVP 문서 정리/제거 대상에서 제외한다.

## 3. 우선순위 원칙

1. 현재 MVP에서는 “기능이 실제로 동작하는가”를 최우선으로 둔다.
2. 문서는 기능 개발을 막기 위한 문서가 아니라, 현재 기준을 고정하기 위한 문서여야 한다.
3. 큰 방향 변경보다 현재 코드가 어떤 상태인지 정확히 적는 것을 우선한다.
4. 미래형 설계보다 현재 구현된 계약과 남은 작업을 먼저 적는다.

## 4. 문서 작성 원칙

1. 문서마다 역할을 하나로 고정한다.
2. 한 문서 안에 목표 아키텍처, 현재 구현 상태, 구현 계획을 섞지 않는다.
3. 중복 설명은 한 문서에만 남기고 나머지는 링크 또는 짧은 참조만 남긴다.
4. “향후 이상적인 구조”를 적을 때는 반드시 “현재 미구현”임을 함께 적는다.
5. 현재 코드와 다른 내용이 있으면 문서를 코드 기준으로 즉시 수정한다.
6. 같은 의미 계약이더라도 레이어별 키 표기가 다르면 canonical 표현과 transport 표현을 구분해 적는다.
7. 외부 API와 내부 workflow signal 이름이 다를 수 있으면 매핑 규칙을 반드시 문서에 남긴다.

## 5. 구현 전 확인 규칙

작업 전에는 아래를 확인한다.

1. 변경 대상이 `project`인지 `studio`인지
2. `studio`라면 이번 문서 정리 범위에서 제외되는지
3. API 계약, DB 계약, workflow 계약 중 무엇이 바뀌는지
4. [agent-test.html](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test.html)에서 검증 가능한지
5. benchmark URL 같은 중복 필드가 있을 때 canonical ownership이 어디인지

## 6. 코드 변경 규칙

1. `project` 플로우의 새 기능은 legacy RabbitMQ snapshot/runtime 위에 추가하지 않는다.
2. `project` 플로우의 실행 보장은 Temporal 경로 기준으로 정리한다.
3. `studio` Celery 파이프라인은 명시적 요청 없이는 수정하지 않는다.
4. 승인 없는 생성 금지, 상태 전이 차단, 입력 validation은 항상 유지한다.
5. 임시 구현이면 주석과 문서에 임시라고 남긴다.

## 7. 상태 동기화 규칙

1. API가 상태를 먼저 바꾸고 Temporal signal을 보내는 현재 구조는 문서에 그대로 적는다.
2. 실제로 outbox/after-commit 구조가 없으면 있는 것처럼 쓰지 않는다.
3. Temporal이 비활성화될 수 있는 현재 fallback도 문서에 숨기지 않는다.
4. Planning Agent canonical schema와 workflow boundary payload의 변환이 있으면 숨기지 않는다.

## 8. 로그와 주석 규칙

1. 운영 로그는 한글 기준으로 작성한다.
2. 식별자는 가능한 한 함께 남긴다.
   - `project_id`
   - `workflow_id`
   - `brief_version_id`
   - `generation_request_id`
3. 주석은 “왜 이런 경계를 뒀는지”를 설명할 때만 쓴다.
4. 민감정보, 토큰, 원문 입력 전체는 로그에 남기지 않는다.

## 9. 테스트 규칙

1. `project` 플로우의 새 기능은 [agent-test.html](/Users/sehyeon/bukae/bukae-backend/api-server/src/main/resources/static/agent-test.html)에서 끝까지 확인 가능해야 한다.
2. benchmark -> planning -> brief -> generation 흐름은 최소 수동 E2E 검증 경로를 유지해야 한다.
3. 아래 실패 케이스는 계속 살아 있어야 한다.
   - 잘못된 URL
   - 허용되지 않은 상태 전이
   - 승인 전 생성 시도
   - 필수 입력 누락

## 10. 문서 갱신 규칙

작업이 끝나면 관련 문서에 아래 중 하나를 남긴다.

- `[완료]`
- `[진행 중]`
- `[예정]`
- `[보류]`
- `[제외]`

중요한 것은 “멋진 문서”가 아니라 “현재 코드 기준으로 틀리지 않은 문서”다.

## 11. 문서 우선순위

현재 루트 문서의 우선순위는 아래와 같다.

1. [PLATFORM_REDESIGN_ARCHITECTURE.md](/Users/sehyeon/bukae/bukae-ai/PLATFORM_REDESIGN_ARCHITECTURE.md)
2. [TEMPORAL_WORKFLOW_SPEC.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_WORKFLOW_SPEC.md)
3. [PROJECT_DATABASE_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PROJECT_DATABASE_SCHEMA_SPEC.md)
4. [PLANNING_AGENT_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PLANNING_AGENT_SCHEMA_SPEC.md)
5. [AGENT_TEST_PAGE_REDESIGN_SPEC.md](/Users/sehyeon/bukae/bukae-ai/AGENT_TEST_PAGE_REDESIGN_SPEC.md)
6. [TEMPORAL_PYTHON_WORKER_IMPLEMENTATION_PLAN.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_PYTHON_WORKER_IMPLEMENTATION_PLAN.md)

## 12. 최종 원칙

현재 단계의 정답은 아래다.

1. `project` MVP 기능을 끝까지 동작시킨다.
2. `studio`와 `project`를 섞지 않는다.
3. 문서에는 현재 사실만 남긴다.
4. 중복 설명은 줄이고, 기준 문서를 분명히 한다.
