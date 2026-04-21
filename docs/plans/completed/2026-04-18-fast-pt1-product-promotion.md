# Fast Pt.1 Product Promotion Plan

Status: completed
Completed at: 2026-04-21

## 완료 요약

- `PRODUCT_PROMOTION` fast pt.1 엔진이 `pt1_question_engine.py`, `slot_readiness.py`, planning activities, planning runtime bridge에 반영됐다.
- intake 제출은 fast pt.1 질문 생성만 수행하고, `slot_answer`는 경량 병합, `workspace_entered` 이후 heavy planning이 실행되는 경계가 구현됐다.
- 최신 구현은 자유서술 LLM 분류, 상품군 vague 판단, 상품정보 form, pt.1 답변의 pt.2 context 병합을 포함한다.

## 목적

MVP에서는 `PRODUCT_PROMOTION`만 우선 안정화한다.

`AI 기획 pt.1`은 무거운 planning 엔진을 실행하는 단계가 아니라, 상품홍보 기획에 필요한 부족 슬롯을 빠르게 질문 카드로 수집하는 단계다. `planning_llm_engine`의 blueprint / critic / repair 루프는 `pt.2` 진입 이후 대화형 planning에 국한한다.

## 최종 사용자 흐름

1. 사용자가 benchmark URL을 제출하고 분석 결과를 확인한다.
2. 사용자가 기획 프리세팅을 제출한다.
3. backend는 intake를 저장하고 Temporal `submitIntake` signal을 보낸다.
4. AI worker는 fast pt.1 질문 생성 경로만 실행한다.
5. frontend는 `clarifyingQuestions`가 준비될 때까지 큰 `bukae.svg` 로고 인디케이터만 보여준다.
6. 사용자는 pt.1 질문 최대 6개에 답한다.
7. 사용자가 `다음 단계`를 누르면 `workspace_entered` planning message가 저장된다.
8. `workspace_entered` 이후부터 heavy planning 엔진이 pt.2 대화형 워크스페이스에서 실행된다.

## 범위

- 이번 MVP 범위는 `PRODUCT_PROMOTION` only다.
- 다른 category는 alias 또는 fallback으로 `PRODUCT_PROMOTION` 질문 프로필을 사용해도 된다.
- pt.1 질문 생성은 LLM 1회 호출을 목표로 한다.
- pt.1 질문 생성이 실패하거나 지연되면 rule-based fallback 질문을 즉시 반환한다.
- pt.1에서는 후보 기획안 생성, blueprint 생성, critic bundle, repair loop를 실행하지 않는다.

## Product Promotion Slot Profile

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

- `target_audience`
- `viewer_problem`
- `main_benefit`
- `cta_goal`
- `benchmark_transfer_intent`
- `proof_source`

pt.1 질문은 우선 슬롯 중 비어 있거나 `vague`인 슬롯을 최대 6개까지 고른다.

## Readiness Level

- `BLOCKED`: 핵심 소재 또는 상품홍보 맥락이 없음.
- `INSUFFICIENT`: 소재는 있으나 타겟 / 문제 / CTA 중 2개 이상 부족.
- `DRAFTABLE`: pt.2 대화형 planning을 시작할 수 있음.
- `ACTIONABLE`: 촬영가이드 / 스크립트 초안 생성이 가능.
- `HIGH_CONFIDENCE`: 타겟, 문제, 장점, 근거, CTA, 제작 제약이 모두 구체적.

MVP에서 pt.2 진입 기준은 `DRAFTABLE` 이상이다.

## Fast Pt.1 Context

LLM에는 전체 benchmark raw payload를 넣지 않는다. 아래 compact context만 전달한다.

```json
{
  "category": "PRODUCT_PROMOTION",
  "user_intake": {
    "core_material": "",
    "face_exposure_plan": "",
    "target_duration_sec": 30,
    "shoot_planned": true,
    "shoot_environment": ""
  },
  "slot_state": {
    "filled_slots": {},
    "missing_slots": [],
    "priority_slots": []
  },
  "benchmark_compact": {
    "hook_pattern": "",
    "story_pattern": "",
    "editing_pattern": "",
    "viral_reason": "",
    "transferable_points": [],
    "avoid_points": [],
    "reference_style_keywords": []
  }
}
```

## LLM 호출 정책

- 모델: `gemini-3.1-flash-lite-preview`
- 호출 횟수: 1회
- 프롬프트 목표 길이: 4k-8k chars
- 출력: `questions` 최대 6개
- timeout 목표: 6-8초
- 실패 시 fallback 질문 반환

LLM 역할:

- 부족 슬롯 중 질문할 항목을 고른다.
- 사용자 입력과 benchmark compact context에 맞춰 질문 문구를 개인화한다.
- 각 질문의 선택지를 3-5개 만든다.

LLM이 책임지지 않는 것:

- category별 필수 슬롯 체계
- readiness 계산
- pt.1 통과 조건
- heavy planning blueprint 생성

## 출력 Contract

fast pt.1 결과는 기존 `PlanningResponse` surface를 재사용한다.

```json
{
  "planningStatus": "WAITING_FOR_USER",
  "planningMode": "pt1_fast",
  "latestSummary": "기획 질문이 준비되었습니다.",
  "candidateAngles": [],
  "decisionCards": [],
  "clarifyingQuestions": [],
  "canonicalSlotState": {
    "readiness_level": "INSUFFICIENT",
    "required_slots": [],
    "priority_slots": [],
    "filled_slots": {},
    "missing_slots": [],
    "blocking_slots": []
  },
  "planningArtifacts": {
    "pt1_question_context": {}
  },
  "readyForApproval": false,
  "sourceType": "fast_pt1_questions"
}
```

## Pt.1 Answer 처리

pt.1 답변은 기존 endpoint를 유지한다.

- endpoint: `POST /projects/{id}/planning/messages`
- `messageType`: `slot_answer`
- `payload.answer_source`: `planning_pt1`
- payload 필수값:
  - `question_id`
  - `slot_key`
  - `selected_option_id`
  - `selected_option_label`
  - `selected_option_value`
  - optional `custom_value`

MVP 정책:

- `slot_answer`는 pt.1 슬롯 저장 / 경량 병합만 수행한다.
- `slot_answer`마다 heavy planning pipeline을 실행하지 않는다.
- heavy planning은 `workspace_entered` 이후부터 실행한다.

## Pt.2 Trigger

pt.2 진입은 `workspace_entered` planning message로 기록한다.

```json
{
  "messageType": "workspace_entered",
  "payload": {
    "transition_type": "pt1_complete",
    "answered_question_ids": [],
    "answered_count": 0,
    "planning_session_id": ""
  }
}
```

AI runtime은 이 메시지를 heavy planning 시작 트리거로 해석한다.

## 구현 작업 순서

1. `PRODUCT_PROMOTION` fast pt.1 slot profile 추가.
2. benchmark compact summary builder 추가.
3. fast pt.1 question engine 추가.
4. fallback question set 추가.
5. `handle_intake_submission`을 fast pt.1 경로로 변경.
6. `handle_planning_message`에서 `slot_answer`와 `workspace_entered` 분기.
7. backend projection이 `planningMode=pt1_fast`, `clarifyingQuestions`, `canonicalSlotState`를 그대로 노출하는지 확인.
8. frontend pt.1 readiness 기준이 새 `canonicalSlotState`와 맞는지 확인.
9. tests 추가.

## 성공 기준

- 기획 프리세팅 제출 후 pt.1 질문이 10초 이내 표시된다.
- pt.1 질문은 최대 6개다.
- `PRODUCT_PROMOTION`에서 target, problem, benefit, CTA, benchmark transfer가 우선 질문으로 나온다.
- pt.1에서는 blueprint / critic / repair heavy planning pipeline이 돌지 않는다.
- pt.2 진입 시 heavy planning pipeline이 시작된다.
- pt.1 답변은 pt.2 context에 반영된다.
- fallback만으로도 pt.1 화면이 깨지지 않는다.
