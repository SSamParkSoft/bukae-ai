# BUKAE Planning Agent 계약서

## 1. 문서 상태

- 기준일: `2026-03-26`
- 역할: planning canonical schema와 LLM runtime extension 경계를 고정

## 2. 문서가 다루는 범위

이 문서는 두 층을 구분해서 설명한다.

1. `planning_state_payload.py`가 보장하는 canonical 의미 계약
2. `planning_llm_engine.py`가 내부적으로 사용하는 runtime extension

중요:

- canonical planner 계약은 `snake_case`
- workflow / API / persistence payload는 `camelCase`
- 두 표현은 같은 의미일 수 있지만 같은 직렬화 키는 아니다

## 3. Planning Agent의 현재 역할

현재 planning은 아래를 수행한다.

1. benchmark 분석과 사용자 입력 연결
2. intake와 benchmark 분석을 전략 규칙으로 해석
3. candidate angle 탐색
4. brief 초안과 adaptation / risk 업데이트
5. `planning_artifacts` 생성
6. 품질 게이트와 `ready_for_approval` 판정

현재 planning의 비역할:

1. benchmark URL 처리
2. DB 저장
3. brief 승인
4. generation 실행

## 4. Canonical 입력 스키마

최상위 입력 블록은 아래다.

```json
{
  "project_context": {},
  "benchmark_profile": {},
  "benchmark_dna": {},
  "intake_context": {},
  "product_fact_sheet": {},
  "project_brief_draft": {},
  "adaptation_rules": {},
  "risk_report": {},
  "planning_context": {}
}
```

### `project_context`

- `project_id`
- `category`
- `planning_mode`
- `planning_session_id`
- `current_step`
- `locale`
- `timezone`

### `benchmark_profile`

- `video_type`
- `hook_summary`
- `edit_pace`
- `subtitle_density`
- `narration_mode`
- `persuasion_structure`
- `target_audience_guess`

### `benchmark_dna`

현재는 dict 형태를 유지하지만, 의미상 아래 축을 본다.

- `hook_pattern`
- `edit_rhythm`
- `subtitle_style`
- `voice_style`
- `persuasion_pattern`

### `reference_selection`

- `selected_dimensions`
- `selection_notes`
- `preferred_dimensions`
- `avoided_dimensions`
- `dimension_priorities`
- `dimension_strengths`
- `selection_rationale_cards`

현재 한계:

- canonical input은 이제 `preference / avoid / strength / priority`를 받을 수 있다.
- 다만 Spring/API/UI가 아직 모든 필드를 적극 노출하는 단계는 아니고, runtime planner가 여전히 `selection_policy`로 승격해 해석을 강화한다.

### `intake_context`

- `category`
- `required_fields_completed`
- `missing_fields`
- `raw_input_summary`

### `product_fact_sheet`

- `product_name`
- `product_url`
- `one_line_intro`
- `core_problem`
- `core_benefits`
- `proof_points`
- `price_or_offer`
- `target_customer`
- `cta_goal`
- `face_exposure_plan`
- `narration_style`
- `target_duration_sec`
- `must_include_phrases`
- `avoid_phrases`

### `project_brief_draft`

- `objective`
- `target_audience`
- `core_message`
- `hook_direction`
- `tone_direction`
- `cta_direction`
- `editing_direction`
- `must_keep`
- `must_avoid`
- `risk_memo`

### `adaptation_rules`

- `keep_rules`
- `change_rules`
- `copy_guardrails`

### `risk_report`

- `copy_risk_level`
- `claim_risk_level`
- `risk_items`
- `safe_borrowing_rules`

### `planning_context`

- `planning_status`
- `messages`
- `previous_candidate_angles`
- `previous_decision_cards`
- `revision_note`

## 5. Canonical 출력 스키마

최상위 출력 블록은 아래다.

```json
{
  "planning_status": "WAITING_FOR_USER | READY_FOR_APPROVAL | FAILED",
  "candidate_angles": [],
  "decision_cards": [],
  "clarifying_questions": [],
  "updated_brief_draft": {},
  "updated_adaptation_rules": {},
  "updated_risk_report": {},
  "planning_artifacts": {},
  "planning_summary": "string",
  "ready_for_approval": true
}
```

### `candidate_angles`

각 angle은 아래 의미를 가진다.

- `angle_id`
- `title`
- `summary`
- `why_it_fits`
- `tradeoffs`
- `recommended`

### `decision_cards`

- `decision_id`
- `title`
- `description`
- `options`
- `recommended_option_id`
- `reason`
- `required`

### `clarifying_questions`

- `question_id`
- `title`
- `question`
- `question_type`
- `options`
- `required`

### `planning_artifacts`

현재 canonical output의 가장 중요한 확장 필드다.

구성:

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
- `planning_trace`

현재 구현 메모:

- `filming_guide_blueprint` 내부에는 runtime execution polish 단계가 보강한 `visual_motif`, `retention_devices`, `performance_notes`, `scene_emphasis`, `execution_guardrails` 같은 메타데이터가 포함될 수 있다.
- `filming_guide_blueprint` 내부에는 `execution_contract`가 들어갈 수 있으며, beat별 `must_show`, `must_say`, `proof_requirement`, `forbidden_moves`를 담는다.
- `script_blueprint` 내부에는 `message_ladder`, `subtitle_keywords`, `proof_bridge_lines`, `cta_close_variants`, `tone_anchors` 같은 generation 직전 보강 데이터가 포함될 수 있다.
- `storyboard_rewrite_plan`의 각 beat는 `emotion_target`, `retention_trigger`, `line_budget_chars`, `subtitle_budget_chars`까지 포함할 수 있다.
- `planning_trace`는 critic bundle, arbitration 결과, repair summary, selection profile snapshot 같은 내부 품질 추적 데이터를 담는다.

이 출력은 planning이 더 이상 단순 brief 초안 생성기가 아니라 `guide/script-ready blueprint` 생성기라는 점을 반영한다.

## 6. `ready_for_approval` 해석

현재 `ready_for_approval`는 단순 슬롯 충족이 아니라 아래를 함께 본다.

1. clarifying question이 비어 있는가
2. `approval_blockers`가 없는가
3. brief 핵심 필드가 채워졌는가
4. planning 자체 오류가 없는가

즉, 현재 planner는 “질문이 끝났는가”보다 “품질 게이트를 통과했는가”에 더 가깝게 움직이고 있다.

## 7. LLM runtime extension

다음 필드들은 현재 `planning_llm_engine.py`가 내부적으로 읽는 runtime helper이며, canonical planner input/output 그 자체는 아니다.

### 입력 확장

- `latest_generation_feedback`
- `revision_focus`

이 필드들은 주로 아래 목적에 쓰인다.

1. 직전 generation reviewer verdict 반영
2. selected variant focus 반영
3. corrective action을 다음 brief/blueprint 수정에 반영

### 내부 pipeline

현재 multi-step planning chain은 아래 단계로 돈다.

1. reference forensics
2. selection policy
3. angle explorer
4. angle judge
5. blueprint builder
6. critic bundle
7. repair loop

### critic bundle

현재 critic은 아래 관점으로 분리돼 있다.

1. selection fidelity
2. originality / persuasion
3. production feasibility

## 8. 현재 문서상 중요한 한계

1. intake canonical input은 8개 카테고리를 보존하며, category registry가 카테고리별 fact sheet와 slot profile을 선택한다.
2. category별 fact sheet의 세부 필드 표준화는 계속 확장 중이다.
3. `latest_generation_feedback`는 runtime extension이지 planner canonical schema 자체는 아니다.

## 9. 한 문장 결론

현재 planning contract는 `brief 초안`보다 `blueprint + quality gate` 중심 계약으로 바뀌었고, generation feedback까지 흡수하는 방향으로 진화하고 있다.
