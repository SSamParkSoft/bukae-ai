# BUKAE `Project` 기능 고도화 계획서

## 1. 문서 상태

- 기준일: `2026-03-26`
- 상태: `[진행 중]`
- 목적: 현재 구현 완료 항목과 남은 기능 작업을 우선순위 기준으로 정리

## 2. 현재 제품 목표

현재 `Project` 플로우의 최종 목표는 `guide + script`를 강하게 만드는 것이다.

이를 위해 지금 가장 중요한 품질 축은 아래 둘이다.

1. `reference selection -> planning` 품질
2. `planning -> guide/script generation` 일관성

## 3. 이미 완료된 기반 작업

### benchmark / input

1. benchmark 분석 vertical slice
2. `fixture://...` benchmark 지원
3. `PRODUCT_PROMOTION` intake completeness 계산
4. `input_quality`, `missing_fields`, `strategic_gaps` 저장

### planning

1. `planningArtifacts` 저장 / 조회
2. `reference_dimension_cards`, `selection_policy`, `winning_angle`
3. `evidence_pack`, `storyboard_rewrite_plan`
4. `filming_guide_blueprint`, `script_blueprint`
5. multi-step planning LLM chain
6. specialist critic bundle
7. repair loop
8. generation feedback 기반 planning revision carryover

### generation

1. planning blueprint 반영 generation
2. reviewer loop
3. variant branching
4. 대표 variant 선택
5. `generation_quality_review`, `variant_bundle`
6. `script_payload`, `generation_scorecard`

### backend / persistence

1. `planning_views.planning_artifacts`
2. generation response의 `generationQualityReview`, `variantBundle`
3. planning context의 `latestGenerationFeedback`
4. artifact manifest의 `artifact_version`, `content_checksum`, `content_type`

## 4. 현재 남은 작업 우선순위

### P0. GPU 서버 통합 QA

목표:

- 실제 LLM API + 실제 benchmark 다운로드 + GPU 분석 기준 품질 검증

세부 작업:

1. GPU 서버에 `ffmpeg`, `yt-dlp`, `gallery-dl`, CUDA / Ray 의존성 점검
2. Temporal / Spring / Python worker full async 연결
3. benchmark 5~10개 실데이터로 planning / generation 결과 비교
4. fixture 결과와 GPU 실결과 차이 정리
5. prompt 튜닝 포인트 목록화

완료 기준:

- fixture가 아닌 실제 benchmark로 `guide + script`가 반복 가능하게 나온다.

### P0. Prompt / Eval 체계 정리

목표:

- planning과 generation 품질을 감으로 조정하지 않게 만들기

세부 작업:

1. 대표 benchmark / 상품 조합 eval set 정의
2. planner 품질 체크 항목 고정
3. generation 품질 체크 항목 고정
4. critic verdict와 실제 사람 평가 차이 기록
5. prompt 버전별 비교 로그 저장 규칙 마련

권장 체크 축:

1. selection fidelity
2. originality
3. persuasion
4. proof coverage
5. CTA clarity
6. production feasibility
7. guide-script consistency

### P1. category 확장

목표:

- `PRODUCT_PROMOTION` 밖으로도 planning contract가 무너지지 않게 확장

세부 작업:

1. 다음 target category 정의
2. category별 required field 규칙 추가
3. raw form -> normalized payload -> fact sheet 매핑 분리
4. category별 strategic gaps 규칙 추가
5. planner prompt에 category별 framing 추가

완료 기준:

- category가 늘어나도 planning / generation contract가 크게 바뀌지 않는다.

### P1. reference selection 데이터 모델 심화

목표:

- 현재의 `selected_dimensions + notes`를 더 강한 제어 모델로 바꾸기

세부 작업:

1. 선호 / 회피 구분
2. 강도 / 우선순위 저장
3. 선택 이유 구조화
4. dimension taxonomy 재정리
5. UI와 persistence 모델 동기화

완료 기준:

- user selection만 봐도 planner가 어떤 방향으로 갈지 예측 가능하다.

### P1. QA payload UI 노출

목표:

- backend와 artifact에 이미 쌓이는 품질 데이터를 사람이 쉽게 읽게 만들기

대상 payload:

1. `planningArtifacts`
2. `generationQualityReview`
3. `variantBundle`
4. `script_payload`
5. `generation_scorecard`

주의:

- 현재는 API와 artifact 쪽 기반 데이터가 먼저다.
- `agent-test` 연결은 이 항목의 하위 작업이며 아직 선행 조건은 아니다.

### P2. artifact / storage 정리

목표:

- 산출물 lifecycle과 publication 경계 정리

세부 작업:

1. object storage publication 규칙 정리
2. benchmark 파생 asset 저장 전략 정리
3. artifact preview와 원본 payload의 분리 원칙 정리

### P2. Temporal 운영 hardening

목표:

- production-like 운영 안정성 확보

세부 작업:

1. retry 정책 정교화
2. heartbeat 도입
3. timeout 분리
4. failure classification
5. out-of-order signal 방어

## 5. 지금 기준 추천 실행 순서

1. GPU 서버 bring-up과 실 benchmark QA
2. prompt / eval 체계 정리
3. reference selection 데이터 모델 심화
4. category 확장
5. QA payload UI 노출
6. storage / Temporal hardening
7. 마지막에 `agent-test` 통합

## 6. 지금 하지 않을 것

1. `studio` 구조 개편
2. `project`와 `studio` 통합
3. `agent-test`를 현재 개발의 선행 게이트로 삼는 것

## 7. 한 문장 결론

현재는 “기능이 없는 상태”가 아니라 “핵심 엔진은 붙었고, 이제 실제 GPU 환경에서 품질을 검증하고 제품 입력 모델을 넓혀야 하는 상태”다.
