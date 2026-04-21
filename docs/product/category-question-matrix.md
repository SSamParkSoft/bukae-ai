# Category Question Matrix

Owner: `bukae-ai`
Role: planning runtime slot/profile 기준 문서

이 문서는 AI worker가 카테고리별 required slot, priority slot, 질문 생성 방향, pt.2 인터뷰 전환을 판단할 때 우선하는 기준이다.  
프론트/API 렌더링 shape와 사용자 노출 문구는 `bukae-backend/docs/product/category-question-matrix.md`와 `runtime-contract.md`를 함께 본다.

## 문서 목적

이 문서는 `AI 기획 pt.1`에서 어떤 질문을 먼저 생성해야 하는지 카테고리별 기준을 정의한다.

`bukae-ai`의 planning runtime은 이 문서를 기준으로

- 카테고리별 required slot
- priority slot
- 질문 옵션 생성 방향
- pt.2 인터뷰 모드 전환

을 맞춘다.

## 전체 원칙

- pt.1은 `추천 기획안 선택 화면`이 아니라 `부족 슬롯 질문 캔버스`다.
- MVP에서는 `PRODUCT_PROMOTION`만 우선 구현한다.
- 다른 카테고리는 추후 확장 대상이며, 필요하면 상품홍보 fast profile로 fallback 할 수 있다.
- pt.1 질문 생성은 LLM 1회 또는 rule-based fallback으로 끝낸다.
- pt.1에서는 후보 기획안 생성, blueprint 생성, critic bundle, repair loop를 실행하지 않는다.
- 한 번에 기본 4개의 질문 카드를 우선 노출한다.
- category상 필수 정보가 더 필요하면 최대 6개까지 확장한다.
- 질문은 `공통 질문층 + 카테고리별 질문층`을 합쳐서 빈 슬롯만 surface 한다.
- 선택지는 제안형 우선, 직접 입력은 보조 수단으로 둔다.
- pt.2는 pt.1에서 비어 있거나 애매한 값을 대화형으로 보완하는 단계다.

## 공통 질문층

모든 카테고리에 공통으로 확인할 수 있는 슬롯:

- `goal_type`
- `target_reaction`
- `available_materials`
- `story_source_type`

이 슬롯은 category-specific slot보다 앞서기보다, `지금 인터뷰 전략을 어떻게 잡을지` 결정하는 기본 정보로 쓴다.

## 내부 추론 상태

- `idea_maturity`
  - pt.1에서 직접 질문하지 않는다.
  - `coreMaterial`의 구체성, 길이, 포함 정보량으로 1차 추정한다.
  - pt.1 카드 응답의 직접 입력 비중과 구체 표현으로 2차 보정한다.
  - pt.2 인터뷰 모드 결정에 사용한다.

## 카테고리별 상세

### 1. 상품 홍보형

- 핵심 질문 목적
  - 무엇을 소개하는지
  - 어떤 문제를 해결하는지
  - 왜 믿어야 하는지
  - 어떤 CTA를 노리는지
- 우선 슬롯
  - `core_subject`
  - `target_audience`
  - `viewer_problem`
  - `main_benefit`
  - `proof_source`
  - `cta_goal`
  - `benchmark_transfer_intent`
  - `production_constraints`
- pt.1 우선 질문 순서
  - `core_subject`
  - `target_audience`
  - `viewer_problem`
  - `main_benefit`
  - `cta_goal`
  - `benchmark_transfer_intent`
  - `proof_source`
- `core_subject`는 상품군명만 있으면 충분하지 않다.
  - 예: `로봇청소기`만 입력되면 선택지가 아니라 상품정보 폼으로 어떤 로봇청소기인지, 상품 URL, 가격대, 핵심 기능, 차별점, 촬영 가능한 데모를 받는다.
  - 이 질문은 이후 타겟, 문제, benefit, proof 선택지의 품질을 결정하므로 다른 질문보다 먼저 나올 수 있다.

### 2. 후기 / 리뷰형

- 핵심 질문 목적
  - 누가 써봤는지
  - 무엇이 달랐는지
  - 누구에게 추천/비추천할지
- 우선 슬롯
  - `review_subject`
  - `before_expectation`
  - `actual_experience`
  - `best_point`
  - `limit_or_concern`
  - `recommendation_target`

### 3. 정보 전달형

- 핵심 질문 목적
  - 무엇을 알려줄지
  - 왜 지금 중요한지
  - 시청자가 어떤 행동을 바로 해야 하는지
- 우선 슬롯
  - `info_topic`
  - `why_now`
  - `common_mistake`
  - `key_takeaway`
  - `practical_action`

### 4. 튜토리얼형

- 핵심 질문 목적
  - 무엇을 따라 하게 만들지
  - 어디서 가장 막히는지
  - 결과적으로 무엇을 할 수 있게 될지
- 우선 슬롯
  - `tutorial_goal`
  - `starting_level`
  - `step_count`
  - `hardest_step`
  - `result_expectation`

### 5. 브이로그형

- 핵심 질문 목적
  - 어떤 상황/장면/감정 흐름을 보여줄지
  - 왜 시청자가 그 일상을 볼지
- 우선 슬롯
  - `vlog_scene_context`
  - `vlog_mood`
  - `vlog_focus_point`
  - `vlog_viewer_reason`
  - `vlog_narration_mode`

### 6. 자기서사형

- 핵심 질문 목적
  - 어떤 사람이
  - 어떤 문제/욕망을 갖고 있었고
  - 무엇이 바뀌었는지
- 우선 슬롯
  - `identity_anchor`
  - `starting_tension`
  - `turning_point`
  - `change_result`
  - `audience_bridge`

### 7. 챌린지 / 밈 활용형

- 핵심 질문 목적
  - 어떤 포맷을 가져올지
  - 우리 소재와 어떻게 연결할지
  - 반응 메커니즘이 무엇인지
- 우선 슬롯
  - `meme_format`
  - `meme_connection_point`
  - `reaction_driver`
  - `novelty_twist`
  - `participation_cta`

### 8. 인터뷰 / 토크형

- 핵심 질문 목적
  - 누가 무슨 관점으로 무엇을 말하는지
  - 그 말을 믿게 만드는 근거가 무엇인지
- 우선 슬롯
  - `speaker_identity`
  - `talk_topic`
  - `main_claim`
  - `credibility_source`
  - `listener_takeaway`

### 9. 직접 입력 / 커스텀

- 핵심 질문 목적
  - 사용자가 상정한 유형이 기존 카테고리 어디에 가까운지
  - 목표, 소재, 반응, 주제를 먼저 구조화
- 우선 슬롯
  - `custom_type_description`
  - `closest_known_category`
  - `goal_type`
  - `available_materials`
  - `target_reaction`

## 질문 카드 DTO 기대값

pt.1 질문 카드용 surface는 아래 typed shape를 지향한다.

- `questionId`
- `slotKey`
- `title`
- `referenceInsight`
- `question`
- `responseType`: 기본 `single_select_with_custom`, 상세 정보가 필요한 슬롯은 `form`
- `options`
- `allowCustom`
- `fields`: `form` 질문의 입력 필드. MVP `core_subject`는 `product_name`, `product_url`, `price_point`, `key_features`, `differentiator`, `proof_material`을 사용한다.
- `submitLabel`
- `required`
- `reasonWhyAsked`

## 우선순위 계산 규칙

1. intake와 기존 fact sheet에 이미 채워진 값 제거
2. 직접 입력 텍스트는 LLM 1회 분류 결과로 `generic`, `partial`, `concrete`를 판정
3. category별 핵심 슬롯을 공통 슬롯보다 우선
4. `idea_maturity`는 `coreMaterial`과 초기 응답 구체성으로 내부 추론
5. 기본 4개를 우선 surface
6. category상 필수 정보가 더 필요하면 최대 6개까지 확장

직접 입력 텍스트 분류 정책:

- rule-based dictionary는 LLM 실패 시 fallback으로만 사용한다.
- intake `core_material`이 `generic_product_category`이면 `core_subject`는 `vague`로 남기고 상품정보 form을 띄운다.
- intake `core_material` 또는 pt.1 form 답변이 `concrete_product_info`이면 추출된 상품명/기능/차별점/가격/근거를 slot 후보로 반영한다.
- 촬영 환경, 타겟, 문제, CTA처럼 사용자가 직접 적은 텍스트도 같은 분류 결과를 통해 해당 slot에 매핑한다.

## pt.2 인터뷰 모드 분기

pt.1 이후 planning runtime은 아래 3가지 모드 중 하나를 고른다.

- `lead`
  - 아이디어가 거의 없고 AI 제안 주도가 필요
- `refine`
  - 아이디어는 있으나 구조화가 덜 됨
- `validate`
  - 이미 구체적이라 검증과 수렴이 필요

## 구현 메모

- 실제 질문 문구와 선택지 초안은 `planning-pt1-question-inventory.md`를 기준으로 구체화한다.
