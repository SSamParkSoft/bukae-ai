# Planning Flow

## 목적

planning은 자유대화가 아니라 `부족 슬롯을 채우는 인터뷰 -> 기획 방향 수렴 -> 브리프 승인` 흐름이다.

`bukae-ai`는 아래를 담당한다.

- 분석 결과와 고정 입력을 읽고
- 현재 비어 있는 슬롯을 계산하고
- pt.1 질문 카드를 만들고
- pt.2 대화형 보완을 통해 브리프로 수렴시킨다.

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
- 우선순위가 높은 질문 카드를 생성
- 기본은 4개를 먼저 노출하고, category상 필수 정보가 더 필요하면 최대 6개까지 확장
- 각 카드에 분석 근거와 선택지 제공
- 슬롯 충족도가 기준선에 도달할 때까지 정형 수집

### pt.2

- pt.1에서 비어 있거나 애매한 항목을 대화형으로 보완
- 선택된 방향을 더 구체적인 스토리/메시지/CTA로 정리
- 브리프 검토와 승인 / 수정 요청 연결

## Discovery

- category별 required slot을 로드한다.
- 공통 질문층과 카테고리별 질문층을 합친다.
- 이미 채워진 값은 제거한다.
- `idea_maturity`와 `canonicalSlotState`를 함께 보고 인터뷰 모드를 결정한다.
- `idea_maturity`는 `coreMaterial`과 초기 응답 구체성으로 내부 추론한다.
- 부족 슬롯 중 우선순위가 높은 질문을 기본 4개, 필요 시 최대 6개까지 pt.1 카드로 surface 한다.

## pt.1 질문 계약

질문 카드는 아래 typed surface를 지향한다.

- `questionId`
- `slotKey`
- `title`
- `referenceInsight`
- `question`
- `options`
- `allowCustom`
- `required`
- `reasonWhyAsked`

답변 제출 계약:

- 프론트엔드는 질문/선택지를 생성하지 않고 `clarifyingQuestions`를 그대로 렌더링한다.
- `clarifyingQuestions`는 deterministic slot 질문을 기본값으로 만들고, planning LLM이 성공하면 질문 문구/선택지/근거를 `clarifying_question_overrides`로 보정한다.
- LLM 보정이 실패하거나 Gemini 설정이 없으면 deterministic 질문을 그대로 사용한다.
- LLM 보정 프롬프트는 카테고리별 핵심 수집 기준과 사용자 고유 소재/증거/촬영 가능 장면 수집을 우선한다.
- LLM 출력은 너무 짧은 질문, 중복 선택지, 허용되지 않은 slot, 슬롯 중복을 제거하고 남은 값만 overlay한다.
- pt.1 선택 답변은 기존 `POST /planning/messages`를 재사용하되 `messageType=slot_answer`로 제출한다.
- 답변 payload에는 `answer_source=planning_pt1`, `question_id`, `slot_key`, `selected_option_id`, `selected_option_label`, `selected_option_value`를 담는다.
- AI runtime은 `payload.slot_key`와 선택 값을 `filled_slots`, `project_brief`, `fact_sheet`에 반영한 뒤 다음 질문/브리프 상태를 다시 계산한다.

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
