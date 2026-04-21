# Planning LLM Token Optimization Design

## 1. 목표

`planning` LLM 체인의 토큰 사용량과 JSON 불안정성을 줄이기 위해, raw context를 그대로 반복 전달하는 구조를 `LLM 전용 compact summary + 단계별 최소 입력` 구조로 바꾼다.

대상 모듈:

- `src/platform/planning_runtime_bridge.py`
- `src/platform/planning_llm_engine.py`
- `src/agent/llm_client.py`

핵심 목표:

- planning 체인 전체 토큰 사용량 30~50% 절감
- `planning_blueprint_prompt` JSON 실패율 감소
- fallback planner 진입 빈도 감소
- 비용 절감과 응답 안정성 동시 개선

## 2. 현재 문제

현재 planning 체인에는 아래 문제가 있다.

1. `deep_dive_analysis`, `benchmark_breakdown`, `latest_generation_feedback`, `revision_focus`가 여러 프롬프트에 반복 투입된다.
2. `_json_dump()`는 문자열 길이는 줄이지만 객체/리스트 규모 자체는 충분히 줄이지 못한다.
3. `blueprint` 단계가 가장 큰 입력과 가장 큰 JSON 출력을 가지므로 실패 확률이 높다.
4. `angle_explorer`가 4개 모드를 병렬로 돌리며 큰 컨텍스트를 4번 복제한다.

결과적으로 비용과 응답 불안정성이 동시에 올라간다.

## 3. 설계 원칙

- raw context는 보존하되 LLM에는 summary만 전달한다.
- prompt마다 필요한 정보만 넣고 공통 대형 payload 재사용을 줄인다.
- deterministic fallback 경로는 유지한다.
- 기존 planning 출력 계약은 최대한 보존한다.
- 프롬프트 토큰 budget을 넘기면 자동 축약한다.

## 4. 제안 아키텍처

planning bridge state 안에 raw와 summary를 분리한다.

예시 구조:

```python
state = {
    ...,
    "deep_dive_analysis": {...},          # raw 유지
    "latest_generation_feedback": {...},  # raw 유지
    "planning_llm_context": {
        "benchmark_summary": {...},
        "deep_dive_summary": {...},
        "generation_feedback_summary": {...},
        "revision_focus_summary": {...},
        "token_budget_report": {...},
    },
}
```

구조 변화:

1. `planning_runtime_bridge`에서 raw 상태를 만든다.
2. 같은 시점에 `planning_llm_context` 요약 payload를 별도로 생성한다.
3. `planning_llm_engine`는 raw state 대신 summary state를 우선 사용한다.
4. prompt별 budget을 넘으면 자동 shrink를 적용한다.

## 5. 신규 함수 설계

### 5.1 planning runtime bridge

파일:

- `src/platform/planning_runtime_bridge.py`

추가 함수:

- `build_planning_llm_context_summary(...) -> dict[str, Any]`
- `summarize_benchmark_breakdown_for_planning(breakdown: dict[str, Any]) -> dict[str, Any]`
- `summarize_deep_dive_for_planning(deep_dive: dict[str, Any]) -> dict[str, Any]`
- `summarize_generation_feedback_for_planning(feedback: dict[str, Any]) -> dict[str, Any]`
- `summarize_revision_focus_for_planning(revision_focus: dict[str, Any]) -> dict[str, Any]`
- `summarize_analysis_evidence_for_planning(analysis_evidence_summary: dict[str, Any]) -> dict[str, Any]`

### 5.2 prompt budget utility

신규 유틸 파일 제안:

- `src/platform/prompt_budgeting.py`

현재 구현 함수:

- `estimate_json_size(payload: Any) -> int`
- `budgeted_json_dump(prompt_name: str, section_name: str, payload: Any) -> str`

현재 구현 메모:

- `shrink_for_prompt(...)`는 별도 public API로 분리하지 않고 `budgeted_json_dump()` 내부 shrink 단계로 구현했다.

### 5.3 optional observability helper

향후 추가 후보:

- `src/platform/prompt_observability.py`

추가 함수:

- `build_prompt_budget_report(...) -> dict[str, Any]`
- `summarize_prompt_inputs(...) -> dict[str, Any]`

상태:

- 아직 미구현
- 현재는 `llm_client` 상세 로그와 `prompt_budgeting` shrink 로그로 관측성을 보강한다

## 6. Summary 규칙

### 6.1 benchmark breakdown summary

전체 `benchmark_breakdown` 대신 아래만 남긴다.

- 전체 scene 수
- `hook`, `problem`, `solution`, `proof`, `cta` 대표 scene 각 1개
- 최대 4~5 scene
- 각 scene은 역할, visual summary, subtitle summary 정도만 유지

예시:

```json
{
  "scene_count": 8,
  "representative_scenes": [
    {"role": "hook", "summary": "문제 장면으로 시작"},
    {"role": "proof", "summary": "핵심 증거 데모"},
    {"role": "cta", "summary": "행동 유도 자막 마감"}
  ]
}
```

### 6.2 deep dive summary

전체 `deep_dive_analysis` 대신 아래만 유지한다.

- `analysis_summary_long` 400~600자 요약
- `applied_takeaways` 최대 5개
- `trend_overlay` 핵심 3개

예시:

```json
{
  "summary": "이 벤치마크는 문제-해결 전환 속도와 proof 위치가 강점이다.",
  "applied_takeaways": [
    "문제 장면은 2초 안에 제시",
    "proof는 중반이 아니라 훅 직후 배치 가능",
    "CTA는 마지막 2초 고정"
  ],
  "trend_notes": [
    "생활 밀착형 직설 훅",
    "자막은 키워드형 압축",
    "데모 중심 proof 선호"
  ]
}
```

### 6.3 generation feedback summary

전체 `latest_generation_feedback` 대신 아래만 유지한다.

- `generation_quality_review.approval_blockers`
- `selected_variant_summary`
- `variant_scorecard` 상위 3개
- carryover target 최대 3개

### 6.4 revision focus summary

전체 `revision_focus` 대신 아래만 유지한다.

- `summary`
- `carryover_targets` 최대 3개
- `reviewer_verdict`
- `selected_variant_focus`
- 현재 revise 목적을 한 문장으로 정리한 `revision_goal`

## 7. Prompt별 입력 정책

### 7.1 reference_forensics

입력:

- `benchmark_profile`
- `benchmark_dna`
- `reference_selection`
- `benchmark_summary`
- `deep_dive_summary.short_takeaways`

제거:

- raw `benchmark_breakdown`
- raw `latest_generation_feedback`

### 7.2 selection_policy

입력:

- `reference_dimension_cards`
- `product_facts`
- `reference_selection`
- `claim_safety_report`

제거:

- raw `deep_dive_analysis`
- raw `benchmark_breakdown`

### 7.3 angle_explorer

입력:

- `product_facts`
- `creative_brief`
- `selection_policy`
- `benchmark_summary`
- `revision_focus_summary`

제거:

- raw `deep_dive_analysis`
- raw `latest_generation_feedback`

### 7.4 angle_judge

입력:

- `candidate_angles`
- `selection_policy`
- `benchmark_dna`
- `brief_summary`

### 7.5 blueprint

입력:

- `winning_angle`
- `brief_review`
- `reference_dimension_cards` 상위 4개
- `benchmark_scene_summary`
- `deep_dive_summary`
- `feedback_summary`

제거:

- raw `benchmark_breakdown`
- raw `deep_dive_analysis`
- raw `latest_generation_feedback`

### 7.6 critic / repair / execution_polish

입력:

- `blueprint`
- `minimal product facts`
- `feedback_summary`
- `revision_focus_summary`

현재 구현 메모:

- `critic` 단계는 위 핵심 입력 외에도 `selection_policy`, `reference_dimension_cards`, `benchmark_scene_summary`, `analysis_evidence_summary`, `claim_safety_report`를 함께 본다
- 대신 각 section에는 explicit budget을 둬서 과도한 토큰 사용을 막는다

## 8. 호출 수 최적화

### 8.1 angle_explorer 축소

현재:

- `problem_first`
- `proof_first`
- `cta_first`
- `originality_first`

개선안:

기본 2개만 실행:

- `problem_first`
- `proof_first`

조건부 추가:

- revise 모드일 때만 `cta_first`
- originality blocker가 있을 때만 `originality_first`

### 8.2 critic 묶음 최적화

현재는 7개 critic을 병렬로 모두 호출한다.

중기 개선안:

- `selection + evidence`
- `originality + brand_voice`
- `production + hook + proof + cta`

3개 critic 묶음으로 통합

## 9. Prompt Budget 설계

프롬프트별 기본 예산:

- `reference_forensics`: 10k chars
- `selection_policy`: 8k chars
- `angle_explorer`: 9k chars
- `angle_judge`: 8k chars
- `blueprint`: 12k chars
- `critic`: 12k chars
- `repair`: 12k chars
- `execution_polish`: 10k chars

현재 구현 메모:

- 실제 코드는 prompt 전체 예산이 아니라 section별 char budget 테이블을 사용한다
- `planning_quality_critic`도 explicit section budget을 둔다

자동 shrink 정책:

1. 예산 초과 시 string/list/dict를 단계적으로 축약
2. 그래도 초과 시 top-N만 유지하도록 추가 축약
3. 그래도 초과 시 `truncated=true` summary payload로 강제 축약

예시:

- `blueprint` 예산 초과 시
  1. `latest_generation_feedback` raw 제거
  2. `benchmark_breakdown` raw 제거
  3. `deep_dive_summary`를 takeaways 3개만 남김

## 10. 모델 라우팅 정책

현재 기본 정책:

- `quality`: `gemini-2.5-flash`
- `review`: `gemini-2.5-pro`

권장 유지:

- `reference_forensics`, `selection_policy`, `angle_explorer`, `critic`, `execution_polish`: `flash`
- `angle_judge`: `pro`

조건부 승격:

- `blueprint`는 아래 조건일 때만 `pro`
  - `generation_feedback_summary.blockers` 존재
  - revise 모드
  - shrink 2회 이상 발생

상태:

- 아직 미구현
- 현재 `blueprint`는 `quality` 라우트를 유지한다

## 11. 캐싱 전략

캐시 대상:

- `planning_llm_context_summary`
- `reference_dimension_cards`
- `selection_policy`

캐시 키:

- `project_id`
- `benchmark_submission_id`
- `intake_version`
- `reference_selection hash`
- `latest_generation_feedback hash`

현재 상태:

- 외부 캐시는 미구현
- `planning_llm_context`를 state 안에 넣어 단계 간 재사용하는 1차 구현까지 완료

## 12. 로깅 및 관측성

### 12.1 llm_client 로그

이미 있는 로그에 아래를 유지/확장한다.

- `prompt_name`
- `model`
- `prompt_length`
- `response_length`
- `schema_keys`
- `first_preview`
- `retry_preview`

### 12.2 planning prompt 메트릭

추가 메트릭:

- `planning_reference_forensics_prompt_size`
- `planning_angle_explorer_prompt_size`
- `planning_blueprint_prompt_size`
- `planning_json_retry_count`
- `planning_fallback_reason`
- `planning_shrink_applied`

## 13. 구현 단계

### Phase 1

- `planning_runtime_bridge`에 compact summary 계층 추가
- `planning_llm_engine`가 summary를 우선 사용하도록 변경
- `angle_explorer` 모드 4개 -> 2개 기본 축소

### Phase 2

- prompt budget/shrink 유틸 추가
- `blueprint` 입력 축소
- `critic/repair` 입력 축소

### Phase 3

- `blueprint` 조건부 `pro` 승격
- state 내 summary/result 캐시
- observability 메트릭 추가

## 14. 테스트 계획

수정/추가 대상:

- `tests/test_planning_llm_engine.py`
- `tests/test_project_runtime_logic.py`
- `tests/test_llm_client.py`

검증 항목:

1. summary state가 raw 대비 충분히 작아지는지
2. `blueprint` prompt 길이가 목표 예산 이하로 줄어드는지
3. 기존 `planning_llm_artifacts` 계약이 유지되는지
4. JSON 파싱 실패 시 retry로 회복되는 케이스가 늘어나는지
5. fallback planner 진입 빈도가 줄어드는지

## 15. 기대 효과

- planning 체인 토큰 사용량 30~50% 절감
- `planning_blueprint_prompt` 실패율 감소
- fallback planner 의존도 감소
- 비용 감소
- 로그 기반 디버깅 속도 개선

## 16. 핵심 결론

현재 최적화의 본질은 `호출 수`보다 `중복 컨텍스트`를 줄이는 것이다.

가장 효과적인 개선은 아래 순서다.

1. `deep_dive_analysis`, `benchmark_breakdown`, `latest_generation_feedback`를 raw로 반복 전달하지 않기
2. planning 전용 compact summary를 한 번 생성해 단계별 최소 입력만 넘기기
3. `angle_explorer` 모드 수를 줄이기
4. prompt budget을 넘으면 자동 shrink하기

이 구조로 바꾸면 비용과 안정성을 동시에 개선할 수 있다.
