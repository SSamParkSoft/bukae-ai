# Agent Test Runtime

## 검증 대상

- 일반 레퍼런스 분석의 closed V3 결과, source acquisition/cleanup, validation repair.
- reference ideation의 입력 두 요약, 구조화 출력, 실패 계약.
- 레퍼런스 템플릿 준비와 template intake/finalize.
- 기획안 승인 후 산출물 생성에 사용되는 기존 generation 계약 (옛 approveBrief 실행과 별개).
- 공용 failure source, persistence acknowledgement, timeout/cancel 처리.
- 폐기된 benchmark/brief 신호와 non-template 질문 요청이 AI activity를 실행하지 않는지.

## 보존 경계

template finalize는 기존 planner와 readiness를 재사용한다. test_pt1_question_engine.py의 남은 테스트는 readiness 검증이며 PT1 질문 실행은 아니다. 혼합 파일을 이름만 보고 제거하지 않는다.

## 로컬 검증

`python -m unittest discover -s tests`는 provider를 mock한 테스트를 실행한다. 옛 fixture benchmark→PT1→PT2 smoke는 폐기했다. 실제 유료 provider 호출 및 운영 Temporal history/cutover 검증은 별도 승인·환경에서 수행한다.
