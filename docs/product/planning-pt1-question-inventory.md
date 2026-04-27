# Planning Pt.1 Question Inventory

Owner: `bukae-ai`
Role: planning runtime 질문 생성 기준 문서

이 문서는 AI worker가 PT1 질문을 생성/보정할 때 따르는 슬롯 및 질문 인벤토리다.  
프론트/API가 렌더링해야 하는 카드 DTO shape는 `bukae-backend/docs/product/planning-pt1-question-inventory.md`를 함께 본다.

## 목적

이 문서는 `bukae-ai` planning runtime이 `AI 기획 pt.1` 질문 카드를 생성할 때 따라야 하는 표준 질문 인벤토리다.

이 문서는 아래를 고정한다.

- 공통 질문 슬롯
- 카테고리별 우선 질문 슬롯
- 각 슬롯의 질문 문구 방향
- 대표 선택지 초안
- 질문을 묻는 이유
- pt.2에서 추가 보강해야 하는 포인트

## 기본 규칙

- MVP에서는 `PRODUCT_PROMOTION` 질문 카드만 우선 구현한다.
- pt.1 질문 생성은 `PRODUCT_PROMOTION` 기준표, intake fixed inputs, benchmark compact context를 사용한 LLM 1회 호출을 목표로 한다.
- 전체 benchmark raw payload를 질문 prompt에 넣지 않는다.
- LLM 실패 / timeout 시 낮은 품질의 rule-based fallback 질문으로 대체하지 않고 planning activity를 실패 처리한다.
- 단, LLM이 정상 JSON을 반환했지만 target slot 일부를 누락한 경우에는 누락 slot만 fallback 질문으로 보강한다.
  - fallback은 질문 surface 복구 전용이며 readiness/slot score를 규칙으로 올리지 않는다.
  - fallback 질문은 `source=fallback`으로 남긴다.
- pt.1에서는 후보 기획안 생성, blueprint 생성, critic bundle, repair loop를 실행하지 않는다.
- 질문 수에는 인위적 상한을 두지 않고, `PRODUCT_PROMOTION` canonical 8개 필드 중 부족한 항목을 모두 노출한다.
- 질문은 선택지 우선이다.
- `직접 입력`은 항상 보조 수단으로 열어둘 수 있다.
- `idea_maturity`는 직접 묻지 않고 `coreMaterial`과 초기 응답 구체성으로 내부 추론한다.
- 이미 intake나 existing fact sheet에 있는 값은 다시 묻지 않는다.

## 공통 질문 슬롯

- `goal_type`
  - 이번 영상의 1차 목적
- `target_reaction`
  - 시청자에게 기대하는 정서/행동 반응
- `available_materials`
  - 실제로 영상에 넣을 수 있는 소재
- `story_source_type`
  - 상품, 경험, 정보, 일상, 주장 중 어떤 축인지

## 카테고리별 우선 슬롯

### 상품 홍보형

- `core_subject`
- `target_audience`
- `viewer_problem`
- `main_benefit`
- `proof_source`
- `cta_goal`
- `benchmark_transfer_intent`
- `production_constraints`

pt.1 우선 질문 순서:

- `target_audience`
- `viewer_problem`
- `main_benefit`
- `cta_goal`
- `benchmark_transfer_intent`
- `proof_source`

### 후기 / 리뷰형

- `review_subject`
- `before_expectation`
- `actual_experience`
- `best_point`
- `limit_or_concern`
- `recommendation_target`

### 정보 전달형

- `info_topic`
- `why_now`
- `common_mistake`
- `key_takeaway`
- `practical_action`

### 튜토리얼형

- `tutorial_goal`
- `starting_level`
- `step_count`
- `hardest_step`
- `result_expectation`

### 브이로그형

- `vlog_scene_context`
- `vlog_mood`
- `vlog_focus_point`
- `vlog_viewer_reason`
- `vlog_narration_mode`

### 자기서사형

- `identity_anchor`
- `starting_tension`
- `turning_point`
- `change_result`
- `audience_bridge`

### 챌린지 / 밈 활용형

- `meme_format`
- `meme_connection_point`
- `reaction_driver`
- `novelty_twist`
- `participation_cta`

### 인터뷰 / 토크형

- `speaker_identity`
- `talk_topic`
- `main_claim`
- `credibility_source`
- `listener_takeaway`

### 커스텀 카테고리

- `custom_type_description`
- `closest_known_category`
- `goal_type`
- `available_materials`
- `target_reaction`

## 질문 생성 원칙

- 공통 질문층과 카테고리별 질문층을 합쳐서 빈 슬롯만 남긴다.
- 공통 질문보다 카테고리 핵심 슬롯을 더 우선한다.
- `idea_maturity`는 `coreMaterial`과 초반 응답 구체성으로 내부 추론한다.
- 기본 4장, 필요 시 최대 6장까지 확장한다.

## pt.2 인터뷰 모드

- `lead`
  - 아이디어가 거의 없고 AI 제안 주도가 필요
- `refine`
  - 아이디어는 있으나 구조화가 덜 됨
- `validate`
  - 이미 구체적이라 검증과 수렴이 필요

## 상세 참조

구체 질문 문구, 선택지 초안, 질문 이유, pt.2 보강 포인트는 backend 저장소의 아래 문서를 표준 원본으로 본다.

- [planning-pt1-question-inventory.md](/Users/sehyeon/bukae/bukae-backend/docs/product/planning-pt1-question-inventory.md)
