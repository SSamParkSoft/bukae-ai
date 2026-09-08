# Planning Eval Rubric

> 2026-09-08 폐기 경계: 아래 인터뷰·PT1/PT2·project benchmark·brief 실행 설명은 과거 기록이며 현재 구현/검증 지시가 아니다. 현재 실행 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 유지하는 generation/template 및 과거 데이터의 읽기 계약까지 폐기한 것은 아니다.

## 확인 항목

- 분석 근거를 앞세운 질문이 생성되는가
- 카테고리별 필수 슬롯이 올바르게 적용되는가
- 제안형 선택지와 `직접 입력` 옵션이 함께 제공되는가
- pt.1 LLM 질문 생성이 정상 응답에서 target slot을 누락했을 때 누락 slot만 LLM 재시도하는가
- pt.1 재시도 후에도 target slot이 누락되면 activity를 실패 처리하는가
- 꼬리질문이 슬롯 부족을 정확히 보완하는가
- pt.2 답변의 `question_text`와 `raw_answer`가 `pt2_context_evidence`로 보존되어 교차 슬롯 근거로 평가되는가
- LLM evaluator가 score=2 usable 이상으로 본 pt.2 답변 슬롯을 selector가 반복 질문하지 않는가
- 사용자에게 촬영 구도, 감정 표현, 카피 문장처럼 AI가 결정할 실행 디테일을 과도하게 요구하지 않는가
- 종료 조건이 슬롯 충분도를 기준으로 동작하는가
- 기획안 요약, 훅, 전체 흐름, CTA 방향이 일관된가
- planning failure가 올바른 화면으로 전달되는가
