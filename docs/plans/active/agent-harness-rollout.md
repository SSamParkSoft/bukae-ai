# Agent Harness Rollout

## 목표

- 에이전트가 `bukae-ai`를 리포지터리 내부 정보만으로 탐색하고 수정할 수 있게 한다.
- planning / generation 하네스를 fixture와 문서 기준으로 고정한다.

## 현재 완료

- `AGENTS.md`, `ARCHITECTURE.md`, `docs/` 기본 체계 생성
- runtime 시나리오 문서화
- 문서 존재와 기본 링크를 확인하는 체크 스크립트 추가
- workflow signal / activity / payload alias drift를 잡는 `scripts/check_runtime_contracts.py` 추가

## 다음 작업

1. planning fixture별 평가 결과를 문서화
2. generation fixture별 평가 결과를 문서화
3. failure source matrix를 테스트 fixture와 1:1로 연결
