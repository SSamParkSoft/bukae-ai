# Planning Flow

> 2026-09-08: 아래 PT1/PT2 사용자 흐름은 역사적 설명이며 실행 경로는 폐기됐다. 현재는 reference-template finalize가 기존 planner/readiness를 재사용한다. 현재 동작은 `docs/architecture/workflow-lifecycle.md`와 `docs/generated/workflow-signals.md`를 따른다.

## Historical flow (not executable)

## 목적

planning은 `fixed input 정리 -> pt.1 fast question -> pt.2 detail gap -> finalize_planning -> generation request` 흐름이다.

`bukae-ai`는 아래를 담당한다.

- 분석 결과와 고정 입력을 읽고
- category context를 해석해 맞는 planning prompt bundle을 고르고
- pt.1에서 필요한 사용자 사실만 빠르게 수집하고
- 필요할 때만 pt.2에서 detail gap을 대화형으로 보강하고
- `finalize_planning`에서만 heavy planning을 1회 실행해 브리프를 만든다.

현재 production tuning은 `PRODUCT_PROMOTION`이 가장 깊지만, 서버 contract와 prompt registry는 이미 8-category routing을 기준으로 동작한다.
`PRODUCT_PROMOTION`은 상품 판매 전용이 아니라 홍보/전환형 콘텐츠로 해석한다. 상품, 서비스, 장소, 레시피, 이벤트, 강의, 계정, 콘텐츠, 캠페인처럼 사용자의 행동을 유도하는 대상을 포함한다.

## Category Contract

- canonical category:
  - `PRODUCT_PROMOTION`, `INFORMATION`, `REVIEW`, `TUTORIAL`, `VLOG`, `SELF_NARRATIVE`, `CHALLENGE_MEME`, `INTERVIEW_TALK`
- prompt variant:
  - `product_promotion`, `information`, `review`, `tutorial`, `daily_vlog`, `self_narrative`, `challenge_meme`, `interview_talk`
- category 해석:
  - `resolve_planning_category_context()`가 `category`, `categoryVariant`, `frontendCategoryKey`, `planningCategoryKey`, `videoCategory`, `categoryKey` 계열 값을 읽어 `categoryProfile`을 만든다.
- planning bundle 목적:
  - `pt1_text_field_classifier`
  - `pt1_fast_question`
  - `slot_readiness_evaluator`
  - `pt2_micro_question_rewrite`
- prompt 파일 위치:
  - `src/agent/prompts/planning/categories/<prompt_variant>/`

## 입력

- 레퍼런스 영상 분석 결과
- 카테고리와 optional variant/front key metadata
- 얼굴 노출 방식
- 목표 길이
- 업로드 플랫폼
- 촬영 환경
- `coreMaterial`
- planning message
- 최신 generation feedback

## planning 전에 고정되는 값

- category / `categoryProfile`
- `face_plan`
- `target_duration_sec`
- `upload_platforms`
- `shootEnvironment`
- `coreMaterial`

원칙:

- `shootPlanned`는 UI helper legacy field로만 남기고, planning 품질 기준의 촬영 제약은 `shootEnvironment`다.
- `shootEnvironment`는 fixed input으로 들어오지만 current PT1 surface에서는 필요 시 `production_constraints` 질문으로 다시 수집될 수 있다.
- 별도 자유 seed 필드는 현재 canonical contract의 핵심 전제가 아니다.

## pt.1 / pt.2 / finalize 역할 분리

### pt.1

- category별 `pt1_text_field_classifier`와 `pt1_fast_question` prompt bundle을 사용한다.
- benchmark compact context만 사용한다.
- 질문 수에는 인위적 상한을 두지 않는다. 필요한 슬롯만큼 모두 묻는다.
- 각 카드에 분석 근거와 선택지 또는 form 필드를 제공한다.
- category bundle이 wording과 evidence 기준을 바꾸더라도 current DTO의 `slotKey` / `questionAxis` 이름은 shared namespace를 유지한다.
- heavy planning, blueprint, critic, repair loop는 실행하지 않는다.

### pt.2

- category별 `slot_readiness_evaluator`와 `pt2_micro_question_rewrite` prompt bundle을 사용한다.
- pt.1에서 필드는 채워졌지만 디테일이 부족한 항목만 대화형으로 보완한다.
- pt.2는 field existence가 아니라 sufficiency / proof / structure / execution viability 부족분을 메우는 단계다.
- pt.2에서는 heavy planning을 실행하지 않는다.
- pt.2는 `다음 질문 1개 선정 -> 사용자 답변 병합 -> sufficiency 재판정` 루프로만 동작한다.

### finalize / generation

- pt.1만으로 충분하거나 pt.2 보강 후 충분하다고 판단되면 `finalize_planning`에서 heavy planning을 1회 실행한다.
- 브리프 승인 후 `requestGeneration`에서 script / filming guide generation이 이어진다.
- generation prompt는 shared bundle이지만 `categoryProfile`과 normalized planning artifacts를 함께 읽는다.

## Category Profile Layer vs Current PT1 Slot Layer

planning 문서에서는 아래 두 레이어를 분리해서 본다.

### 1. category profile layer

- canonical `required_slots` / `priority_slots`는 `src/domain/category_profiles.py`가 정한다.
- `PRODUCT_PROMOTION` required slots:
  - `core_subject`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`
- non-product 기본 required slots:
  - `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `cta_goal`, `target_duration_sec`, `face_plan`, `upload_platforms`
- `REVIEW`는 여기에 `product_name`을 추가한다.

### 2. current fast PT1 question-card layer

- current `slotKey` surface:
  - `core_subject`, `target_audience`, `hook_point`, `story_direction`, `core_message`, `target_reaction`, `proof_source`, `cta_goal`, `production_constraints`
- current `questionAxis` surface:
  - `product_fact`, `audience`, `hook`, `story`, `message`, `reaction`, `cta`, `proof`, `production`
- axis mapping:
  - `product_fact -> core_subject`
  - `audience -> target_audience`
  - `hook -> hook_point`
  - `story -> story_direction`
  - `message -> core_message`
  - `reaction -> target_reaction`
  - `proof -> proof_source`
  - `cta -> cta_goal`
  - `production -> production_constraints`

주의:

- current PT1 card namespace는 category bundle이 달라도 shared shape를 유지한다.
- readiness / bridge compatibility layer에는 `viewer_problem`, `main_benefit`, `benchmark_transfer_intent`가 여전히 나타날 수 있다.
- 이 호환성 키를 current PT1 main slot 이름으로 다시 설명하지 않는다.

## pt.1 질문 계약

질문 카드는 아래 typed surface를 지향한다.

- `questionId`
- `slotKey`
- `questionAxis`
- `title`
- `referenceInsight`
- `referenceApplication`
- `question`
- `responseType`
- `options`
- `allowCustom`
- `customPlaceholder`
- `fields`
- `submitLabel`
- `required`
- `reasonWhyAsked`
- `priority`
- `source`

답변 제출 계약:

- 프론트엔드는 질문/선택지를 생성하지 않고 `clarifyingQuestions`를 그대로 렌더링한다.
- `clarifyingQuestions`는 fast pt.1 question engine이 만든다.
- fast pt.1 question engine은 category-specific prompt bundle, intake fixed inputs, benchmark compact context를 사용한다.
- 질문 문구의 기준은 고정 질문폼이 아니라 레퍼런스 구조와 category intent다.
- `slotKey`는 current shared PT1 slot namespace를, `questionAxis`는 레퍼런스 구조 축을 표현한다.
- `questionAxis` 기반 답변이 오면 runtime은 현재 slot surface로 정규화한다.
  - `product_fact -> core_subject`
  - `audience -> target_audience`
  - `hook -> hook_point`
  - `story -> story_direction`
  - `message -> core_message`
  - `reaction -> target_reaction`
  - `proof -> proof_source`
  - `cta -> cta_goal`
  - `production -> production_constraints`
- 전체 benchmark raw payload를 prompt에 넣지 않는다.
- 사용자가 직접 텍스트필드에 적은 값은 rule로 판단하지 않는다.
- AI runtime은 pt.1 질문 생성 전에 직접 입력 텍스트들을 모아 category별 `*_pt1_text_field_classifier_prompt`로 1회 분류한다.
- 분류 결과는 `source_prefill.subject_card`, `source_prefill.slot_prefill`로 정규화해 `canonicalSlotState.source_prefill`과 planning artifacts에 보존한다.
- 직접 입력 분류에는 deterministic / rule-based fallback을 사용하지 않는다.
- LLM 분류가 실패하면 재시도 후에도 성공하지 않으면 activity를 실패로 처리한다.
- `core_subject`가 generic하거나 `needsDetailForm=true`이면 form 질문을 유지한다.
- form field key는 DTO 호환을 위해 유지하지만, label과 placeholder는 category / subject type에 맞게 바뀔 수 있다.
- LLM 출력은 중복 선택지, 허용되지 않은 slot, 슬롯 중복 같은 DTO 계약 위반만 제거하고 남은 값만 overlay한다.
- normalize 이후 target slot 질문이 빠진 경우에는 한 번 더 LLM에 누락 slot만 요청한다.
  - 재시도 후에도 target slot 질문이 빠지면 activity를 실패 처리한다.
  - 질문 surface를 템플릿이나 safety bank로 보강하지 않는다.
  - LLM 호출 실패, timeout, 텍스트 분류 실패는 낮은 품질 기본값으로 대체하지 않고 failure surface로 남긴다.
- pt.1 선택 답변은 기존 `POST /planning/messages`를 재사용하되 `messageType=slot_answer`로 제출한다.
- 답변 payload에는 `answer_source=planning_pt1`, `question_id`, `slot_key`, `selected_option_id`, `selected_option_label`, `selected_option_value`, 선택적으로 `custom_value`를 담는다.
- 신규 프론트는 선택적으로 `question_axis` 또는 `questionAxis`를 함께 보낼 수 있다. 보내지 않아도 기존 `slot_key`만으로 동작한다.
- `responseType=form` 답변은 `answer_type=form`, `field_values`를 함께 담는다. runtime은 `field_values`를 사람이 읽을 수 있는 slot summary로 병합한다.
- AI runtime은 `message_type=slot_answer`이고 `payload.answer_source=planning_pt1`인 메시지만 pt.1 답변으로 흡수한다.
- AI runtime은 `payload.slot_key`와 선택 값을 `filled_slots`에 반영하되, pt.1 답변마다 heavy planning pipeline을 실행하지 않는다.
- pt.2에서도 사용자 답변은 canonical field memory에만 반영하고, heavy planning은 실행하지 않는다.
- `planning_workspace_entered`, `refresh_request` 같은 control message는 slot answer나 revision note로 흡수하지 않는다.

## 현재 readiness / sufficiency surface

- current readiness 결과는 `canonicalSlotState.slot_readiness`, `canonicalSlotState.planning_readiness`, `planningArtifacts.slot_readiness`, `planningArtifacts.planning_readiness`에 노출된다.
- readiness 평가는 category별 `slot_readiness_evaluator` prompt bundle을 호출하지만, 현재 bridge / compatibility layer에서는 아래 평가 키가 계속 보일 수 있다.
  - `core_subject`
  - `target_audience`
  - `viewer_problem`
  - `main_benefit`
  - `proof_source`
  - `cta_goal`
  - `benchmark_transfer_intent`
  - `production_constraints`
- 이 compatibility key는 question-card 주 슬롯 이름이 아니라 evaluation / bridge layer다.
- 규칙 기반 점수 fallback은 사용하지 않는다.

## pt.1 -> pt.2 / finalize 전환 계약

- frontend는 pt.1 질문을 모두 답변하면 다음 단계 버튼을 연다.
- pt.1 결과가 `planningArtifacts.pt1_question_context.ready_to_finalize=true`이고 `clarifyingQuestions`가 비어 있으면 pt.2를 열지 않고 `finalize_planning`을 보낼 수 있다.
- pt.2 진입 이벤트는 `messageType=planning_workspace_entered` planning message로 전달된다.
- payload는 `planning_session_id`, `answered_question_ids`, `answered_count`, `selected_angle_id`를 포함한다.
- 이 이벤트는 heavy planning 시작 트리거가 아니라 `detail interview mode entered` 기록이다.
- pt.2의 `free_text` / `revision_note`는 detail-gap 질문 1개를 갱신하는 경량 루프만 실행한다.
- pt.2 답변 payload의 `question_text`와 `raw_answer`는 `pt2_context_evidence`로 보존한다.
- `planning_readiness.can_generate_filming_guide=true`이고 `planning_readiness.blocking_slots=[]`이면 detail-gap selector는 추가 질문을 만들지 않고 `detail_gap_state.is_sufficient=true`, `remaining_gap_count=0`, `next_question=null`을 반환한다.
- `weak_slots`는 optional improvement로만 취급한다. weak slot만 남았다는 이유로 finalize를 막지 않는다.
- pt.2에서 추가 질문이 없고 `planningArtifacts.ready_to_finalize=true` 또는 `planningSurface.ready_to_finalize=true`이면 `finalize_planning`을 보낼 수 있다.
- 최종 브리프/blueprint heavy planning은 `messageType=finalize_planning`에서만 1회 실행한다.
- 촬영가이드/스크립트 artifact는 finalize 완료 후 브리프 승인, `POST /api/v1/projects/{projectId}/generations` 순서로 생성한다.
- finalize 완료 후에만 `readyForApproval=true`와 `READY_FOR_APPROVAL` 상태를 정상 완료 신호로 사용한다.

## 출력

- `clarifying_questions`
  - pt.1 primary surface 또는 pt.2 next question surface
- `canonical_slot_state`
  - readiness / missing / reopened state의 기준
- `detail_gap_state`
  - pt.2에서 어떤 field가 왜 약한지
- `creative_brief`
- `creative_brief_review`
- `approval_blockers`
  - heavy planning 1회 실행 후에만 확정
