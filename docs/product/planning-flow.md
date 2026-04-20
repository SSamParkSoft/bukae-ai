# Planning Flow

## 목적

planning은 자유대화가 아니라 `부족 슬롯을 채우는 인터뷰 -> 기획 방향 수렴 -> 브리프 승인` 흐름이다.

`bukae-ai`는 아래를 담당한다.

- 분석 결과와 고정 입력을 읽고
- 현재 비어 있는 슬롯을 계산하고
- pt.1 질문 카드를 빠르게 만들고
- pt.2부터 대화형 planning 엔진으로 브리프를 수렴시킨다.

MVP 기준에서는 `PRODUCT_PROMOTION`을 우선 지원한다. 다른 category는 추후 확장 대상이며, 현재 구현에서는 상품홍보 질문 프로필로 fallback 할 수 있다.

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
- `shootPlanned`
- `shootEnvironment`
- `coreMaterial`

원칙:

- `shootPlanned`는 legacy nullable field로 남을 수 있지만, planning 품질 기준의 핵심 제약은 `shootEnvironment`다.
- `shootPlanned=true`이면 `shootEnvironment`가 비어 있지 않아야 한다.
- 별도 자유 seed 필드는 현재 UI 기준 필수 전제가 아니다.

## pt.1 / pt.2 역할 분리

### pt.1

- 부족 슬롯 계산
- `PRODUCT_PROMOTION` slot profile 기준으로 우선순위가 높은 질문 카드를 생성
- LLM 호출은 최대 1회만 사용하고, 실패하면 rule-based fallback 질문을 반환
- 기본은 4개를 먼저 노출하고, 상품홍보 필수 정보가 더 필요하면 최대 6개까지 확장
- 각 카드에 분석 근거와 선택지 제공
- 슬롯 충족도가 기준선에 도달할 때까지 정형 수집
- 후보 기획안 생성, blueprint 생성, critic bundle, repair loop는 실행하지 않음

### pt.2

- pt.1에서 비어 있거나 애매한 항목을 대화형으로 보완
- 선택된 방향을 더 구체적인 스토리/메시지/CTA로 정리
- 브리프 검토와 승인 / 수정 요청 연결
- heavy planning 엔진은 `workspace_entered` 이후 pt.2에서 실행

## Discovery

- category별 required slot을 로드한다.
- 공통 질문층과 카테고리별 질문층을 합친다.
- 이미 채워진 값은 제거한다.
- `idea_maturity`와 `canonicalSlotState`를 함께 보고 인터뷰 모드를 결정한다.
- `idea_maturity`는 `coreMaterial`과 초기 응답 구체성으로 내부 추론한다.
- 부족 슬롯 중 우선순위가 높은 질문을 기본 4개, 필요 시 최대 6개까지 pt.1 카드로 surface 한다.
- 질문 생성 중에는 frontend가 질문 대기 문구 카드 대신 큰 `bukae.svg` 로고 인디케이터를 보여준다.

## pt.1 질문 계약

질문 카드는 아래 typed surface를 지향한다.

- `questionId`
- `slotKey`
- `title`
- `referenceInsight`
- `question`
- `responseType`: 기본 `single_select_with_custom`, 상품 구체화처럼 사용자가 직접 상세 정보를 적어야 하는 경우 `form`
- `options`
- `allowCustom`
- `fields`: `responseType=form`일 때 사용. 예: `product_name`, `product_url`, `price_point`, `key_features`, `differentiator`, `proof_material`
- `submitLabel`
- `required`
- `reasonWhyAsked`

답변 제출 계약:

- 프론트엔드는 질문/선택지를 생성하지 않고 `clarifyingQuestions`를 그대로 렌더링한다.
- `clarifyingQuestions`는 fast pt.1 question engine이 만든다.
- fast pt.1 question engine은 `PRODUCT_PROMOTION` 기준표, intake fixed inputs, benchmark compact context만 사용한다.
- 전체 benchmark raw payload를 prompt에 넣지 않는다.
- 사용자가 직접 텍스트필드에 적은 값은 rule만으로 판단하지 않는다.
- AI runtime은 pt.1 질문 생성 전에 직접 입력 텍스트들을 모아 `pt1_text_field_classifier_prompt` LLM 1회 호출로 분류한다.
- 분류 대상은 intake `core_material`, `shoot_environment`, `raw_input_summary`, pt.1 직접입력/폼 필드 답변이다.
- 분류 결과는 `generic_product_category`, `concrete_product_info`, `target_audience`, `viewer_problem`, `main_benefit`, `proof_source`, `cta_goal`, `shoot_environment`, `other` 중 하나로 기록한다.
- `core_subject`가 `generic_product_category` 또는 `concreteness=generic`이면 상품정보 폼을 유지한다. `concrete_product_info`이면 상품정보 폼을 다시 묻지 않고 다음 부족 슬롯으로 넘어간다.
- LLM 보정이 실패하거나 timeout되면 deterministic fallback 질문을 그대로 사용한다.
- LLM prompt는 상품홍보 핵심 수집 기준과 사용자 고유 소재/증거/촬영 가능 장면 수집을 우선한다.
- LLM 출력은 너무 짧은 질문, 중복 선택지, 허용되지 않은 slot, 슬롯 중복을 제거하고 남은 값만 overlay한다.
- pt.1 선택 답변은 기존 `POST /planning/messages`를 재사용하되 `messageType=slot_answer`로 제출한다.
- 답변 payload에는 `answer_source=planning_pt1`, `question_id`, `slot_key`, `selected_option_id`, `selected_option_label`, `selected_option_value`, 선택적으로 `custom_value`를 담는다.
- `responseType=form` 답변은 `answer_type=form`, `field_values`를 함께 담는다. runtime은 `field_values`를 사람이 읽을 수 있는 slot summary로 병합한다.
- AI runtime은 `message_type=slot_answer`이고 `payload.answer_source=planning_pt1`인 메시지만 pt.1 답변으로 흡수한다.
- AI runtime은 `payload.slot_key`와 선택 값을 `filled_slots`에 반영하되, pt.1 답변마다 heavy planning pipeline을 실행하지 않는다.
- `workspace_entered` 이후 pt.2에서 누적된 slot answer를 `project_brief`, `fact_sheet`, planning state에 반영한다.
- `workspace_entered`, `pt1_complete`, `refresh_request` 같은 control message는 slot answer나 revision note로 흡수하지 않는다.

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

필드 충분성 평가는 규칙 기반 점수로 만들지 않는다. `slot_readiness_evaluator_prompt`를 통해 `gemini-3.1-flash-lite-preview`가 각 필드를 0~3점으로 평가하고, 실패하면 재시도한다. 재시도 후에도 유효한 JSON/score가 나오지 않으면 낮은 품질의 기본값으로 대체하지 않고 planning activity 실패로 남긴다.

LLM 평가 결과는 `canonicalSlotState.slot_readiness`, `canonicalSlotState.planning_readiness`, `planningArtifacts.slot_readiness`, `planningArtifacts.planning_readiness`에 노출한다.

pt.2 진입 기준은 MVP에서 `DRAFTABLE` 이상이다.

## pt.1 -> pt.2 전환 계약

- frontend는 `clarifyingQuestions`가 없을 때 다음 단계 진입을 막는다.
- 기본 활성화 기준은 required slot 최소 3개 충족과 priority slot 상위 2개 충족이다.
- pt.2 진입 이벤트는 `messageType=workspace_entered` planning message로 전달된다.
- payload는 `transition_type=pt1_complete`, `planning_session_id`, `answered_question_ids`, `answered_count`, `selected_angle_id`를 포함한다.
- legacy `pt1_complete`는 현재 session의 workspace 진입 marker로만 호환 처리한다.

## Planning LLM 라우팅

- pt.1 질문 생성은 `gemini-3.1-flash-lite-preview` 단일 호출을 목표로 한다.
- pt.1 prompt 목표 길이는 4k-8k chars 범위다.
- pt.1 질문 생성 timeout 목표는 6-8초다.
- pt.1에서 heavy planning review / critic / repair route는 실행하지 않는다.
- pt.2부터 기존 planning LLM route를 사용한다.

원칙:

- option-first
- evidence-grounded
- default 4 cards, max 6 cards
- selected answer can be serialized into `planning/messages`

## Conditional follow-up

- 답변이 비어 있거나 너무 추상적이면 같은 슬롯에 대해 최대 2회까지 보완 질문을 허용한다.
- revise / refresh 흐름이면 `reopened_slots`, `priority_slots`, `requested_values`를 같이 반영한다.
- `shootEnvironment`가 비어 있으면 supporting slot이지만 planning 품질상 중요 follow-up으로 취급한다.

## Synthesis

- 필수 슬롯 충족도가 기준선에 도달하면 pt.2 workspace로 넘어간다.
- pt.2에서는 메시지와 기존 응답을 바탕으로
  - 기획 방향 요약
  - 핵심 후킹 문구
  - 전체 영상 흐름
  - target reaction
  - CTA 방향
  를 수렴시킨다.

## 출력

- `candidate_angles`
  - 보조 surface
- `clarifying_questions`
  - pt.1 primary surface
- `canonical_slot_state`
  - readiness / missing / reopened state의 기준
- `creative_brief`
- `creative_brief_review`
- `approval_blockers`
