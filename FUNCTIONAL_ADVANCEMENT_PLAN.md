# BUKAE `Project` 기능 고도화 계획서

## 1. 문서 상태

- 기준일: `2026-04-01`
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
9. category profile baseline / required slot 분리

### generation

1. planning blueprint 반영 generation
2. reviewer loop
3. variant branching
4. 대표 variant 선택
5. `generation_quality_review`, `variant_bundle`
6. `script_payload`, `generation_scorecard`
7. generation boundary direct QA surface

### backend / persistence

1. `planning_views.planning_artifacts`
2. generation response의 `generationQualityReview`, `variantBundle`
3. planning context의 `latestGenerationFeedback`
4. artifact manifest의 `artifact_version`, `content_checksum`, `content_type`
5. artifact manifest의 `artifact_policy`, `preview_payloads`
6. `evaluationTrace`의 benchmark / planning / generation 응답 연결
7. persistence payload / artifact storage contract의 evaluation trace 연결
8. `evaluationPolicyVersion`, `evaluationSummary`, `evaluation_summary` 기준 통일

### workflow / architecture

1. `runtime_logic.py` benchmark / planning / generation 분리
2. `planning_schema.py` 다중 모듈 분리
3. workflow failure classification / retry support 추가
4. workflow step helper 분리와 step-level 테스트 추가
5. `ProjectWorkflow` signal failure context 캡처와 planning signal helper 정리
6. `src/platform/evaluation_fixture_sets.py` fixture 기반 eval set 정의
7. focused runtime/workflow 회귀 테스트 보강
8. RabbitMQ source / analysis worker와 `src.agent.workflow` 기반 레거시 체인 1차 제거

## 4. 현재 남은 작업 우선순위

### P0. Prompt / Eval 체계 정리 `[완료]`

목표:

- planning과 generation 품질을 감으로 조정하지 않게 만들기

이번 실행으로 닫힌 baseline:

1. `evaluationTrace`가 benchmark / planning / generation 응답에 포함된다.
2. persistence payload와 artifact manifest에도 trace가 같이 기록된다.
3. `evaluation_policy.py` 기준으로 planning / generation 평가 축이 코드에 고정됐다.
4. `evaluationPolicyVersion`, `evaluationSummary`, `evaluation_summary`가 trace와 surface에 함께 연결된다.
5. planning / generation 품질 회귀를 테스트로 먼저 잡을 기반이 생겼다.

이번 실행 완료 항목:

1. planner 품질 체크 항목 고정
2. generation 품질 체크 항목 고정
3. trace / surface 비교 메타데이터 버전 규칙 추가
4. `core-regression`, `planning-smoke` fixture eval set 정의
5. 관련 runtime / workflow 테스트 보강

후속 확장 작업:

1. 실 benchmark까지 포함한 eval set 확장
2. critic verdict와 실제 사람 평가 차이 기록
3. prompt 버전별 비교 로그 저장 규칙 확장

권장 체크 축:

1. selection fidelity
2. originality
3. persuasion
4. proof coverage
5. CTA clarity
6. production feasibility
7. guide-script consistency

### P0. Temporal 운영 hardening `[완료]`

목표:

- production-like 운영 안정성 확보

이번 실행으로 닫힌 baseline:

1. activity timeout 분리
2. retry baseline
3. out-of-order signal step guard
4. failure classification
5. workflow runtime support 테스트
6. workflow step helper 분리와 step-level 테스트
7. signal failure context를 workflow state에 기록
8. planning signal dispatch helper 정리

이번 실행 완료 항목:

1. signal 처리 실패 시 `signal`, `operation`, `failureCategory`, `summary`, `retryable`를 상태에 남기도록 정리
2. planning 계열 signal dispatch 중복을 helper로 정리
3. failure context 회귀 테스트 추가
4. 문서 기준의 timeout / retry / failure logging 정책 최신화

후속 확장 작업:

1. heartbeat 도입
2. 운영 오류의 status / projection 반영 규칙 외부 노출 정리
3. retry 정책의 activity별 세분화
4. GPU 서버 기준 real benchmark E2E 검증

### P0. legacy 오케스트레이션 분리 `[완료]`

목표:

- 현재 `project` 플로우 바깥에 남아 있는 대형 오케스트레이션 파일을 다음 병목으로 줄이기

이번 실행으로 닫힌 baseline:

1. `runtime_logic.py`는 facade 수준까지 분리 완료
2. `planning_schema.py`는 support / blueprints / strategy / interactions / briefing / assembler / runtime 모듈로 분리 완료
3. 모듈별 단위 테스트 추가 완료
4. RabbitMQ source / analysis worker 제거 완료
5. `src.agent.workflow` 기반 legacy orchestration 제거 완료

이번 실행 완료 항목:

1. `project_workflow.py` signal dispatch 추가 경량화
2. benchmark breakdown helper를 남기고 legacy workflow handoff 제거
3. RabbitMQ source / analysis worker와 관련 테스트 제거
4. `src.agent.workflow` 계열과 관련 테스트 제거

후속 확장 작업:

1. root / archive 문서 경계 정리
2. active 경로 기준 관측성 보강

### P1. GPU 서버 통합 QA `[다음 단계]`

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

### P1. category 확장 `[기반 완료, 추가 확장 대기]`

목표:

- `PRODUCT_PROMOTION` 밖으로도 planning contract가 무너지지 않게 확장

현재 baseline:

1. canonical category profile 추가
2. `REVIEW`, `INFORMATION_TUTORIAL`, `DAILY_VLOG`, `PERSONAL_BRANDING`, `EVENT_PROMOTION`, `ENTERTAINMENT` 지원
3. legacy alias 호환(`TUTORIAL`, `VLOG`, `VENUE_PROMOTION`)
4. planning required slot의 category별 분기

세부 작업:

1. 다음 target category 정의
2. category별 required field 규칙 추가
3. raw form -> normalized payload -> fact sheet 매핑 분리
4. category별 strategic gaps 규칙 추가
5. planner prompt에 category별 framing 추가

완료 기준:

- category가 늘어나도 planning / generation contract가 크게 바뀌지 않는다.

### P1. reference selection 데이터 모델 심화 `[미착수]`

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

### P1. QA payload UI 노출 `[기반 완료, UI 마감 대기]`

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
- direct boundary payload는 이미 `generationQualityReview`, `generationScorecard`, `variantBundle`, `qaSurface`, `categoryProfile`까지 노출된다.

### P2. artifact / storage 정리 `[진행 중]`

목표:

- 산출물 lifecycle과 publication 경계 정리

세부 작업:

1. object storage publication 규칙 정리
2. benchmark 파생 asset 저장 전략 정리
3. artifact preview와 원본 payload의 분리 원칙 정리

현재 baseline:

1. generation manifest에 publication policy 추가
2. manifest preview payload 분리
3. workflow finalization의 artifact publication helper 분리

## 5. 지금 기준 추천 실행 순서

1. reference selection 데이터 모델 심화
2. category 확장
3. QA payload UI 노출
4. storage 정리
5. GPU 서버 실 benchmark QA
6. 마지막에 `agent-test` 통합

## 6. 지금 하지 않을 것

1. `agent-test`를 현재 개발의 선행 게이트로 삼는 것

## 7. 한 문장 결론

현재는 “핵심 엔진과 주요 리팩터링은 이미 붙었고, 이제 평가 체계와 운영 안정성을 닫아가며 남은 대형 오케스트레이션을 정리하는 상태”다.
