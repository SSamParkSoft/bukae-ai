# Planning Engine Upgrade Log

## 1. 문서 상태

- 기준일: `2026-03-26`
- 역할: planning / generation 품질 고도화 변경 이력과 현재 상태 기록

## 2. 목표

`Project` 시스템의 최종 목표는 `guide + script` 산출물 생성이다.

따라서 planning 단계는 아래를 강하게 수행해야 한다.

1. reference selection을 실제 전략과 구조에 반영
2. brief를 넘어 `guide/script-ready blueprint` 생성
3. 품질 게이트를 통과한 결과만 approval-ready로 넘김
4. generation은 planning blueprint를 신뢰성 있게 렌더
5. generation reviewer 결과를 다음 planning revision에 되먹임

## 3. 완료된 단계 요약

### Phase 1. Contract Widening

- [x] `planningArtifacts` 추가
- [x] backend projection 저장 경로 추가
- [x] planning response에 artifact 노출

### Phase 2. Reference Selection Binding

- [x] `selectedDimensions`, `selectionNotes`를 planning state에 반영
- [x] `reference_dimension_cards`, `selection_policy` 생성

### Phase 3. Blueprint-first Planning

- [x] `winning_angle`, `angle_scorecard`
- [x] `evidence_pack`
- [x] `storyboard_rewrite_plan`
- [x] `filming_guide_blueprint`
- [x] `script_blueprint`
- [x] `quality_scores`, `approval_blockers`

### Phase 4. Generation Binding

- [x] planning blueprint 기반 generation
- [x] generation reviewer loop
- [x] variant branching
- [x] `script_payload`, `generation_scorecard`

### Phase 5. Closed-loop Revision

- [x] latest generation feedback를 planning revision으로 다시 주입
- [x] variant scorecard / selected variant summary carryover

### Phase 6. Local QA Acceleration

- [x] fixture benchmark mode
- [x] `FIXTURE` platform flow

## 4. 라운드별 구현 기록

### Round 1

- `planningArtifacts` 저장 / 조회 경로 추가
- `force_ready=True` 기반 자동 통과 제거
- generation이 planning storyboard / blueprint를 읽도록 연결

### Round 2

- `planning_llm_engine.py` 추가
- `reference_forensics -> selection_policy -> angle_explorer -> angle_judge -> blueprint -> quality_critic` 체인 추가
- planner unavailable 시 deterministic fallback 유지

### Round 3

- angle explorer 병렬 모드 확장
- repair loop 추가
- `planning_llm_repair_max` 설정 추가

### Round 4

- `generation_llm_engine.py` 추가
- `review -> repair -> re-review` generation QA loop 추가

### Round 5

- planning critic을 `selection / originality / production` specialist bundle로 분리

### Round 6

- fixture benchmark library 추가
- `fixture://product-hook-proof-fastcut`
- `fixture://testimonial-demo-cta`
- `fixture://talking-head-problem-solution`

### Round 7

- variant branching 추가
- `balanced / hook_push / proof_push / cta_push`
- reviewer score 기반 primary variant 선택

### Round 8

- `latestGenerationFeedback`를 planning context에 공급
- generation reviewer 결과와 variant scorecard를 revision planning에 반영
- generation API가 `generationQualityReview`, `variantBundle` 노출

### Round 9

- `script_payload`, `generation_scorecard`, enriched `variant_bundle`
- generation traceability 강화
- intake completeness와 `input_quality` 실제 계산 반영

### Round 10

- 루트 문서 정비
- 중복 문서 제거
- 남은 작업을 GPU QA / eval / category 확장 중심으로 재정리

### Round 11

- planning execution polish 단계 추가
- `filming_guide_blueprint`, `script_blueprint`에 delivery metadata 보강
- generation polish 단계 추가
- generation output에 `delivery_strategy` surface 추가
- structured JSON prompt별 temperature 세분화

### Round 12

- reference selection을 `preferred / avoided / priority / strength / rationale` 구조로 확장
- storyboard beat에 execution contract(`must_show`, `must_say`, `proof_requirement`, `forbidden_moves`, line/subtitle budget) 추가
- planning critic bundle에 `hook / proof / CTA / brand voice` critic 추가
- critic arbitration 단계 추가
- generation polish를 `hook / proof / CTA / director` 서브패스로 분해
- deterministic `output_audit_report`와 `planningSurface` / `production_surface` 추가
- planning / generation / runtime 테스트 강화

## 5. 현재 상태 스냅샷

### 구현 완료

1. reference selection binding 1차
2. blueprint-first planning 1차
3. planning critic / repair loop 1차
4. generation reviewer loop 1차
5. generation variant branching 1차
6. closed-loop revision 1차
7. fixture benchmark mode 1차
8. intake completeness 1차
9. execution polish / generation polish 1차

### 아직 남은 것

1. GPU 서버 실 benchmark 품질 검증
2. prompt / eval 체계 정리
3. category 확장
4. selection semantics 저장 모델 확장
5. QA payload UI 노출
6. storage / Temporal hardening

## 6. 최근 검증 근거

마지막으로 기록된 주요 검증:

- Python:
  - `./venv/bin/python -m unittest tests.test_project_runtime_logic tests.test_planning_llm_engine tests.test_generation_llm_engine`
  - 결과: `13 tests OK`
  - `./venv/bin/python -m unittest discover -s tests`
  - 결과: `228 tests OK`
- Java:
  - `./gradlew test --tests com.java.bukae.project.service.ProjectIntakeServiceTest --tests com.java.bukae.project.runtime.ProjectRuntimeInternalServiceTest --tests com.java.bukae.project.service.ProjectGenerationServiceTest --tests com.java.bukae.project.service.ProjectPlanningServiceTest --tests com.java.bukae.project.controller.ProjectGenerationControllerTest`
  - 결과: `BUILD SUCCESSFUL`

## 7. 한 문장 결론

planner와 generation의 핵심 구조는 이미 크게 올라왔고, 이제 남은 승부는 GPU 서버 기준 실품질 검증과 입력 모델 확장이다.
