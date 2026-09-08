# Planning Exit Criteria

> 2026-09-08 폐기 경계: 아래 인터뷰·PT1/PT2·project benchmark·brief 실행 설명은 과거 기록이며 현재 구현/검증 지시가 아니다. 현재 실행 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 유지하는 generation/template 및 과거 데이터의 읽기 계약까지 폐기한 것은 아니다.

## 목적

질문 종료는 턴 수가 아니라 `필드 존재 + 디테일 충분성`으로 판단한다. backend는 이 상태를 projection과 response DTO에 반영해야 한다.

## pt.1 종료 조건

- 카테고리별 canonical 필수 슬롯이 모두 채워졌다.
- pt.1 질문 카드가 모두 답변되었다.
- `planningArtifacts.pt1_question_context.ready_to_finalize=true`이고 `clarifyingQuestions`가 비어 있으면 pt.2를 스킵하고 `finalize_planning`을 보낸다.

## pt.2 종료 조건

정책 문장:

> PT2의 목표는 완성된 전략 문서를 사용자에게서 받아내는 것이 아니라, AI가 최종 기획안과 촬영가이드를 생성할 수 있는 최소 충분 단서를 확보하는 것이다. 사용자가 촬영 가능한 장면, 강조할 혜택, 타겟, CTA 중 핵심 정보를 제공했다면 구도, 연출, 감정 표현, 장면 순서는 AI가 추론한다. LLM evaluator는 점수와 blocking 여부를 판단하되, selector는 usable 이상의 슬롯을 반복 질문하지 않는다.

- canonical 필드는 모두 존재한다.
- `planning_readiness.can_generate_filming_guide=true`이고 `planning_readiness.blocking_slots=[]`이면 즉시 종료한다.
- detail gap evaluator 기준으로 blocking gap이 없다.
- `planningArtifacts.ready_to_finalize=true` 또는 `planningSurface.ready_to_finalize=true`이고 `clarifyingQuestions`가 비어 있으면 `finalize_planning`을 보낸다.
- 구버전 payload의 `detail_gap_state.is_sufficient=true`는 과거 projection 호환 신호로만 읽는다.
- 같은 field에 대한 추가 질문 2회 이후에도 개선이 없으면 현재 정보로 종료한다.
- `weak_slots`는 보강하면 품질이 좋아지는 정보일 뿐 MVP 진행 차단 사유가 아니다. 촬영가이드 생성 가능 상태에서는 weak slot 질문을 계속 만들지 않는다.
- score=2 usable 이상인 슬롯에 pt.2 답변이 1회 이상 있으면 MVP 기준으로 재질문하지 않는다. selector는 LLM evaluator의 점수를 신뢰하되, blocking 목록에 남아 있더라도 usable 이상 슬롯을 반복 질문하지 않는다.
- pt.2 답변의 `question_text`와 `raw_answer`는 `pt2_context_evidence`로 LLM evaluator에 전달한다. 한 답변이 `proof_source`, `hook_point`, `core_message`, `production_constraints`를 동시에 보강할 수 있음을 평가해야 한다.
- `hook_point`, `story_direction`, `production_constraints`는 다른 핵심 슬롯에서 충분히 추론 가능하면 직접 답변이 없어도 종료 후보로 볼 수 있다.
- 촬영 구도, 컷 구성, 감정 표현, 장면 순서처럼 기획자가 결정할 수 있는 실행 디테일은 PT2 추가 질문 사유가 아니다.

## 최종 생성 조건

- `messageType=finalize_planning`만 heavy planning pipeline을 실행한다.
- finalize 완료 후에만 `planning.readyForApproval=true`를 브리프 승인 준비 신호로 사용한다.

## 권장 상한

- pt.1: 필요한 필드 수만큼 모두 질문
- pt.2: 최대 5턴 이내. MVP 기본 목표는 3-4턴 이내다.

## detail gap 예시

- `core_subject`
  - 상품군 수준이 아니라 모델/가격/핵심 기능 수준으로 구체적이다.
  - 단, LLM evaluator가 `can_generate_filming_guide=true`와 `blocking_slots=[]`를 반환했다면 MVP에서는 모델명/핵심 기능 보강을 optional improvement로 보고 PT2를 종료한다.
- `target_audience`
  - 너무 넓지 않고 훅 문장에 바로 들어갈 수 있다.
- `hook_point`
  - 시청자의 실제 불편이 선명하다.
- `core_message`
  - 일반론이 아니라 설득 포인트가 명확하다.
- `proof_source`
  - 실제로 보여줄 수 있는 장면/근거가 있다.
- `cta_goal`
  - 영상 말미 행동 유도가 구체적이다.
- `story_direction`
  - 레퍼런스 구조를 어떻게 차용할지 설명 가능하다.
- `production_constraints`
  - 실제 촬영 가능 조건이 정리돼 있다.
