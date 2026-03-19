# BUKAE Planning Agent 계약서

## 1. 문서 목적

이 문서는 현재 MVP에서 Planning Agent가 받아야 하는 입력과 반환해야 하는 출력 계약을 정의한다.

이 문서의 역할은 하나다.

- planning의 의미 계약을 하나로 고정하고, 다른 레이어가 같은 의미를 공유하게 한다.

즉, Planning Agent 구현체가 어떻게 바뀌더라도 아래 입출력 계약은 먼저 유지해야 한다.

주의:

- 이 문서의 canonical 키 표기는 `snake_case`다.
- API / Temporal signal / persistence boundary에서 `camelCase`를 쓰더라도, 그 차이는 bridge가 흡수한다고 본다.

## 2. Planning Agent의 현재 역할

Planning Agent는 더 이상 긴 인터뷰형 정보 수집 봇이 아니다.

현재 역할:

- benchmark 분석과 유저 입력 연결
- 기획 방향 제안
- 옵션 비교
- 빠진 핵심 의사결정 질문 제시
- 브리프 초안 정리
- adaptation / risk 보정

현재 비역할:

- benchmark URL 처리
- storage 업로드
- DB 저장
- 승인 처리
- generation 실행

## 3. 입력 원칙

1. raw form 전체를 직접 읽지 않는다.
2. 정규화된 중간 객체를 입력으로 받는다.
3. 구조화 가능한 사실값 수집은 intake form이 맡는다.
4. Planning Agent는 전략 보조에만 집중한다.

## 4. 레이어별 표현 규칙

현재 기준:

- Planning Agent canonical 입력 / 출력 계약은 `snake_case`
- DB 저장 시 의미가 같은 필드는 이 계약을 기준으로 매핑한다.
- API / workflow boundary에서는 현재 코드 기준 `camelCase`를 사용할 수 있다.

예:

- `message_type` <-> `messageType`
- `ready_for_approval` <-> `readyForApproval`

중요:

- 이 문서는 transport payload를 직접 정의하는 문서가 아니다.
- boundary payload 예시는 [TEMPORAL_WORKFLOW_SPEC.md](/Users/sehyeon/bukae/bukae-ai/TEMPORAL_WORKFLOW_SPEC.md)를 우선한다.

## 5. 최상위 입력 스키마

```json
{
  "project_context": {},
  "benchmark_profile": {},
  "benchmark_dna": {},
  "reference_selection": {},
  "intake_context": {},
  "product_fact_sheet": {},
  "project_brief_draft": {},
  "adaptation_rules": {},
  "risk_report": {},
  "planning_context": {}
}
```

## 6. 입력 블록 정의

### 6.1 `project_context`

역할:

- 현재 프로젝트 / 세션 / planning mode 메타정보

필수 필드:

- `project_id`
- `category`
- `planning_mode`

권장 필드:

- `user_id`
- `planning_session_id`
- `current_step`
- `brief_version_no`
- `locale`
- `timezone`

### 6.2 `benchmark_profile`

역할:

- planning에서 바로 읽는 benchmark 요약

필수 필드:

- `video_type`
- `hook_summary`
- `edit_pace`

권장 필드:

- `subtitle_density`
- `narration_mode`
- `persuasion_structure`
- `target_audience_guess`

### 6.3 `benchmark_dna`

역할:

- benchmark의 구조 / 리듬 / 설득 패턴

현재는 유연성을 위해 object 형태로 받되, 아래 축은 유지한다.

- `hook_pattern`
- `edit_rhythm`
- `subtitle_style`
- `voice_style`
- `persuasion_pattern`

### 6.4 `reference_selection`

역할:

- 유저가 실제로 가져가고 싶은 benchmark 요소

필수 필드:

- `selected_dimensions`

허용 예시:

- `structure`
- `edit_style`
- `subtitle_style`
- `tone`
- `hook_idea`
- `demo_style`
- `overall_feel`

### 6.5 `intake_context`

역할:

- intake 제출 상태와 누락 필드 요약

필수 필드:

- `category`
- `required_fields_completed`
- `missing_fields`

### 6.6 `product_fact_sheet`

역할:

- planning / generation이 읽는 구조화 facts

필수 필드:

- `product_name`
- `core_problem`
- `core_benefits`
- `target_customer`
- `cta_goal`

권장 필드:

- `product_url`
- `one_line_intro`
- `proof_points`
- `price_or_offer`
- `face_exposure_plan`
- `narration_style`
- `target_duration_sec`
- `must_include_phrases`
- `avoid_phrases`

### 6.7 `project_brief_draft`

역할:

- planning 전 단계에서 만들어진 브리프 초안

필수 필드:

- `objective`
- `target_audience`
- `core_message`

권장 필드:

- `hook_direction`
- `tone_direction`
- `cta_direction`
- `editing_direction`
- `must_keep`
- `must_avoid`
- `risk_memo`

### 6.8 `adaptation_rules`

역할:

- benchmark에서 유지할 것 / 바꿀 것 / 복제 금지 규칙

필수 필드:

- `keep_rules`
- `change_rules`

권장 필드:

- `copy_guardrails`

### 6.9 `risk_report`

역할:

- planning 시점에서 고려할 위험 요소

필수 필드:

- `risk_items`

권장 필드:

- `copy_risk_level`
- `claim_risk_level`
- `safe_borrowing_rules`

### 6.10 `planning_context`

역할:

- 현재 planning 대화와 세션 상태

필수 필드:

- `planning_status`
- `messages`

권장 필드:

- `previous_candidate_angles`
- `previous_decision_cards`
- `revision_note`

`messages` 예시:

```json
{
  "role": "user",
  "message_type": "free_text",
  "content": "CTA를 더 직접적으로 바꿔줘"
}
```

## 7. 최상위 출력 스키마

```json
{
  "planning_status": "WAITING_FOR_USER",
  "candidate_angles": [],
  "decision_cards": [],
  "clarifying_questions": [],
  "updated_brief_draft": {},
  "updated_adaptation_rules": {},
  "updated_risk_report": {},
  "planning_summary": "...",
  "ready_for_approval": false
}
```

## 8. 출력 블록 정의

### 8.1 `planning_status`

허용값:

- `DRAFTING`
- `WAITING_FOR_USER`
- `READY_FOR_APPROVAL`
- `FAILED`

### 8.2 `candidate_angles`

역할:

- 유저에게 제안하는 방향 옵션

필수 필드:

- `angle_id`
- `title`
- `summary`
- `recommended`

규칙:

- 기본 2~3개
- `recommended=true`는 최대 1개

### 8.3 `decision_cards`

역할:

- 유저가 선택해야 하는 핵심 기획 결정 카드

필수 필드:

- `decision_id`
- `title`
- `options`
- `required`

권장 필드:

- `description`
- `recommended_option_id`
- `reason`

### 8.4 `clarifying_questions`

역할:

- 정말 필요한 추가 질문

필수 필드:

- `question_id`
- `title`
- `question`
- `question_type`
- `required`

규칙:

- 질문 수는 최소화
- 사실 수집 질문보다 전략 결정 질문을 우선

### 8.5 `updated_brief_draft`

역할:

- planning 이후 최신 브리프 초안

필수 필드:

- `objective`
- `target_audience`
- `core_message`
- `hook_direction`
- `cta_direction`

### 8.6 `updated_adaptation_rules`

역할:

- planning 반영 후의 최신 adaptation rules

필수 필드:

- `keep_rules`
- `change_rules`

### 8.7 `updated_risk_report`

역할:

- planning 반영 후의 최신 risk report

필수 필드:

- `risk_items`

### 8.8 `planning_summary`

역할:

- UI / projection용 압축 요약

규칙:

- 1~3문장
- 사람이 바로 읽을 수 있어야 함
- 내부 reasoning log처럼 길어지면 안 됨

### 8.9 `ready_for_approval`

역할:

- 브리프 승인 단계로 넘어갈 수 있는지 여부

`true` 조건:

- 구조적 validation 통과
- 브리프 필수 필드 충족
- 질문이 더 이상 남지 않음

## 9. validation 규칙

### 9.1 입력 validation

Planning 실행 전에 최소 아래를 검증한다.

- `project_context.category`
- `benchmark_profile`
- `reference_selection.selected_dimensions`
- `product_fact_sheet`
- `project_brief_draft`
- `planning_context.messages` 배열 여부

원칙:

- schema 위반이면 LLM / planning 실행 전에 차단한다.

### 9.2 출력 validation

최소 아래를 검증한다.

- `planning_status` 허용값
- `candidate_angles` 배열 여부
- `decision_cards` 배열 여부
- `clarifying_questions` 배열 여부
- `updated_brief_draft` 필수 필드
- `ready_for_approval` boolean

추가 의미 검증:

- `ready_for_approval=true`이면 `clarifying_questions`는 비어 있어야 한다.
- `recommended=true` angle은 최대 1개여야 한다.
- `recommended_option_id`는 실제 option 중 하나여야 한다.

## 10. 저장 연결 규칙

### 10.1 `planning_views`

다음 값을 projection으로 반영한다.

- `planning_status`
- `latest_summary`
- `candidate_angles`
- `decision_cards`
- `clarifying_questions`

### 10.2 `brief_versions`

다음 값을 `BriefVersion` 재료로 사용한다.

- `updated_brief_draft`
- `updated_adaptation_rules`
- `updated_risk_report`
- `planning_summary`

## 11. 현재 구현 메모

현재 planning activity는 이 계약을 직접 생성하는 bridge 구조를 사용한다.

즉:

- 현재 내부 로직이 완전한 독립 Planning Agent 그래프가 아니더라도
- 최종 입출력은 이 문서의 JSON 계약으로 맞춰야 한다
- workflow / persistence boundary가 `camelCase`를 요구하면 bridge에서 변환한다.

현재 기준 canonical entrypoint:

- `src.agent.planning_schema.build_planning_state_payload`

## 12. MVP에서 꼭 지킬 것

1. Planning Agent를 긴 fact-collection 챗봇으로 되돌리지 않는다.
2. 입력은 정규화 객체 기준으로 유지한다.
3. 출력은 곧바로 DB / projection / UI에 연결 가능한 구조를 유지한다.
4. `ready_for_approval` 의미를 흐리지 않는다.
5. generation 힌트를 넣더라도 이 기본 계약을 깨지 않는다.
6. `snake_case` canonical 계약과 `camelCase` transport 계약을 섞어 쓰지 않는다.
