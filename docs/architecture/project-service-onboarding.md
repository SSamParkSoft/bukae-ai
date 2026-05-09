# BUKAE `Project` 서비스 온보딩

## 1. 문서 상태

- 기준일: `2026-04-01`
- 역할: `project` 플로우를 가장 먼저 이해시키는 입구 문서

## 2. 서비스 한 줄 정의

BUKAE `Project`는 레퍼런스 숏폼 benchmark를 분석해 바이럴 구조와 근거를 추출하고, 이를 사용자 제품 정보와 촬영 조건으로 치환해 `planning -> brief -> guide + script`를 만드는 제작 시스템이다.

핵심은 “원본을 복제”하는 것이 아니라 “원본의 작동 원리와 설득 구조를 사용자 상황으로 다시 쓰는 것”이다.

## 3. 가장 먼저 고정할 경계

`bukae-ai`에는 두 개의 런타임 경계가 있다.

### `project`

- Spring API + Temporal + Python worker 기반 새 플로우
- benchmark / planning / generation 기능 고도화 대상

현재 문서와 작업의 기준 범위는 항상 `project`다.

### 운영 경계 메모

- 현재 GPU 서버 운영 컨트롤은 `scripts/manage_temporal_server.sh`, `scripts/manage_temporal_worker.sh`, `scripts/tail_temporal_stack.sh`만 사용한다.
- 즉, 운영자가 직접 다루는 런타임은 Temporal dev server와 `src.platform.temporal_worker`다.
- `api-server`의 `project` 서비스는 Temporal gateway와 persistence activity worker로 닫혀 있고 RabbitMQ를 쓰지 않는다.
- `api-server`의 `studio` RabbitMQ는 `bukae-backend/worker`와 연결되는 별도 런타임이다.
- RabbitMQ 기반 `src/worker/main.py`, `src/worker/analysis_worker.py`, `src.agent.workflow` 계열은 현재 `project` 운영 경로와 분리된 레거시로 판단했고 1차 제거를 완료했다.
- 기존 `src/agent/legacy_nodes/*`는 active runtime 경로에 없어서 제거했다.
- planning 결과 payload 조립은 이제 `src/platform/planning/planning_state_payload*.py` 계층이 맡는다.
- `src/pipeline` 기반 legacy media pipeline은 active runtime에서 제거했다. 현재 benchmark breakdown은 Gemini direct 결과를 `src/platform/benchmark/normalizers/gemini_frontend_analysis.py`가 프론트/기획용 payload로 정규화한다.

## 4. 현재 제품 프로세스

현재 기준 상위 플로우는 아래다.

1. `Project` 생성
2. benchmark URL 제출
3. benchmark 분석
4. category 선택
5. intake 제출
6. planning
7. brief review / approval
8. generation
9. 결과 조회 / revision loop

각 단계의 의미는 아래처럼 보면 된다.

- benchmark
  - 영상 메타가 아니라 `hook / structure / proof / CTA / risk`를 추출한다.
- intake
  - 제품 facts와 촬영 조건을 구조화해 planning 입력 품질을 만든다.
- planning
  - benchmark 구조와 사용자 상황을 결합해 `planningArtifacts`와 brief 초안을 만든다.
- brief
  - generation의 유일한 계약서다.
- generation
  - guide / script를 만들고 polish -> reviewer loop와 variant scorecard를 남긴다.
- revision loop
  - 최신 generation feedback을 다시 planning 입력으로 되먹인다.

## 5. 현재 구현 상태

### 강하게 구현된 부분

1. benchmark 제출 / 분석 vertical slice
2. `planningArtifacts` 저장 / 조회
3. multi-step planning LLM pipeline
4. planning critic bundle + repair loop
5. planning execution polish metadata
6. brief 승인 게이트
7. generation polish + reviewer loop
8. variant branching과 대표안 선택
9. generation feedback 기반 planning revision carryover
10. fixture benchmark 기반 로컬 QA
11. `PRODUCT_PROMOTION` intake completeness 계산
12. category profile baseline 확장
13. generation QA payload direct surface
14. artifact publication helper / preview policy
15. `evaluationTrace` 기반 benchmark / planning / generation 품질 trace
16. persistence payload / storage contract의 evaluation trace 연결
17. workflow failure classification / retry support
18. workflow step helper 분리와 step-level 테스트
19. `planning_state_payload.py` 다중 모듈 분리
20. `runtime_entrypoints.py` facade 수준 분리

### 아직 얇은 부분

1. benchmark 후 category / intake 연결 UX 정교화
2. GPU 서버 실데이터 평가
3. Temporal 운영 hardening의 마지막 마감
4. 앱 레벨 로그/관측성 정리
5. QA payload의 실제 UI 시각화 마감
6. historical 문서 정리와 active 경로 기준 관측성 보강

### 지금 상태를 한 문장으로 요약하면

`benchmark -> planning -> brief -> generation` 세로 흐름은 이미 존재하고, 지금은 planner와 generation의 품질을 계속 끌어올리는 단계다.

## 6. 현재 planning / generation 품질 방향

현재 시스템의 승부처는 `benchmark -> planning -> guide/script generation`이다.

이미 반영된 방향:

1. planner가 `reference_dimension_cards`, `selection_policy`, `winning_angle`, `evidence_pack`, `storyboard_rewrite_plan`, `filming_guide_blueprint`, `script_blueprint`, `quality_scores`, `approval_blockers`를 만든다.
2. planning LLM chain은 `reference forensics -> selection policy -> angle explorer -> angle judge -> blueprint -> critic -> repair -> execution polish` 순서로 동작한다.
3. generation은 planning blueprint를 바탕으로 deterministic draft를 만든 뒤 polish -> reviewer / repair loop를 태우고 `generation_quality_review`, `variant_bundle`, `script_payload`, `generation_scorecard`, `qaSurface`를 남긴다.
4. revision 단계에서는 최신 generation reviewer 결과와 variant scorecard가 planning 입력으로 다시 들어간다.
5. benchmark / planning / generation 응답은 `evaluationTrace`를 같이 내보내고 persistence / artifact에서도 같은 trace를 이어받는다.

즉, generation은 점점 “창작 단계”보다 “planning blueprint를 신뢰성 있게 렌더하는 단계”에 가까워지고 있다.

## 7. 런타임 구조

### Spring API

- command / query API
- validation
- Temporal workflow start / signal 호출
- projection 조회
- persistence activity worker

### Temporal

- `ProjectWorkflow` durable execution
- signal 기반 단계 재개
- activity 경계 제공
- failure classification / retry support / workflow step helper 적용

### Python worker (`bukae-ai`)

- benchmark / planning / generation AI activity 실행
- planning / generation LLM chain 실행
- guide / script 렌더
- facade runtime에서 benchmark / planning bridge / generation runtime 모듈을 조합

### Postgres

- write model, projection, artifact metadata 저장

## 8. 현재 실행 제약

### Temporal

1. 기본값은 `TEMPORAL_ENABLED=false`다.
2. 실제 full async 흐름을 보려면 Spring / Python 양쪽에서 Temporal을 켜야 한다.

### Benchmark 분석 의존성

1. benchmark 분석은 Gemini direct video analysis를 사용한다.
2. `bukae-ai` benchmark worker는 미디어 다운로드, ffmpeg 전처리, Ray/GPU actor를 요구하지 않는다.
3. Gemini API를 사용할 수 없는 로컬 환경에서는 fixture benchmark 경로를 우선 사용한다.

### 로컬 대체 경로

현재 허용 fixture는 아래 세 개다.

1. `fixture://product-hook-proof-fastcut`
2. `fixture://testimonial-demo-cta`
3. `fixture://talking-head-problem-solution`

이 경로를 통해 GPU 없이도 `benchmark -> planning -> generation` 품질 개발을 계속할 수 있다.

## 9. 현재 문서 읽기 순서

1. [docs/architecture/system-overview.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/system-overview.md)
2. [docs/architecture/workflow-lifecycle.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/workflow-lifecycle.md)
3. [docs/architecture/temporal-workflow-spec.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/temporal-workflow-spec.md)
4. [docs/architecture/project-database-schema.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/project-database-schema.md)
5. [docs/architecture/planning-agent-schema.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/planning-agent-schema.md)
6. [PLANNING_ENGINE_UPGRADE_LOG.md](/Users/sehyeon/bukae/bukae-ai/docs/archive/PLANNING_ENGINE_UPGRADE_LOG.md)

## 10. 지금 당장 기억할 것

1. `project`가 주 대상이다.
2. 최종 산출물은 `guide + script`다.
3. planner 품질이 generation 품질의 대부분을 결정한다.
4. 로컬 QA는 fixture benchmark 중심으로 돈다.
5. `agent-test`는 기능이 더 닫힌 뒤 붙일 예정이며 현재 필수 게이트가 아니다.
