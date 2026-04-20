# Platform Structure

## 목적

- `src/platform` 패키지의 현재 책임을 실제 코드 기준으로 정리한다.
- platform의 공식 역할을 `Temporal/API runtime orchestration`으로 제한한다.
- benchmark / planning / generation / contracts / evaluation / workflow support 경계를 다음 리팩터링 기준으로 고정한다.

## Platform의 공식 역할

`src/platform`은 모델 자체나 저수준 파이프라인 구현 패키지가 아니다. 현재 공식 역할은 아래로 제한한다.

- Temporal worker 진입점
- workflow step orchestration
- backend API contract payload shaping
- benchmark / planning / generation runtime composition
- quality / evaluation gate orchestration

다음 책임은 `platform` 밖으로 유지하는 것이 맞다.

- 비디오 다운로드 / OCR / scene capture / framebank 같은 media pipeline 세부 구현
- 프롬프트 원문 저장소 자체
- 범용 util / settings / logger

## 파일 책임 표

| 파일 | 현재 책임 | 권장 분류 |
| --- | --- | --- |
| `temporal_worker.py` | Temporal worker 부팅, activity 등록, prewarm | orchestration |
| `contracts.py` | backend-Temporal payload 계약 모델, signal/activity 상수 | contracts |
| `benchmark_runtime.py` | 벤치마크 다운로드, 분석 pipeline 호출, asset publish, 응답 payload 조립 | benchmark |
| `benchmark_deep_dive_engine.py` | deep dive LLM 호출, grounded schema, 캐시 | benchmark |
| `benchmark_deep_dive_schema.py` | deep dive schema 정의 | benchmark |
| `benchmark_grounding_queries.py` | grounded query hint 생성 | benchmark |
| `benchmark_fixture_library.py` | fixture benchmark payload 제공 | evaluation / harness |
| `planning_llm_engine.py` | planning angle 생성, judge, critic, repair, polish, clarifying question override | planning |
| `planning_runtime_bridge.py` | backend planning context를 planning state로 정규화 | planning |
| `pt1_question_engine.py` | PT1 질문 생성, 자유 텍스트 1회 분류, 슬롯 기반 질문 hydrate | planning |
| `pt1_question_profiles.py` | PT1 카테고리별 slot/question profile | planning |
| `slot_readiness.py` | 슬롯 충족도와 planning 진입 가능성 평가 | planning |
| `runtime_logic.py` | Temporal activity용 planning/generation 상위 진입점과 결과 surface 합성 | orchestration |
| `runtime_surfaces.py` | planning/generation surface view-model 조립 | orchestration |
| `generation_runtime.py` | generation variant 생성, quality loop 연결, 최종 payload 조립 | generation |
| `generation_llm_engine.py` | generation polish/review/repair loop | generation |
| `generation_context.py` | generation 입력 context 정규화 | generation |
| `generation_filming_guide.py` | filming guide 구조 생성 | generation |
| `generation_variants.py` | variant spec, score, profile | generation |
| `generation_artifacts.py` | 스크립트/아티팩트 payload 및 audit report 조립 | generation |
| `category_profiles.py` | 카테고리별 required slot / label / profile | shared domain |
| `prompt_budgeting.py` | prompt 길이 budget 및 shrink | shared quality |
| `latency_observability.py` | latency trace/observability helper | shared quality |
| `evaluation_policy.py` | benchmark/planning/generation 평가 focus와 threshold | evaluation |
| `evaluation_trace.py` | benchmark/planning/generation 평가 trace 조립 | evaluation |
| `evaluation_fixture_sets.py` | 회귀/스모크 fixture set 정의 | evaluation / harness |
| `activities/*.py` | activity entrypoint -> runtime orchestration 호출 | orchestration |
| `workflows/*.py` | workflow 상태전이, step policy, persistence payload | orchestration |

## 제품 런타임 vs QA/Harness 구분

### 제품 런타임 파일

- `benchmark_runtime.py`
- `benchmark_deep_dive_engine.py`
- `planning_llm_engine.py`
- `planning_runtime_bridge.py`
- `pt1_question_engine.py`
- `slot_readiness.py`
- `generation_runtime.py`
- `generation_llm_engine.py`
- `generation_context.py`
- `generation_filming_guide.py`
- `generation_variants.py`
- `generation_artifacts.py`
- `contracts.py`
- `runtime_logic.py`
- `runtime_surfaces.py`
- `activities/*`
- `workflows/*`

### QA / Harness 성격이 강한 파일

- `benchmark_fixture_library.py`
- `evaluation_fixture_sets.py`

### 경계성 파일

- `evaluation_policy.py`
- `evaluation_trace.py`

이 둘은 제품 런타임에도 사용되지만, 품질 게이트와 평가 스키마를 담기 때문에 `platform/evaluation` 후보로 분리하는 것이 맞다.

## 하위 패키지 후보

### `platform/benchmark`

- `benchmark_runtime.py`
- `benchmark_deep_dive_engine.py`
- `benchmark_deep_dive_schema.py`
- `benchmark_grounding_queries.py`

### `platform/planning`

- `planning_llm_engine.py`
- `planning_runtime_bridge.py`
- `pt1_question_engine.py`
- `pt1_question_profiles.py`
- `slot_readiness.py`

### `platform/generation`

- `generation_runtime.py`
- `generation_llm_engine.py`
- `generation_context.py`
- `generation_filming_guide.py`
- `generation_variants.py`
- `generation_artifacts.py`

### `platform/contracts`

- `contracts.py`
- `workflows/persistence_payloads.py`
- `workflows/models.py`

### `platform/evaluation`

- `evaluation_policy.py`
- `evaluation_trace.py`
- `evaluation_fixture_sets.py`
- `benchmark_fixture_library.py`

## `planning_llm_engine.py` stage 책임 분해

현재 stage 흐름은 아래와 같다.

1. `reference_forensics`
- benchmark / deep dive / reference selection에서 참고 차원을 추출한다.

2. `selection_policy`
- 무엇을 빌리고 무엇을 피할지 선택 원칙을 만든다.

3. `angle_explorer`
- 여러 creative angle 후보를 만든다.

4. `angle_judge`
- winning angle과 brief review를 선택한다.

5. `blueprint_builder`
- evidence pack, storyboard rewrite, filming guide blueprint, script blueprint를 만든다.

6. `quality_critic`
- selection/originality/production/hook/proof/cta/brand voice를 병렬 critic으로 심사한다.

7. `blueprint_repair`
- critic blocker가 있으면 blueprint를 수리한다.

8. `quality_critic_recheck`
- repair 이후 blocker를 재평가한다.

9. `execution_polish`
- 실행 세부를 보강한다.

10. `clarifying_question_polish`
- follow-up 질문을 보정한다.

평가:

- 이 파일은 현재 `planning candidate generation + judging + QA + repair + question override`를 모두 갖고 있다.
- 기능상 문제는 없지만 stage 수가 많고 수정 축이 다양하다.
- 다음 분리 후보는 `planning_candidate_engine`, `planning_quality_critic`, `planning_question_polish` 3갈래다.

## `pt1_question_engine.py`와 `slot_readiness.py` 경계

### `pt1_question_engine.py`

- user intake 요약
- benchmark compact context 조립
- 자유서술 텍스트 1회 분류
- slot state 계산
- PT1 질문 생성 / fallback / hydrate

즉, 질문 설계와 질문 surface 책임이다.

### `slot_readiness.py`

- 이미 채워진 slot과 context summary를 기반으로
- LLM-only readiness score와 planning readiness를 평가한다.

즉, 질문 생성기가 아니라 readiness evaluator다.

### 경계 결론

- `pt1_question_engine.py`는 “무엇을 물어볼지”를 결정한다.
- `slot_readiness.py`는 “지금 정보로 기획을 진행해도 되는지”를 판단한다.
- 현재 경계는 의미상 맞다. 다만 `pt1_question_engine.py`가 readiness 호출까지 직접 들고 있어 orchestration이 두꺼운 편이다.
- 다음 단계에서는 `PT1QuestionOrchestrator`와 `TextFieldClassifier`를 분리하면 더 명확해진다.

## rename 후보

### `runtime_logic.py`

문제:

- 파일명이 너무 넓다.
- 실제로는 아무 runtime logic이나 다 들어 있는 파일이 아니라 planning/generation 결과 진입점이다.

후보:

- `project_runtime_orchestrator.py`
- `planning_generation_runtime.py`
- `activity_runtime_orchestrator.py`

가장 보수적인 후보는 `project_runtime_orchestrator.py`다.

### `runtime_surfaces.py`

현재 의미는 “runtime surface view-model builder”라서 비교적 맞다.
즉시 rename 필요성은 `runtime_logic.py`보다 낮다.

## 현재 결론

- `src/platform`은 이미 기능 축별 묶음이 보이지만, 파일이 루트에 평평하게 쌓여 있어서 책임 파악 비용이 크다.
- 지금 단계에서 바로 물리 이동까지 하지 않아도 된다.
- 먼저 문서 기준을 고정하고, 이후 `benchmark / planning / generation / evaluation / contracts / orchestration` 하위 패키지로 천천히 옮기는 것이 안전하다.
