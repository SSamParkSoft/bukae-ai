# Reference-Driven Product Promotion Planning Redesign

Status: completed
Closed at: 2026-05-12
Completion note: implementation and regression coverage landed; final live sample review is tracked under the active category/runtime smoke plans.
Created at: 2026-04-30
Owner: bukae-ai
Scope: `PRODUCT_PROMOTION` only

## 1. 배경

BUKAE의 핵심 경험은 카테고리별 고정 질문폼을 제공하는 것이 아니다.

핵심 경험은 사용자가 참고하고 싶은 레퍼런스 영상을 넣으면, AI가 그 영상의 후킹, 스토리 구조, CTA, 감정 반응, 리텐션 장치를 분석하고, 그 바이럴 구조를 사용자가 만들고 싶은 콘텐츠에 맞는 기획안, 대본, 촬영가이드로 변환하는 것이다.

따라서 이번 수정의 기준은 다음 한 문장이다.

> 레퍼런스 영상 분석 기반 질문 생성 + 사용자 카테고리 기반 결과 변환

현재 MVP에서는 카테고리를 `PRODUCT_PROMOTION`만 지원한다. 다만 구현 방향은 향후 8개 카테고리로 확장할 수 있어야 한다. 확장 방식은 카테고리별 고정 질문폼을 계속 늘리는 방식이 아니라, 공통 바이럴 구조 축을 유지하고 카테고리는 질문 표현, 부족 정보 판단, 최종 변환 방향을 보정하는 값으로 사용하는 방식이어야 한다.

## 2. 현재 구현 진단

현재 구현은 `PRODUCT_PROMOTION` fast PT1 엔진을 중심으로 동작한다.

관련 파일:

- `src/platform/planning/pt1_question_engine.py`
- `src/platform/planning/pt1_question_profiles.py`
- `src/platform/planning/slot_readiness.py`
- `src/platform/planning/pt2_detail_gap_engine.py`
- `src/platform/planning/planning_llm_engine.py`
- `src/agent/prompts/planning/categories/product_promotion/product_promotion_pt1_fast_question_prompt.yaml`
- `src/agent/prompts/planning/categories/product_promotion/product_promotion_slot_readiness_evaluator_prompt.yaml`

현재 PT1의 주요 슬롯은 다음과 같다.

- `core_subject`
- `target_audience`
- `viewer_problem`
- `main_benefit`
- `proof_source`
- `cta_goal`
- `benchmark_transfer_intent`
- `production_constraints`

이 구조는 상품홍보 관점에서는 실용적이지만, 요구사항 기준으로는 질문의 기준이 아직 “레퍼런스 바이럴 구조”보다 “상품홍보 필수 슬롯”에 더 가깝다.

현재 prompt는 `benchmark_compact.hook_pattern`, `story_pattern`, `viral_reason`, `transferable_points`를 참고하지만, 질문 축 자체는 `target_audience`, `viewer_problem`, `main_benefit`, `proof_source`, `cta_goal` 중심이다. 즉, 레퍼런스 구조를 설명한 뒤 “이 구조를 사용자 콘텐츠에 어떻게 적용할지” 묻는 경험이 일관되게 강제되어 있지 않다.

또한 기존 완료 문서 `docs/plans/completed/2026-04-18-fast-pt1-product-promotion.md`에는 “PT1은 부족 슬롯 질문 캔버스”라는 설계가 남아 있다. 이번 변경 이후에는 이 표현을 “PT1은 레퍼런스 구조 적용 정보를 한 번에 수집하는 단계”로 바꿔 해석해야 한다.

## 3. 목표

이번 작업의 목표는 `PRODUCT_PROMOTION`만 대상으로, PT1/P2/최종 기획 생성의 기준을 레퍼런스 분석 기반으로 재정렬하는 것이다.

구체 목표:

1. PT1 질문은 카테고리 고정 질문이 아니라 레퍼런스 분석 기반 질문으로 생성한다.
2. PT1은 다음 5개 공통 축을 반드시 수집 대상으로 삼는다.
   - 후킹
   - 스토리 구조
   - 핵심 메시지 / 강조 포인트
   - 원하는 시청자 반응
   - CTA
3. 상품홍보 카테고리는 질문의 기준이 아니라 표현 보정값으로 사용한다.
4. 상품홍보 카테고리는 부족 정보 판단과 최종 변환 방향에는 강하게 반영한다.
5. P2는 PT1에서 부족하거나 모호한 정보만 1~3개 질문으로 보완한다.
6. 최종 산출물은 최소 4개 Scene 역할을 명확히 분리한다.
   - Scene 1: Hook
   - Scene 2: Context / Problem
   - Scene 3: Proof / Story
   - Scene 4: CTA / Closing
7. 각 Scene에는 장면 설명, 대본/자막, 촬영가이드, 기획 산출 근거가 포함되어야 한다.

## 4. 명시적 비목표

이번 작업에서 하지 않는 것:

- 8개 카테고리별 고정 질문폼을 만들지 않는다.
- 상품홍보 외 카테고리 런타임을 구현하지 않는다.
- 카테고리별 정답 슬롯 체계를 확장하지 않는다.
- fallback으로 낮은 품질의 최종 분석/기획 산출물을 사용자에게 제공하지 않는다.
- 프론트 API 계약을 불필요하게 깨지 않는다.

이번 작업은 “상품홍보 PT1/P2/기획 생성 기준을 레퍼런스 기반으로 재정렬하는 작업”이다.

## 5. 핵심 설계 원칙

### 5.1 질문의 기준은 레퍼런스 분석이다

질문은 다음 구조를 가져야 한다.

```text
이 레퍼런스 영상은 [분석된 바이럴 포인트]를 활용했습니다.
상품홍보형으로 바꾸면, 이 구조를 제품/서비스의 어떤 변화, 장점, 근거, 행동 유도로 적용할까요?
```

나쁜 방향:

```text
어떤 상품홍보 영상을 만들고 싶나요?
```

좋은 방향:

```text
이 레퍼런스는 초반에 강한 결과를 먼저 보여줘 시선을 잡았습니다.
상품홍보형으로 바꾼다면, 제품을 통해 가장 먼저 보여줄 수 있는 변화나 장점은 무엇인가요?
```

### 5.2 사용자는 기획자가 아니라 사실 제공자다

사용자에게 훅 카피, 촬영 구도, 컷 순서, 감정 연출을 직접 만들게 하지 않는다.

사용자에게 받아야 하는 것은 다음이다.

- 제품/서비스가 실제로 제공하는 변화
- 보여줄 수 있는 근거 장면
- 타겟이 겪는 문제
- 남기고 싶은 메시지
- 유도하고 싶은 행동
- 레퍼런스 구조 중 적용하고 싶은 방향

### 5.3 카테고리는 보정값이다

현재는 `PRODUCT_PROMOTION`만 사용한다.

상품홍보 카테고리는 세 지점에서만 사용한다.

1. PT1 질문 표현 조정
   - 레퍼런스 훅을 제품 변화/장점/혜택 질문으로 변환한다.
2. P2 부족 정보 판단
   - 상품/강점/증명 장면/CTA가 없으면 부족으로 판단한다.
3. 최종 기획안 변환
   - 문제 제기, 제품 장점, 사용 장면/근거, 구매/문의 CTA 중심으로 결과를 만든다.

## 6. 새로운 PT1 정보 구조

기존 상품홍보 슬롯은 완전히 버리지 않는다. 대신 레퍼런스 기반 공통 축을 상위 계약으로 추가하고, 기존 슬롯은 상품홍보 실행에 필요한 하위 필드로 매핑한다.

### 6.1 신규 상위 축

`reference_hook_application`

- 목적: 초반 3초에서 레퍼런스의 훅 구조를 사용자 상품홍보에 어떻게 적용할지 수집한다.
- 상품홍보 매핑:
  - 제품 사용 후 변화
  - 제품의 가장 강한 장점
  - 전후 비교 가능한 결과
  - 문제 상황을 깨는 반전
- 기존 슬롯 매핑:
  - `main_benefit`
  - `viewer_problem`
  - `proof_source`

`reference_story_application`

- 목적: 레퍼런스의 전개 방식을 사용자 상품홍보에 어떤 순서로 적용할지 수집한다.
- 선택지 예:
  - 결과 먼저
  - 문제 제기 후 해결
  - 사용 과정 먼저
  - 전후 비교 중심
  - AI 추천
- 기존 슬롯 매핑:
  - `benchmark_transfer_intent`
  - `viewer_problem`
  - `proof_source`

`core_message`

- 목적: 영상이 끝난 뒤 시청자에게 남길 인식을 결정한다.
- 상품홍보 선택지 예:
  - 제품 장점 강조
  - 사용 후 변화 강조
  - 가격/가성비 강조
  - 신뢰/검증 강조
  - 문제 해결 강조
  - 직접 입력
- 기존 슬롯 매핑:
  - `core_subject`
  - `main_benefit`
  - `proof_source`

`desired_viewer_reaction`

- 목적: 시청자가 어떤 감정/행동 전 단계 반응을 보이길 원하는지 결정한다.
- 선택지 예:
  - 구매 욕구
  - 정보성 납득
  - 신뢰
  - 공감
  - 댓글 반응
  - 저장/공유 욕구
- 기존 슬롯 매핑:
  - `target_audience`
  - `main_benefit`
  - `cta_goal`

`cta_intent`

- 목적: 영상 마지막 행동 유도를 결정한다.
- 선택지 예:
  - 상세페이지 이동
  - 구매/문의 유도
  - 댓글 문의
  - 저장/공유
  - 팔로우
  - CTA 없이 마무리
- 기존 슬롯 매핑:
  - `cta_goal`

### 6.2 기존 슬롯 유지 기준

기존 슬롯은 내부 실행 계약으로 유지한다.

- `core_subject`: 상품명/모델/서비스명/핵심 기능
- `target_audience`: 상품홍보 대상 세그먼트
- `viewer_problem`: 타겟이 겪는 문제
- `main_benefit`: 제품 사용 후 변화
- `proof_source`: 보여줄 수 있는 근거 장면
- `cta_goal`: 행동 목적지
- `benchmark_transfer_intent`: 레퍼런스에서 적용할 구조
- `production_constraints`: 촬영 조건

하지만 프론트에 보이는 질문은 이 슬롯명을 직접 드러내는 방식보다, 레퍼런스 구조 적용 질문으로 표현한다.

## 7. PT1 질문 생성 설계

### 7.1 입력 컨텍스트

PT1 질문 생성에는 전체 raw payload를 넣지 않는다. 현재 compact 정책은 유지한다.

다만 `benchmark_compact`는 기존보다 레퍼런스 질문 생성에 필요한 구조 필드를 명확히 가져야 한다.

필요 필드:

```json
{
  "hook_pattern": "초반에 어떤 방식으로 시선을 잡았는가",
  "story_pattern": "어떤 순서로 설득/몰입을 만들었는가",
  "cta_pattern": "어떤 행동을 유도하기 쉬운 구조인가",
  "emotion_pattern": "어떤 감정 반응을 만들었는가",
  "retention_pattern": "왜 계속 보게 만드는가",
  "proof_pattern": "무엇을 근거로 신뢰를 만들었는가",
  "transferable_points": [],
  "avoid_points": []
}
```

현재 `build_benchmark_compact_context()`에는 `hook_pattern`, `story_pattern`, `editing_pattern`, `viral_reason`, `transferable_points`, `avoid_points`, `reference_style_keywords`가 있다. 여기에 다음 필드를 추가한다.

- `cta_pattern`
- `emotion_pattern`
- `retention_pattern`
- `proof_pattern`
- `reference_question_seed`

`reference_question_seed`는 LLM 질문 생성에서 바로 쓸 수 있는 3~5개 구조 요약이다.

예:

```json
[
  {
    "axis": "hook",
    "insight": "초반에 강한 결과를 먼저 보여줘 시선을 잡음",
    "product_promotion_application": "제품 사용 후 가장 먼저 보여줄 변화나 장점을 묻는다"
  },
  {
    "axis": "story",
    "insight": "결과를 보여준 뒤 과정/근거로 설득함",
    "product_promotion_application": "결론 먼저 보여줄지, 문제 제기 후 해결할지 묻는다"
  }
]
```

### 7.2 질문 개수

기본 PT1 질문은 5개 축을 기준으로 한다.

- 후킹
- 스토리 구조
- 핵심 메시지 / 강조 포인트
- 원하는 시청자 반응
- CTA

단, `core_subject`가 상품군 수준으로만 들어온 경우 상품 정보 form 질문이 최우선으로 들어간다. 이 경우 총 질문 수는 6개까지 허용한다.

정책:

- 기본: 5개
- 상품정보 form 필요: 최대 6개
- 이미 충분히 채워진 축은 생략 가능
- 단, `reference_hook_application`, `reference_story_application`, `cta_intent` 중 부족한 축은 우선 노출

### 7.3 질문 카드 출력 계약

기존 계약은 유지하되, 레퍼런스 기반 정보를 강화한다.

필드:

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

추가 권장 필드:

- `questionAxis`
  - `hook`
  - `story`
  - `message`
  - `reaction`
  - `cta`
  - `product_fact`
- `referenceApplication`
  - 레퍼런스 구조를 상품홍보에 어떻게 바꾸는 질문인지 설명

프론트 호환을 위해 신규 필드는 optional로 추가한다.

### 7.4 질문 예시

후킹 질문:

```json
{
  "questionId": "q_reference_hook_application",
  "slotKey": "reference_hook_application",
  "questionAxis": "hook",
  "title": "초반 시선 고정",
  "referenceInsight": "이 레퍼런스는 초반에 강한 결과를 먼저 보여줘 시선을 잡았습니다.",
  "question": "상품홍보형으로 바꾼다면, 제품을 통해 가장 먼저 보여줄 수 있는 변화나 장점은 무엇인가요?",
  "responseType": "text",
  "allowCustom": true,
  "reasonWhyAsked": "Scene 1 Hook에서 시청자가 바로 이해할 제품 변화로 사용합니다."
}
```

스토리 구조 질문:

```json
{
  "questionId": "q_reference_story_application",
  "slotKey": "reference_story_application",
  "questionAxis": "story",
  "title": "전개 방식",
  "referenceInsight": "이 레퍼런스는 결과를 먼저 보여준 뒤 과정으로 설득력을 만들었습니다.",
  "question": "이 제품 영상은 어떤 순서가 가장 적합할까요?",
  "responseType": "single_choice",
  "options": [
    {"id": "result_first", "label": "결과 먼저", "value": "제품 사용 후 변화를 먼저 보여준다"},
    {"id": "problem_solution", "label": "문제 후 해결", "value": "불편을 먼저 보여주고 제품으로 해결한다"},
    {"id": "proof_first", "label": "근거 먼저", "value": "성능이나 사용 장면을 먼저 보여준다"},
    {"id": "ai_recommend", "label": "AI 추천", "value": "레퍼런스 구조와 상품 정보를 기준으로 AI가 전개 방식을 정한다"}
  ],
  "allowCustom": true
}
```

핵심 메시지 질문:

```json
{
  "questionId": "q_core_message",
  "slotKey": "core_message",
  "questionAxis": "message",
  "title": "남길 메시지",
  "referenceInsight": "이 레퍼런스는 단순한 장면보다 결과가 왜 의미 있는지 남기는 구조입니다.",
  "question": "시청자가 이 제품에 대해 가장 기억했으면 하는 인식은 무엇인가요?",
  "responseType": "single_choice",
  "options": [
    {"id": "benefit", "label": "사용 후 변화", "value": "제품 사용 후 달라지는 변화를 기억하게 한다"},
    {"id": "proof", "label": "검증/신뢰", "value": "직접 보여준 근거로 믿을 수 있게 한다"},
    {"id": "value", "label": "가성비/가격", "value": "가격 대비 가치가 크다는 인식을 남긴다"},
    {"id": "problem", "label": "문제 해결", "value": "기존 불편을 해결해주는 제품으로 기억하게 한다"}
  ],
  "allowCustom": true
}
```

원하는 시청자 반응 질문:

```json
{
  "questionId": "q_desired_viewer_reaction",
  "slotKey": "desired_viewer_reaction",
  "questionAxis": "reaction",
  "title": "시청자 반응",
  "referenceInsight": "이 레퍼런스는 부러움, 대리만족, 댓글 반응을 유도하는 구조입니다.",
  "question": "이 상품홍보 영상에서는 어떤 반응을 가장 만들고 싶나요?",
  "responseType": "single_choice",
  "options": [
    {"id": "purchase_desire", "label": "구매 욕구", "value": "바로 써보고 싶다는 구매 욕구"},
    {"id": "trust", "label": "신뢰", "value": "직접 검증된 제품이라는 신뢰"},
    {"id": "empathy", "label": "공감", "value": "내 상황에도 필요하다는 공감"},
    {"id": "save_share", "label": "저장/공유", "value": "나중에 다시 보거나 공유하고 싶은 반응"},
    {"id": "comment", "label": "댓글 반응", "value": "가격, 구매처, 사용법을 묻는 댓글 반응"}
  ]
}
```

CTA 질문:

```json
{
  "questionId": "q_cta_intent",
  "slotKey": "cta_intent",
  "questionAxis": "cta",
  "title": "마지막 행동",
  "referenceInsight": "이 레퍼런스는 댓글과 후속 반응을 유도하기 좋은 마무리 구조를 갖고 있습니다.",
  "question": "상품홍보형으로 바꾼다면 마지막에 어떤 행동을 유도할까요?",
  "responseType": "single_choice",
  "options": [
    {"id": "detail_page", "label": "상세페이지", "value": "상세페이지에서 제품 정보를 확인하게 한다"},
    {"id": "purchase", "label": "구매/문의", "value": "구매 또는 문의로 이어지게 한다"},
    {"id": "comment", "label": "댓글 문의", "value": "댓글로 가격이나 사용법을 묻게 한다"},
    {"id": "save_share", "label": "저장/공유", "value": "저장하거나 공유하게 한다"},
    {"id": "follow", "label": "팔로우", "value": "후속 제품 콘텐츠를 위해 팔로우하게 한다"}
  ]
}
```

## 8. P2 보완 질문 설계

P2는 긴 대화 단계가 아니다. PT1 답변을 평가한 뒤 부족하거나 모호한 축만 1~3개 질문한다.

### 8.1 P2 작동 조건

P2는 다음 경우에만 작동한다.

- PT1 필수 축 중 비어 있는 축이 있음
- 답변이 너무 추상적이라 Scene으로 변환하기 어려움
- 상품홍보 실행에 필요한 최소 사실이 부족함
- 레퍼런스 구조 적용 방향이 불명확함

P2가 작동하지 않아야 하는 경우:

- 모든 축이 usable 이상이고 blocking 정보가 없음
- weak 정보만 남아 있고 AI가 충분히 보완 가능한 경우
- 사용자가 카피/촬영 구도/컷 순서를 쓰지 않았다는 이유만으로는 질문하지 않음

### 8.2 상품홍보 P2 부족 판단

상품홍보에서 blocking에 가까운 부족 정보:

- 제품/서비스가 무엇인지 알 수 없음
- 제품이 제공하는 변화나 장점이 없음
- 보여줄 수 있는 근거 장면이 없음
- CTA 목적지가 없음
- 레퍼런스 구조를 제품 홍보로 어떻게 적용할지 전혀 없음

weak로만 볼 정보:

- 모델명은 없지만 제품군, 장점, 증명 장면, CTA가 있음
- 타겟이 넓지만 문제/효익/증명 장면이 명확함
- 촬영 장소가 없지만 proof_source로 실제 장면이 충분히 추론됨
- 시청자 반응이 추상적이지만 CTA와 메시지가 명확함

### 8.3 P2 질문 예시

후킹 적용이 부족한 경우:

```text
레퍼런스는 초반에 강한 결과를 먼저 보여줘 시선을 잡았습니다.
이 제품은 첫 3초에 어떤 변화나 장점을 가장 먼저 보여줄 수 있나요?
```

근거 장면이 부족한 경우:

```text
이 구조는 말보다 눈에 보이는 근거가 있을 때 설득력이 강해집니다.
집이나 촬영 현장에서 바로 보여줄 수 있는 제품 사용 장면은 무엇인가요?
```

CTA가 부족한 경우:

```text
레퍼런스는 마지막 반응 유도가 명확할수록 전환이 좋아지는 구조입니다.
이 영상의 마지막 행동은 상세페이지 확인, 구매 문의, 댓글 문의 중 어디에 가장 가깝나요?
```

## 9. 최종 기획 생성 설계

최종 기획 생성은 PT1/P2 답변을 레퍼런스 구조에 매핑해 만든다.

### 9.1 상품홍보 변환 규칙

레퍼런스 구조가 “성취/결과 먼저”라면:

- 상품홍보형에서는 제품 사용 후 변화/혜택을 먼저 보여준다.

레퍼런스 구조가 “문제 제기 후 해결”이라면:

- 상품홍보형에서는 타겟의 불편을 먼저 보여주고 제품 사용 장면으로 해결한다.

레퍼런스 구조가 “검증/근거 중심”이라면:

- 상품홍보형에서는 데모, 전후 비교, 사용 장면을 중심으로 설득한다.

레퍼런스 구조가 “댓글/논쟁 유도”라면:

- 상품홍보형에서는 가격, 사용 조건, 필요성, 비교 포인트로 댓글 질문을 유도한다.

### 9.2 Scene 4역할 강제

최소 Scene 계약:

```json
[
  {
    "scene_number": 1,
    "scene_role": "hook",
    "purpose": "초반 이탈 방지와 가장 강한 포인트 제시"
  },
  {
    "scene_number": 2,
    "scene_role": "context_problem",
    "purpose": "상황 설명, 문제 제기, 공감 유도"
  },
  {
    "scene_number": 3,
    "scene_role": "proof_story",
    "purpose": "과정, 근거, 변화, 제품 장점 제시"
  },
  {
    "scene_number": 4,
    "scene_role": "cta_closing",
    "purpose": "행동 유도와 메시지 마무리"
  }
]
```

기존 benchmark 컷 수가 4개보다 많으면 Scene 역할은 4개 핵심 역할을 유지하되 세부 beat로 확장한다.

예:

- Scene 1 Hook
- Scene 2 Problem A
- Scene 3 Problem B
- Scene 4 Product Reveal
- Scene 5 Proof
- Scene 6 Benefit
- Scene 7 CTA

단, 최종 산출물 검증에서는 4대 역할이 모두 존재해야 한다.

### 9.3 각 Scene 필수 항목

각 Scene에는 다음 항목이 있어야 한다.

- `scene_role`
- `role_purpose`
- `subject`
- `visual_direction`
- `subtitle_text`
- `narration`
- `director_note`
- `planning_rationale`
- `reference_mapping`
- `must_show`
- `must_say`

현재 generation artifact에는 `scene_role`, `subject`, `subtitle_text`, `narration`, `director_note`, `reference_dimensions`, `must_show`, `must_say` 등이 존재한다. 여기에 `planning_rationale`, `reference_mapping`, `role_purpose`를 generation prompt와 validation에서 강화한다.

## 10. 코드 변경 계획

### Phase 1. 계약 정의

수정 대상:

- `src/platform/planning/pt1_question_profiles.py`
- `src/platform/planning/pt1_question_engine.py`
- `tests/test_pt1_question_engine.py`

작업:

- `PRODUCT_PROMOTION_REFERENCE_AXES` 추가
  - `hook`
  - `story`
  - `message`
  - `reaction`
  - `cta`
- 축별 slot 매핑 정의
- 기존 `PRODUCT_PROMOTION_PRIORITY_SLOTS`를 보존하되 PT1 질문 target 계산에 reference axis 우선순위 반영
- `questionAxis`, `referenceApplication` optional 필드 normalize 지원
- 기존 프론트 계약이 깨지지 않도록 `slotKey`는 계속 제공

성공 기준:

- 기존 PT1 테스트 통과
- 신규 axis 질문 normalize 테스트 추가
- 상품정보 form이 필요한 경우 product fact 질문이 1순위로 유지됨

### Phase 2. benchmark compact context 확장

수정 대상:

- `src/platform/planning/pt1_question_engine.py`
- `src/platform/planning/planning_runtime_bridge.py`
- 필요 시 `src/platform/benchmark/*`

작업:

- `build_benchmark_compact_context()`에 다음 필드 추가
  - `cta_pattern`
  - `emotion_pattern`
  - `retention_pattern`
  - `proof_pattern`
  - `reference_question_seed`
- `analysis_evidence_summary`, `normalized_analysis_tabs`, `deep_dive_analysis`, `benchmark_breakdown`에서 해당 값 추출
- 정보가 없을 때도 일반 fallback 문장을 넣는 대신 “unknown/empty”와 안전한 기본 설명을 구분

성공 기준:

- PT1 prompt에 레퍼런스 기반 질문 생성 단서가 명확히 들어감
- prompt length가 기존 목표 범위에서 크게 벗어나지 않음
- raw payload 전체 주입 없음

### Phase 3. PT1 prompt 재작성

수정 대상:

- `src/agent/prompts/planning/categories/product_promotion/product_promotion_pt1_fast_question_prompt.yaml`

작업:

- prompt 철학을 “상품홍보 필수 슬롯 질문”에서 “레퍼런스 구조를 상품홍보로 적용하기 위한 질문”으로 변경
- 5개 공통 축을 명시
- 각 질문은 반드시 `reference_insight`를 포함하도록 강제
- 질문 본문은 레퍼런스 구조 설명 후 상품홍보 적용 질문으로 작성하도록 강제
- 카테고리 고정 폼 확장 금지 명시
- 사용자가 카피/촬영 구도/연출을 직접 쓰지 않도록 금지
- `core_subject` 상품정보 form 정책은 유지

성공 기준:

- 신규 테스트 fixture에서 질문 5개가 reference axis 기준으로 생성됨
- 각 질문에 `referenceInsight`가 존재
- 질문이 “어떤 영상을 만들고 싶나요?”처럼 추상적으로 나오지 않음

### Phase 4. readiness evaluator 재정렬

수정 대상:

- `src/agent/prompts/planning/categories/product_promotion/product_promotion_slot_readiness_evaluator_prompt.yaml`
- `src/platform/planning/slot_readiness.py`
- `tests/test_pt1_question_engine.py`

작업:

- 기존 슬롯 점수는 유지
- 상위 축 점수 추가 또는 context_summary 안에서 축별 증거를 평가
- P2 종료 조건을 다음 기준으로 재정의
  - 상품/서비스 식별 가능
  - 후킹 적용 방향 있음
  - 스토리 전개 방향 있음
  - 핵심 메시지 있음
  - 원하는 반응 또는 CTA 있음
  - 보여줄 근거 장면 또는 사용 장면 있음
- weak와 blocking을 더 엄격히 분리
- 카피/구도/컷 순서 미제공은 blocking 금지

성공 기준:

- PT1 5축 답변이 충분하면 P2 없이 `ready_to_finalize=true`
- 상품 장점/근거/CTA가 없으면 P2 질문 생성
- weak만 남으면 추가 질문 없이 finalize 가능

### Phase 5. P2 selector 보강

수정 대상:

- `src/platform/planning/pt2_question_selector.py`
- `src/platform/planning/pt2_detail_gap_engine.py`
- `src/agent/prompts/planning/categories/product_promotion/product_promotion_pt2_micro_question_rewrite_prompt.yaml`

작업:

- P2 gap 후보를 기존 슬롯뿐 아니라 reference axis 기준으로도 생성
- 최대 1~3개 질문 제한 유지
- 질문 문구는 반드시 레퍼런스 구조를 먼저 설명하고 부족한 적용 정보를 묻도록 변경
- 같은 의미의 질문 반복 방지

성공 기준:

- `reference_hook_application` 부족 시 hook 보완 질문 생성
- `proof_source` 부족 시 근거 장면 보완 질문 생성
- `cta_goal` 부족 시 CTA 보완 질문 생성
- 충분하면 P2 질문 0개

### Phase 6. planning LLM blueprint 강화

수정 대상:

- `src/agent/prompts/planning/shared/heavy/planning_reference_forensics_prompt.yaml`
- `src/agent/prompts/planning/shared/heavy/planning_selection_policy_prompt.yaml`
- `src/agent/prompts/planning/shared/heavy/planning_blueprint_prompt.yaml`
- `src/platform/planning/planning_llm_engine.py`
- `tests/test_planning_llm_engine.py`

작업:

- `reference_dimension_cards`에 hook/story/message/reaction/cta 축을 명시적으로 반영
- `selection_policy`가 레퍼런스 구조를 상품홍보 변환 규칙으로 정리하도록 변경
- `storyboard_rewrite_plan`에 최소 4대 scene role을 강제
- 각 beat에 `planning_rationale`, `reference_mapping`, `role_purpose`를 포함하도록 prompt/schema 보강

성공 기준:

- winning angle이 제품/서비스 중심이어도 레퍼런스 hook/story/CTA 구조를 반영
- storyboard beat에 hook/context_problem/proof_story/cta_closing 역할이 모두 존재
- evidence_pack에서 어떤 레퍼런스 단서를 어떤 Scene에 썼는지 확인 가능

### Phase 7. generation prompt 및 validation 강화

수정 대상:

- `src/platform/generation/generation_artifacts.py`
- `src/utils/artifact_validation.py`
- `tests/test_runtime_entrypoints.py`

작업:

- scene role 4대 축 검증 추가
- 각 scene에 planning rationale/reference mapping 누락 시 validation 실패 처리
- CTA scene 누락, proof scene 누락, hook scene 누락 시 품질 실패 처리
- benchmark cut count 적합성은 유지하되, 컷 수 맞추기 때문에 Scene 역할이 반복/붕괴되지 않도록 검증

성공 기준:

- 최종 script/filming guide에서 Scene 1~4 역할이 분리됨
- 같은 장면/대사가 반복되어 4대 역할이 무너지는 결과가 validation에서 걸림
- 각 scene의 기획 산출 근거가 프론트 렌더링 가능한 형태로 보존됨

### Phase 8. 문서 최신화

수정 대상:

- `docs/product/planning-flow.md`
- `docs/product/planning-pt1-question-inventory.md`
- `docs/product/categories/product-promotion-pt1.md`
- `docs/product/category-question-matrix.md`
- 필요 시 Notion API Reference

작업:

- “카테고리별 고정 질문폼” 표현 제거
- PT1을 “레퍼런스 구조 적용 정보 수집 단계”로 재정의
- 상품홍보 MVP에서만 적용한다고 명시
- 프론트 처리 기준 업데이트
  - `clarifyingQuestions=[]`
  - `planningSurface.ready_to_finalize=true`
  - `canonicalSlotState`의 새 axis/slot 의미
- Scene 산출물 필수 필드 문서화

## 11. API 영향도

기본 API 순서는 유지한다.

1. `POST /benchmark`
2. `GET /benchmark-analysis`
3. 카테고리 선택 및 intake 제출
4. `GET /planning`
5. PT1 질문 답변 `POST /planning/messages`
6. `GET /planning`
7. 필요 시 P2 질문 답변
8. `finalize_planning`
9. `GET /projects/{projectId}` 또는 `GET /planning`
10. `BRIEF_APPROVED`, `currentStep=GENERATION`, `activeBriefVersionId` 확인
11. `POST /generations`
12. `GET /generations/{generationRequestId}`

계약 변경:

- `clarifyingQuestions[]` 안에 optional field 추가 가능
  - `questionAxis`
  - `referenceApplication`
- 기존 필드 제거 없음
- `slotKey`는 기존 프론트 호환을 위해 유지
- `canonicalSlotState.filled_slots`에 신규 axis 키가 들어갈 수 있음

프론트 주의:

- `slotKey`가 기존 상품홍보 슬롯만 온다고 가정하면 안 된다.
- `questionAxis`가 있으면 UI 그룹/라벨링에 사용할 수 있다.
- `referenceInsight`는 질문 카드에서 강조 표시할 수 있다.
- `ready_to_finalize=true`면 질문이 0개여도 정상이다.

## 12. 테스트 계획

### Unit tests

- PT1 질문 생성 normalize
  - `questionAxis` 보존
  - `referenceApplication` 보존
  - 기존 camelCase/snake_case 호환
- benchmark compact builder
  - hook/story/cta/emotion/proof seed 생성
- readiness evaluator fixture
  - 5축 충분 입력이면 P2 없이 종료
  - 상품 장점 없음이면 P2 필요
  - proof 없음이면 P2 필요
  - CTA 없음이면 P2 필요
- P2 selector
  - 부족 축만 질문
  - 1~3개 제한
  - 반복 질문 방지
- planning blueprint
  - 4대 scene role 존재
  - evidence_pack scene mapping 존재

### Integration tests

- 상품홍보 레퍼런스 분석 완료 후 PT1 질문 생성
- PT1 5개 답변 후 finalize 가능
- 부족 답변 입력 시 P2 1~3개 질문 생성
- P2 답변 후 finalize 가능
- generation 결과에 Scene 1~4 역할 포함

### Regression tests

- 기존 `tests.test_pt1_question_engine`
- 기존 `tests.test_planning_llm_engine`
- 기존 `tests.test_runtime_entrypoints`

## 13. 품질 기준

PT1 질문 품질:

- 모든 질문은 레퍼런스 인사이트를 포함한다.
- 질문은 사용자 상품홍보에 적용할 사실을 묻는다.
- 질문은 카피/연출/촬영 구도를 사용자에게 요구하지 않는다.
- 질문 수는 기본 5개, 최대 6개다.

P2 품질:

- 질문은 최대 3개다.
- 이미 답한 의미를 반복하지 않는다.
- weak만 남았으면 질문하지 않는다.

최종 결과 품질:

- Hook, Context/Problem, Proof/Story, CTA/Closing 역할이 모두 있다.
- 각 Scene의 역할이 서로 다르다.
- 레퍼런스 구조를 베끼지 않고 상품홍보 맥락으로 변환한다.
- 각 Scene에 기획 산출 근거가 있다.

## 14. 리스크와 대응

### 리스크 1. PT1 질문이 다시 길어질 수 있음

대응:

- 5축 고정
- 기본 5개, 최대 6개 제한
- 질문은 90자 이내 목표
- `referenceInsight`는 별도 필드로 분리해 질문 본문이 과하게 길어지지 않도록 함

### 리스크 2. 신규 axis와 기존 slot이 충돌할 수 있음

대응:

- 신규 axis는 상위 수집 계약
- 기존 slot은 내부 실행 계약
- `_extract_pt1_slot_answers()`에서 axis 답변을 기존 슬롯으로 매핑하는 계층 추가

### 리스크 3. 프론트가 기존 slotKey만 가정할 수 있음

대응:

- 기존 slotKey 제거 없음
- 신규 필드는 optional
- 문서에 신규 `questionAxis` 처리 기준 명시
- 필요하면 slotKey는 기존 슬롯으로 두고 questionAxis만 신규 축으로 제공하는 호환 모드 적용

### 리스크 4. LLM이 레퍼런스 구조 설명 없이 일반 질문을 만들 수 있음

대응:

- prompt 출력 전 검사 강화
- `referenceInsight` 누락 시 normalize 단계에서 reject 또는 fallback 보강
- 테스트 fixture 추가

### 리스크 5. 최종 산출물이 benchmark cut count 맞추기에 끌려 Scene 역할이 반복될 수 있음

대응:

- 최소 4대 scene role 검증 추가
- cut count 확장은 4대 역할 내부 beat 확장으로만 허용
- 반복 scene role은 가능하지만 핵심 역할 누락은 실패 처리

## 15. 구현 체크리스트

- [x] `PRODUCT_PROMOTION_REFERENCE_AXES` 정의
- [x] PT1 question normalize에 `questionAxis`, `referenceApplication` 보존
- [x] axis 답변을 기존 상품홍보 slot으로 매핑하는 함수 추가
- [x] `benchmark_compact`에 cta/emotion/retention/proof/question seed 추가
- [x] `product_promotion_pt1_fast_question_prompt.yaml` 재작성
- [x] readiness evaluator에 reference axis 충분성 반영
- [x] P2 selector가 axis gap을 질문하도록 보강
- [x] P2 micro question prompt를 레퍼런스 구조 기반으로 수정
- [x] planning reference forensics prompt에 5축 구조 반영
- [x] planning blueprint prompt에 4대 Scene 역할 강제
- [x] generation validation에 4대 Scene 역할 검증 추가
- [x] API 문서와 제품 문서 최신화
- [x] PT1/P2/generation 회귀 테스트 추가
- [ ] 실제 로그에서 PT1 질문 문구와 Scene 결과 샘플 검수

## 16. 권장 구현 순서

1. 문서와 contract부터 확정한다.
2. PT1 질문 생성만 먼저 변경한다.
3. readiness/P2 종료 조건을 변경한다.
4. planning blueprint에 4대 Scene 역할을 반영한다.
5. generation validation을 강화한다.
6. 프론트 API 문서를 최신화한다.
7. 실제 레퍼런스 3개로 end-to-end 샘플을 검수한다.

이 순서를 지켜야 중간에 프론트 계약이 흔들리지 않고, PT1 질문 품질 변화와 최종 산출물 품질 변화를 분리해서 검증할 수 있다.
