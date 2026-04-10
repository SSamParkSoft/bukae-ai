# Edit Revision Loop

## 문서 목적

- 유저가 "이 방향으로 바꿔줘"라고 요청했을 때 하네스가 어떤 루프를 검증해야 하는지 정의한다.

## 현재 계약

- planning 중 수정 요청
  - `submitPlanningMessage`
- 기획안 수정 요청
  - `requestBriefRevision`
- 산출물 재생성
  - `requestGeneration`

## 중요한 해석

- 현재 시스템은 direct edit 엔진보다 revision + regenerate 엔진에 가깝다.
- 하네스는 "직접 편집"이 아니라 "수정 요청이 재기획과 재생성으로 이어지는가"를 검증해야 한다.

## 검증 시나리오

1. planning message로 방향 수정
2. brief revision note로 planning 복귀
3. generation feedback을 revision focus로 요약
4. 새 기획안 승인 후 generation 재실행

## pass 기준

- 수정 요청이 사라지지 않고 planning state에 반영된다.
- revision note가 planning summary 또는 decision surface에 흔적을 남긴다.
- 재생성 결과가 이전 corrective action과 모순되지 않는다.
