# Prompt Registry

Status: active prompt bundle 기준
Last updated: 2026-04-29

이 문서는 `src/agent/prompts`에 남아 있는 프롬프트의 소유 영역과 운영 상태를 정리한다.
호출 경로가 확인되지 않은 legacy 프롬프트는 prompt bundle에서 제거한다.

## 운영 원칙

- `active`: 현재 코드에서 직접 호출되거나, 테스트/런타임 경로가 유지되는 프롬프트.
- `category-scoped`: 특정 카테고리 전용 프롬프트. 파일명에 카테고리 prefix를 둔다.
- `legacy`: 직접 호출 경로가 없는 구형 프롬프트. 유지하지 않고 삭제한다.
- 사용자 질문 프롬프트는 사용자가 가진 사실만 묻는다.
- planning/generation 프롬프트는 촬영 구도, 훅, 카피, 편집 판단을 AI가 완성한다.
- critic/reviewer 프롬프트는 `blocker`와 `optional polish`를 구분한다.

## Product Promotion Intake

| Prompt | Status | Purpose |
| --- | --- | --- |
| `product_promotion_pt1_fast_question_prompt.yaml` | active, category-scoped | 상품홍보 PT1 fast 질문 생성 |
| `product_promotion_pt1_text_field_classifier_prompt.yaml` | active, category-scoped | PT1 직접 입력 필드 분류 |
| `product_promotion_slot_readiness_evaluator_prompt.yaml` | active, category-scoped | 상품홍보 슬롯 충분성 평가 |
| `product_promotion_pt2_micro_question_rewrite_prompt.yaml` | active, category-scoped | PT2 단일 follow-up 질문 문장화 |

## General Answer Interpretation

| Prompt | Status | Purpose |
| --- | --- | --- |
| `answer_interpreter_prompt.yaml` | active | 구형 슬롯 인터프리터 경로의 짧은 답변 구조화 |

## Benchmark

| Prompt | Status | Purpose |
| --- | --- | --- |
| `benchmark_deep_dive_prompt.yaml` | active | 레퍼런스 영상 내부 근거와 웹 trend overlay 분리 분석 |

## Planning Pipeline

| Prompt | Status | Purpose |
| --- | --- | --- |
| `planning_reference_forensics_prompt.yaml` | active | reference selection을 planning evidence card로 변환 |
| `planning_selection_policy_prompt.yaml` | active | 가져올 것, 변형할 것, 피할 것을 제작 규칙으로 정리 |
| `planning_angle_explorer_prompt.yaml` | active | 후보 angle 탐색 |
| `planning_angle_judge_prompt.yaml` | active | winning angle 선택 |
| `planning_blueprint_prompt.yaml` | active | generation 직전 blueprint 구성 |
| `planning_execution_polish_prompt.yaml` | active | blueprint 실행성 보강 |
| `planning_repair_prompt.yaml` | active | critic blocker 기반 planning repair |
| `planning_clarifying_question_prompt.yaml` | active | legacy planning 경로의 질문 카드 생성 |

## Planning Critics

| Prompt | Status | Purpose |
| --- | --- | --- |
| `planning_selection_critic_prompt.yaml` | active | selection fidelity 검수 |
| `planning_originality_critic_prompt.yaml` | active | originality, persuasion 검수 |
| `planning_production_critic_prompt.yaml` | active | production feasibility, script readiness 검수 |
| `planning_quality_critic_prompt.yaml` | active | planning quality gate |
| `planning_hook_critic_prompt.yaml` | active | hook quality 검수 |
| `planning_proof_critic_prompt.yaml` | active | proof quality 검수 |
| `planning_cta_critic_prompt.yaml` | active | CTA clarity 검수 |
| `planning_brand_voice_critic_prompt.yaml` | active | brand voice alignment 검수 |
| `planning_critic_arbitration_prompt.yaml` | active | critic bundle 중재 |

## Generation Quality Loop

| Prompt | Status | Default route | Purpose |
| --- | --- | --- | --- |
| `generation_polish_prompt.yaml` | active | `quality` | compact context 기반 guide/script 전체 polish |
| `generation_hook_polish_prompt.yaml` | active | `fast` | hook 관련 scene/guide patch 생성 |
| `generation_proof_polish_prompt.yaml` | active | `fast` | proof 관련 scene/guide patch 생성 |
| `generation_cta_polish_prompt.yaml` | active | `fast` | CTA 관련 scene/guide patch 생성 |
| `generation_director_polish_prompt.yaml` | active | `fast` | director note 관련 scene/guide patch 생성 |
| `output_reviewer_prompt.yaml` | active | `review` | guide/script 최종 reviewer |
| `generation_repair_prompt.yaml` | active | `quality` | reviewer blocker 기반 generation repair |

Generation specialized polish 프롬프트는 전체 `filming_guide`와 `script_markdown`을 다시 반환하지 않는다. 반드시 `scene_patches`, `filming_guide_patches`, `polish_summary` 형태로 필요한 변경만 반환한다.

Generation prompt 호출은 모두 `prompt_name`을 Gemini client에 전달해야 하며, usage 로그는 prompt/output/thoughts/cached/billable token과 estimated cost를 남긴다.

## Removed Legacy Prompts

2026-04-27 기준 직접 호출 경로가 없어 삭제했다.

| Prompt | Reason |
| --- | --- |
| `analyzer_prompt.yaml` | current benchmark deep dive 경로로 대체 |
| `interviewer_prompt.yaml` | current PT1/PT2 planning flow와 철학이 달라 제거 |
| `generator_prompt.yaml` | current generation runtime에서 직접 호출하지 않음 |
| `shot_strategist_prompt.yaml` | current planning/generation strategy context 경로로 대체 |
| `brief_reviewer_prompt.yaml` | current planning pipeline에서 직접 호출하지 않음 |
| `pt1_fast_question_prompt.yaml` | `product_promotion_pt1_fast_question_prompt.yaml`로 category-scoped rename |
| `pt2_micro_question_rewrite_prompt.yaml` | `product_promotion_pt2_micro_question_rewrite_prompt.yaml`로 category-scoped rename |
