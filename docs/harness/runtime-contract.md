# Runtime Contract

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
  - `requestedReferencePoints`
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
  - `shootPlanned=true`이면 `shootEnvironment`를 같은 단계에서 조건부로 받는다.
  - `shootEnvironment`가 비어 있으면 planning follow-up 후보로 남긴다.
  - 사용자가 만들고 싶은 방향은 별도 seed field 대신 planning pt.1 질문 카드와 pt.2 대화에서 받는다.

### 3. planning pt.1 질문 카드

- 입력
  - `fixed_inputs`
  - benchmark evidence
  - `canonicalSlotState`
  - category question matrix
- observable
  - `clarifyingQuestions`
  - `canonicalSlotState`
  - `planningStatus`
  - `readyForApproval`
- contract
  - pt.1은 추천 기획안 선택 브리지 화면이 아니라 부족 슬롯 질문 카드 캔버스다.
  - 우선순위가 높은 최대 4개 질문만 동시에 surface 한다.
  - 질문은 evidence-grounded여야 한다.
  - 질문은 option-first이며, 필요하면 직접 입력을 허용한다.
  - `candidateAngles`는 있더라도 보조 surface다.
  - `다음 단계` 활성화는 단순 클릭이 아니라 `canonicalSlotState` 기반 준비도 판정을 따라야 한다.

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
  - pt.1에서 비어 있거나 애매한 항목을 추가 질문으로 보완한다.
  - revise 흐름에서는 `reopened_slots`, `requested_values`를 함께 surface 한다.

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
- category별 required slot은 존재하지만, pt.1 질문 카드 surface는 코드와 문서 간 잔여 드리프트가 남아 있을 수 있다.
- `candidateAngles` 중심의 구형 pt.1 설명은 최신 계약이 아니다.
