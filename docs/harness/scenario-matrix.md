# Scenario Matrix

## 문서 목적

- 하네스가 단계별로 어떤 happy path, degraded path, retry path, re-entry path를 가져야 하는지 정리한다.

## 단계 매트릭스

- benchmark
  - happy: 분석 payload 완성
  - degraded: 일부 모달리티 약함
  - failure: 다운로드 실패, 분석 치명 오류
- fixed inputs
  - happy: category / duration / face plan 저장
  - failure: validation error
- slot interview
  - happy: 질문 -> 응답 -> slot 채움
  - degraded: 애매한 응답 -> 꼬리질문
  - branch: refresh_request
- brief
  - happy: review_ready -> approved
  - branch: revision_note -> planning 복귀
- generation
  - happy: guide/script/quality review 생성
  - failure: retryable generation error
  - re-entry: generation feedback -> planning revision

## 자동화 우선순위

1. benchmark happy path
2. fixed input -> planning happy path
3. clarifying question branch
4. brief revision branch
5. generation retry branch
6. generation feedback re-entry branch

## 현재 공백

- degraded OCR/STT를 UI observable contract로 고정한 fixture가 부족하다.
- category별 질문 구조 차이를 검증하는 fixture가 부족하다.
