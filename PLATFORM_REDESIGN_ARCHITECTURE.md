# BUKAE `Project` 아키텍처 기준서

## 1. 문서 상태

- 기준일: `2026-03-26`
- 역할: `project` 플로우의 상위 경계와 ownership을 고정하는 문서

## 2. 현재 목표

현재 `Project` 아키텍처의 목표는 benchmark를 분석하고, reference selection과 intake를 바탕으로 전략적 brief를 만들고, 최종적으로 `guide + script`를 생성하는 파이프라인을 안정적으로 유지하는 것이다.

현재 단계에서 아키텍처의 핵심은 두 가지다.

1. `project`와 `studio`를 섞지 않는다.
2. planner와 generation의 품질 개선이 가능한 구조를 유지한다.

## 3. 확정된 실행 경계

### Spring API

책임:

- 인증 / 권한 확인
- `Project` command / query API
- validation
- Temporal workflow start / signal
- projection 조회
- persistence activity worker

비책임:

- benchmark / planning / generation AI 로직 직접 실행
- Python worker로 direct callback 강제

### Temporal

책임:

- `ProjectWorkflow` durable execution
- signal 기반 단계 재개
- activity 호출 경계

주의:

- 현재 코드에는 Temporal disabled fallback이 존재한다.
- 따라서 문서상 목표 아키텍처와 현재 실행 상태를 구분해서 이해해야 한다.

### Python worker (`bukae-ai`)

책임:

- benchmark / planning / generation activity 실행
- planning / generation LLM chain 실행
- guide / script 렌더
- generation QA payload 생성

핵심 파일:

- `src/platform/workflows/project_workflow.py`
- `src/platform/runtime_logic.py`
- `src/platform/planning_llm_engine.py`
- `src/platform/generation_llm_engine.py`

### Spring persistence worker

책임:

- benchmark / planning / generation context fetch
- 결과 persistence
- projection 갱신
- latest generation feedback를 planning context로 재조립

### Postgres

책임:

- write model source of truth
- projection / read model
- artifact metadata 보존

### Object storage

현재 상태:

- 목표 저장소 역할은 유지하지만, 일부 artifact는 아직 DB metadata + content payload 중심으로 보존된다.
- 따라서 storage publication은 아직 후속 작업이다.

## 4. 상위 데이터 흐름

1. Spring이 `Project`를 생성하고 workflow를 시작한다.
2. benchmark 제출 시 signal을 보내고 persistence worker가 context를 fetch한다.
3. Python worker가 benchmark를 분석하고 결과를 persistence worker에 돌려준다.
4. reference selection, intake, planning, brief, generation도 같은 패턴으로 이어진다.
5. generation 결과의 QA payload는 다시 다음 planning revision context로 들어간다.

현재 아키텍처의 중요한 특징은 `feedback closed loop`가 이미 생겼다는 점이다.

- planning -> generation으로 blueprint가 내려간다.
- generation reviewer -> planning revision으로 corrective signal이 다시 올라온다.

## 5. 핵심 ownership

1. benchmark URL canonical ownership: `benchmark_submissions`
2. 최신 benchmark snapshot: `projects.benchmark_url`
3. benchmark 분석 결과: `benchmark_analyses`
4. reference selection 저장: `reference_selections`
5. intake raw/normalized: `intake_submissions`
6. fact sheet: `product_fact_sheets`
7. planning projection: `planning_views`
8. 승인 계약서: `brief_versions`
9. generation 요청/산출물: `generation_requests`, `generated_artifacts`

## 6. 현재 아키텍처상 중요한 구현 포인트

### planning

현재 planning은 단순 bridge 단계를 넘어 아래 구조를 가진다.

1. reference forensics
2. selection policy
3. angle explorer
4. angle judge
5. blueprint builder
6. critic bundle
7. repair loop

결과는 `planningArtifacts`로 projection에 저장된다.

### generation

현재 generation은 아래 산출물을 남긴다.

1. `guide_content`
2. `script_content`
3. `generation_quality_review`
4. `variant_bundle`
5. `script_payload`
6. `generation_scorecard`
7. `delivery_strategy`

### revision

planning revision은 최신 generation artifact에서 아래를 다시 읽는다.

1. reviewer verdict
2. corrective actions
3. selected variant summary
4. variant scorecard
5. script payload preview

## 7. 현재 아키텍처상 남은 일

1. QA payload를 UI에서 더 잘 시각화하는 것
2. category를 `PRODUCT_PROMOTION` 밖으로 넓히는 것
3. GPU 서버에서 실 benchmark와 실제 LLM 호출로 품질 검증하는 것
4. storage publication과 artifact lifecycle을 정리하는 것
5. Temporal retry / heartbeat / failure classification을 더 다듬는 것

## 8. 지금 기준으로 하지 않을 것

1. `studio` Celery 파이프라인 구조 변경
2. `project`와 `studio` 통합
3. `agent-test`를 현재 기능 완료의 선행 게이트로 두는 것

## 9. 한 문장 결론

현재 아키텍처는 `benchmark -> planning -> generation` 품질 개선을 반복할 수 있는 구조까지는 닫혀 있고, 남은 일은 그 구조를 GPU 서버와 UI까지 확장하는 것이다.
