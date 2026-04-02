# BUKAE AI Legacy Removal Report

## 1. 문서 상태

- 기준일: `2026-04-01`
- 범위: `bukae-ai` 내부 RabbitMQ source / analysis worker와 `src.agent.workflow` 기반 구형 체인 제거 결과 정리

## 2. 현재 상태

2026-04-01 기준 1차 제거가 반영됐다.

이미 제거한 항목:

1. `scripts/run_source_worker.sh`
2. `scripts/run_analysis_worker.sh`
3. `src/worker/main.py`
4. `src/worker/analysis_worker.py`
5. `src/agent/workflow.py`
6. `src/agent/workflow_control.py`
7. `src/agent/workflow_interview_recovery.py`
8. `src/agent/workflow_interview_state.py`
9. `src/agent/workflow_interview_trace.py`
10. `src/agent/workflow_llm_interpretation.py`
11. `src/agent/workflow_nodes.py`
12. `src/agent/workflow_state.py`
13. 관련 unit test

남은 정리 대상:

1. archive 문서까지 전면 정리할지 여부 결정
2. active 경로 기준 관측성 보강

## 3. 최종 결론

현재 `bukae-ai`의 운영 경로는 `Temporal dev server -> src.platform.temporal_worker -> ProjectWorkflow`다.

`api-server`의 `project` 서비스는 Spring API -> Temporal gateway -> Temporal workflow -> Spring persistence activity worker로 닫혀 있고 RabbitMQ를 거치지 않는다.

`api-server`의 `studio` RabbitMQ는 `bukae-backend/worker` 전용 경로이며 `bukae-ai`의 source / analysis worker와 연결되지 않는다.

따라서 아래 체인은 현재 `project` 운영 경로와 분리된 `bukae-ai` 내부 레거시였고, 2026-04-01 기준 제거 완료로 본다.

1. `scripts/run_source_worker.sh`
2. `scripts/run_analysis_worker.sh`
3. `src/worker/main.py`
4. `src/worker/analysis_worker.py`
5. 옛 `src/pipeline/analysis_orchestrator.py` 안의 legacy workflow handoff
6. `src/agent/workflow.py` 및 관련 분리 helper
7. `src/utils/settings.py` 안의 agent queue 설정
8. 관련 단위 테스트와 문서

## 4. 근거 요약

### 현재 운영 경로

1. GPU 서버 운영 컨트롤은 `scripts/manage_temporal_server.sh`, `scripts/manage_temporal_worker.sh`, `scripts/tail_temporal_stack.sh`만 사용한다.
2. `scripts/run_temporal_worker.sh`는 `python -m src.platform.temporal_worker`만 실행한다.
3. `src.platform.temporal_worker`는 `ProjectWorkflow`와 benchmark / planning / generation activity만 등록한다.

### Spring `project` 경로

1. `ProjectService.createProject()`는 project 저장 후 `TemporalWorkflowGateway.startProjectWorkflow()`를 호출한다.
2. benchmark / reference selection / category / intake / planning / brief / generation 서비스는 모두 Temporal signal을 직접 발행한다.
3. Spring 내부 Temporal persistence worker는 `ProjectTemporalActivitiesImpl`와 `ProjectRuntimeInternalService`로 DB 반영을 처리한다.
4. `project` 패키지 내 RabbitMQ 참조는 없다.

### RabbitMQ 분리 근거

1. `api-server`의 RabbitMQ 설정은 `studio.work.queue`, `studio.status.queue` 기준이다.
2. `bukae-backend/worker` 역시 동일한 `studio.*` 큐를 사용한다.
3. `bukae-backend` 전체에서 `agent.source.queue`, `agent.analysis.queue`, `start_agent_workflow`, `analysis_orchestrator` 참조는 발견되지 않았다.
4. 1차 제거 후 `bukae-ai` 코드 범위에서도 위 참조는 사라졌고 문서상 historical mention만 남아 있다.

## 5. 제거 대상 상세

### A. 이미 제거 완료

현재 운영 경로와 직접 연결되지 않고, `bukae-ai` 내부 레거시 체인에서만 쓰이는 항목이다.

1. `scripts/run_source_worker.sh`
2. `scripts/run_analysis_worker.sh`
3. `src/worker/main.py`
4. `src/worker/analysis_worker.py`
5. `tests/test_worker_main.py`
6. `tests/test_analysis_worker.py`

### B. 연쇄 정리 완료

위 항목 제거 후 import / 테스트 / 문서 정리와 함께 제거해야 한다.

1. 옛 `src/pipeline/analysis_orchestrator.py`
2. `tests/test_benchmark_breakdown.py`
3. `src/agent/workflow.py`
4. `src/agent/workflow_state.py`
5. `src/agent/workflow_interview_state.py`
6. legacy workflow 관련 테스트 일체

### C. 마지막 설정 정리 완료

실제 코드 제거 후 설정과 문서 잔여물을 정리한다.

1. `.env.example`의 `RABBITMQ_AGENT_SOURCE_QUEUE`, `RABBITMQ_AGENT_ANALYSIS_QUEUE`
2. `src/utils/settings.py`의 agent queue 설정
3. README / onboarding / QA 문서의 legacy 설명

## 6. 권장 제거 순서

### 1단계

레거시 worker 엔트리 제거

1. `scripts/run_source_worker.sh`
2. `scripts/run_analysis_worker.sh`
3. `src/worker/main.py`
4. `src/worker/analysis_worker.py`
5. 관련 unit test 제거

### 2단계

legacy workflow handoff 제거

1. 옛 `src/pipeline/analysis_orchestrator.py`에서 `start_agent_workflow()` 호출 제거
2. helper를 `src/pipeline/benchmark_breakdown.py`로 분리
3. 관련 orchestrator test 정리

### 3단계

`src.agent.workflow` 계열 제거

1. `src/agent/workflow.py`
2. `src/agent/workflow_state.py`
3. `src/agent/workflow_interview_state.py`
4. 기타 legacy workflow support 모듈과 테스트

### 4단계

설정 / 문서 / QA 기준선 정리

1. `.env.example`
2. `src/utils/settings.py`
3. README
4. onboarding
5. QA / advancement / split 관련 문서

## 7. 실행 시 주의점

1. benchmark runtime이 가져가는 `build_benchmark_breakdown()` helper는 계속 유지해야 한다.
2. legacy 제거 중에는 `benchmark_runtime.py`가 의존하는 분석 helper를 별도 모듈로 옮기거나 유지해야 한다.
3. historical 문서가 남아 있을 수 있으니 root 문서와 archive 문서를 구분해서 다뤄야 한다.

## 8. 완료 기준

아래 조건을 모두 만족하면 레거시 제거 완료로 본다.

1. `bukae-ai`에서 `agent.source.queue`, `agent.analysis.queue` 문자열 참조가 남지 않는다.
2. `src/worker/main.py`, `src/worker/analysis_worker.py`, `src/agent/workflow.py`가 제거된다.
3. `scripts/run_source_worker.sh`, `scripts/run_analysis_worker.sh`가 제거된다.
4. legacy handoff와 옛 파일명 참조가 제거된다.
5. 전체 Python 테스트가 새 기준선 `Ran 232 tests in 0.103s / OK (skipped=2)`로 통과한다.
6. README / onboarding / QA 문서가 Temporal-only 운영 경계로 정리된다.

## 9. 검증 체크리스트

### 코드 검색

1. `rg "agent\\.source\\.queue|agent\\.analysis\\.queue" src tests scripts`
2. `rg "start_agent_workflow|src\\.agent\\.workflow|analysis_orchestrator" src tests scripts`

### 런타임 확인

1. `./scripts/manage_temporal_server.sh status`
2. `./scripts/manage_temporal_worker.sh status`
3. `./scripts/tail_temporal_stack.sh`

### 테스트

1. `./venv/bin/python -m unittest discover -s tests`

## 10. 현재 판단

지금은 “삭제해도 되는지 조사 중” 단계가 아니라 “삭제 범위를 나누고 순서대로 실행하면 되는 단계”다.

남은 불확실성은 운영 경로가 아니라 archive 문서를 어디까지 적극적으로 손볼지에 있다.
