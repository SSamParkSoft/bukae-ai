# Category Question Matrix

Owner: `bukae-ai`
Role: planning runtime index

## 목적

이 문서는 AI runtime이 참조해야 할 카테고리별 PT1 기준 문서의 진입점이다.

상세 슬롯, 질문 우선순위, `core_subject` 충분성, form 질문 정책은 각 카테고리 runtime 문서를 canonical로 본다. MVP에서는 `PRODUCT_PROMOTION`만 품질 기준으로 사용한다.

## MVP 정책

- PT1은 `부족 슬롯 질문 캔버스`다.
- MVP에서는 `PRODUCT_PROMOTION`만 우선 구현한다.
- 다른 카테고리는 추후 확장 대상이며, 필요하면 상품홍보 fast profile로 fallback 할 수 있다.
- 기본 4개, 최대 6개 질문 카드를 우선 surface 한다.
- 자유서술 분류는 LLM-only다.
- readiness 평가는 LLM-only canonical 기준을 사용한다.

## Canonical Category Docs

- `PRODUCT_PROMOTION`
  - canonical doc: `docs/product/categories/product-promotion-pt1.md`
  - MVP 출시 기준 카테고리
- `REVIEW`
  - status: planned
- `TUTORIAL`
  - status: planned
- `VLOG`
  - status: planned
- `PERSONAL_BRANDING`
  - status: planned
- `VENUE_PROMOTION`
  - status: planned
- `ENTERTAINMENT`
  - status: planned

## Runtime 공통 원칙

- PT1 질문 생성에는 benchmark compact context만 사용한다.
- 전체 benchmark raw payload를 PT1 prompt에 넣지 않는다.
- 직접 입력 텍스트는 `product_promotion_pt1_text_field_classifier_prompt`로 분류한다.
- 규칙 기반 분류 fallback은 사용하지 않는다.
- `source_prefill`은 `canonicalSlotState.source_prefill`과 planning artifacts에 보존한다.

## 질문 카드 Output Contract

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

## 확장 규칙

새 카테고리를 추가할 때는 아래를 먼저 만든다.

1. `docs/product/categories/<category>-pt1.md`
2. required slot / priority slot
3. `DRAFTABLE` 기준
4. form 질문 필요 조건
5. question priority
6. runtime test fixture

카테고리 상세 규칙을 이 문서에 다시 길게 복제하지 않는다.
