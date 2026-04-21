# Legacy Runtime Cleanup

Status: completed

## 목적

`bukae-ai`에 남아 있는 레거시/임시성 계층 중, 현재 `project` active runtime과 직접 관련된 4개 영역을 정리한다.

범위:

1. `src/platform/*.py` compatibility shim
2. `src/agent/legacy_nodes/*` 및 planning payload bridge 계층
3. RabbitMQ status/control logger
4. `src/pipeline/benchmark_source_paths.py` 네이밍/책임 정리

비범위:

- `__pycache__` 삭제
- archive/history 문서 삭제
- PT1/PT2 제품 정책 변경

## 원칙

- active runtime을 먼저 단순화하고, 테스트 전용/legacy graph 전용 계층은 명확히 분리한다.
- 외부 import 호환이 불명확한 shim은 즉시 삭제하지 않고, 내부 import 0 확인 후 제거한다.
- `project`의 현재 공식 실행 경로는 `Temporal worker -> ProjectWorkflow -> benchmark/planning/generation runtime`이다.
- RabbitMQ는 현재 core runtime이 아니라 관측/과거 worker 흔적에 가깝다. 다만 공통 logger 결합은 안전하게 분리한다.

## 체크리스트

### 1. Platform Shim

- [x] `src/platform/*.py` shim 파일 목록을 canonical 하위 패키지 기준으로 확정한다.
- [x] 저장소 내부 import에서 shim 사용처가 남아있는지 다시 검증한다.
- [x] 내부 사용처가 0인 shim과 외부 호환용으로 잠시 유지할 shim을 분리한다.
- [x] 삭제 가능한 shim은 제거하고 import를 canonical 경로로 통일한다.
- [x] 유지하는 shim은 이유와 제거 조건을 `docs/architecture/platform-structure.md`에 적는다.

### 2. Agent Graph / Planning Bridge

- [x] `src/agent/nodes/*`가 active runtime에서 직접 호출되는지 확인한다.
- [x] planning payload bridge가 runtime bridge로 필요한 범위를 확정한다.
- [x] 테스트 전용 legacy node와 active runtime bridge를 문서상 분리한다.
- [x] 바로 제거 가능한 node/helper가 있으면 정리한다.
- [x] 남겨야 하는 bridge는 장기 이동 후보와 함께 `docs/plans/tech-debt.md`에 명시한다.

현재 판단:

- `src/agent/legacy_nodes/*`는 active runtime 경로에 없어서 이번 라운드에서 삭제했다.
- planning payload bridge는 삭제 대상이 아니라 active runtime assembler라서 `src/platform/planning/planning_state_payload*.py`로 이동했다.

### 3. RabbitMQ Logger

- [x] `status_logger`와 `control_logger`의 실제 호출 지점을 분리해서 목록화한다.
- [x] 공통 Python logger와 RabbitMQ publish 책임을 분리할 수 있는지 결정한다.
- [x] active runtime에서 RabbitMQ publish가 필수가 아닌 경로는 의존성을 약화한다.
- [x] `pika`를 당장 제거할 수 있는지, 아니면 후속 단계인지 판단한다.
- [x] 결과를 운영 문서와 tech debt에 반영한다.

현재 판단:

- `status_logger.logger`는 active runtime용 `runtime_logger`로 분리했다.
- `control_logger`는 저장소 내부 호출 지점이 없어 제거했다.
- `status_logger`와 `agent_status_payload`는 저장소 내부 active 호출 지점이 0이라 제거했다.
- RabbitMQ status/control 전용 settings 필드와 `pika` 의존성도 함께 제거했다.

### 4. Benchmark Source Paths

- [x] `src/pipeline/benchmark_source_paths.py`의 현재 실제 책임을 한 줄로 재정의한다.
- [x] 파일명과 docstring이 현재 책임을 정확히 반영하는지 점검한다.
- [x] 필요하면 `benchmark_source_paths.py` 또는 동등한 이름으로 변경한다.
- [x] benchmark runtime과 테스트 import를 새 이름으로 정리한다.
- [x] old RabbitMQ sourcing 표현을 제거한다.

## 이번 라운드 목표

- 최소 1개 영역은 실제 코드 정리까지 완료한다.
- 나머지 영역은 제거 가능/보류를 근거 있게 확정한다.

## 검증

- `./venv/bin/python scripts/check_agent_docs.py`
- `./venv/bin/python scripts/check_runtime_contracts.py`
- 영향받는 테스트만 선별 실행
