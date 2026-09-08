# Reference Empty Response Retry Design

## Goal

Make a Gemini `200 OK` response with no parsed JSON or text observable and retryable for Reference analysis.

## Scope

- Log only provider diagnostics: `finish_reason`, `prompt_feedback`, and `safety_ratings`.
- Do not log model text, prompt, source URL, or video-derived data.
- Retry an empty primary generation response at most three total generation attempts using the same prepared video input.
- Keep contract-repair rounds and source-input fallback behavior unchanged.
- After the third empty response, retain the existing typed `ReferenceAnalysisGenerationError` failure path.

## Design

`GeminiDirectAnalysisResponseError` gains an explicit retryable marker. The response parser creates this error for an empty response after emitting the allowlisted diagnostics. `_run_reference_generation_attempt` catches only that error around the primary `generate_content` plus parse operation, logs each retry, waits for the existing configured retry delay, and retries the original request. The successful response then follows the existing contract-validation and repair flow.

This stays local to Reference generation. It neither broadens retries for malformed JSON nor changes the existing external URI refresh/file fallback strategy.

## Verification

- A first empty response, followed by valid JSON, yields success after two calls and emits diagnostics plus one retry marker.
- Three empty responses make exactly three calls, emit diagnostics for each, and fail with the existing typed generation error.
- Diagnostics contain only allowlisted provider fields.
