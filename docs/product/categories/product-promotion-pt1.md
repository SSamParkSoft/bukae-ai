# PRODUCT_PROMOTION PT1 MVP Runtime Contract

> 2026-09-08 폐기 경계: 아래 PT1/PT2 질문·project benchmark·brief revision 실행 설명과 관련 운영 점검은 과거 기록이다. 해당 실행 코드는 제거됐으며 현재 기능/작업 지시로 사용하지 않는다. 현재 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 일반분석·ideation·generation/template 및 과거 결과의 읽기 계약은 별도로 유지한다.

Owner: `bukae-ai`
Role: AI runtime category contract
Status: MVP canonical

## 목적

`PRODUCT_PROMOTION`은 MVP에서 유일하게 품질을 고정하는 PT1 카테고리다.
내부 enum 이름은 유지하지만 의미는 상품 판매 전용이 아니라 홍보/전환형 콘텐츠다.
상품, 서비스, 장소, 레시피, 이벤트, 강의, 계정, 콘텐츠, 캠페인처럼 특정 대상의 가치를 알리고 행동을 유도하는 영상을 포함한다.

이 문서는 `bukae-ai`가 PT1 질문 생성, 자유서술 분류, readiness 평가를 수행할 때 따라야 하는 실행 기준이다.

## 런타임 원칙

- Spring/backend는 `coreMaterial`을 해석하지 않는다.
- 자유서술 해석은 `product_promotion_pt1_text_field_classifier_prompt` LLM 호출만 canonical source다.
- 규칙 기반 분류 fallback은 사용하지 않는다.
- LLM 분류 실패 시 PT1은 hard fail 처리한다.
- PT1 질문 생성은 LLM hard dependency로 본다.
  - LLM 호출 실패, timeout, invalid JSON은 hard fail 처리한다.
  - 정상 JSON 응답이 일부 target slot을 누락한 경우에는 누락 slot만 LLM에 재요청한다.
  - 재시도 후에도 누락되면 질문 템플릿으로 보강하지 않고 hard fail 처리한다.
- readiness 평가는 `product_promotion_slot_readiness_evaluator_prompt` LLM 평가를 canonical 기준으로 사용한다.

## 입력 source

PT1 질문 생성은 아래 compact context만 사용한다.

- intake fixed inputs
- benchmark compact context
- `source_prefill`
- 이전 `slot_answer`
- form field answer

전체 benchmark raw payload를 PT1 prompt에 넣지 않는다.

## source_prefill

LLM classifier 결과는 아래 구조를 목표로 한다.

- `source_prefill.subject_card`
  - `promotion_subject_type`
  - `promotion_subject_reason`
  - `product_name`
  - `product_url`
  - `price_point`
  - `key_features`
  - `differentiator`
  - `proof_material`
  - `concreteness`
- `source_prefill.slot_prefill`
  - `core_subject`
  - `target_audience`
  - `hook_point`
  - `story_direction`
  - `core_message`
  - `target_reaction`
  - `proof_source`
  - `cta_goal`
  - `shoot_environment`

`source_prefill`은 `canonicalSlotState.source_prefill`과 planning artifacts에 보존한다.

## 필수 슬롯

- `core_subject`
- `target_audience`
- `hook_point`
- `story_direction`
- `core_message`
- `target_reaction`
- `proof_source`
- `cta_goal`
- `production_constraints`

## core_subject 판정

홍보 대상 이름이나 유형만 있으면 충분하지 않다.

부족한 예:

- `로봇청소기`
- `청소기`
- `화장품`
- `앱`
- `3분 돈코츠라멘 레시피`
- `성수동 와인바`
- `초보자 숏폼 강의`

충분한 예:

- `물걸레 겸용 로봇청소기`
- `OO 브랜드 로봇청소기`
- `OO 로봇청소기 상세페이지 상품`
- `월 9,900원 구독형 수면 관리 앱`
- `돈코츠라멘, 생면/육수/차슈를 넣고 3분 끓인 뒤 완성샷과 시식 리액션을 보여줄 수 있음`
- `성수동 와인바, 내추럴 와인 20종과 예약 가능한 창가 좌석, 방문 후기 컷 보유`
- `초보자 숏폼 강의, 4주 커리큘럼과 수강생 전후 계정 성과 자료 보유`

`core_subject`가 홍보 대상 이름/유형 수준이면 `responseType=form` 홍보 대상 상세정보 카드를 우선 생성한다.

## 홍보 대상 상세정보 form

form field:

- `product_name`
- `product_url`
- `price_point`
- `key_features`
- `differentiator`
- `proof_material`

LLM classifier가 일부 값을 식별했다면 form field의 초기값 후보로 제공한다.
field key는 DTO 호환을 위해 유지하지만, field label과 placeholder는 LLM이 홍보 대상 유형에 맞게 생성한다.

예:

- product: `상품명/모델명`, `핵심 기능 및 장점`, `경쟁 제품 대비 차별점`
- recipe: `레시피 이름`, `핵심 재료 및 조리 방식`, `기존 레시피 대비 차별점`
- place: `장소/매장 이름`, `대표 메뉴/공간 특징`, `다른 장소 대비 차별점`
- course: `강의/프로그램 이름`, `핵심 커리큘럼`, `다른 강의 대비 차별점`

## Draftable 기준

`canonicalSlotState.readiness_level >= DRAFTABLE`이 PT1 완료 기준이다.

MVP 판정 기준:

- `core_subject`는 반드시 충분해야 한다.
- 9개 canonical 슬롯을 모두 수집 대상으로 본다.
- 핵심 슬롯(`core_subject`, `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `proof_source`, `cta_goal`)이 Draftable 판단의 중심이다.
- `proof_source`가 비어 있으면 follow-up 우선순위를 높인다.
- 단순 답변 개수로 readiness를 올리지 않는다.

## 질문 생성 우선순위

1. `core_subject`
2. `target_audience`
3. `hook_point`
4. `story_direction`
5. `core_message`
6. `target_reaction`
7. `proof_source`
8. `cta_goal`
9. `production_constraints`

질문 수는 6개로 제한하지 않는다. 필요한 canonical 슬롯을 모두 질문 surface로 내릴 수 있다.

## 출력 contract

각 질문은 아래 field를 가진다.

- `questionId`
- `slotKey`
- `title`
- `referenceInsight`
- `question`
- `responseType`
- `options`
- `allowCustom`
- `fields`
- `submitLabel`
- `required`
- `reasonWhyAsked`

`question`은 완전한 문장이어야 한다.

`responseType=form`이면 `fields`가 비어 있으면 안 된다.

## 카테고리 확장 기준

이 문서는 `PRODUCT_PROMOTION` 전용 PT1 품질 기준이다.

다른 카테고리는 같은 question contract를 공유하되 category registry의 전용 prompt variant와 slot profile을 따른다.
카테고리별 현재 범위는 `docs/product/category-question-matrix.md`를 기준으로 본다.
