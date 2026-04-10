# Failure Surfaces

## source -> 사용자 의미

- `benchmark`, `reference`, `category`
  - URL 입력 및 멀티모달 분석 단계 surface
- `intake`
  - 고정 입력 수집 단계 surface
- `planning`
  - 대화형 기획 보조와 꼬리질문 단계 surface
- `generation`
  - 산출물 생성 및 검수 단계 surface

## fallback 규칙

- OCR 실패 시 visual + audio 중심 분석으로 전환한다.
- STT 실패 시 OCR + visual 중심 분석으로 전환한다.
- OCR/STT가 모두 약하면 비언어적 구조 분석 중심으로 질문 전략을 바꾼다.
- fallback은 분석 축소가 아니라 질문 전략 변경으로 이어져야 한다.

## UX 규칙

- retryable failure는 같은 단계에서 다시 시도할 수 있어야 한다.
- non-retryable failure는 이유와 필요한 조치가 명확해야 한다.
- 로그, persistence payload, frontend banner가 같은 source/category를 사용해야 한다.
