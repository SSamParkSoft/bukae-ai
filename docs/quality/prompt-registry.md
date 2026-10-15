# Prompt Registry

## Reference analysis quality update (2026-10-15)

Primary generation and every family repair share a Korean-only system instruction (`outputLanguage: ko`). Generated analysis prose uses Korean; `transcriptSegments.text` and `captionSignals` preserve source language, and JSON keys, identifiers and enums are not translated. This does not add a language setting or re-enable language validation.

Transcript timing repairs use full transcript context as untrusted source data and a closed timestamp-patch response limited to the failing segment and its immediate neighbors. The failing ID is required; neighbor patches are optional. The server preserves transcript content and identifiers rather than replacing the transcript family. Other repair families are unchanged.

Follow-up: individual reference analysis still requests Korean analysis prose, but missing Hangul alone no longer triggers model repair or rejects the final activity result. Runtime validation uses the existing semantic-warning allowance immediately; nonempty fields, closed structure, timestamps and linkage constraints remain enforced. Non-language repairs retain their existing three-round limit. Reference ideation is unchanged.

`reference_analysis.v3` retains its output schema, verbatim transcript rules, timestamps, model, thinking level, and retry policy. Primary generation and family repair receive the same optional original source text in a JSON-encoded untrusted-data block. The title/caption can frame audience expectations; it cannot establish observed video facts, private creator intent, or measured retention.

Scenes follow visible shot changes; framework stages follow changes in informational or emotional function without a forced stage count. Interpretations connect concrete evidence, presentation mechanism, plausible viewer effect, and a transferable principle. The three-line summary separates subject/value, distinctive construction, and an evidence-grounded takeaway. These instructions are contract-tested; actual provider analysis quality remains unmeasured.

> 2026-09-08 우선 기준: PT1 fast/text-classifier/repair 및 PT2 rewrite prompt 26개는 삭제됐다. category registry에는 readiness 목적만 남는다. readiness9/heavy planner9/generation/template prompt와 일반분석 Reference prompt는 보존한다. 아래 옛 benchmark/question 목록은 과거 기록이며 활성 목록이 아니다.

Status: 2026-09-08 retirement override; older inventory below is historical
Last updated: 2026-09-08

이 문서는 `src/agent/prompts` 하위 용도별 prompt bundle과 benchmark direct prompt의 운영 상태를 정리한다.
상태 기준은 코드 참조 여부가 아니라 기본 설정으로 실제 실행되는지 여부다.

## Layout Rules

- 카테고리별로 달라지는 planning prompt는 `src/agent/prompts/planning/categories/<category_slug>/`에 둔다.
- 공용 planning prompt는 `src/agent/prompts/planning/shared/`에 둔다.
- 공용 generation prompt는 `src/agent/prompts/generation/shared/`에 둔다.
- 향후 카테고리별 generation prompt가 필요하면 `src/agent/prompts/generation/categories/<category_slug>/`에 둔다.
- `prompt_name` 호출 계약은 파일명 기준으로 유지한다. 따라서 모든 YAML 파일명은 `src/agent/prompts` 아래에서 유일해야 한다.

## Status Definitions

- `active-default`: 현재 기본 런타임에서 직접 호출된다.
- `active-direct`: YAML prompt bundle은 아니지만 현재 기본 런타임에서 직접 호출된다.
- `opt-in`: 코드 경로는 유지되지만 운영 플래그를 명시적으로 켠 경우에만 호출된다.
- `disabled-default`: 코드 경로는 유지되지만 기본 설정에서 비활성이다.
- `legacy-retained`: 기본 런타임에서는 쓰지 않지만 테스트/문서/롤백 목적 때문에 아직 보관한다.
- `removed`: 직접 호출 경로가 없어 삭제했다.

저품질 fallback으로 성공 처리하지 않는다. CTA 분석, 영상 구조 요약, 바이럴 포인트, PT1/PT2 질문, 최종 기획안, 촬영가이드는 구조화 실패 시 명시적으로 실패해야 한다.

## Benchmark

| Prompt | Status | Runtime condition | Purpose |
| --- | --- | --- | --- |
| `src/platform/benchmark/prompts/gemini_direct_analysis_prompt.py` | active-direct | `BENCHMARK_ANALYSIS_ENGINE=gemini_direct` | Gemini video input 기반 프론트 표시용 benchmark 분석 |
| `src/platform/benchmark/prompts/reference_analysis_prompt.py` | active-reference | reference analysis Gemini direct generation | 단일 요청에서 전체 원문 전사를 먼저 수행한 뒤 V3 장면·프레임워크 해석 생성. LLM 시간은 MM:SS(.sss), AI가 기존 초 계약으로 변환. 같은 전사·시간 규칙을 family repair에도 적용 |

## Historical Product Promotion PT1/PT2 (retired)

| Prompt | Status | Runtime condition | Purpose |
| --- | --- | --- | --- |
| `planning/categories/product_promotion/product_promotion_pt1_text_field_classifier_prompt.yaml` | active-default | PRODUCT_PROMOTION intake with text fields | PT1 직접 입력 필드 분류 및 홍보 대상 유형 판단 |
| `planning/categories/product_promotion/product_promotion_slot_readiness_evaluator_prompt.yaml` | active-default | PRODUCT_PROMOTION intake/planning readiness evaluation | 전환형 홍보 슬롯 충분성 평가 |
| `planning/categories/product_promotion/product_promotion_pt1_fast_question_prompt.yaml` | active-default | PRODUCT_PROMOTION PT1 question generation | 레퍼런스 기반 PT1 질문 생성 및 대상별 form label 생성 |
| `planning/categories/product_promotion/product_promotion_pt1_missing_slot_repair_prompt.yaml` | active-default | PRODUCT_PROMOTION PT1 fast question omitted one or more target slots | 누락된 PT1 target slot 질문만 LLM으로 재생성 |
| `planning/categories/product_promotion/product_promotion_pt2_micro_question_rewrite_prompt.yaml` | active-default | PT2 detail gap question rewrite when gap exists | PT2 단일 follow-up 질문 문장 보정 |

## Historical Category PT1/PT2 (retired)

Before retirement, all eight category variants resolved these purposes; only `slot_readiness_evaluator` remains:

- `pt1_text_field_classifier`
- `slot_readiness_evaluator`
- `pt1_fast_question`
- `pt1_missing_slot_repair`
- `pt2_micro_question_rewrite`

Non-product variants use `planning/shared/pt1_missing_slot_repair_prompt.yaml` for PT1 missing-slot repair.
This repair prompt is LLM-led and category-aware through `category_profile`; it does not synthesize fallback questions in Python.

## Planning Fast Finalize

Product Promotion finalize 기본 경로는 LLM heavy chain이 아니라 fast standard planner다.

| Prompt | Status | Runtime condition | Purpose |
| --- | --- | --- | --- |
| none | active-default | `PRODUCT_PROMOTION + planning_mode=finalize` | `planning_llm_engine._build_fast_product_promotion_finalize_updates`가 deterministic planning artifacts를 생성 |

## Generation

| Prompt | Status | Runtime condition | Purpose |
| --- | --- | --- | --- |
| `generation/shared/generation_filming_guide_prompt.yaml` | active-default | `requestGeneration` with LLM filming guide enabled | 최종 촬영가이드/스크립트 scene payload 생성 |

## Planning Heavy Chain

아래 프롬프트는 `PLANNING_LLM_HEAVY_CHAIN_ENABLED=true`일 때만 호출된다.
기본 운영에서는 호출되지 않는다.

| Prompt | Status | Runtime condition | Purpose |
| --- | --- | --- | --- |
| `planning/shared/heavy/planning_reference_forensics_prompt.yaml` | opt-in | heavy chain enabled | reference selection을 planning evidence card로 변환 |
| `planning/shared/heavy/planning_selection_policy_prompt.yaml` | opt-in | heavy chain enabled | 가져올 것, 변형할 것, 피할 것을 제작 규칙으로 정리 |
| `planning/shared/heavy/planning_angle_explorer_prompt.yaml` | opt-in | heavy chain enabled | 후보 angle 탐색 |
| `planning/shared/heavy/planning_angle_judge_prompt.yaml` | opt-in | heavy chain enabled | winning angle 선택 |
| `planning/shared/heavy/planning_blueprint_prompt.yaml` | opt-in | heavy chain enabled | generation 직전 blueprint 구성 |
| `planning/shared/heavy/planning_quality_critic_prompt.yaml` | opt-in | heavy chain enabled | compact planning quality gate |
| `planning/shared/heavy/planning_execution_polish_prompt.yaml` | opt-in | heavy chain enabled | blueprint 실행성 보강 |
| `planning/shared/heavy/planning_repair_prompt.yaml` | opt-in | heavy chain enabled and `PLANNING_LLM_REPAIR_MAX > 0` | critic blocker 기반 planning repair |
| `planning/shared/heavy/planning_clarifying_question_prompt.yaml` | opt-in | heavy chain enabled and open decisions exist | legacy heavy chain 질문 카드 보정 |

## Removed Legacy Prompts

| Prompt | Reason |
| --- | --- |
| `answer_interpreter_prompt.yaml` | `src/agent/slot_interpreter.py` 전용 프롬프트였고 현재 호출 경로가 없어 제거 |
| `benchmark_deep_dive_prompt.yaml` | Gemini direct 분석으로 대체되어 구형 grounded deep dive 엔진과 함께 제거 |
| `planning_selection_critic_prompt.yaml` | compact `planning_quality_critic_prompt.yaml`로 통합 |
| `planning_originality_critic_prompt.yaml` | compact `planning_quality_critic_prompt.yaml`로 통합 |
| `planning_production_critic_prompt.yaml` | compact `planning_quality_critic_prompt.yaml`로 통합 |
| `planning_hook_critic_prompt.yaml` | compact `planning_quality_critic_prompt.yaml`로 통합 |
| `planning_proof_critic_prompt.yaml` | compact `planning_quality_critic_prompt.yaml`로 통합 |
| `planning_cta_critic_prompt.yaml` | compact `planning_quality_critic_prompt.yaml`로 통합 |
| `planning_brand_voice_critic_prompt.yaml` | compact `planning_quality_critic_prompt.yaml`로 통합 |
| `planning_critic_arbitration_prompt.yaml` | compact critic 응답의 `execution_must_haves` / `risk_watchouts`로 통합 |
| `generation_polish_prompt.yaml` | deterministic generation runtime으로 고정하며 LLM quality loop 제거 |
| `generation_hook_polish_prompt.yaml` | deterministic generation runtime으로 고정하며 LLM quality loop 제거 |
| `generation_proof_polish_prompt.yaml` | deterministic generation runtime으로 고정하며 LLM quality loop 제거 |
| `generation_cta_polish_prompt.yaml` | deterministic generation runtime으로 고정하며 LLM quality loop 제거 |
| `generation_director_polish_prompt.yaml` | deterministic generation runtime으로 고정하며 LLM quality loop 제거 |
| `output_reviewer_prompt.yaml` | deterministic generation runtime으로 고정하며 LLM quality loop 제거 |
| `generation_repair_prompt.yaml` | deterministic generation runtime으로 고정하며 LLM quality loop 제거 |
| `analyzer_prompt.yaml` | current benchmark direct 경로로 대체 |
| `interviewer_prompt.yaml` | current PT1/PT2 planning flow와 철학이 달라 제거 |
| `generator_prompt.yaml` | current generation runtime에서 직접 호출하지 않음 |
| `shot_strategist_prompt.yaml` | current planning/generation strategy context 경로로 대체 |
| `brief_reviewer_prompt.yaml` | current planning pipeline에서 직접 호출하지 않음 |
| `pt1_fast_question_prompt.yaml` | `product_promotion_pt1_fast_question_prompt.yaml`로 category-scoped rename |
| `pt2_micro_question_rewrite_prompt.yaml` | `product_promotion_pt2_micro_question_rewrite_prompt.yaml`로 category-scoped rename |

## Next Cleanup Candidates

- `generation/shared/generation_filming_guide_prompt.yaml`는 현재 category context를 입력으로 받아 공용 prompt로 동작한다. 특정 카테고리에서 대본/촬영가이드 정책이 크게 달라지면 `generation/categories/<category_slug>/`로 분기한다.
