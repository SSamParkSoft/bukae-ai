# Reference Analysis Shared Runtime

The benchmark package name remains because individual reference analysis uses its source, engine, retry and cleanup helpers. The old project benchmark result generator/normalizer/transcript pipeline is removed.

## Retained execution

`activities/reference_intelligence_activities.py::analyze_individual_reference` calls `benchmark_runtime.py::build_benchmark_analysis_async` with internal `REFERENCE_V1` mode. This selects the existing single-call V3 analysis path; the routing label is not a legacy result version.

- source_materializer and platform providers acquire video input.
- Gemini direct engine uses the Reference prompt/schema, canonical validator and existing bounded repair/retry.
- social URI refresh and Gemini Files fallback remain source/provider handling, not synthetic analysis fallback.
- private Reference thumbnail and temporary source cleanup remain.
- generation keeps compact_visual_motion_beats.

Each Gemini response emits `benchmark_step=reference_gemini_usage` before JSON parsing. The log includes the reference analysis ID, model, application/response attempt, primary/repair phase, configured `max_output_tokens`, `gemini_finish_reason`, and provider-reported `prompt_token_count`, `candidates_token_count`, `thoughts_token_count`, and `total_token_count`. Missing counts remain absent rather than becoming zero. Prompts, source media, and response text are not included in this usage event. An API exception with no response has no usage event.

## Removed execution

Project benchmark activity, fixture execution, gemini_direct_frontend_analysis normalizer/prompt, scene_timeline_builder, scene_transcript_sanitizer and persistent project source-video asset production are removed.

Stored historical benchmark data may still be read by template/generation. This is distinct from producing new project benchmark results.

Authoritative contracts: [Workflow Signals](../generated/workflow-signals.md), [AI Backend Contracts](ai-backend-contracts.md).
