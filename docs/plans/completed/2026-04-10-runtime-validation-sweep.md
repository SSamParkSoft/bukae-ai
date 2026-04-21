# Runtime Validation Sweep

## 날짜

- 2026-04-10

## 상태 메모

- 이 문서는 2026-04-10 시점 점검 기록이다.
- 현재 최신 intake / planning 계약은 별도 product, harness, generated 문서를 기준으로 본다.

## 목적

- `bukae-ai`의 agent 문서 체계와 planning / generation runtime 회귀가 현재 `main` 기준으로 깨지지 않았는지 확인한다.
- backend와 맞물리는 workflow / contract 변경이 최소한 테스트와 문서 기준으로 닫혀 있는지 확인한다.

## 실행 항목

1. `./venv/bin/python scripts/check_agent_docs.py`
2. `./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_downloader tests.test_planning_llm_engine tests.test_generation_context tests.test_project_runtime_logic tests.test_planning_runtime_bridge tests.test_planning_schema tests.test_interview_slots`
3. AI contract 문서와 backend contract 문서 비교
4. workflow signal 문서와 backend signal 상수 비교

## 결과

- agent 문서 검사 통과
- 지정 Python 테스트 86건 통과
- `ProjectWorkflow` signal 이름과 주요 activity 이름이 backend 구현과 일치함
- planning refresh가 별도 signal이 아니라 `refresh_request` planning message로 변환된다는 문서가 backend와 일치함
- `canonicalSlotState`, intake 고정 입력, generation context 관련 문서 기준선이 backend 문서와 모순 없이 유지됨

## 이번 점검 당시 확인한 기준

- signal 기준
  - `submitBenchmark`
  - benchmark 다음 중간 selection signal 없이 `selectCategory`
  - `selectCategory`
  - `submitIntake`
  - `submitPlanningMessage`
  - `approveBrief`
  - `requestBriefRevision`
  - `requestGeneration`
- intake 고정 입력 기준
  - `shootPlanned`
  - `shootEnvironment`
- planning / generation surface 기준
  - `canonicalSlotState`
  - `revision_hints`

## 당시 남은 다음 작업

아래 항목은 2026-04-10 점검 당시 후속으로 남아 있던 내용이다. 현재는 기능 MVP 우선순위에 맞춰 필요한 검증만 유지하고, GPU 실데이터 누적 QA는 별도 운영 검증으로 분리한다.

1. fixture 기반 planning / generation 평가 결과를 문서화한다.
2. failure source matrix를 테스트 fixture와 1:1로 연결한다.
3. GPU 실데이터 benchmark를 포함한 통합 QA를 시작한다.
