# BUKAE AI

`bukae-ai`는 현재 두 개의 실행 경계를 함께 포함한다.

1. `project`
   - Spring API + Temporal + Python worker 기반의 새 제작 플로우
   - benchmark / planning / brief / generation 품질 고도화 대상
2. `studio`
   - RabbitMQ 기반 레거시 source / analysis / agent runtime
   - 현재 운영 중인 별도 bounded context

중요:

- 지금 이 저장소에서 문서와 기능 고도화의 기준 범위는 `project`다.
- `studio` 경로는 명시적 요청 없이는 구조 변경 대상이 아니다.

## 현재 상태 요약

기준일: `2026-03-26`

현재 `project` 플로우는 아래까지 구현돼 있다.

1. benchmark 분석 vertical slice
2. reference selection 기반 `planningArtifacts` 생성
3. LLM multi-step planning chain + critic / repair loop
4. planning execution polish metadata 생성
5. brief 승인 게이트
6. guide / script generation
7. generation polish + reviewer / repair loop + variant branching
8. generation feedback -> planning revision closed-loop
9. fixture benchmark 기반 GPU 없는 반복 QA
10. `PRODUCT_PROMOTION` intake completeness 계산

아직 남은 핵심 작업은 아래다.

1. planning / generation QA payload UI 노출
2. category 확장
3. GPU 서버 통합 QA
4. prompt 튜닝과 평가셋 정리
5. storage / Temporal 운영 hardening
6. `agent-test` 통합

## 먼저 읽을 문서

1. [PROJECT_SERVICE_ONBOARDING.md](/Users/sehyeon/bukae/bukae-ai/PROJECT_SERVICE_ONBOARDING.md)
   - 전체 플로우, 현재 구현 수준, 런타임 제약
2. [PLATFORM_REDESIGN_ARCHITECTURE.md](/Users/sehyeon/bukae/bukae-ai/PLATFORM_REDESIGN_ARCHITECTURE.md)
   - 경계, ownership, 상위 아키텍처
3. [TEMPORAL_WORKFLOW_SPEC.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_WORKFLOW_SPEC.md)
   - start / signal / activity / queue 계약
4. [PROJECT_DATABASE_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PROJECT_DATABASE_SCHEMA_SPEC.md)
   - write model / projection / artifact ownership
5. [PLANNING_AGENT_SCHEMA_SPEC.md](/Users/sehyeon/bukae/bukae-ai/PLANNING_AGENT_SCHEMA_SPEC.md)
   - planner canonical schema와 runtime extension 경계
6. [FUNCTIONAL_ADVANCEMENT_PLAN.md](/Users/sehyeon/bukae/bukae-ai/FUNCTIONAL_ADVANCEMENT_PLAN.md)
   - 남은 작업 우선순위
7. [PLANNING_ENGINE_UPGRADE_LOG.md](/Users/sehyeon/bukae/bukae-ai/PLANNING_ENGINE_UPGRADE_LOG.md)
   - 구현/검증 변경 이력
8. [DEVELOPMENT_WORKING_RULES.md](/Users/sehyeon/bukae/bukae-ai/DEVELOPMENT_WORKING_RULES.md)
   - 작업 규칙과 문서 갱신 기준
9. [INSTAGRAM_COOKIES_GUIDE.md](/Users/sehyeon/bukae/bukae-ai/INSTAGRAM_COOKIES_GUIDE.md)
   - 인스타그램 다운로드 차단 대응

정리하면서 제거한 문서:

- `AGENT_TEST_PAGE_REDESIGN_SPEC.md`
- `TEMPORAL_PYTHON_WORKER_IMPLEMENTATION_PLAN.md`

둘 다 별도 독립 문서로 유지할 가치보다 중복이 더 커져서, 현재 기준은 상위 문서와 계획서로 통합했다.

## 디렉터리 요약

- `src/platform`
  - `ProjectWorkflow`, activity, runtime logic, LLM engine
- `src/agent`
  - planning schema, prompt, LLM client
- `src/pipeline`
  - benchmark 다운로드 / 분석 파이프라인
- `src/worker`
  - `studio` 레거시 worker entrypoint
- `tests`
  - Python 회귀 테스트

## 실행

작업 디렉터리: `bukae-ai`

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Temporal worker:

```bash
./scripts/run_temporal_worker.sh
```

Python 테스트:

```bash
./venv/bin/python -m unittest discover -s tests
```

## 현재 QA 메모

- GPU가 없는 로컬 환경에서는 `fixture://product-hook-proof-fastcut`, `fixture://testimonial-demo-cta`, `fixture://talking-head-problem-solution`를 사용한다.
- `agent-test`는 나중에 붙일 QA surface다. 현재 기능 완료 기준은 API / projection / automated test / fixture QA다.
- 실제 benchmark 다운로드가 필요하면 [INSTAGRAM_COOKIES_GUIDE.md](/Users/sehyeon/bukae/bukae-ai/INSTAGRAM_COOKIES_GUIDE.md)와 시스템 바이너리 의존성(`ffmpeg`, `yt-dlp`, `gallery-dl`)을 먼저 확인한다.
