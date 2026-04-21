# PT1/PT2 Contract Cleanup

Status: completed
Started: 2026-04-21
Owner: bukae-ai

## 목적

PT1/PT2 초기 계약에서 남은 `pt1_complete` / `workspace_entered` 호환 marker를 제거하고, AI runtime이 하나의 canonical PT2 진입 이벤트만 해석하도록 정리한다.

## 1차 범위

- [x] AI runtime control message 기준을 `planning_workspace_entered`로 통일한다.
- [x] `pt1_complete`를 control message 기준에서 제거한다.
- [x] `workspace_entered`를 control message 기준에서 제거한다.
- [x] PT1 질문/slot answer 흡수 테스트를 새 타입 기준으로 갱신한다.
- [x] workflow / harness / product docs를 새 타입 기준으로 갱신한다.
- [x] generated docs와 runtime contract check를 새 계약에 맞춘다.

## 2차 범위

- [x] `shoot_planned`를 AI normalized fact sheet에서 제거한다.
- [x] `shoot_environment`를 촬영 조건의 단일 canonical slot으로 고정한다.
- [x] generation context에서 `shoot_planned` 의존을 제거한다.

## 검증

- `./venv/bin/python -m unittest tests.test_pt1_question_engine tests.test_planning_runtime_bridge`
- `./venv/bin/python scripts/check_agent_docs.py`
- `./venv/bin/python scripts/check_runtime_contracts.py`
