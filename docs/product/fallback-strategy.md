# Fallback Strategy

## 목적

OCR이나 STT가 실패해도 인터뷰를 멈추지 않고, 남은 신호를 바탕으로 기획 슬롯을 채울 수 있어야 한다.

## fallback 단계

### PT1 질문 생성 응답이 일부 target slot을 누락

- LLM이 반환한 유효 질문은 유지한다.
- 누락 slot만 `PRODUCT_PROMOTION_FALLBACK_QUESTIONS`에서 가져와 `source=fallback` 질문으로 보강한다.
- 이 fallback은 질문 surface 복구 전용이며, slot 점수나 충분성 판단에는 사용하지 않는다.
- LLM 호출 자체 실패, timeout, 텍스트 분류 실패는 안전 질문으로 덮지 않는다. 이 경우 activity 실패와 failure surface를 남겨 운영자가 원인을 볼 수 있어야 한다.

### OCR 실패

- visual + audio 중심 분석으로 전환한다.
- 말투, 속도, 컷 리듬, 얼굴 노출, 장면 전환, 구조 분석을 우선 사용한다.

### STT 실패

- OCR + visual 중심 분석으로 전환한다.
- 자막 내용, 자막 밀도, 후킹 텍스트, 화면 구조를 우선 사용한다.

### OCR/STT 모두 약함

- 비언어 분석 중심으로 전환한다.
- 컷 구조, 훅 방식, 얼굴 노출, 자막 밀도, 제품 노출 방식, CTA 위치 추정 중심으로 질문한다.

## 질문 전략 전환 예시

- 언어 분석이 약할 때
  - "이 레퍼런스는 자막보다 장면 전환과 결과 노출로 끌어당기는 구조였습니다. 사용자님도 이런 결과 중심 구성을 원하시나요?"

## 문서화 규칙

- fallback은 단순 오류 설명이 아니라 질문 전략 변경 규칙으로 적는다.
- failure surface, planning 질문, generation 근거 설명이 같은 fallback 모드를 공유해야 한다.
- PT1 fallback 질문이 섞인 경우 frontend는 일반 질문과 동일하게 렌더링하되, QA/로그에서는 `source=fallback`으로 LLM 누락을 추적한다.
