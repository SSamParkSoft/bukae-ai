# Tech Debt

## 현재 관찰된 부채

- 실 benchmark 로그 축적과 fixture QA 간극
- planning / generation 평가 하네스 자동화 부족
- `agent-test`와 운영 품질 기준의 연결 고리 강화 필요
- `src/platform` 루트 과밀화와 shared domain 파일의 계층 위치 불명확성
- `tests/test_*.py` 평면 구조로 인한 unit / contract / workflow / runtime 테스트 구분 비용
- planning payload bridge를 더 작은 assembler / presenter 계층으로 쪼갤지 여부 미결정
- `planning_llm_engine.py`의 prompt assembly / response normalization / validation 경계 추가 분해 미완료
- benchmark progress는 현재 HTTP DB sink와 API HTTP tunnel에 의존한다. 장기적으로 Temporal workflow 경로로 일원화해야 하며, 현재 우선순위와 남은 작업은 `plans/active/2026-05-12-runtime-hardening-backlog.md`에 통합했다.
- legacy surface cleanup은 `plans/completed/2026-04-21-legacy-surface-cleanup.md`에서 완료했다.
  - 남은 후속 판단은 prompt store 디렉터리 구조와 `runtime_entrypoints.py` 추가 물리 분해 여부다.
- RabbitMQ status/control logger 정리는 완료됐고, 이후에는 active runtime 기준의 실제 호출 surface만 남긴다.

## 최근 cleanup 결과

- `plans/completed/2026-04-21-ai-structure-convention-cleanup.md`
