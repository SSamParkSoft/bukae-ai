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
4. 인터뷰 시작
  - 카테고리별 필수 슬롯과 현재 빈 슬롯을 계산한다.
  - 분석 근거를 앞에 둔 제안형 질문을 보낸다.
5. 꼬리질문 반복
  - 답변 충분도가 낮으면 같은 슬롯에 대해 보완 질문을 보낸다.
  - 충분도 판정 또는 최대 질문 수 도달 시 종료한다.
6. 기획안 버전 생성
  - 인터뷰 결과를 기획안 형태로 묶는다.
7. 산출물 생성
  - 기획안을 기반으로 Scene별 산출물을 생성한다.
8. 산출물 피드백 기반 재기획
  - generation feedback이 들어오면 planning revision으로 되돌아간다.

## 주의점

- workflow history는 UI가 직접 읽지 않는다.
- 사용자는 backend projection/API를 통해 상태를 본다.
- 질문 종료 기준은 시간이나 턴 수가 아니라 슬롯 충분도다.
- signal failure는 persistence payload와 frontend failure surface까지 연결돼야 한다.
