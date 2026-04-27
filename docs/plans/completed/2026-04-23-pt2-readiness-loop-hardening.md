# PT2 Readiness Loop Hardening

Status: completed

## 목표

PT2를 "질문 표시" 수준이 아니라 "답변 누적 -> Flash Lite 충분성 평가 -> 다음 질문 또는 finalize 가능" 루프로 고정한다.

핵심 원칙:

- PT2 중간 턴에서는 heavy planning pipeline을 실행하지 않는다.
- PT2 평가는 `product_promotion_slot_readiness_evaluator_prompt` 기반 Flash Lite 경로를 사용한다.
- 사용자 답변은 `payload.slot_key`를 기준으로 canonical field memory에 먼저 병합한다.
- 답변 병합이 끝난 뒤 LLM readiness를 재평가한다.
- 같은 field를 무한 반복 질문하지 않는다.

## 구현 체크리스트

- [x] `free_text` / `revision_note`의 `event_type=pt2_answer`를 canonical slot answer로 읽는다.
- [x] PT2 답변을 `core_subject`, `target_audience`, `viewer_problem`, `main_benefit`, `proof_source`, `cta_goal`, `benchmark_transfer_intent`, `production_constraints`에 병합한다.
- [x] LLM readiness 입력값이 canonical 8개 slot key를 직접 포함하게 정리한다.
- [x] PT2 질문 선택 시 slot별 PT2 답변 횟수를 전달한다.
- [x] 같은 slot은 최대 2회까지만 질문하고, 이후에는 현재 정보로 종료 후보 처리한다.
- [x] `detail_gap_state`에 `answered_counts`, `exhausted_slots`, `remaining_gap_count`를 노출한다.
- [x] 충분하면 `clarifyingQuestions=[]`와 `detail_gap_state.is_sufficient=true`가 같이 내려오게 유지한다.
- [x] PT2 관련 단위 테스트를 추가/수정한다.

## 비목표

- PT2 질문 문장을 LLM으로 rewrite하는 고도화는 이번 범위에서 제외한다.
- `PlanningStatus` enum을 새로 추가하지 않는다.
- 최종 기획안 생성 품질 개선은 `finalize_planning` 단계에서 별도 작업으로 다룬다.
