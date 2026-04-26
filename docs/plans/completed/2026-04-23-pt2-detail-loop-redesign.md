# PT2 Detail Loop Redesign

Status: completed

## 목표

PT2를 heavy planning runtime에서 분리하고, `detail interview loop`로 재정의한다.

핵심 원칙:

- PT1은 canonical field 수집 단계다.
- PT2는 field의 디테일 부족분만 채우는 대화 단계다.
- heavy planning은 최종 생성 직전 1회만 실행한다.

## 구현 체크리스트

- [x] `handle_planning_message`에서 `planning_workspace_entered` / `free_text` / `revision_note`를 heavy planning이 아니라 PT2 detail loop로 분기한다.
- [x] `pt2_detail_gap_engine.py`를 추가한다.
- [x] canonical 8개 field에 대한 detail gap 평가 기준을 코드로 고정한다.
- [x] `specificity`, `proof_strength`, `shootability`, `cta_clarity`, `benchmark_fit` 기준을 정의한다.
- [x] `pt2_question_selector.py`를 추가한다.
- [x] 한 번에 질문 1개만 고르는 규칙을 넣는다.
- [x] 같은 field를 2회 이상 반복 질문하지 않는 제한을 넣는다.
- [x] PT2 free text 답변을 canonical field memory에 병합한다.
- [x] free text 답변을 canonical field memory에 병합하는 규칙을 고정한다.
- [x] PT2 sufficiency judge를 추가한다.
- [x] `can_generate_filming_guide`와 별개로 PT2 detail sufficiency를 계산한다.
- [x] heavy planning 호출을 `finalize` 시점으로 이동한다.
- [x] `planning_workspace_entered` 의미를 “pt2 detail mode entered”로 문서와 코드에서 통일한다.
- [x] PT2 transcript에는 control message가 노출되지 않게 유지한다.
- [x] PT2 첫 질문은 assistant message로 명시적으로 surface 한다.
- [x] 기존 `build_planning_result_async` 호출 지점을 final generation 경로로 축소한다.
- [x] workflow signal / runtime contract / frontend guide 문서를 새 구조로 갱신한다.

## 금지 규칙

- PT2 중간 턴마다 blueprint / critic / repair를 실행하지 않는다.
- PT2에서 candidate angles를 다시 생성하지 않는다.
- PT2를 브리프 승인 단계와 섞지 않는다.

## 현재 결정

- 상품홍보 MVP에서는 PT1 canonical 8개를 기준으로 한다.
- PT1만으로 충분하면 PT2를 스킵한다.
- PT2는 질문 품질보다 heavy planning 호출 억제가 우선이다.
