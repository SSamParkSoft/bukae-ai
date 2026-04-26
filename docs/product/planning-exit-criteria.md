# Planning Exit Criteria

## 목적

질문 종료는 턴 수가 아니라 `필드 존재 + 디테일 충분성`으로 판단한다.

## pt.1 종료 조건

- 카테고리별 canonical 필수 슬롯이 모두 채워졌다.
- pt.1 질문 카드가 모두 답변되었다.
- `planningArtifacts.pt1_question_context.ready_to_finalize=true`이고 `clarifyingQuestions`가 비어 있으면 pt.2를 스킵하고 `finalize_planning`을 보낸다.

## pt.2 종료 조건

- canonical 필드는 모두 존재한다.
- detail gap evaluator 기준으로 blocking gap이 없다.
- `planningArtifacts.ready_to_finalize=true` 또는 `planningSurface.ready_to_finalize=true`이고 `clarifyingQuestions`가 비어 있으면 `finalize_planning`을 보낸다.
- 구버전 payload는 `detail_gap_state.is_sufficient=true`를 fallback으로 볼 수 있다.
- `proof_source`, `main_benefit`, `cta_goal`, `production_constraints`가 generation 가능한 수준으로 올라왔다.
- 같은 field에 대한 추가 질문 2회 이후에도 개선이 없으면 현재 정보로 종료한다.

## 최종 생성 조건

- `messageType=finalize_planning`만 heavy planning pipeline을 실행한다.
- finalize 완료 후에만 `planning.readyForApproval=true`를 브리프 승인 준비 신호로 사용한다.

## 권장 상한

- pt.1: 필요한 필드 수만큼 모두 질문
- pt.2: 최대 5턴 이내

## detail gap 예시

- `core_subject`
  - 상품군 수준이 아니라 모델/가격/핵심 기능 수준으로 구체적이다.
- `target_audience`
  - 너무 넓지 않고 훅 문장에 바로 들어갈 수 있다.
- `viewer_problem`
  - 시청자의 실제 불편이 선명하다.
- `main_benefit`
  - 일반론이 아니라 설득 포인트가 명확하다.
- `proof_source`
  - 실제로 보여줄 수 있는 장면/근거가 있다.
- `cta_goal`
  - 영상 말미 행동 유도가 구체적이다.
- `benchmark_transfer_intent`
  - 레퍼런스 구조를 어떻게 차용할지 설명 가능하다.
- `production_constraints`
  - 실제 촬영 가능 조건이 정리돼 있다.
