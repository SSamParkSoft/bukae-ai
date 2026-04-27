# Agent Test Runtime

`agent-test`는 backend 정적 페이지이지만, 이 저장소는 그 흐름을 위한 AI activity와 failure surface를 제공한다.

## 문서 목적

- 하네스가 `agent-test` 화면에서 어떤 AI 런타임 계약을 검증해야 하는지 정리한다.

## 검증 대상

- 분석 결과가 projection surface로 전달되는지
- 슬롯 인터뷰 질문과 꼬리질문이 생성되는지
- 기획안 승인 후 산출물 생성으로 자연스럽게 넘어가는지
- 단계별 failure source가 일관되게 분류되는지

## 확인 포인트

- benchmark fixture와 실제 URL 모두 처리 가능한가
- 고정 입력 이후 슬롯 인터뷰 질문이 자연스럽게 이어지는가
- 기획 방향 제안과 기획안 버전이 안정적으로 생성되는가
- generation 결과가 Scene별 preview와 QA surface를 채우는가
- failure source가 benchmark / intake / planning / generation으로 올바르게 분류되는가

## planning runtime 관측 포인트

- PT1 질문 생성은 LLM 기반 fast question engine이 수행한다.
- LLM 응답이 target slot 일부를 누락하면 누락 slot만 `PRODUCT_PROMOTION_FALLBACK_QUESTIONS`로 보강한다.
  - 이 fallback은 질문 surface 복구용이며, 점수/충분성 판단에는 사용하지 않는다.
  - LLM 호출 실패, timeout, 텍스트 분류 실패는 fallback 질문으로 덮지 않고 activity 실패로 남긴다.
- PT2 사용자 답변은 `question_text`, `raw_answer`, `slot_key`, `question_id`를 포함해야 한다.
- AI runtime은 PT2 질문/답변 묶음을 `pt2_context_evidence`로 보존해 LLM readiness evaluator에 전달한다.
- selector는 LLM evaluator가 score=2 usable 이상으로 판정한 PT2 답변 슬롯을 반복 질문하지 않는다.
- 답변 점수와 충분성 평가는 frontend/backend rule이 아니라 AI worker의 LLM readiness evaluator가 수행한다.
