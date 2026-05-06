# Planning Flow

## 목적

planning은 `필수 필드 수집 -> 디테일 보강 -> 최종 생성` 흐름이다.

`bukae-ai`는 아래를 담당한다.

- 분석 결과와 고정 입력을 읽고
- pt.1에서 canonical field를 전부 수집하고
- 필요할 때만 pt.2에서 detail gap을 대화형으로 보강하고
- 정보가 충분해진 시점에만 heavy planning을 1회 실행해 기획안/스크립트를 만든다.

MVP 기준에서는 `PRODUCT_PROMOTION`만 우선 지원한다.
단, `PRODUCT_PROMOTION`은 상품 판매 전용이 아니라 홍보/전환형 콘텐츠로 해석한다.
상품, 서비스, 장소, 레시피, 이벤트, 강의, 계정, 콘텐츠, 캠페인처럼 사용자의 행동을 유도하는 대상을 포함한다.

## 입력

- 레퍼런스 영상 분석 결과
- 카테고리
- 얼굴 노출 방식
- 목표 길이
- 촬영 여부 / 촬영 환경
- 핵심 영상 소스
- planning message
- 최신 generation feedback

## planning 전에 고정되는 값

- category
- face exposure mode
- target duration bucket
- `shootEnvironment`
- `coreMaterial`

원칙:

- `shootPlanned`는 UI helper로만 남기고, planning 품질 기준의 핵심 제약은 `shootEnvironment`다.
- `shootEnvironment`가 비어 있으면 supporting slot follow-up 후보로 남긴다.
- 별도 자유 seed 필드는 현재 UI 기준 필수 전제가 아니다.

## pt.1 / pt.2 / final generation 역할 분리

### pt.1

- canonical field를 전부 채우는 단계다.
- `PRODUCT_PROMOTION` slot profile 기준으로 우선순위가 높은 질문 카드를 생성한다.
- 질문 수에는 인위적 상한을 두지 않는다. 필요한 슬롯만큼 모두 묻는다.
- 각 카드에 분석 근거와 선택지 또는 폼 필드를 제공한다.
- heavy planning, blueprint, critic, repair loop는 실행하지 않는다.

### pt.2

- pt.1에서 필드는 모두 채워졌지만 디테일이 부족한 항목만 대화형으로 보완한다.
- pt.2는 field existence가 아니라 `specificity / persuasion / proof / shootability / CTA clarity` 부족분을 메우는 단계다.
- pt.2에서는 heavy planning을 실행하지 않는다.
- pt.2는 `다음 질문 1개 선정 -> 사용자 답변 병합 -> sufficiency 재판정` 루프로만 동작한다.

### final generation

- pt.1만으로 충분하거나, pt.2 보강 후 충분하다고 판단되면 heavy planning을 1회 실행한다.
- 이 1회 실행에서만 blueprint, critic, repair, execution polish, script/filming guide generation을 수행한다.
- 즉 heavy planning은 질문 생성 엔진이 아니라 최종 생성 엔진이다.

## Discovery

- category는 고정 질문폼을 고르는 기준이 아니라, 레퍼런스 구조를 어떤 콘텐츠 방향으로 변환할지 정하는 보정값이다.
- 공통 입력, 레퍼런스 분석 요약, category별 canonical 실행 슬롯을 canonical slot state로 정리한다.
- 이미 채워진 값은 제거한다.
- pt.1에서는 레퍼런스의 hook/story/message/reaction/CTA/proof 구조를 사용자 콘텐츠에 적용하기 위해 부족한 사용자 사실을 surface 한다.
- pt.2에서는 비어 있는 슬롯이 아니라 detail gap이 큰 슬롯을 surface 한다.
- 질문 생성 중에는 frontend가 큰 `bukae.svg` 로고 인디케이터를 보여준다.

## pt.1 질문 계약

질문 카드는 아래 typed surface를 지향한다.

- `questionId`
- `slotKey`
- `questionAxis`: `product_fact`, `hook`, `story`, `message`, `reaction`, `cta`, `proof` 중 하나. UI 그룹/라벨링에 사용할 수 있는 optional field.
- `title`
- `referenceInsight`
- `referenceApplication`: 레퍼런스 작동 원리를 현재 홍보 대상 질문으로 어떻게 바꿨는지 설명하는 optional field.
- `question`
- `responseType`: 기본 `single_select_with_custom`, 홍보 대상 구체화처럼 사용자가 직접 상세 정보를 적어야 하는 경우 `form`
- `options`
- `allowCustom`
- `fields`: `responseType=form`일 때 사용. 예: `product_name`, `product_url`, `price_point`, `key_features`, `differentiator`, `proof_material`
- `submitLabel`
- `required`
- `reasonWhyAsked`

답변 제출 계약:

- 프론트엔드는 질문/선택지를 생성하지 않고 `clarifyingQuestions`를 그대로 렌더링한다.
- `clarifyingQuestions`는 fast pt.1 question engine이 만든다.
- fast pt.1 question engine은 `PRODUCT_PROMOTION` canonical slot, intake fixed inputs, benchmark compact context를 사용한다.
- 질문 문구의 기준은 상품홍보 고정 문항이 아니라 레퍼런스 영상의 바이럴 구조와 홍보 대상 유형이다.
- `slotKey`는 기존 상품홍보 실행 슬롯 호환을 위해 유지하고, `questionAxis`는 레퍼런스 구조 축을 표현한다.
- `questionAxis` 기반 답변이 오면 runtime은 기존 상품홍보 슬롯으로 정규화한다.
  - `hook -> viewer_problem`
  - `story -> benchmark_transfer_intent`
  - `message -> main_benefit`
  - `reaction -> target_audience`
  - `cta -> cta_goal`
  - `proof -> proof_source`
  - `product_fact -> core_subject`
- 전체 benchmark raw payload를 prompt에 넣지 않는다.
- 사용자가 직접 텍스트필드에 적은 값은 rule로 판단하지 않는다.
- AI runtime은 pt.1 질문 생성 전에 직접 입력 텍스트들을 모아 `product_promotion_pt1_text_field_classifier_prompt` LLM 1회 호출로 분류한다.
- 분류 대상은 intake `core_material`, `shoot_environment`, `raw_input_summary`, pt.1 직접입력/폼 필드 답변이다.
- 분류 결과는 `generic_product_category`, `concrete_product_info`, `target_audience`, `viewer_problem`, `main_benefit`, `proof_source`, `cta_goal`, `shoot_environment`, `other` 중 하나로 기록한다.
- classifier는 추가로 `promotionSubjectType`을 보존할 수 있다. 값은 `product`, `service`, `recipe`, `place`, `event`, `course`, `content`, `campaign`, `other` 중 하나다.
- 분류 결과는 `source_prefill.subject_card`, `source_prefill.slot_prefill`로 정규화해 `canonicalSlotState.source_prefill`과 planning artifacts에 보존한다.
- 직접 입력 분류에는 deterministic / rule-based fallback을 사용하지 않는다.
- LLM 분류가 실패하면 재시도 후에도 성공하지 않으면 activity를 실패로 처리한다.
- `core_subject`가 `generic_product_category`, `concreteness=generic`, 또는 `needsDetailForm=true`이면 홍보 대상 상세정보 폼을 유지한다. `concrete_product_info`이고 `needsDetailForm=false`이면 상세정보 폼을 다시 묻지 않고 다음 부족 슬롯으로 넘어간다.
- 상세정보 form의 field key는 기존 DTO 호환을 위해 유지하지만, field label과 placeholder는 LLM이 홍보 대상 유형에 맞게 생성한다. 예를 들어 recipe는 `레시피 이름`, `핵심 재료 및 조리 방식`, place는 `장소/매장 이름`, `대표 메뉴/공간 특징`처럼 노출될 수 있다.
- LLM prompt는 상품홍보 핵심 수집 기준과 사용자 고유 소재/증거/촬영 가능 장면 수집을 우선한다.
- LLM 출력은 너무 짧은 질문, 중복 선택지, 허용되지 않은 slot, 슬롯 중복을 제거하고 남은 값만 overlay한다.
- normalize 이후 target slot 질문이 빠진 경우에는 전체 activity를 실패시키지 않고, 누락 slot만 `PRODUCT_PROMOTION_FALLBACK_QUESTIONS`의 안전 질문으로 채운다.
  - 이 fallback은 점수/충분성 판단이 아니라 질문 surface 복구 전용이다.
  - `source=fallback`을 남겨 운영 로그와 QA에서 LLM 누락을 식별할 수 있어야 한다.
  - LLM 호출 실패, timeout, 텍스트 분류 실패는 낮은 품질 기본값으로 대체하지 않고 실패 surface로 남긴다.
- pt.1 선택 답변은 기존 `POST /planning/messages`를 재사용하되 `messageType=slot_answer`로 제출한다.
- 답변 payload에는 `answer_source=planning_pt1`, `question_id`, `slot_key`, `selected_option_id`, `selected_option_label`, `selected_option_value`, 선택적으로 `custom_value`를 담는다.
- 신규 프론트는 선택적으로 `question_axis` 또는 `questionAxis`를 함께 보낼 수 있다. 보내지 않아도 기존 `slot_key`만으로 동작한다.
- `responseType=form` 답변은 `answer_type=form`, `field_values`를 함께 담는다. runtime은 `field_values`를 사람이 읽을 수 있는 slot summary로 병합한다.
- AI runtime은 `message_type=slot_answer`이고 `payload.answer_source=planning_pt1`인 메시지만 pt.1 답변으로 흡수한다.
- AI runtime은 `payload.slot_key`와 선택 값을 `filled_slots`에 반영하되, pt.1 답변마다 heavy planning pipeline을 실행하지 않는다.
- pt.2에서도 사용자 답변은 canonical field memory에만 반영하고, heavy planning은 실행하지 않는다.
- `planning_workspace_entered`, `refresh_request` 같은 control message는 slot answer나 revision note로 흡수하지 않는다.

## Product Promotion Fast Slot Profile

필수 슬롯:

- `core_subject`
- `target_audience`
- `viewer_problem`
- `main_benefit`
- `proof_source`
- `cta_goal`
- `benchmark_transfer_intent`
- `production_constraints`

우선 슬롯:

- `core_subject`
- `target_audience`
- `viewer_problem`
- `main_benefit`
- `cta_goal`
- `benchmark_transfer_intent`
- `proof_source`

`core_subject`는 단순 카테고리명만 있으면 충족으로 보지 않는다. 예를 들어 `로봇청소기`, `청소기`, `화장품`처럼 상품군만 들어오면 vague로 판정한다. 이때 pt.1은 선택지형이 아니라 상품정보 폼을 띄워 `상품명/모델명`, `상품 URL`, `가격대`, `핵심 기능`, `차별점`, `보여줄 수 있는 근거/장면`을 사용자가 직접 적게 한다.

readiness level:

- `BLOCKED`
- `INSUFFICIENT`
- `DRAFTABLE`
- `ACTIONABLE`
- `HIGH_CONFIDENCE`

필드 충분성 평가는 규칙 기반 점수로 만들지 않는다. `product_promotion_slot_readiness_evaluator_prompt`를 통해 `gemini-3.1-flash-lite-preview`가 각 필드를 0~3점으로 평가하고, 실패하면 재시도한다. 재시도 후에도 유효한 JSON/score가 나오지 않으면 낮은 품질의 기본값으로 대체하지 않고 planning activity 실패로 남긴다.

LLM 평가 결과는 `canonicalSlotState.slot_readiness`, `canonicalSlotState.planning_readiness`, `planningArtifacts.slot_readiness`, `planningArtifacts.planning_readiness`에 노출한다.

pt.2 진입 기준은 단순 readiness level이 아니라 아래 중 하나다.

- pt.1 질문이 모두 답변되었지만 `planning_readiness.can_generate_filming_guide`가 false
- 또는 필드는 모두 채워졌지만 detail gap evaluator가 보강 필요로 판정
- `planning_readiness.can_generate_filming_guide`가 true이고 `planning_readiness.blocking_slots=[]`이면 weak slot이 남아도 pt.2를 종료하거나 스킵한다.

## pt.1 -> pt.2 / finalize 전환 계약

- frontend는 pt.1 질문을 모두 답변하면 다음 단계 버튼을 연다.
- pt.1 결과가 `planningArtifacts.pt1_question_context.ready_to_finalize=true`이고 `clarifyingQuestions`가 비어 있으면 pt.2를 열지 않고 `finalize_planning`을 보낼 수 있다.
- pt.2 진입 이벤트는 `messageType=planning_workspace_entered` planning message로 전달된다.
- payload는 `planning_session_id`, `answered_question_ids`, `answered_count`, `selected_angle_id`를 포함한다.
- 이 이벤트는 heavy planning 시작 트리거가 아니라 `detail interview mode entered` 기록이다.
- pt.2의 `free_text` / `revision_note`는 detail-gap 질문 1개를 갱신하는 경량 루프만 실행한다.
- pt.2 답변 payload의 `question_text`와 `raw_answer`는 `pt2_context_evidence`로 보존한다.
  - LLM readiness evaluator는 이 evidence를 교차 슬롯 근거로 참고한다.
  - 예: `proof_source` 질문의 "소파 아래 먼지"와 `main_benefit` 질문의 "손도 잘 안 닿아서 편하다"는 `viewer_problem`, `production_constraints` 판단에도 참고될 수 있다.
- LLM evaluator가 `can_generate_filming_guide=true`와 `blocking_slots=[]`를 반환하면 detail-gap selector는 추가 질문을 만들지 않고 `detail_gap_state.is_sufficient=true`, `remaining_gap_count=0`, `next_question=null`을 반환한다.
- `weak_slots`는 optional improvement로만 취급한다. MVP에서는 weak slot 때문에 최종 기획안/촬영가이드 생성을 지연하지 않는다.
- pt.2에서 추가 질문이 없고 `planningArtifacts.ready_to_finalize=true` 또는 `planningSurface.ready_to_finalize=true`이면 `finalize_planning`을 보낼 수 있다.
- 최종 브리프/blueprint heavy planning은 `messageType=finalize_planning`에서만 1회 실행한다.
- 촬영가이드/스크립트 artifact는 finalize 완료 후 브리프 승인, `POST /api/v1/projects/{projectId}/generations` 순서로 생성한다.
- finalize 완료 후에만 `readyForApproval=true`와 `READY_FOR_APPROVAL` 상태를 정상 완료 신호로 사용한다.

## Planning LLM 라우팅

- pt.1 질문 생성은 `gemini-3.1-flash-lite-preview` 단일 호출을 목표로 한다.
- pt.1 prompt 목표 길이는 4k-8k chars 범위다.
- pt.1 질문 생성 timeout 목표는 6-8초다.
- pt.1에서 heavy planning review / critic / repair route는 실행하지 않는다.
- pt.2는 heavy planning route가 아니라 detail-gap evaluator + next-question selector를 사용한다.
- pt.2 충분성 판단은 Flash Lite readiness 평가 결과와 `ready_to_finalize` surface를 기준으로 한다.
- `can_generate_filming_guide=true`와 `blocking_slots=[]`가 동시에 성립하면 충분 상태로 본다. 이때 `core_subject` 같은 weak slot은 사용자에게 더 묻지 않고 AI가 일반 상품군 맥락으로 초안을 생성한다.
- heavy planning route는 final generation 직전 1회만 사용한다.

원칙:

- option-first
- evidence-grounded
- selected answer can be serialized into `planning/messages`

## Conditional follow-up

- pt.2에서는 같은 field를 2회 이상 반복 질문하지 않는다.
- 디테일이 약한 field가 여러 개여도 한 번에 1개만 묻는다.
- `production_constraints`, `proof_source`, `main_benefit`는 generation 품질에 직접 영향이 크므로 우선순위를 높게 둔다.
- `planning_readiness.blocking_slots`에 없는 슬롯은 selector가 임의로 blocking으로 승격하지 않는다.
- LLM evaluator가 score=2 usable 이상으로 판단했고 해당 슬롯에 pt.2 답변이 1회 이상 있으면, selector는 blocking 목록에 남아 있어도 같은 슬롯을 다시 묻지 않는다.
- proof 장면과 사용자 불편/효익이 함께 확인되면, 촬영 구도/감정 표현/한 문장 카피 같은 기획자 실행 디테일은 질문하지 않는다.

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
