# Runtime Contract

> 2026-09-08 폐기 경계: 아래 PT1/PT2 질문·project benchmark·brief revision 실행 설명과 관련 운영 점검은 과거 기록이다. 해당 실행 코드는 제거됐으며 현재 기능/작업 지시로 사용하지 않는다. 현재 계약은 `docs/architecture/temporal-workflow-spec.md`와 `docs/generated/workflow-signals.md`를 따른다. 일반분석·ideation·generation/template 및 과거 결과의 읽기 계약은 별도로 유지한다.

## 문서 목적

- `bukae-ai`가 하네스에 대해 어떤 입력을 받고 어떤 출력 surface를 돌려줘야 하는지 정의한다.

## 검증 대상

- 레퍼런스 영상 분석 contract
- 고정 입력 수집 contract
- planning pt.1 질문 카드 contract
- planning pt.2 워크스페이스 contract
- 기획안 생성 contract
- 산출물 생성 contract
- failure / fallback contract

## 런타임 경계

- 입력
  - benchmark context
  - fixed inputs
  - planning messages
  - brief revision note
  - latest generation feedback
- 출력
  - benchmark analysis payload
  - planning projection payload
  - brief payload
  - generation payload
  - failure surface payload

## 단계별 observable contract

### 1. URL 입력 및 멀티모달 분석

- 입력
  - `sourceUrl`
- observable
  - `hookSummary`
  - `editPace`
  - `subtitleStyleSummary`
  - `narrationStyleSummary`
  - `benchmarkProfile`
  - `benchmarkDna`
- degraded success
  - 일부 분석 신호가 비어 있어도 구조화 payload를 반환
- hard failure
  - 다운로드 또는 핵심 분석 파이프라인이 중단돼 benchmark surface를 채우지 못함

### 2. 고정 입력 수집

- 입력
  - analysis summary surface
  - category
  - face exposure mode
  - target duration bucket
  - shoot planned toggle
  - conditional shoot environment
  - core material
- observable
  - `fixed_inputs`
  - `missing_fields`
  - `input_quality`
  - `raw_input_summary`
- contract
  - 사용자는 분석 요약을 다시 본 뒤 고정 입력을 잠가야 한다.
  - category / face exposure / duration / shoot plan은 선택형-first로 수집한다.
  - `shootEnvironment`가 비어 있으면 planning follow-up 후보로 남긴다.
  - 사용자가 만들고 싶은 방향은 별도 seed field 대신 planning pt.1 질문 카드와 pt.2 대화에서 받는다.

### 3. planning pt.1 질문 카드

- 입력
  - `fixed_inputs`
  - benchmark compact context
  - `canonicalSlotState`
  - `PRODUCT_PROMOTION` question profile
- observable
  - `clarifyingQuestions`
  - `canonicalSlotState`
  - `planningStatus`
  - `readyForApproval`
- contract
  - pt.1은 추천 기획안 선택 브리지 화면이 아니라 부족 슬롯 질문 카드 캔버스다.
  - frontend는 8개 카테고리 중 하나를 `category`로 보내고, AI는 category registry에서 해당 PT1 prompt variant를 선택한다.
  - pt.1 질문 생성은 LLM 1회 호출을 기준으로 하며, 의미 판단을 코드 fallback으로 대체하지 않는다.
  - pt.1에서는 blueprint / critic / repair heavy planning pipeline을 실행하지 않는다.
  - 질문 수는 고정 상한으로 자르지 않고 현재 부족한 슬롯/필드에 필요한 만큼 surface 한다.
  - 질문은 evidence-grounded여야 한다.
  - 질문은 option-first이며, 필요하면 직접 입력을 허용한다.
  - `candidateAngles`는 있더라도 보조 surface다.
  - `다음 단계` 활성화는 단순 클릭이 아니라 `canonicalSlotState.readiness_level` 기반 준비도 판정을 따라야 한다.
  - MVP 기준은 `readiness_level >= DRAFTABLE`이다.
  - legacy compatibility 기준은 과거 payload 읽기 전용이며, 현재 충분성 판단은 LLM readiness 결과를 따른다.
  - 질문이 아직 준비되지 않은 상태에서는 frontend가 다음 단계 진입을 막고 로고 인디케이터만 표시한다.
  - pt.1 선택 답변은 `messageType=slot_answer`, `payload.answer_source=planning_pt1`로 들어온다.
  - 답변 payload에는 `question_id`, `slot_key`, `selected_option_id`, `selected_option_label`, `selected_option_value`, 선택적으로 `custom_value`가 포함된다.
  - `slot_answer`는 pt.1 슬롯 저장 / 경량 병합만 수행하고, 답변마다 heavy planning을 실행하지 않는다.

### 4. planning pt.2 워크스페이스

- 입력
  - `filled_slots`
  - `required_slots`
  - `chat_history`
  - `latest_generation_feedback`
- observable
  - `candidate_angles`
  - `decision_cards`
  - `clarifying_questions`
  - `canonical_slot_state`
  - `planning_status`
  - `ready_for_approval`
- contract
  - pt.2는 유연한 대화형 인터뷰와 기획 워크스페이스다.
  - heavy planning 엔진은 `planning_workspace_entered` 이후부터 실행한다.
  - pt.1에서 비어 있거나 애매한 항목을 추가 질문으로 보완한다.
  - revise 흐름에서는 `reopened_slots`, `requested_values`를 함께 surface 한다.
  - pt.2 진입은 backend planning message의 `messageType=planning_workspace_entered`로 기록된다.
  - transcript에는 `planning_summary`, `candidate_angles`, `system_summary`, `refresh_request`, `planning_workspace_entered` 같은 control message가 노출되지 않아야 한다.

### 5. 기획안 생성

- 입력
  - 분석 근거
  - filled slots
  - revision note
- observable
  - `creative_brief`
  - `creative_brief_review`
  - `planning_summary`
  - `approval_blockers`

### 6. 산출물 생성

- 입력
  - 승인된 기획안
  - generation mode
- observable
  - `guidePreview`
  - `scriptPreview`
  - `generationQualityReview`
  - `variantBundle`

## 현재 구현 주의점

- fallback은 일부 경로에서 only-internal 처리라 UI 계약과 완전히 1:1은 아니다.
- `candidateAngles` 중심의 구형 pt.1 설명은 최신 계약이 아니다.
- AI runtime은 `message_type=slot_answer`이고 `payload.answer_source=planning_pt1`인 메시지만 pt.1 답변으로 흡수한다.
- `planning_workspace_entered`, `refresh_request` 등 control message는 slot answer나 revision note로 흡수하지 않는다.

## Planning LLM 라우팅

- pt.1 질문 생성은 `gemini_fast_model_name=gemini-3.1-flash-lite` 단일 호출을 목표로 한다.
- pt.1 prompt는 `PRODUCT_PROMOTION` 기준표, intake fixed inputs, benchmark compact context만 사용한다.
- pt.1 LLM 실패 / timeout / invalid JSON은 planning activity 실패로 남긴다.
- 단, LLM이 정상 JSON을 반환했지만 target slot 일부를 누락하면 누락 slot만 canonical recovery question으로 보강한다.
  - 이 보강은 질문 surface 복구 전용이며 readiness/slot score를 규칙으로 올리지 않는다.
  - recovery 질문은 `source=fallback`으로 남겨 운영 로그에서 LLM 누락을 식별한다.
- `planning_angle_judge_prompt`, critic bundle, critic arbitration, repair prompt는 pt.1에서 실행하지 않는다.
- pt.2부터 heavy planning route를 사용한다.
- 더 높은 품질 검수가 필요하면 환경변수 `PLANNING_LLM_REVIEW_ROUTE=quality` 또는 `review`로 올릴 수 있다.
