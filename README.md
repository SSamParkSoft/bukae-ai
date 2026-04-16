# BUKAE AI

`bukae-ai`는 현재 `project` 제작 플로우의 실행 경계를 중심으로 구성되어 있다.

- Spring API + Temporal + Python worker 기반의 새 제작 플로우
- benchmark / planning / brief / generation 품질 고도화 대상

## 현재 상태 요약

기준일: `2026-04-16`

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
11. category profile baseline 확장
12. generation QA payload direct surface
13. artifact manifest preview / publication policy
14. `evaluationTrace` 기반 planning / generation / benchmark 품질 trace
15. persistence payload / artifact storage contract에 evaluation trace 연결
16. `runtime_logic.py`, `planning_schema.py` 핵심 분리 완료
17. workflow step helper 분리와 step-level 테스트 추가
18. `evaluation_policy.py` 도입과 `evaluationPolicyVersion` / `evaluationSummary` trace 연결
19. planning / generation surface에 `evaluation_summary` direct payload 추가
20. `ProjectWorkflow` signal failure context 캡처와 planning signal helper 정리
21. legacy workflow state / interview support 분리 후 전체 레거시 orchestration 제거 완료
22. `evaluation_fixture_sets.py`로 fixture 기반 eval set 정의
23. GPU QA 직전 범위 전체 회귀 테스트 재통과
24. RabbitMQ source / analysis worker와 `src.agent.workflow` 기반 레거시 체인 제거 완료

GPU QA 직전까지 닫은 범위는 아래다.

1. `[완료]` prompt / eval baseline 정리
2. `[완료]` Temporal hardening 1차 마감
3. `[완료]` legacy `src/agent/workflow.py` state / interview support 축 분리
4. `[완료]` fixture 기반 eval set 코드화

현재 후속 작업 우선순위는 아래다.

1. `[최우선]` 실 benchmark 비교 로그 축적과 deep dive 품질 확인
2. `[진행 중]` active 경로 기준 관측성 보강
3. `[진행 중]` `agent-test` QA surface 정리
4. `[후속]` deep dive cache / timeout / citation hardening
5. `[보류]` shared GPU 부하 테스트와 운영 계측은 기능 개발 마감 후 진행

### 2026-04-16 현재 판정

| 영역 | 상태 | 메모 |
| --- | --- | --- |
| benchmark analysis advancement | 구현 대부분 완료 | FrameBank, OCR/YOLO/CLIP evidence, deep dive, shared GPU guardrail까지 반영됨 |
| shared GPU 운영 | 구조 검증 완료 / 운영 검증 진행 중 | reserve GPU 분리, topology check, lane pool inspection, 실 benchmark 1회 성공 확인 |
| Temporal benchmark E2E | 1차 통과 | API server 재기동 및 worker 설정 보정 후 실제 benchmark 완료 확인 |
| observability | 진행 중 | AI worker 완료 로그, persistence 로그, benchmark-analysis 조회 로그를 보강함 |
| agent-test QA surface | 진행 중 | Google login 진입, access token hydration, benchmark viewer 검증이 이어지는 상태 |
| planning / generation 상위 구조 | 안정 | closed-loop와 core trace/evaluation 축은 이미 닫혀 있음 |

### 지금 바로 봐야 할 문서

1. [docs/architecture/gpu-video-analysis-advancement-plan.md](/Users/sehyeon/bukae/bukae-ai/docs/architecture/gpu-video-analysis-advancement-plan.md)
   - 분석 고도화 구현 범위와 실서버 검증 잔여 항목
2. [GROUNDED_DEEP_DIVE_ANALYSIS_SPEC.md](/Users/sehyeon/bukae/bukae-ai/GROUNDED_DEEP_DIVE_ANALYSIS_SPEC.md)
   - deep dive 구현 상태와 hardening 잔여 항목
3. [PROJECT_SERVICE_ONBOARDING.md](/Users/sehyeon/bukae/bukae-ai/PROJECT_SERVICE_ONBOARDING.md)
   - 전체 workflow 운영 컨텍스트
4. [TEMPORAL_WORKFLOW_SPEC.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_WORKFLOW_SPEC.md)
   - signal / activity / persistence 계약
5. [FUNCTIONAL_ADVANCEMENT_PLAN.md](/Users/sehyeon/bukae/bukae-ai/FUNCTIONAL_ADVANCEMENT_PLAN.md)
   - 상위 기능 우선순위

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
7. [DEVELOPMENT_WORKING_RULES.md](/Users/sehyeon/bukae/bukae-ai/DEVELOPMENT_WORKING_RULES.md)
   - 작업 규칙과 문서 갱신 기준
8. [INSTAGRAM_COOKIES_GUIDE.md](/Users/sehyeon/bukae/bukae-ai/INSTAGRAM_COOKIES_GUIDE.md)
   - Instagram / YouTube 다운로드 인증 대응

참고 이력 문서:

- [PLANNING_ENGINE_UPGRADE_LOG.md](/Users/sehyeon/bukae/bukae-ai/docs/archive/PLANNING_ENGINE_UPGRADE_LOG.md)
- [PRODUCTION_QUALITY_UPGRADE_EXECUTION_REPORT.md](/Users/sehyeon/bukae/bukae-ai/docs/archive/PRODUCTION_QUALITY_UPGRADE_EXECUTION_REPORT.md)
- [2026-03-31_BUKAE_AI_REMAINING_7_TASKS_EXECUTION_PLAN.md](/Users/sehyeon/bukae/bukae-ai/docs/archive/2026-03-31_BUKAE_AI_REMAINING_7_TASKS_EXECUTION_PLAN.md)
- [LEGACY_REMOVAL_PLAN.md](/Users/sehyeon/bukae/bukae-ai/docs/archive/LEGACY_REMOVAL_PLAN.md)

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
  - worker entrypoint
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

- 현재 로컬 회귀 기준선:
  - `./venv/bin/python -m unittest discover -s tests`
  - 최근 회귀 기준은 `tests/` 전체 통과와 `skipped=3` 유지 여부를 우선 확인한다.
- GPU가 없는 로컬 환경에서는 `core-regression`, `planning-smoke` fixture set과 `fixture://product-hook-proof-fastcut`, `fixture://testimonial-demo-cta`, `fixture://talking-head-problem-solution`를 사용한다.
- `agent-test`는 여전히 QA surface이며 현재 기능 완료 기준은 API / projection / automated test / fixture QA다. 다만 analysis / intake 분리와 category-first 흐름 정리는 이미 진행됐다.
- 실제 benchmark 다운로드가 필요하면 [INSTAGRAM_COOKIES_GUIDE.md](/Users/sehyeon/bukae/bukae-ai/INSTAGRAM_COOKIES_GUIDE.md)와 시스템 바이너리 의존성(`ffmpeg`, `yt-dlp`, `gallery-dl`, `node`)을 먼저 확인한다.
- 레거시 제거 판단과 정리 순서는 [LEGACY_REMOVAL_PLAN.md](/Users/sehyeon/bukae/bukae-ai/docs/archive/LEGACY_REMOVAL_PLAN.md)에 기록한다.

## 현재 운영 메모

- GPU 서버 운영 컨트롤은 `scripts/manage_temporal_server.sh`, `scripts/manage_temporal_worker.sh`, `scripts/tail_temporal_stack.sh`만 사용한다.
- 현재 운영 런타임은 `scripts/run_temporal_worker.sh -> python -m src.platform.temporal_worker -> ProjectWorkflow` 경로다.
- `api-server`의 `project` 서비스는 RabbitMQ를 거치지 않고 Temporal gateway로 직접 `ProjectWorkflow`를 시작하고 signal을 보낸다.
- `api-server`의 `studio` RabbitMQ는 `bukae-backend/worker` 전용 경로이며 `bukae-ai`의 source/analysis worker와는 연결되지 않는다.
- `src/worker/main.py`, `src/worker/analysis_worker.py`, `scripts/run_source_worker.sh`, `scripts/run_analysis_worker.sh`, `src.agent.workflow` 계열은 1차 제거를 완료했다.
- `src/pipeline/benchmark_breakdown.py`는 `build_benchmark_breakdown()` helper만 남긴 benchmark support 모듈이다.
- Temporal helper script는 PID 파일 유실 시 실제 실행 중인 server/worker를 복구 감지하고, duplicate worker를 경고/정리할 수 있게 보강됐다.
- benchmark activity 응답은 `numpy.float32` 같은 값을 JSON-safe 타입으로 정규화한 뒤 Temporal payload로 반환한다.
- 관련 정리 순서는 [LEGACY_REMOVAL_PLAN.md](/Users/sehyeon/bukae/bukae-ai/docs/archive/LEGACY_REMOVAL_PLAN.md)를 기준으로 진행한다.

## 최근 완료 기록

- `[완료]` `src/platform/runtime_logic.py`를 benchmark / planning bridge / generation runtime으로 분리
- `[완료]` `src/agent/planning_schema.py`를 support / blueprints / strategy / interactions / briefing / assembler / runtime 모듈로 분리
- `[완료]` planning schema 모듈별 단위 테스트 추가
- `[완료]` `evaluationTrace`를 benchmark / planning / generation 응답과 persistence payload, artifact manifest까지 연결
- `[완료]` `evaluation_policy.py`를 추가하고 `evaluationPolicyVersion` / `evaluationSummary`를 trace와 surface에 연결
- `[완료]` failure classification, retry support, workflow step helper 테스트 추가
- `[완료]` `ProjectWorkflow` signal failure context와 planning signal helper 정리
- `[완료]` `src/platform/evaluation_fixture_sets.py`를 추가하고 fixture 기반 eval set을 코드로 선언
- `[완료]` RabbitMQ source / analysis worker와 `src.agent.workflow` 기반 레거시 체인 1차 제거
- `[완료]` `src/pipeline/benchmark_breakdown.py`로 benchmark breakdown helper를 분리하고 legacy 파일명을 정리
