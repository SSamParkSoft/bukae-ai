# Prompt Registry Cleanup Plan

Status: completed
Date: 2026-05-05

## Context

Benchmark analysis moved to Gemini direct video analysis and Product Promotion finalize now uses the fast standard planner by default.
The prompt bundle still contained files from older planning, benchmark deep dive, answer interpretation, and generation quality-loop paths.

## Goals

- Keep default runtime prompts small and explicit.
- Remove prompt files that have no runtime caller.
- Do not delete opt-in paths that still have code/tests unless the runtime path is removed in the same change.
- Keep prompt registry aligned with actual defaults, not historical capabilities.

## Default Active Prompts

- `src/platform/benchmark/prompts/gemini_direct_analysis_prompt.py`
- `product_promotion_pt1_text_field_classifier_prompt.yaml`
- `product_promotion_slot_readiness_evaluator_prompt.yaml`
- `product_promotion_pt1_fast_question_prompt.yaml`
- `product_promotion_pt2_micro_question_rewrite_prompt.yaml`

## Removed In This Pass

- `src/agent/prompts/answer_interpreter_prompt.yaml`
- `src/agent/slot_interpreter.py`
- `src/agent/prompts/benchmark_deep_dive_prompt.yaml`
- `src/platform/benchmark/benchmark_deep_dive_engine.py`
- `src/platform/benchmark/benchmark_deep_dive_schema.py`
- `src/platform/benchmark/benchmark_grounding_queries.py`
- `tests/test_benchmark_deep_dive_engine.py`
- `tests/test_benchmark_grounding_queries.py`
- `docs/architecture/grounded-deep-dive-analysis.md`
- `src/agent/prompts/planning_selection_critic_prompt.yaml`
- `src/agent/prompts/planning_originality_critic_prompt.yaml`
- `src/agent/prompts/planning_production_critic_prompt.yaml`
- `src/agent/prompts/planning_hook_critic_prompt.yaml`
- `src/agent/prompts/planning_proof_critic_prompt.yaml`
- `src/agent/prompts/planning_cta_critic_prompt.yaml`
- `src/agent/prompts/planning_brand_voice_critic_prompt.yaml`
- `src/agent/prompts/planning_critic_arbitration_prompt.yaml`
- `src/agent/prompts/generation_polish_prompt.yaml`
- `src/agent/prompts/generation_hook_polish_prompt.yaml`
- `src/agent/prompts/generation_proof_polish_prompt.yaml`
- `src/agent/prompts/generation_cta_polish_prompt.yaml`
- `src/agent/prompts/generation_director_polish_prompt.yaml`
- `src/agent/prompts/output_reviewer_prompt.yaml`
- `src/agent/prompts/generation_repair_prompt.yaml`
- `src/platform/generation/generation_llm_engine.py`
- `tests/test_generation_llm_engine.py`

Reason: answer interpreter belonged to a standalone answer interpretation path with no current runtime caller.
The benchmark deep dive path was superseded by Gemini direct video analysis, and `engine_resolver.py` now only supports `gemini_direct`.
The planning multi-critic fan-out was superseded by the compact `planning_quality_critic_prompt.yaml` path.
The generation LLM quality loop was removed because deterministic generation is now the supported generation path.

## Retained But Reclassified

- Planning heavy chain prompts: retained as `opt-in` behind `PLANNING_LLM_HEAVY_CHAIN_ENABLED=true`.

## Settings Cleanup

- Replaced `BENCHMARK_DEEP_DIVE_MODEL_NAME` with `BENCHMARK_ANALYSIS_MODEL_NAME`.
- Removed unused `benchmark_deep_dive_*` settings.
- Removed `PLANNING_LLM_COMPACT_CRITIC_ENABLED`; heavy chain now uses compact critic only.
- Removed `GENERATION_LLM_ENABLED`, reviewer repair loop, and generation polish/review route settings.

## Next Pass

- No remaining prompt-bundle cleanup target. Further cleanup should focus on data DTO simplification only after frontend compatibility is confirmed.
