# AI Structure Convention Cleanup

Status: completed
Started: 2026-04-21
Completed: 2026-04-21
Owner: bukae-ai

## 목적

`bukae-ai`의 코드 컨벤션, 디렉터리 계층, 파일 책임 경계를 MVP 이후에도 유지 가능한 구조로 정리한다.

현재 구조는 기능 개발 속도에는 유리하지만 `src/platform` 루트가 비대하고, shared domain 규칙이 orchestration 계층에 남아 있어 신규 개발자가 책임 위치를 판단하기 어렵다. 이 계획은 대규모 리라이트가 아니라 안전한 순서로 구조를 정돈하기 위한 실행 체크리스트다.

기준 문서:

- `docs/architecture/platform-structure.md`
- `docs/index.md`
- `AGENTS.md`

## 완료 기준

- 신규 shared domain 코드는 `src/platform` 루트에 추가하지 않는다.
- benchmark / planning / generation / evaluation / orchestration 경계가 문서와 실제 코드에서 크게 어긋나지 않는다.
- 구조 이동 후 최소 검증이 통과한다.
- 테스트 위치와 이름만 봐도 unit / contract / workflow / runtime 성격을 구분할 수 있다.

## 2026-04-21 1차 안정화 결과

완료된 물리 분리:

- `src/domain`
- `src/platform/benchmark`
- `src/platform/planning`
- `src/platform/generation`
- `src/platform/evaluation`

호환성 전략:

- 기존 `src/platform/*.py` import 경로는 compatibility shim으로 유지한다.
- 신규 코드는 실제 하위 패키지 경로를 직접 import한다.
- shim 제거는 기능 릴리즈 안정화 이후 별도 작업으로 진행한다.

검증 결과:

- `./venv/bin/python -m unittest discover tests` 통과: 362 tests, 18 skipped
- `./venv/bin/python scripts/check_agent_docs.py` 통과
- `./venv/bin/python scripts/check_runtime_contracts.py` 통과

남은 구조 판단:

- `runtime_entrypoints.py`는 planning/generation runtime 접착제 역할을 유지하고, 물리 이동은 별도 판단 대상으로 둔다.
- `runtime_surfaces.py`는 surfaces 패키지 후보지만, 현재 API surface 조립 책임이 안정화된 뒤 이동한다.
- `contracts.py`와 workflow DTO 계층은 backend contract 변경과 함께 움직여야 하므로 지금은 보류한다.
- planning/generation 하위 패키지의 `ruff` 장문 라인 정리는 완료했다. 대형 함수 분해는 별도 설계 작업으로 남긴다.

## 2026-04-21 2차 스타일 안정화 결과

완료된 정리:

- `src/platform/generation` 하위 패키지와 generation compatibility shim의 `ruff` 오류를 정리했다.
- `src/platform/planning` 하위 패키지와 planning compatibility shim의 `ruff` 오류를 정리했다.
- 자동 포맷과 긴 문자열/로그 라인 분할만 적용했고, 알고리즘 동작은 변경하지 않았다.

검증 결과:

- `./venv/bin/python -m ruff check src/platform/generation ...` 통과
- `./venv/bin/python -m ruff check src/platform/planning ...` 통과
- `./venv/bin/python -m unittest tests.test_generation_artifacts tests.test_generation_context tests.test_generation_filming_guide tests.test_generation_llm_engine tests.test_generation_variants tests.test_project_runtime_logic tests.test_planning_runtime_bridge` 통과: 30 tests
- `./venv/bin/python -m unittest tests.test_pt1_question_engine tests.test_planning_runtime_bridge tests.test_planning_llm_engine tests.test_project_runtime_logic tests.test_project_workflow_runtime` 통과: 44 tests
- `./venv/bin/python scripts/check_agent_docs.py` 통과
- `./venv/bin/python scripts/check_runtime_contracts.py` 통과

## 2026-04-21 3차 Planning 엔진 분해 분석

현재 판단:

- `src/platform/planning/planning_llm_engine.py`는 stage 함수가 이미 존재하므로 즉시 대규모 리라이트할 필요는 없다.
- 문제는 stage가 한 파일 안에서 prompt 조립, schema 정의, LLM 호출, critic aggregation, repair merge, output artifact 조립까지 모두 담당한다는 점이다.
- MVP 기능 안정성을 우선하면 물리 분리는 `candidate`, `critic`, `repair`, `question_polish` 순서로 작게 진행하는 것이 안전하다.
- `src/platform/planning/pt1_question_engine.py`는 fast PT1 전용이며, `planning_llm_engine.py`의 `clarifying_question_polish`는 PT2/후속 보정용 질문 품질 개선 단계다. 둘은 같은 질문 도메인이지만 호출 시점과 목적이 다르므로 당장 합치지 않는다.
- `src/platform/planning/slot_readiness.py`는 질문 생성기가 아니라 LLM 기반 readiness evaluator로 유지한다.

`planning_llm_engine.py` stage 흐름:

| 순서 | 함수 | 입력 | 출력 | 책임 | 분리 후보 |
| --- | --- | --- | --- | --- | --- |
| 1 | `_run_reference_forensics` | `state`, benchmark summary, benchmark DNA, evidence, product facts | `reference_dimension_cards` | 벤치마크에서 가져갈 구조적 기준 추출 | `planning/reference_forensics.py` |
| 2 | `_run_selection_policy` | reference cards, product facts, creative brief, reference selection, deep dive, risk report | `selection_policy` | 무엇을 차용/변형/회피할지 정책화 | `planning/selection_policy.py` |
| 3 | `_run_angle_explorer` | product facts, creative brief, reference cards, selection policy, deep dive, revision focus | `candidate_angles` | 후보 기획 angle 생성 | `planning/candidate_angles.py` |
| 4 | `_run_angle_judge` | candidate angles, reference cards, selection policy, benchmark DNA, deep dive | `winning_angle`, `angle_scorecard`, `brief_review` | 후보 중 최종 방향 선택 | `planning/candidate_angles.py` |
| 5 | `_run_blueprint_builder` | winning angle, brief review, reference cards, selection policy, candidate angles, benchmark breakdown | `evidence_pack`, `storyboard_rewrite_plan`, `filming_guide_blueprint`, `script_blueprint` | 촬영가이드/스크립트 초안 blueprint 생성 | `planning/blueprint_builder.py` |
| 6 | `_run_quality_critic` | blueprint, angle, policy, evidence, open decisions, safety report | `quality_scores`, `critic_bundle`, `critic_arbitration`, `approval_blockers` | 7개 전문 critic 병렬 평가와 중재 | `planning/quality_critic.py` |
| 7 | `_run_blueprint_repair` | critic 결과, blueprint, angle, policy, reference cards | revised blueprint/review, repair summary | critic blocker 기반 blueprint 보정 | `planning/blueprint_repair.py` |
| 8 | `_run_execution_polish` | blueprint, critic, angle, reference cards | filming/script additions, polish summary | 실행 가능성 보강 | `planning/execution_polish.py` |
| 9 | `_run_clarifying_question_polish` | target slots, open decisions, slot state, blueprint, critic, policy | `clarifying_question_overrides` | PT2 질문 문장/선택지 품질 보정 | `planning/question_polish.py` |
| 10 | `_build_creative_brief_review_from_llm` 외 merge helpers | stage outputs | final `creative_brief_review`, `planning_llm_artifacts` | API/Temporal state에 실을 결과 조립 | `planning/planning_artifacts.py` |

`pt1_question_engine.py` 내부 책임:

| 책임 | 현재 함수 | 권장 분리 후보 | 판단 |
| --- | --- | --- | --- |
| fast PT1 orchestration | `build_fast_pt1_question_result`, `generate_pt1_questions_once` | 유지 | public entrypoint라 유지한다. |
| 자유 텍스트 LLM 분류 | `classify_direct_text_fields_once`, `_classify_direct_text_fields_with_llm`, `_normalize_direct_text_classifications` | `planning/pt1_text_classifier.py` | 상품군만 입력한 케이스 감지의 핵심이라 독립 테스트 가치가 높다. |
| slot state 계산 | `build_product_promotion_slot_state`, `_extract_slots_from_text_classification`, `_slot_quality` | `planning/pt1_slot_state.py` | PT1 질문 타겟 결정의 핵심이므로 분리 가치가 높다. |
| benchmark compact context | `build_benchmark_compact_context` | `planning/pt1_context.py` | prompt context 절감 정책이므로 독립 가능하다. |
| 질문 hydrate/normalize | `_normalize_questions`, `_hydrate_question_field_defaults`, `_fallback_questions_for_slots` | `planning/pt1_question_normalizer.py` | UI contract와 직접 연결되어 분리 가치가 있다. |
| fallback profile | `pt1_question_profiles.py` | 유지 | 현재처럼 profile data 파일로 유지한다. |

분리 우선순위:

1. `pt1_text_classifier.py`, `pt1_slot_state.py`를 먼저 분리한다. PT1 속도/정확도와 직접 연결되고 함수 경계가 비교적 명확하다.
2. `quality_critic.py`를 분리한다. 병렬 critic, score aggregation, arbitration이 한 덩어리라 테스트 독립성이 가장 크다.
3. `candidate_angles.py`를 분리한다. explorer/judge를 함께 묶어야 흐름이 자연스럽다.
4. `blueprint_builder.py`, `blueprint_repair.py`는 prompt contract가 안정된 뒤 분리한다.
5. `question_polish.py`는 PT2 설계가 더 굳은 뒤 분리한다.

## 2026-04-21 4차 Agent / Planning 경계 분석

현재 `src/agent`의 공식 역할:

| 영역 | 파일 예시 | 현재 역할 | MVP 판단 |
| --- | --- | --- | --- |
| Legacy graph agent | `graph_state.py`, `workflow*.py`, `nodes/*` | 기존 LangGraph/노드 기반 분석, 인터뷰, 생성 흐름 | 유지하되 신규 planning runtime 책임은 추가하지 않는다. |
| LLM 공통 인프라 | `llm_client.py`, `model_armor.py`, `sanitized_context.py` | prompt load, Gemini 호출, sanitization, prompt protection | 공통 인프라로 유지한다. |
| Prompt store | `prompts/*.yaml` | benchmark, planning, generation, PT1 prompt YAML 저장 | 현재 `llm_client.load_prompt()` 경로가 고정되어 있어 유지한다. |
| Planning schema bridge | `planning_schema*.py` | agent/legacy state를 runtime payload로 조립 | `src/platform/runtime_entrypoints.py`에서 사용하는 bridge로 유지한다. |
| Policy helpers | `policy_registry.py` | generation safety/policy 평가 | 공통 policy helper로 유지한다. |

경계 결정:

- 신규 PT1/Planning orchestration 코드는 `src/platform/planning`에 둔다.
- `src/agent/planning_schema*.py`는 “legacy/agent state -> planning runtime payload” 변환 계층으로만 본다.
- `src/platform/planning_runtime_bridge.py`는 “planning payload -> runtime creative brief/open decisions/ready state” 변환 계층으로 본다.
- 따라서 두 파일군은 이름은 비슷하지만 방향이 다르다. `planning_schema*.py`는 입력 정규화, `planning_runtime_bridge.py`는 runtime 상태 반영이 책임이다.
- `src/agent/prompts`는 단기적으로 유지한다. `llm_client.load_prompt(prompt_name)`가 이 경로를 전제로 하므로, prompt 디렉터리 이동은 loader 변경과 함께 별도 작업으로 진행한다.
- 신규 prompt를 추가할 때는 파일 위치는 `src/agent/prompts`를 쓰되, prompt name prefix는 `planning_`, `generation_`, `benchmark_`, `pt1_`처럼 소유 영역을 명확히 한다.

향후 분리 후보:

| 후보 | 이점 | 리스크 | 판단 |
| --- | --- | --- | --- |
| `src/agent/prompts/planning/*` 하위 폴더화 | prompt 소유권이 선명해짐 | `llm_client.load_prompt()` 경로 변경 필요 | 보류 |
| `planning_schema*.py`를 `src/platform/planning/schema_bridge`로 이동 | planning 코드 응집도 증가 | legacy node import 영향 큼 | 보류 |
| `llm_client.py`를 `src/platform/llm` 또는 `src/infrastructure/llm`로 이동 | agent와 platform 의존 방향 개선 | 전체 코드 import 영향 큼 | MVP 이후 |
| legacy `nodes/*`와 신규 runtime 완전 통합 | 중복 감소 | 현재 기능 회귀 위험 큼 | MVP 이후 |

## 2026-04-21 5차 테스트 구조 기준

현재 상태:

- `tests`는 `tests/test_*.py` 평면 구조다.
- `unittest discover tests`가 안정적으로 동작하므로 즉시 물리 이동은 하지 않는다.
- `__pycache__` 산출물이 많이 보이지만 테스트 구조 판단 대상은 아니다.

테스트 분류 기준:

| 분류 | 예시 | 목적 | 신규 테스트 위치 기준 |
| --- | --- | --- | --- |
| unit | `test_category_profiles.py`, `test_generation_variants.py`, `test_prompt_budgeting.py` | 순수 함수/작은 모듈 검증 | 새 파일은 장기적으로 `tests/unit/{domain}.py` 후보 |
| runtime | `test_benchmark_runtime.py`, `test_runtime_entrypoints.py`, `test_generation_llm_engine.py`, `test_planning_runtime_bridge.py` | platform runtime 조립과 상태 변환 검증 | 새 파일은 장기적으로 `tests/runtime/{feature}.py` 후보 |
| workflow | `test_project_workflow_runtime.py`, `test_project_workflow_policies.py`, `test_project_workflow_steps.py` | Temporal workflow state/policy 검증 | 새 파일은 장기적으로 `tests/workflow/{case}.py` 후보 |
| contract | `test_agent_command_payload.py`, `test_agent_status_payload.py`, `test_project_persistence_payloads.py`, `test_artifact_validation.py` | backend/worker/API payload 계약 검증 | 새 파일은 장기적으로 `tests/contracts/{surface}.py` 후보 |
| prompt/schema | `test_planning_llm_engine.py`, `test_pt1_question_engine.py`, `test_slot_readiness` 관련 테스트 | LLM prompt input/output schema와 fallback 검증 | 새 파일은 장기적으로 `tests/prompt/{feature}.py` 후보 |
| node/legacy agent | `test_analyzer_node.py`, `test_interviewer_node.py`, `test_generator_node.py` | legacy graph node 단위 검증 | 기존 위치 유지, 신규는 runtime 전환 여부 판단 후 배치 |
| integration/journey | 현재 명시 디렉터리 없음 | URL 분석 -> intake -> planning -> generation 여정 검증 | 별도 `tests/integration` 또는 harness smoke로 분리 |

계약 변경 시 최소 테스트 세트:

- benchmark surface 변경: `tests.test_benchmark_runtime`, `tests.test_benchmark_analysis_tabs`, `tests.test_benchmark_deep_dive_engine`, `tests.test_artifact_validation`
- PT1 질문/slot/readiness 변경: `tests.test_pt1_question_engine`, `tests.test_planning_runtime_bridge`, `tests.test_planning_llm_engine`
- planning runtime 변경: `tests.test_planning_runtime_bridge`, `tests.test_planning_llm_engine`, `tests.test_project_runtime_logic`
- generation 결과 변경: `tests.test_generation_artifacts`, `tests.test_generation_context`, `tests.test_generation_filming_guide`, `tests.test_generation_llm_engine`, `tests.test_generation_variants`
- Temporal workflow signal/step 변경: `tests.test_project_workflow_runtime`, `tests.test_project_workflow_policies`, `tests.test_project_workflow_steps`, `tests.test_project_persistence_payloads`
- 전체 안전 확인: `./venv/bin/python -m unittest discover tests`

운영 규칙:

- 기존 테스트 파일 이동은 지금 하지 않는다. CI 안정성이 더 중요하다.
- 신규 테스트는 당분간 기존 평면 구조를 유지하되, 파일명에 성격을 드러낸다. 예: `test_pt1_question_contract.py`, `test_generation_runtime_contract.py`.
- 실제 디렉터리 이동은 별도 작업에서 `unit/runtime/workflow/contracts/prompt/integration`을 만들고 `unittest discover` 영향부터 확인한다.
- LLM 실제 호출 테스트는 기본 단위 테스트에 넣지 않는다. prompt schema/normalizer/fallback까지만 local test로 고정한다.

## 2026-04-21 6차 문서 구조 기준

현재 상태:

- canonical entrypoint는 `docs/index.md`로 둔다.
- `AGENTS.md`는 전체 상세 문서가 아니라 작업자가 처음 보는 짧은 맵으로 유지한다.
- 루트 문서는 아직 남긴다. 단, 신규 상세 문서는 루트에 추가하지 않는다.
- 최신 상세 문서는 `docs/architecture`, `docs/product`, `docs/quality`, `docs/plans`, `docs/harness`, `docs/generated`, `docs/references` 중 하나에 둔다.

문서 위치 기준:

| 위치 | 역할 | 신규 문서 기준 |
| --- | --- | --- |
| `docs/architecture` | 시스템 구조, workflow, runtime, backend contract | 코드 구조나 서비스 간 계약 설명 |
| `docs/product` | 사용자 플로우, 기획/생성 기준, failure surface | 제품 동작과 UX/기능 정책 |
| `docs/quality` | 평가 루브릭, 리뷰 체크리스트, 품질 점수 | 결과물 품질 판단 기준 |
| `docs/harness` | 테스트 하네스, fixture, observability | QA/harness 전용 프로세스 |
| `docs/plans/active` | 현재 진행 중인 작업 계획 | 아직 완료되지 않은 실행 계획 |
| `docs/plans/completed` | 완료된 작업 기록 | 완료된 계획 또는 rollout |
| `docs/generated` | 스크립트나 계약에서 파생된 산출물 | 수동 편집 최소화 대상 |
| `docs/references` | 배경 지식, 장기 참고 문서 | 실행 체크리스트가 아닌 참고 자료 |

루트 문서 처리 기준:

- `ARCHITECTURE.md`, `README.md`, `AGENTS.md`만 루트 진입점으로 유지한다.
- `PROJECT_SERVICE_ONBOARDING.md`, `TEMPORAL_WORKFLOW_SPEC.md`는 `docs/architecture/`로 이동했다.
- `FUNCTIONAL_ADVANCEMENT_PLAN.md`, `TEST_QAQC_FIX_PLAN.md`처럼 계획 성격이 강한 루트 문서는 `docs/archive/`로 이동했다.
- `GROUNDED_DEEP_DIVE_ANALYSIS_SPEC.md`, `PLANNING_AGENT_SCHEMA_SPEC.md`처럼 architecture 성격이 명확한 문서는 `docs/architecture/`로 이동했다.

이번 정리에서 갱신한 내용:

- `docs/index.md`에 최신 PT1 질문 inventory 문서와 현재 active 구조 정리 계획을 추가했다.
- `AGENTS.md`는 이미 현재 `src/platform/{benchmark,planning,generation,evaluation}` 구조를 가리키고 있어 유지한다.

## 1. 즉시 정리

- [x] `src/domain` 패키지를 만든다.
- [x] `src/platform/category_profiles.py`를 `src/domain/category_profiles.py`로 이동할지 확정한다.
- [x] 이동 전 import 사용처를 전부 목록화한다.
- [x] 이동 후 compatibility shim 필요 여부를 결정한다.
- [x] `pipeline` 또는 `agent`가 `platform`의 shared domain 파일을 직접 참조하는 구조를 제거한다.
- [x] `src/platform/__init__.py`의 역할을 명확히 한다.
- [x] `__pycache__`, `.pytest_cache`, `.ruff_cache`, `.mypy_cache`, `venv` 같은 로컬 산출물이 구조 검토 노이즈가 되지 않도록 정리 방법을 문서화한다.

## 2. Platform 하위 패키지 분리

- [x] `src/platform/benchmark` 후보 파일을 확정한다.
- [x] `benchmark_runtime.py` 이동 전 public entrypoint와 activity import 경로를 확인한다.
- [x] `benchmark_deep_dive_engine.py`, `benchmark_deep_dive_schema.py`, `benchmark_grounding_queries.py`를 benchmark group으로 묶는다.
- [x] `benchmark_fixture_library.py`를 benchmark가 아니라 evaluation/harness 후보로 유지할지 결정한다.
- [x] `src/platform/planning` 후보 파일을 확정한다.
- [x] `planning_llm_engine.py`, `planning_runtime_bridge.py`, `pt1_question_engine.py`, `pt1_question_profiles.py`, `slot_readiness.py`를 planning group으로 묶는다.
- [x] `src/platform/generation` 후보 파일을 확정한다.
- [x] `generation_runtime.py`, `generation_llm_engine.py`, `generation_context.py`, `generation_filming_guide.py`, `generation_variants.py`, `generation_artifacts.py`를 generation group으로 묶는다.
- [x] `src/platform/evaluation` 후보 파일을 확정한다.
- [x] `evaluation_policy.py`, `evaluation_trace.py`, `evaluation_fixture_sets.py`를 evaluation group으로 묶는다.
- [x] `benchmark_fixture_library.py`를 evaluation/harness group으로 묶는다.
- [x] `runtime_entrypoints.py` rename 적용과 참조 정리를 완료한다.
- [x] `runtime_surfaces.py`를 `surfaces` 또는 `orchestration` 중 어디에 둘지 결정한다.

## 3. Planning 엔진 분해

- [x] `planning_llm_engine.py` stage별 함수와 데이터 흐름을 표로 만든다.
- [x] candidate generation 책임을 별도 모듈로 뺄 수 있는지 확인한다.
- [x] quality critic 책임을 별도 모듈로 뺄 수 있는지 확인한다.
- [x] repair 책임을 별도 모듈로 뺄 수 있는지 확인한다.
- [x] clarifying question polish 책임이 PT1 fast path와 충돌하지 않는지 확인한다.
- [x] `pt1_question_engine.py`에서 자유 텍스트 분류, slot state 계산, question hydrate 책임을 분리할 후보를 정한다.
- [x] `slot_readiness.py`는 질문 생성기가 아니라 readiness evaluator라는 경계를 유지한다.

## 4. Agent / Planning 경계

- [x] `src/agent`의 공식 역할을 legacy graph agent, prompt store, LLM client, planning schema 중 어디까지로 둘지 확정한다.
- [x] `src/agent/planning_schema*.py`와 `src/platform/planning_runtime_bridge.py`의 책임 중복을 점검한다.
- [x] `src/agent/prompts`의 prompt 소유권을 유지할지, planning/generation 별 prompt 하위 디렉터리로 나눌지 결정한다.
- [x] 신규 PT1/Planning 코드는 `src/platform/planning` 또는 `src/domain` 중 하나에만 배치한다.

## 5. 테스트 구조

- [x] 현재 `tests/test_*.py` 평면 구조를 기능별로 분류한다.
- [x] 새 테스트부터 `tests/unit`, `tests/contracts`, `tests/workflow`, `tests/runtime` 중 하나에 넣는 기준을 정한다.
- [x] 기존 테스트 이동은 import 안정성을 확인하면서 영역별로 진행한다.
- [x] contract 변경 시 필수 테스트 세트를 문서화한다.
- [x] LLM prompt/output schema 테스트와 순수 unit 테스트를 구분한다.

## 6. 문서 구조

- [x] 루트 문서 중 canonical entrypoint로 남길 파일을 확정한다.
- [x] 상세 문서는 `docs/architecture`, `docs/product`, `docs/quality`, `docs/plans`로 이동할 후보를 정한다.
- [x] `docs/architecture/platform-structure.md`를 실제 구조 변경 때마다 갱신한다.
- [x] `AGENTS.md`의 저장소 역할 목록을 구조 변경에 맞게 갱신한다.
- [x] `docs/index.md`가 현재 문서 위치를 모두 가리키는지 확인한다.

## 7. 나중에 할 일

- [x] `src/platform` 대규모 물리 이동은 기능 릴리즈 직전에는 하지 않는다.
- [x] 기존 import 경로를 한 번에 갈아엎지 않고 compatibility shim을 두고 단계적으로 제거한다.
- [x] `src/agent` legacy graph와 신규 planning runtime 통합 여부는 MVP 이후 tech debt로 이관한다.
- [x] `tests` 전체 이동은 별도 PR/작업 단위로 분리한다.
- [x] `src/platform` compatibility shim 제거 시점은 tech debt로 이관한다.
- [x] planning/generation 장문 라인 정리를 별도 style debt 작업으로 진행한다.
- [x] planning/generation 대형 함수 분해는 별도 설계 작업으로 이관한다.

## 최소 검증

- `./venv/bin/python scripts/check_agent_docs.py`
- `./venv/bin/python scripts/check_runtime_contracts.py`
- `./venv/bin/python -m unittest tests.test_category_profiles tests.test_pt1_question_engine tests.test_planning_llm_engine`
- `./venv/bin/python -m unittest discover tests`
