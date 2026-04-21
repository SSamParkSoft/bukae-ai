# Agent Harness Rollout

Status: completed
Completed at: 2026-04-21

## 완료 요약

- `bukae-ai` runtime/planning/generation 하네스를 문서와 fixture, 계약 검증 스크립트 기준으로 탐색 가능하게 정리했다.
- `check_agent_docs.py`와 `check_runtime_contracts.py`가 workflow docs, generated surface, runtime 계약 drift를 검증한다.
- fixture별 정밀 품질 평가는 기능 고도화 시 별도 계획으로 분리한다.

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
