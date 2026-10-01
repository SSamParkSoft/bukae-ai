# Agent Test Runtime

## 검증 대상

- 일반 레퍼런스 분석의 closed V3 결과, source acquisition/cleanup, validation repair.
- reference ideation의 입력 두 요약, 구조화 출력, 실패 계약.
- worker가 reference 활동 세 개만 등록하고 fresh process import에서 retired 실행 모듈을 로드하지 않는지.
- reconnect supervisor, cancellation, metrics와 namespace reaper.
- 과거 Common/result closed validator.

## 로컬 검증

`python -m unittest discover -s tests`는 provider를 mock한 테스트를 실행한다. 폐기 ProjectWorkflow/activity/entrypoint 전용 테스트는 삭제했다. 현재 호출자 없는 readiness/leaf와 전용 테스트도 제거했다. 혼합 concurrency/failure 테스트는 현재 경로만 남긴다.

기존 project job 실패를 허용하며 replay/대기 호환 검증은 요구하지 않는다. 과거 데이터는 삭제하지 않는다. 유료 provider 호출은 별도 승인·환경에서 수행한다.
