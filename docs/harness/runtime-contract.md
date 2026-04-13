# Runtime Contract

## 문서 목적

- `bukae-ai`가 하네스에 대해 어떤 입력을 받고 어떤 출력 surface를 돌려줘야 하는지 정의한다.

## 검증 대상

- 레퍼런스 영상 분석 contract
- 슬롯 인터뷰 contract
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
  - upload platforms
  - shoot environment
  - initial idea seed
- observable
  - `fixed_inputs`
  - `missing_fields`
  - `input_quality`
  - `raw_input_summary`
- contract
  - 사용자는 분석 요약을 다시 본 뒤 고정 입력을 잠가야 한다.
  - category / face exposure / duration / platform / shoot plan은 선택형-first로 수집한다.
  - 촬영 여부는 별도로 묻지 않고 `shootEnvironment`로 촬영 / 제작 환경을 받는다.
  - `shootEnvironment`가 비어 있으면 follow-up slot으로 남긴다.
  - 사용자가 이미 가진 아이디어는 `oneLineIntro` 기반 planning seed로 전달한다.

### 3. 슬롯 인터뷰

- 입력
  - `filled_slots`
  - `required_slots`
  - `chat_history`
  - `latest_generation_feedback`
- observable
  - `candidate_angles`
  - `decision_cards`
  - `clarifying_questions`
  - `planning_status`
  - `ready_for_approval`

### 4. 기획안 생성

- 입력
  - 분석 근거
  - filled slots
  - revision note
- observable
  - `creative_brief`
  - `creative_brief_review`
  - `planning_summary`
  - `approval_blockers`

### 5. 산출물 생성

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
- category별 required slot은 존재하지만 문서의 새 5대 슬롯 모델과 완전히 일치하지는 않는다.
