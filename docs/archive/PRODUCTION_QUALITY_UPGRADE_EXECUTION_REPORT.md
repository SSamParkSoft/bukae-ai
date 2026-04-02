# Production Quality Upgrade Execution Report

기준일: `2026-03-26`

## 1. 목표

이번 라운드의 목표는 `project` 플로우의 결과물을 더 프로덕션급으로 끌어올리는 것이었다.

핵심 방향:

1. planner를 더 강한 실행 계약 생성기로 만들기
2. generation을 더 세분화된 polish 파이프라인으로 만들기
3. reviewer 외에 deterministic audit를 추가하기
4. 사용자가 “고도화된 에이전트”라고 느낄 수 있는 quality surface를 노출하기

## 2. 상세 Task List

### Task 1. Planning contract 확장

목표:

- planner 결과를 단순 brief가 아니라 execution-ready contract로 강화

작업:

1. `PlanningReferenceSelection`에 `preferred_dimensions`, `avoided_dimensions`, `dimension_priorities`, `dimension_strengths`, `selection_rationale_cards` 추가
2. `PlanningStoryboardBeat`에 `must_show`, `must_say`, `emotion_target`, `retention_trigger`, `proof_requirement`, `forbidden_moves`, `line_budget_chars`, `subtitle_budget_chars` 추가
3. `PlanningArtifacts`에 `planning_trace` 추가
4. runtime filming guide / script payload가 위 execution contract를 표면화하도록 연결

상태: `[완료]`

주요 파일:

- `src/agent/planning_schema.py`
- `src/platform/runtime_logic.py`
- `src/platform/contracts.py`
- `PLANNING_AGENT_SCHEMA_SPEC.md`

### Task 2. Planning critic bundle 강화 + arbitration 추가

목표:

- planner 결과를 더 많이 심사하고, critic 결과를 마지막에 한 번 더 정리

작업:

1. `hook / proof / CTA / brand voice` critic 추가
2. `planning_critic_arbitration_prompt` 추가
3. arbitration 결과를 `execution_must_haves`, `risk_watchouts`, `summary`로 수렴
4. planning trace에 critic bundle / arbitration / repair summary 기록

상태: `[완료]`

주요 파일:

- `src/platform/planning_llm_engine.py`
- `src/agent/prompts/planning_hook_critic_prompt.yaml`
- `src/agent/prompts/planning_proof_critic_prompt.yaml`
- `src/agent/prompts/planning_cta_critic_prompt.yaml`
- `src/agent/prompts/planning_brand_voice_critic_prompt.yaml`
- `src/agent/prompts/planning_critic_arbitration_prompt.yaml`

### Task 3. Generation multi-pass polish 분해

목표:

- generation을 단일 polish pass에서 `역할별 정제 파이프라인`으로 전환

작업:

1. 기존 `generation_polish` 유지
2. 추가로 `hook`, `proof`, `CTA`, `director` specialized polish step 추가
3. 각 pass 결과를 `polish_trace`로 남김
4. review payload에 `polish_summary`와 `polish_trace`를 표면화

상태: `[완료]`

주요 파일:

- `src/platform/generation_llm_engine.py`
- `src/agent/prompts/generation_hook_polish_prompt.yaml`
- `src/agent/prompts/generation_proof_polish_prompt.yaml`
- `src/agent/prompts/generation_cta_polish_prompt.yaml`
- `src/agent/prompts/generation_director_polish_prompt.yaml`

### Task 4. Deterministic output audit 추가

목표:

- reviewer 말만 믿지 않고 결과물을 기계적으로 감사

작업:

1. `output_audit_report` 추가
2. 검사 항목: `hook_scene_present`, `cta_scene_present`, `proof_scene_present`, `must_show_coverage`, `must_say_coverage`, `line_budget`, `forbidden_moves`, `product_fact_surface`
3. variant score 계산에 audit score를 일부 반영
4. generation scorecard에 audit summary 반영

상태: `[완료]`

주요 파일:

- `src/platform/runtime_logic.py`

### Task 5. Fixture / golden 성격의 테스트 보강

목표:

- GPU 없이도 품질 계약이 깨지는지 빠르게 감지

작업:

1. planning schema 테스트에 structured reference selection / execution contract 검증 추가
2. planning LLM engine 테스트에 critic/arbitration 검증 추가
3. generation LLM engine 테스트에 multi-pass polish trace 검증 추가
4. runtime logic 테스트에 `planningSurface`, `output_audit_report`, `production_surface` 노출 검증 추가

상태: `[완료]`

주요 파일:

- `tests/test_planning_schema.py`
- `tests/test_planning_llm_engine.py`
- `tests/test_generation_llm_engine.py`
- `tests/test_project_runtime_logic.py`

### Task 6. Reference selection 모델 심화

목표:

- 현재의 `selectedDimensions + selectionNotes`를 더 강한 제어 모델로 확장

작업:

1. workflow / runtime contract가 `preferredDimensions`, `avoidedDimensions`, `dimensionPriorities`, `dimensionStrengths`, `selectionRationaleCards`를 받을 수 있게 확장
2. explicit 값이 없을 때는 현재 `selectedDimensions`와 note로부터 runtime default profile 생성
3. selection policy에 structured semantics를 반영

상태: `[완료]`

주요 파일:

- `src/platform/contracts.py`
- `src/platform/runtime_logic.py`
- `src/agent/planning_schema.py`

### Task 7. UI/response quality surface 강화

목표:

- 사용자와 UI가 “왜 이런 결과가 나왔는지” 읽을 수 있게 surface 강화

작업:

1. planning response에 `planningSurface` 추가
2. generation guide content에 `output_audit_report` 추가
3. generation guide content에 `production_surface` 추가
4. variant bundle 안에도 `output_audit_report`, `production_surface` 노출

상태: `[완료]`

주요 파일:

- `src/platform/runtime_logic.py`

## 3. 진행 과정 요약

### Step 1. 계약층 먼저 확장

- `contracts.py`와 `planning_schema.py`를 먼저 넓혀서 이후 LLM / runtime / test가 같은 방향으로 움직이게 만들었다.
- 이 단계에서 reference selection과 storyboard beat에 structured execution semantics를 넣었다.

### Step 2. planner를 더 많이 심사하도록 변경

- 기존 `selection / originality / production` critic만으로는 “프로덕션 느낌”을 충분히 밀어내기 어렵다고 판단했다.
- 그래서 `hook / proof / CTA / brand voice` critic을 추가하고, 마지막 arbitration으로 최종 must-have와 watchout를 정리하도록 했다.

### Step 3. generation polish 세분화

- global polish 뒤에 `hook -> proof -> CTA -> director` 순으로 specialized polish를 추가했다.
- 결과는 `polish_trace`에 남겨서 나중에 UI나 로그에서 읽을 수 있게 했다.

### Step 4. deterministic audit 추가

- reviewer는 좋지만 재현성과 traceability가 약해질 수 있으므로, 별도 audit score와 check list를 계산하도록 했다.
- variant score도 reviewer 점수만 쓰지 않고 audit score를 일부 섞도록 변경했다.

### Step 5. response surface 정리

- planning에는 `planningSurface`
- generation에는 `output_audit_report`, `production_surface`
- variant bundle variant마다 `output_audit_report`, `production_surface`

이렇게 surface를 넓혀서 “결과물만 내려주는 생성기”가 아니라 “자기 판단과 품질 근거를 같이 보여주는 에이전트” 쪽으로 옮겼다.

## 4. 구현 결과 요약

### Planning

추가된 핵심 결과:

1. selection semantics 구조화
2. beat별 execution contract
3. critic bundle 확장
4. critic arbitration
5. `planning_trace`
6. `planningSurface`

### Generation

추가된 핵심 결과:

1. multi-pass polish
2. `polish_trace`
3. deterministic `output_audit_report`
4. audit-aware variant scoring
5. `production_surface`

### 문서

반영:

1. `PLANNING_AGENT_SCHEMA_SPEC.md`
2. `PLANNING_ENGINE_UPGRADE_LOG.md`
3. 본 보고서

## 5. 검증 결과

### 타깃 테스트

실행:

```bash
./venv/bin/python -m unittest tests.test_planning_schema
./venv/bin/python -m unittest tests.test_planning_llm_engine
./venv/bin/python -m unittest tests.test_generation_llm_engine
./venv/bin/python -m unittest tests.test_project_runtime_logic
```

결과:

- 모두 통과

### 전체 회귀

실행:

```bash
./venv/bin/python -m unittest discover -s tests
```

결과:

- `228 tests OK`

## 6. 현재 체감 개선 포인트

이번 라운드 이후 사용자가 체감할 가능성이 큰 변화:

1. reference selection이 더 구조적으로 읽힌다
2. planner가 장면별 실행 계약을 더 많이 남긴다
3. generation 결과가 `hook / proof / CTA / director` 단위로 더 다듬어진다
4. 결과물과 함께 audit / polish / trace surface를 읽을 수 있다
5. variant 비교가 reviewer 점수뿐 아니라 audit score까지 일부 반영한다

## 7. 남은 리스크

아직 남아 있는 한계:

1. GPU 서버 실 benchmark 평가는 아직 못 했다
2. 실제 Gemini 호출 품질은 `GEMINI_API_KEY` 없는 환경에서 검증하지 못했다
3. UI가 이 새 surface를 얼마나 잘 소비하는지는 별도 프론트/백엔드 연동에서 확인해야 한다

## 8. 한 문장 결론

이번 라운드에서 `project` 플로우는 “좋은 초안 생성기”에서 한 단계 더 나아가, `구조화된 planning contract + 다중 critic + 다중 polish + deterministic audit + explainable surface`를 갖춘 프로덕션 지향 에이전트에 가까워졌다.
