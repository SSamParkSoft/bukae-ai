# Runtime Contract Guardrails

## 날짜

- 2026-04-10

## 목적

- `bukae-ai`의 workflow signal, persistence activity, payload alias, generated 문서가 현재 구현과 함께 움직이는지 자동 점검 기준을 추가한다.

## 실행 항목

1. `scripts/check_runtime_contracts.py` 추가
2. `scripts/check_agent_docs.py`에 runtime contract 검사 연결
3. generated / architecture 문서와 `src/platform/contracts.py` 기준선 비교

## 결과

- `src/platform/contracts.py`의 workflow signal 상수와 persistence activity 상수를 자동 점검하도록 정리
- signal payload alias가 문서 기준선과 함께 유지되는지 검사 추가
- `docs/generated/api-shapes.md`, `docs/generated/workflow-signals.md`, `docs/architecture/ai-backend-contracts.md`, `docs/architecture/agent-test-runtime.md`의 핵심 계약 키워드를 자동 점검 기준에 포함
- `./venv/bin/python scripts/check_runtime_contracts.py` 통과
- `./venv/bin/python scripts/check_agent_docs.py` 통과

## 당시 남은 다음 작업

아래 항목은 2026-04-10 점검 당시 후속으로 남아 있던 내용이다. 현재는 runtime contract 검증, fixture 전략, completed plan 일부로 흡수됐고, 추가 정밀 평가는 기능 고도화 시 별도 active plan으로 다시 연다.

1. planning fixture별 평가 결과를 문서화한다.
2. generation fixture별 평가 결과를 문서화한다.
3. failure source matrix를 테스트 fixture와 1:1로 연결한다.
