# BUKAE `Project` DB 스키마 기준서

## 1. 문서 상태

- 기준일: `2026-03-26`
- 역할: `project` 플로우의 write model / projection / artifact ownership 정리

## 2. 핵심 원칙

1. 최상위 제품 엔터티는 `Project`다.
2. benchmark URL canonical ownership은 `benchmark_submissions`다.
3. generation은 승인된 `brief_versions`에서만 시작한다.
4. UI는 workflow history가 아니라 projection을 읽는다.
5. planning과 generation의 근거 데이터는 재조회 가능해야 한다.
6. 현재 구현과 목표 저장 구조가 다르면 둘을 분리해서 적는다.

## 3. 테이블 분류

### Write model

- `projects`
- `benchmark_submissions`
- `benchmark_analyses`
- `reference_selections`
- `intake_submissions`
- `product_fact_sheets`
- `planning_sessions`
- `planning_messages`
- `brief_versions`
- `generation_requests`
- `generated_artifacts`
- `project_events`

### Projection / read model

- `project_views`
- `benchmark_analysis_views`
- `planning_views`
- `brief_views`
- `generation_views`

## 4. 핵심 ownership

### `projects`

- 제품 루트
- 현재 단계 / 상태 / active brief 포인터
- 최신 benchmark URL snapshot

주의:

- `projects.benchmark_url`은 canonical 제출 기록이 아니다.

### `benchmark_submissions`

- 유저 제출 benchmark URL canonical 기록
- `source_url`, `normalized_source_url`, `platform_type`

현재 특이점:

- `FIXTURE` platform type이 추가돼 있다.
- `fixture://...`도 정식 submission 경로를 사용한다.

### `benchmark_analyses`

- benchmark 분석 결과 저장
- planning / generation 근거 데이터

현재 보존 관점:

- `benchmark_profile`
- `benchmark_dna`
- `risk_report`
- `analysis_raw_payload`

실제 활용:

- fixture benchmark도 이와 동일한 shape를 흉내 낸 payload를 만든다.

### `reference_selections`

- 사용자 선택 결과 저장
- 현재 컬럼은 비교적 얇다

현재 한계:

- UI 모델은 아직 `선호/회피/강도/우선순위`까지 구조화돼 있지 않다.
- planner는 저장된 `selected_dimensions`, `selection_notes`를 해석해 `selection_policy`로 승격한다.

### `intake_submissions`

- raw form과 normalized form 저장

현재 구현 포인트:

- `PRODUCT_PROMOTION` category 기준 `missing_fields`, `required_fields_completed`, `input_quality`를 normalized payload에 남긴다.

### `product_fact_sheets`

- planning / generation이 읽는 정규화 facts 저장

현재 구현 포인트:

- `input_quality`
- `strategic_gaps`
- `proof_points`
- `target_duration_sec`

### `planning_sessions`, `planning_messages`

- planning lifecycle와 message history 저장

### `planning_views`

- planning projection
- 현재 `planning_artifacts` JSON 컬럼이 추가돼 있다

현재 여기에 저장되는 대표 구조:

- `reference_dimension_cards`
- `selection_policy`
- `angle_scorecard`
- `winning_angle`
- `evidence_pack`
- `storyboard_rewrite_plan`
- `filming_guide_blueprint`
- `script_blueprint`
- `quality_scores`
- `approval_blockers`

### `brief_versions`

- generation의 유일한 계약서
- draft / review_ready / approved / superseded lifecycle

### `generation_requests`

- generation mode와 variant count를 포함한 요청 기록

### `generated_artifacts`

- 최종 generation 산출물 저장
- guide / script의 content payload와 metadata 보존

현재 artifact metadata / content 관점:

- `artifact_version`
- `content_checksum`
- `content_type`
- guide payload 내부의 `generation_quality_review`
- guide payload 내부의 `variant_bundle`
- guide payload 내부의 `script_payload`
- guide payload 내부의 `generation_scorecard`

## 5. 현재 projection 사용 원칙

1. UI는 `planning_views`, `brief_views`, `generation_views`를 우선 읽는다.
2. workflow state 자체를 UI의 주 조회 원천으로 보지 않는다.
3. planner / generation 품질 관련 payload는 projection 또는 artifact preview를 통해 다시 읽을 수 있어야 한다.

## 6. 현재 구현과 목표 저장 구조의 차이

### 이미 반영된 것

1. `planning_views.planning_artifacts`
2. generation artifact manifest의 checksum / version / content_type
3. intake completeness와 input quality 저장
4. generation QA payload carryover용 artifact preview 조립

### 아직 남은 것

1. object storage publication 정리
2. benchmark 파생 asset 저장 구조 정리
3. category 확장에 맞는 intake normalization schema 확장
4. selection semantics를 더 구조화한 저장 모델 검토

## 7. 지금 기준으로 꼭 기억할 것

1. benchmark 제출 기준은 `benchmark_submissions`
2. planning projection 기준은 `planning_views`
3. generation 계약 기준은 `brief_versions`
4. generation QA payload의 원본 근거는 `generated_artifacts` 쪽에 있다
