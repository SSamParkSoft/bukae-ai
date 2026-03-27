# BUKAE `Project` 개발 작업 규칙

## 1. 문서 상태

- 기준일: `2026-03-26`
- 범위: `bukae-ai`의 `project` 경로
- 목적: 현재 기능 개발과 문서 갱신의 공통 원칙 고정

## 2. 현재 작업 범위

이번 문서 정리와 기능 고도화의 기준 범위는 `Project` 플로우다.

포함:

- benchmark
- reference selection
- category / intake
- planning
- brief
- generation
- Temporal 기반 `project` workflow

제외:

- `studio` API
- `bukae-backend/worker` Celery 기반 `studio` 파이프라인
- `test-studio.html`
- `agent-test.html` 개편 작업

중요:

- `agent-test`는 나중에 붙일 예정인 QA surface다.
- 현재 기능 완료 기준은 `API + projection + automated test + fixture/manual QA path`를 우선한다.

## 3. 우선순위 원칙

1. `reference selection -> planning -> guide/script generation` 품질을 가장 먼저 끌어올린다.
2. `project`와 `studio`를 절대 섞지 않는다.
3. 설계 문서보다 현재 코드 사실을 우선한다.
4. 문서는 미래형 설명보다 “지금 구현된 것 / 남은 것”을 더 명확히 적는다.
5. 새 기능은 legacy RabbitMQ / Celery 경로 위에 얹지 않는다.

## 4. 구현 전 확인 규칙

작업 전에는 아래를 먼저 확인한다.

1. 변경 대상이 `project`인지 `studio`인지
2. API / DB / workflow / planner contract 중 무엇이 바뀌는지
3. projection과 response payload가 함께 갱신되어야 하는지
4. GPU가 필요한 작업인지, `fixture://...`로 대체 가능한지
5. benchmark URL, brief 승인 상태, artifact metadata처럼 canonical ownership이 어디인지

## 5. 코드 변경 규칙

1. `project` 플로우의 durable execution 기준은 Temporal 경로다.
2. 다만 현재 기본 설정에 Temporal disabled fallback이 있으므로, 문서에는 이 사실을 숨기지 않는다.
3. 승인 전 generation 금지, 상태 전이 검증, 입력 validation은 항상 유지한다.
4. planner canonical schema는 `snake_case`, workflow / API / persistence boundary는 `camelCase`로 정리한다.
5. planning / generation 품질 개선 시에는 reviewer/critic 결과가 다음 단계로 어떻게 carry over 되는지 같이 기록한다.

## 6. QA 규칙

현재 우선 검증 경로는 아래다.

1. Python / Java 자동화 테스트
2. `fixture://product-hook-proof-fastcut`
3. `fixture://testimonial-demo-cta`
4. `fixture://talking-head-problem-solution`
5. 실제 benchmark URL 수동 검증

현재는 아래 항목을 최소 QA 기준으로 본다.

1. benchmark -> planning -> brief -> generation 흐름이 projection/API 기준으로 끊기지 않는가
2. planning이 `planningArtifacts`를 정상 생성하는가
3. generation 결과에 `generation_quality_review`, `variant_bundle`, `script_payload`, `generation_scorecard`가 남는가
4. revision 시 최신 generation feedback이 planning으로 다시 들어가는가
5. `PRODUCT_PROMOTION` intake의 `missing_fields`, `input_quality`가 일관되게 계산되는가

주의:

- `agent-test.html`은 현재 기능 완료의 필수 게이트가 아니다.
- GPU 없는 로컬 환경에서는 fixture benchmark 경로를 기본 QA 경로로 본다.

## 7. 문서 갱신 규칙

작업이 끝나면 관련 문서에 아래를 반드시 반영한다.

1. 구현 완료 여부
2. 남은 작업 우선순위
3. 테스트 또는 검증 근거
4. 새 canonical field / payload / queue / table 변화

변경 후 우선 확인 문서는 아래 순서다.

1. [PROJECT_SERVICE_ONBOARDING.md](/Users/sehyeon/bukae/bukae-ai/PROJECT_SERVICE_ONBOARDING.md)
2. [PLATFORM_REDESIGN_ARCHITECTURE.md](/Users/sehyeon/bukae/bukae-ai/PLATFORM_REDESIGN_ARCHITECTURE.md)
3. [TEMPORAL_WORKFLOW_SPEC.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_WORKFLOW_SPEC.md)
4. [PROJECT_DATABASE_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PROJECT_DATABASE_SCHEMA_SPEC.md)
5. [PLANNING_AGENT_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PLANNING_AGENT_SCHEMA_SPEC.md)
6. [FUNCTIONAL_ADVANCEMENT_PLAN.md](/Users/sehyeon/bukae/bukae-ai/FUNCTIONAL_ADVANCEMENT_PLAN.md)
7. [PLANNING_ENGINE_UPGRADE_LOG.md](/Users/sehyeon/bukae/bukae-ai/PLANNING_ENGINE_UPGRADE_LOG.md)
8. [INSTAGRAM_COOKIES_GUIDE.md](/Users/sehyeon/bukae/bukae-ai/INSTAGRAM_COOKIES_GUIDE.md)

## 8. 최종 원칙

현재 단계의 정답은 아래다.

1. 기능을 먼저 완성하고, 문서는 그 결과를 정확히 따라간다.
2. planner와 generation의 품질 관련 근거 데이터를 끝까지 보존한다.
3. `agent-test`는 기능이 충분히 닫힌 뒤 붙인다.
4. 중복 문서는 줄이고, 남은 문서는 역할을 하나씩만 가진다.
