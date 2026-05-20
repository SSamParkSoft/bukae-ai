# Generation Scene Duration Contract Hardening

Status: active / deployed, 60-second default generation smoke pending
Owner: AI / Temporal worker  
Frontend scope: read-only. Do not edit `bukae_client`.  
Created on: 2026-05-16

Current state note, 2026-05-20:

- Prompt/context/schema/validator work is deployed to the GPU worker.
- `duration_contract`, `duration_check`, maximum-duration validation, and LLM repair coverage are present.
- Product default maximum duration has been raised from 30 seconds to 60 seconds in the AI generation
  fallback path, backend intake fallback, and smoke script defaults.
- Historical sections below still describe the original 30-second incident and remain useful for why
  exact-fill validation was removed.
- Keep this document active until GPU/production generation smoke proves that a real generation
  request treats the current maximum duration as an upper bound, not an exact-fill requirement.

Completion note, 2026-05-20:

- GPU worker was updated to commit `833db19`.
- LLM generation smoke passed with:
  - run id: `codex-full-20260520-60s-ayRk-llm`
  - URL: `https://www.youtube.com/shorts/ayRk_P7BMnM`
  - `--duration-sec 60`
  - `--llm-generation-guide`
- Final guide used `duration_check.max_duration_sec=60.0`.
- Final scene duration sum was `14.0`, proving the runtime treats the configured duration as a
  maximum rather than an exact-fill target.
- `coverage_complete=true` and the generated script rendered successfully.

## 1. Incident Summary

Production generation failed during `handle_generation_request`.

Observed logs:

- Gemini request succeeded with HTTP 200.
- Structured JSON response contained the expected top-level keys:
  - `hook_strategy`
  - `viral_point`
  - `benchmark_rationale`
  - `camera_guide`
  - `layout_guide`
  - `differentiation`
  - `delivery_strategy`
  - `scenes`
- The worker rejected the response in `_normalize_scenes()` because the current validator treats `target_duration_sec` as an exact target and requires scene durations to sum close to that value:
  - attempt 1: `sum=10.5`, `target=30`
  - attempt 2: `sum=15.0`, `target=30`

Failure:

```text
GenerationGuideLLMError: LLM scene durations must sum close to target duration: sum=10.5 target=30
GenerationGuideLLMError: LLM scene durations must sum close to target duration: sum=15.0 target=30
```

The failure is not a Gemini transport/API failure. It is a product-contract mismatch between the prompt, the validator, and the intended meaning of `target_duration_sec`.

## 2. Current Runtime Path

Generation activity path:

1. `src/platform/activities/generation_activities.py`
   - `handle_generation_request()`
2. `src/platform/runtime_entrypoints.py`
   - `build_generation_result_async()`
3. `src/platform/generation/generation_runtime.py`
   - `_render_single_generation_result_async()`
4. `src/platform/generation/generation_llm_guide.py`
   - `build_llm_filming_guide()`
   - `_normalize_llm_guide()`
   - `_normalize_scenes()`

Current validation:

- `scenes` count must be between 2 and 8.
- every `duration_sec` must be positive.
- `sum(scenes[].duration_sec)` must be close to `target_duration_sec`.
- for 30 seconds, allowed drift is `max(2.0, 30 * 0.12) = 3.6` seconds.

This validator is too strict for the product intent. In generation, `target_duration_sec` should be treated as the maximum allowed final length, not a mandatory exact duration.

## 3. Non-Goals

Do not implement these for this fix:

- Do not disable `GENERATION_LLM_GUIDE_ENABLED`.
- Do not fall back to deterministic `build_filming_guide()` when LLM guide fails.
- Do not silently rescale, redistribute, clamp, or auto-correct `duration_sec` in Python.
- Do not force a 30-second output to become exactly 30 seconds when the content can be delivered well in less time.
- Do not hard-code 30 seconds to 6, 7, or 8 scenes.
- Do not modify frontend DTOs or frontend rendering.

Rationale:

- User-visible generation quality should come from the LLM contract, not a Python fallback pretending success.
- Duration is part of creative/directing intent. If Python silently fixes it, scene pacing can become incoherent with narration, director notes, and script.
- The model should decide how much of the maximum duration is actually needed, then justify that pacing.
- The product expectation is high-quality generation. Invalid LLM output should remain invalid, but the prompt must make valid output much more likely.

## 4. Root Cause

### 4.1 Prompt Contract Is Too Weak

Current prompt says:

- scene count can be decided by the model.
- scene count is usually 2 to 8.
- output must follow the JSON schema.

But it does not state strongly enough that:

- `duration_sec` means the final timeline duration of the whole scene.
- `duration_sec` is not a single cut length, not narration length, and not approximate attention span.
- `target_duration_sec` is a maximum allowed duration, not an exact duration to fill.
- the total duration must stay within the maximum while still covering the brief, proof, CTA, and reference transfer.
- the model must check the total before returning JSON and explain why the chosen total is enough.

### 4.2 Schema Cannot Enforce Cross-Field Sum

JSON schema can require `duration_sec` to be a number, but it cannot enforce:

```text
minimum_required_duration <= sum(scenes[].duration_sec) <= target_duration_sec
```

Therefore the prompt must state the maximum-duration rule and the coverage rule. Python should validate structure and bounds, but it should not invent creative duration allocation.

### 4.3 Current Exact-Sum Assumption Can Produce Overlong Scenes

The log shows:

```text
storyboard_count=4 script_outline_count=4 target_duration_sec=30
```

If 30 seconds is forced into 4 scenes, the average scene length becomes 7.5 seconds. For short-form content this can feel too long unless a scene contains multiple micro-actions. That is not always desirable.

The prompt currently does not clearly distinguish:

- planning storyboard beats
- output filming scenes
- individual cuts/micro-actions inside a scene

Result:

- The model may keep 4 scenes because storyboard has 4 beats.
- The model may also assign only short cut-like durations such as 2.5 to 4 seconds.
- The current validator rejects that because it expects the full 30 seconds to be filled.
- But in the intended product contract, a 15 to 25 second result can be valid if it covers the content well and the user only gave 30 seconds as the maximum.

## 5. Target Design

The LLM must produce a complete timeline, not isolated scene snippets.

For a `target_duration_sec=30` output:

- 30 seconds is the maximum allowed final length, not a required exact length.
- total scene duration must be greater than zero and less than or equal to 30 seconds.
- the model should choose the shortest realistic duration that still covers the brief, proof, CTA, and reference transfer.
- scene count must be decided from content density, not from a hard-coded 30-second table.
- scene count can remain 2 to 8, but each scene must have a clear job.
- each scene should be realistically short:
  - hook/opening: 2.0 to 4.0 seconds
  - problem/context: 3.0 to 5.0 seconds
  - demo/proof/action: 4.0 to 6.5 seconds
  - CTA/closing: 2.0 to 4.0 seconds
- one storyboard beat may be split into multiple filming scenes when needed.
- no scene should become long only to fill the maximum duration.
- if the message is complete in 18 to 24 seconds, do not stretch it to 30 seconds.
- if the message requires more proof or setup, use more scenes, but still stay under the maximum.

Valid examples when `target_duration_sec=30`:

```text
simple 4-scene concept: 3.0 + 4.0 + 5.5 + 3.5 = 16.0
standard 5-scene concept: 3.0 + 4.0 + 5.0 + 5.0 + 4.0 = 21.0
dense 6-scene concept: 3.0 + 4.0 + 4.5 + 5.0 + 5.0 + 4.0 = 25.5
maximum-use 7-scene concept: 3.0 + 4.0 + 4.5 + 4.5 + 5.0 + 5.0 + 4.0 = 30.0
```

Decision rules:

- Use 3 to 4 scenes when the message is simple and the CTA is straightforward.
- Use 5 to 6 scenes when there are multiple proof points, demonstrations, or before/after comparisons.
- Use 7 to 8 scenes only when the brief is dense, the reference pace is fast, or the content needs multiple separate evidence beats.
- Do not use extra scenes just because the maximum duration is 30 seconds.

## 6. Implementation Plan

### P0. Strengthen The Prompt Duration Contract

File:

- `src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml`

Add a dedicated section:

```text
[씬 시간 배분 규칙 - 반드시 지킬 것]
```

Rules to add:

- `target_duration_sec` is the maximum final video length.
- `duration_sec` is the exact timeline duration occupied by that scene in the final video.
- `duration_sec` is not a single camera cut length and not only narration length.
- Sum all `scenes[].duration_sec` before returning.
- The sum must be less than or equal to `target_duration_sec`.
- The sum should be as short as possible while still covering the user input, reference transfer, proof, and CTA.
- If the sum is far below the maximum, it is valid only when the content is genuinely complete and the duration decision is explained.
- If any scene becomes too long just to fill time, shorten it or split it only when the split adds meaning.
- For a 30-second maximum short-form video, choose 3 to 8 scenes based on content density.
- The planning storyboard count is a source structure, not a required output scene count.
- A storyboard beat can become multiple output scenes.

Add explicit anti-patterns:

```text
나쁜 예:
- target_duration_sec=30인데 핵심 메시지/증명/CTA가 빠진 채 scenes 합계가 10.5초
- target_duration_sec=30인데 4개 scene만 만들고 각 scene을 2~4초로 끝내면서 proof와 CTA를 생략함
- 30초를 맞추기 위해 한 scene을 12초 이상으로 늘림
- 내용이 18초면 충분한데 의미 없는 B-roll로 30초를 채움
```

Add good examples:

```text
좋은 예:
- target_duration_sec=30, 간단한 저장형 레시피는 scenes 4개, 합계 16~20초
- target_duration_sec=30, 증명 장면이 많은 상품 홍보는 scenes 5~6개, 합계 22~27초
- target_duration_sec=30, 정보량이 많은 비교/튜토리얼은 scenes 6~8개, 합계 26~30초
- hook 3초, context 4초, proof/demo 4~6초, CTA 3~4초
```

Acceptance criteria:

- Prompt defines `target_duration_sec` as maximum duration.
- Prompt includes realistic duration bands.
- Prompt explicitly says storyboard count is not output scene count.
- Prompt includes examples where a 30-second maximum can validly produce 16, 21, 25.5, or 30 seconds depending on content density.

### P1. Add Machine-Readable Duration Contract To Prompt Context

File:

- `src/platform/generation/generation_llm_guide.py`

Current `generation_contract` includes:

- `validation_context`
- `scene_count_hint`
- `seed_guide_shape`

Add `duration_contract` to `generation_contract`.

Proposed shape:

```python
"duration_contract": {
    "max_duration_sec": target_duration_sec,
    "total_duration_rule": "sum(scenes[].duration_sec) must be <= max_duration_sec and must cover all required content",
    "duration_semantics": "duration_sec is final timeline scene duration, not a single cut duration",
    "storyboard_count_is_not_required_scene_count": True,
    "scene_count_rule": "choose 3 to 8 scenes from content density; do not hard-code scene count from max duration",
    "recommended_scene_count_by_density": {
        "simple": {"min": 3, "max": 4},
        "standard": {"min": 4, "max": 6},
        "dense": {"min": 6, "max": 8}
    },
    "scene_duration_bands": {
        "hook_or_opening": {"min": 2.0, "max": 4.0},
        "context_or_problem": {"min": 3.0, "max": 5.0},
        "demo_or_proof": {"min": 4.0, "max": 6.5},
        "cta_or_closing": {"min": 2.0, "max": 4.0}
    },
    "valid_examples_for_30s_max": [
        [3.0, 4.0, 5.5, 3.5],
        [3.0, 4.0, 5.0, 5.0, 4.0],
        [3.0, 4.0, 4.5, 5.0, 5.0, 4.0],
        [3.0, 4.0, 4.5, 4.5, 5.0, 5.0, 4.0],
    ],
    "self_check_before_return": [
        "count scenes",
        "sum duration_sec",
        "confirm sum <= max_duration_sec",
        "confirm all required content is covered",
        "remove filler scenes",
        "split overlong scenes only when the split adds meaning"
    ]
}
```

Important:

- This is not Python duration correction.
- Python only provides the contract and examples.
- The LLM must still generate the final durations.
- The validator remains the gate, but it must be updated from exact-sum validation to maximum-duration and coverage-consistency validation.

Acceptance criteria:

- Generated prompt context contains `duration_contract`.
- Unit test proves `duration_contract.max_duration_sec == 30`.
- Unit test proves simple, standard, and dense scene-count guidance exists.
- Unit test proves valid examples for a 30-second maximum include totals below 30.

### P2. Update Schema With Numeric Bounds Where Supported

File:

- `src/platform/generation/generation_llm_guide.py`

Current schema only says:

```python
"duration_sec": {"type": "number"}
```

Change to:

```python
"duration_sec": {
    "type": "number",
    "minimum": 1.5,
    "maximum": 8.0,
    "description": "Final timeline duration of this scene in seconds. The sum across all scenes must be less than or equal to max_duration_sec."
}
```

Do not rely on schema alone.

Reasoning:

- It reduces pathological scene-level outputs.
- It prevents a single 15-second scene from being accepted as a realistic short-form scene.
- The cross-scene maximum and coverage rules still require prompt and Python validation.

Risk:

- Gemini structured output may ignore some descriptive schema metadata depending on SDK handling.
- Therefore prompt text remains the primary control.

Acceptance criteria:

- Schema has min/max bounds for `duration_sec`.
- Existing valid fixtures with `14.0` seconds must be updated because that duration is no longer desirable under the new pacing policy.
- Tests reflect realistic short-form scene lengths.

### P3. Add Duration Self-Check Requirement To Top-Level Output

File:

- `src/platform/generation/generation_llm_guide.py`

Add optional or required top-level `duration_check` object to the response schema.

Proposed schema:

```json
{
  "duration_check": {
    "max_duration_sec": 30,
    "scene_duration_sum_sec": 21,
    "scene_count": 5,
    "coverage_complete": true,
    "reasoning": "5개 씬, 21초 안에 hook, 증명, CTA가 모두 전달되어 30초를 채우지 않았습니다."
  }
}
```

Prompt instruction:

- The model must calculate this after writing scenes.
- `duration_check.scene_duration_sum_sec` must equal the actual sum of `scenes[].duration_sec`.
- `duration_check.scene_duration_sum_sec` must be less than or equal to `duration_check.max_duration_sec`.
- `duration_check.coverage_complete` must be true.
- If any value does not match the actual scenes, the JSON is invalid.

Python validation:

- Verify `duration_check.scene_duration_sum_sec` equals actual scene sum within 0.1 seconds.
- Verify `duration_check.max_duration_sec` equals the requested maximum.
- Verify actual scene sum is `<= max_duration_sec`.
- Replace the current exact-target sum check with maximum-bound and minimum-coverage validation.

Important:

- This is not correction.
- This is consistency validation.
- If the model lies or calculates incorrectly, fail.

Acceptance criteria:

- Tests fail if `duration_check` says 21 but actual scenes sum to 15.
- Tests fail if actual scenes sum exceeds `max_duration_sec`.
- Tests fail if `coverage_complete` is false.
- Tests pass for realistic 16, 21, 25.5, and 30-second distributions under a 30-second maximum.

### P4. Add Prompt-Level Repair Retry, Not Python Correction

Current behavior:

- Temporal retries the whole activity with the same prompt.
- The second attempt repeats the same failure pattern.

Target behavior:

- If the LLM output fails only the duration contract, call a dedicated repair prompt once.
- The repair prompt receives:
  - original invalid JSON
  - validation error
  - maximum duration
  - duration contract
  - required field list
- It must return a full corrected JSON object, not a patch.

This is allowed because:

- The LLM is still responsible for creative duration allocation.
- Python does not rescale or fix durations.
- The validator still rejects the repaired response if invalid.

Files:

- `src/platform/generation/generation_llm_guide.py`
- `src/agent/prompts/generation/shared/generation_filming_guide_duration_repair_prompt.yaml`
- prompt registry file, if generation prompts require explicit registration
- `tests/test_prompt_bundle_layout.py`
- `tests/test_generation_llm_guide.py`

Repair prompt rules:

- Preserve user/brief/reference meaning.
- Recompute scene count and duration distribution.
- Do not stretch scenes just to fill the maximum.
- Prefer removing filler and keeping the timeline concise.
- Split scenes only when the split adds a distinct filming purpose.
- For a 30-second maximum, choose 3 to 8 scenes based on content density.
- The repaired total must be less than or equal to the maximum and must cover all required content.
- Return all required fields.
- Do not add unsupported claims.

Acceptance criteria:

- A mock invalid response with missing coverage or a total above max triggers one repair call.
- If repair returns valid scenes under the maximum, generation succeeds.
- If repair still invalid, generation fails with `GenerationGuideLLMError`.
- No deterministic fallback is used.

### P5. Make Failure Classification Explicit

File:

- `src/platform/workflows/failure_classification.py`
- `tests/test_failure_classification.py`

Add classification:

```text
GenerationGuideLLMError -> generation_guide_contract_failed
retryable -> true if duration-contract style failure, false only for impossible validation/input contract issues
summary -> "촬영가이드 생성 중 시간 배분이 맞지 않았습니다. 다시 시도해 주세요."
```

Reasoning:

- Today's production failure would otherwise show as `unknown`.
- Operators need to distinguish generation prompt-contract failures from Temporal, storage, and network failures.

Acceptance criteria:

- `GenerationGuideLLMError("LLM scene durations exceed max..." or "duration_check...")` classifies as `generation_guide_contract_failed`.
- Summary is user-safe and does not expose internal stack details.

### P6. Test Fixture Rewrite For Realistic Pacing

File:

- `tests/test_generation_llm_guide.py`

Current fixture includes:

```text
3.5 + 6.5 + 14.0 + 6.0 = 30.0
```

This validates total duration but encourages one overlong 14-second scene and assumes 30 seconds must be fully filled.

Replace with multiple realistic fixtures under a 30-second maximum:

```text
simple: 3.0 + 4.0 + 5.5 + 3.5 = 16.0
standard: 3.0 + 4.0 + 5.0 + 5.0 + 4.0 = 21.0
dense: 3.0 + 4.0 + 4.5 + 5.0 + 5.0 + 4.0 = 25.5
```

Each scene should have:

- specific `subject`
- natural `narration`
- short `subtitle_text`
- `planning_rationale` with reference + user input + scene role
- `director_note` with actionable filming instructions
- non-duplicated `subject`

Acceptance criteria:

- Existing tests still validate non-even duration preservation.
- New tests reject overlong scenes if max bound is enforced.
- New tests reject short totals only when required content is missing or `coverage_complete` is false.
- New tests accept concise totals under the maximum when coverage is complete.
- New tests validate `duration_check`.

### P7. GPU Smoke Scenario

After local implementation and tests:

1. Commit and push local changes.
2. Pull on GPU server:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && git pull'
```

3. Restart worker:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && ./scripts/manage_temporal_worker.sh restart'
```

4. Run or re-run a generation request with:

- `target_duration_sec=30` as maximum duration
- storyboard count around 4
- script outline count around 4
- product promotion or equivalent category

5. Confirm logs show:

```text
generation_filming_guide_prompt ... HTTP/1.1 200 OK
duration_check max=30 sum<=30 scene_count=content_density_based coverage_complete=true
generation AI activity 완료
```

Acceptance criteria:

- No exact-sum validation failure.
- Generated scenes have realistic duration distribution under or equal to the maximum.
- Logs show the model selected a justified scene count and total duration.
- No Python duration correction log exists.
- No fallback to deterministic guide occurs.

## 7. Validation Commands

Local minimum:

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_generation_llm_guide tests.test_prompt_bundle_layout tests.test_failure_classification
```

Broader generation/runtime validation:

```bash
./venv/bin/python -m unittest tests.test_generation_filming_guide tests.test_generation_context tests.test_generation_artifacts tests.test_runtime_entrypoints tests.test_artifact_validation
```

Full focused suite:

```bash
./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_generation_llm_guide tests.test_generation_filming_guide tests.test_runtime_entrypoints tests.test_failure_classification
```

GPU verification:

```bash
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python scripts/check_agent_docs.py'
ssh bukae-gpu 'cd /home/bukae/bukae-ai && /home/bukae/miniconda3/envs/bukae-ai/bin/python -m unittest tests.test_generation_llm_guide tests.test_prompt_bundle_layout tests.test_failure_classification'
```

## 8. Rollout Order

Recommended implementation order:

1. Prompt duration contract section.
2. `duration_contract` context injection.
3. Validator change from exact target to maximum duration plus coverage consistency.
4. Schema min/max and `duration_check`.
5. Duration repair prompt.
6. Failure classification.
7. Local test suite.
8. Commit/push.
9. GPU pull/restart.
10. Production generation smoke.

## 9. Done Definition

This plan is complete when:

- LLM prompt explicitly defines target duration arithmetic.
- Prompt context includes machine-readable duration contract.
- Tests represent realistic short-form pacing where 30 seconds is a maximum, not a forced exact total.
- Totals over the maximum are rejected.
- Concise totals under the maximum pass only when `coverage_complete=true` and required fields are present.
- The current exact-sum validator is replaced with a maximum-duration validator.
- One LLM repair retry can fix duration-only contract failures.
- No Python-side duration redistribution or deterministic guide fallback is introduced.
- GPU worker runs the updated code.
- A real generation request completes without duration-sum failure.

## 10. Risk Notes

- Prompt strengthening alone may reduce but not eliminate failures. That is why the plan includes a prompt-level repair retry.
- More or fewer scenes can change frontend visual density. This should not require frontend changes if the DTO already renders arbitrary `scenes` arrays.
- If frontend assumes exactly 4 scenes somewhere, backend should report the contract gap instead of modifying frontend directly.
- Strong scene max duration may require older tests and examples to be updated.
- If Gemini structured output still ignores maximum-duration arithmetic despite the repair prompt, the next escalation should be model routing for generation guide only, not Python correction.
