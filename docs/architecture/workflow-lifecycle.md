# Workflow Lifecycle

## 사용자 경험 단계

1. URL 입력 및 멀티모달 분석
2. 고정 입력 수집
3. 대화형 기획 보조
4. 조건부 꼬리질문
5. 기획안 생성
6. 산출물 생성 및 검수

## 내부 workflow 해석

1. 프로젝트 생성
  - backend가 workflow를 시작한다.
2. 레퍼런스 영상 분석
  - 다운로드, OCR, STT, 비전 분석을 수행한다.
  - 분석이 약하면 fallback 전략을 결정한다.
3. 초기 제약조건 반영
  - 카테고리, 길이, 촬영 제약, 플랫폼을 저장한다.
4. pt.1 fast 질문 생성
  - MVP에서는 `PRODUCT_PROMOTION` 필수 슬롯과 현재 빈 슬롯을 계산한다.
  - LLM 1회 또는 fallback으로 질문 카드를 만든다.
  - heavy planning engine은 실행하지 않는다.
5. pt.1 답변 수집
  - `slot_answer`는 슬롯 저장 / 경량 병합으로 처리한다.
  - 답변마다 blueprint / critic / repair pipeline을 실행하지 않는다.
6. pt.2 detail interview
  - `planning_workspace_entered` 이후에는 heavy planning이 아니라 detail interview loop를 실행한다.
  - 누적된 pt.1 답변의 디테일 부족분만 질문한다.
7. 기획안 버전 생성
  - pt.1 또는 pt.2 정보가 충분해진 시점에 heavy planning을 1회 실행한다.
  - 이 결과를 brief draft와 planning artifacts로 저장한다.
8. 산출물 생성
  - 확정된 기획안을 기반으로 Scene별 산출물을 생성한다.
9. 산출물 피드백 기반 재기획
  - generation feedback이 들어오면 planning revision으로 되돌아간다.

## 주의점

- workflow history는 UI가 직접 읽지 않는다.
- 사용자는 backend projection/API를 통해 상태를 본다.
- 질문 종료 기준은 시간이나 턴 수가 아니라 슬롯 충분도다.
- signal failure는 persistence payload와 frontend failure surface까지 연결돼야 한다.
