# Generation Korean Output Contract Hardening

Status: active / deployed, production generation smoke pending  
Owner: AI / Temporal worker  
Frontend scope: read-only. Do not edit `bukae_client`.  
Created on: 2026-05-19
Implementation state: implementation deployed to the GPU worker; production generation verification pending

## 1. Incident Summary

Production generation completed successfully, but the generated script table contained English user-facing text.

Observed production `script_preview`:

```markdown
| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |
| 0.0s - 4.5s | Disheveled creator looking at a failed morning planner and a pile of snack wrappers. / Close-up | 갓생 다짐하고 폭식으로 끝났다면? | 미라클모닝, 다이어트 다짐하고 결국 폭식으로 끝난 사람? | Frame the shot tightly on the creator's face and the messy desk. Use natural indoor lighting. Ensure the creator looks genuinely tired and frustrated. Keep the cut length under 5 seconds. |
```

The generation activity did not fail:

- Gemini request succeeded with HTTP 200.
- Structured JSON passed schema validation.
- `_normalize_llm_guide()` accepted the scenes.
- `build_script_markdown()` rendered the values as-is.
- Spring persisted the result and project moved to `COMPLETED`.

This is a quality-contract failure, not an API transport failure.

## 2. Affected User-Facing Fields

The following fields are directly visible in the generated script, guide preview, or production surface and therefore must be Korean unless the value is a deliberate brand name, URL, model code, product code, or standard technical token.

Scene-level fields:

- `scene_role`
- `role_purpose`
- `subject`
- `shot_type`
- `camera_action`
- `narration`
- `subtitle_text`
- `transition`
- `proof_insertion`
- `must_show[]`
- `must_say[]`
- `emotion_target`
- `retention_trigger`
- `proof_requirement`
- `forbidden_moves[]`
- `scene_emphasis`
- `planning_rationale`
- `reference_mapping`
- `director_note`

Top-level guide fields:

- `hook_strategy`
- `viral_point`
- `benchmark_rationale`
- `camera_guide.primary_angle`
- `camera_guide.movement`
- `camera_guide.face_instruction`
- `layout_guide.subtitle_zone`
- `layout_guide.text_density`
- `differentiation.*`
- `delivery_strategy.visual_motif`
- `delivery_strategy.transition_motif`
- `delivery_strategy.retention_devices[]`
- `delivery_strategy.performance_notes[]`
- `delivery_strategy.subtitle_keywords[]`
- `delivery_strategy.proof_bridge_lines[]`
- `delivery_strategy.cta_close_variants[]`
- `delivery_strategy.tone_anchors[]`
- `delivery_strategy.execution_guardrails[]`

Rendered artifact:

- `scriptContent`
- `guideContent.filming_guide`
- `guideContent.script_payload`
- `guideContent.production_surface`
- `guideContent.output_audit_report`

## 3. Current Runtime Path

Generation path:

1. `src/platform/activities/generation_activities.py`
   - `handle_generation_request()`
2. `src/platform/runtime_entrypoints.py`
   - `build_generation_result_async()`
3. `src/platform/generation/generation_runtime.py`
   - `_render_generation_result_async()`
   - `_render_generation_variant_candidates_async()`
   - `_render_single_generation_result_async()`
4. `src/platform/generation/generation_llm_guide.py`
   - `build_llm_filming_guide()`
   - `_build_generation_context_dump_v2()`
   - `_response_schema()`
   - `_normalize_llm_guide()`
   - `_normalize_scenes()`
5. `src/platform/generation/generation_artifacts.py`
   - `build_script_markdown()`
   - `build_script_payload()`

The generated markdown table is assembled from the LLM guide:

```text
subject -> 화면/피사체
shot_type -> 화면/피사체 suffix
subtitle_text -> 자막
narration -> 나레이션
director_note -> 감독 지시
```

There is no language validation between LLM response and markdown rendering.

## 4. Root Cause

### 4.1 Prompt Has No Global Korean-Only Contract

`src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml` says the model is a Korean short-form director, but it does not explicitly say:

```text
All user-facing string values must be Korean.
```

It also contains this line:

```text
scene_role은 한국어/영어 모두 가능하지만...
```

This can make the model treat some execution fields as acceptable in English.

### 4.2 Context Dump Uses English Field Instructions

`_build_generation_context_dump_v2()` sends `visible_field_contract` in English:

```python
"director_note": "Shown as AI 디렉팅. Write executable filming instructions..."
"narration": "Natural spoken line."
"subtitle_text": "Short on-screen copy..."
```

The prompt itself is Korean, but the immediate field-level instruction around the exact output keys is English. Gemini followed this for execution-oriented fields such as `subject`, `shot_type`, and `director_note`.

### 4.3 JSON Schema Only Validates Shape

`_response_schema()` only declares string types. It cannot enforce Korean output.

Current validator checks:

- required fields exist
- duration sum is valid
- scene count matches duration check
- subject is not duplicated

It does not check language quality.

### 4.4 Markdown Renderer Trusts The LLM Output

`build_script_markdown()` renders the LLM values without language normalization:

```python
subject / shot_type / subtitle_text / narration / director_note
```

This is correct architecturally. Rendering should not translate or patch content. The upstream guide contract must reject invalid user-facing language before artifacts are persisted.

## 5. Product Decision

English user-facing script text should be treated as an invalid generation result.

Do not silently translate or replace English with deterministic fallback text in Python.

The correct behavior is:

1. Prompt strongly asks the model to write Korean user-facing text.
2. Normalizer validates the language contract.
3. If violation is detected, raise `GenerationGuideLLMError`.
4. Existing repair path calls the LLM again with the original output and violation details.
5. If repair still violates the contract, the generation activity fails and Spring receives a retryable generation failure.

This follows the existing quality rule:

- Do not produce low-quality success.
- Do not create plausible output with rules.
- Use Python only for structure, enum, duration, and contract validation.

## 6. Non-Goals

Do not implement these in this fix:

- Do not edit `bukae_client`.
- Do not add a deterministic Korean translation layer in Python.
- Do not auto-translate English fields with a second non-structured model call outside the existing repair path.
- Do not silently drop English fields.
- Do not replace English `subject` or `director_note` with seed guide values.
- Do not block legitimate brand/model/URL/code tokens such as `iPhone`, `USB-C`, `AI`, `B2B`, `https://...`, `SKU-123`.
- Do not change artifact DTO shapes.
- Do not change generation duration semantics.

## 7. Target Design

### 7.1 Language Contract

All user-facing text must be Korean.

Allowed exceptions:

- brand names
- product/model names
- URLs
- file names
- numbers and units
- common platform/service names
- common technical abbreviations such as `AI`, `TTS`, `CTA`, `URL`, `BGM`, `USB-C`, `SNS`
- short enum-like internal tokens only if not shown directly to user

Required Korean fields:

- `subject`
- `camera_action`
- `narration`
- `subtitle_text`
- `director_note`
- `planning_rationale`
- `reference_mapping`
- `must_show[]`
- `must_say[]`
- top-level guide strings
- delivery strategy strings

`scene_role` may remain controlled internal role names if downstream code relies on them, but user-facing explanatory fields around it must be Korean.

### 7.2 Validation Model

The validator should be conservative and field-aware.

It should reject obvious English paragraphs:

```text
Disheveled creator looking at...
Frame the shot tightly...
Use natural indoor lighting...
Ensure the creator looks...
```

It should allow mixed Korean with legitimate English tokens:

```text
USB-C 케이블을 제품 옆에 놓고 클로즈업합니다.
AI TTS는 낮은 톤으로 한 문장만 사용합니다.
BGM은 1초 뒤부터 낮게 깔아 주세요.
iPhone 화면에서 앱 알림을 보여줍니다.
```

Suggested heuristic:

- Strip URLs, code-like tokens, numbers, punctuation, and approved short uppercase abbreviations.
- Count Hangul characters and Latin alphabet characters.
- For fields longer than a minimum threshold, reject when:
  - Latin characters are materially present, and
  - Hangul characters are absent or too low, and
  - Latin ratio is above a configured threshold.

Initial threshold proposal:

```text
min_checked_length = 16
reject if latin_count >= 12 and hangul_count == 0
reject if latin_count >= 24 and latin_count > hangul_count * 1.5
```

This catches English sentences while avoiding false positives on Korean text with product names.

## 8. Implementation Plan

### P0. Strengthen Main Generation Prompt

File:

- `src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml`

Add a dedicated section near `[핵심 원칙]`:

```text
[언어 출력 규칙 - 반드시 지킬 것]
- JSON key, enum-like internal code, URL, 브랜드명, 모델명, 제품 코드, `AI`, `TTS`, `CTA`, `BGM`, `SNS` 같은 짧은 약어를 제외한 모든 사용자 노출 문자열은 반드시 한국어로 작성합니다.
- 특히 subject, shot_type, camera_action, narration, subtitle_text, must_show, must_say, director_note, planning_rationale, reference_mapping은 한국어여야 합니다.
- 영어 촬영 지시문을 쓰지 마세요. "Frame the shot", "Use natural lighting", "Close-up", "Medium shot"처럼 영어로 된 실행 지시는 금지합니다.
- 필요한 경우 "클로즈업", "미디엄 샷", "하드컷", "슬로우 줌인"처럼 한국어 또는 한국어화된 촬영 용어로 씁니다.
- 레퍼런스 입력이나 schema 설명에 영어가 있더라도 최종 값은 한국어로 번역/재작성합니다.
```

Revise existing line:

```text
scene_role은 한국어/영어 모두 가능하지만...
```

to:

```text
scene_role은 내부 역할 코드로 짧은 영어 값을 사용할 수 있지만, role_purpose와 모든 사용자 노출 설명은 한국어로 작성합니다.
```

Acceptance criteria:

- Prompt has explicit Korean-only rule.
- Prompt names the exact fields that were observed in English.
- Prompt gives bad English examples.
- Prompt says schema/context English does not permit English final values.

### P1. Koreanize Generation Context Field Instructions

File:

- `src/platform/generation/generation_llm_guide.py`

Change `_build_generation_context_dump_v2()` `visible_field_contract` from English to Korean.

Current:

```python
"director_note": "Shown as AI 디렉팅. Write executable filming instructions..."
```

Target:

```python
"language_contract": (
    "JSON key와 내부 enum을 제외한 모든 사용자 노출 문자열은 한국어로 작성합니다. "
    "브랜드명, URL, 짧은 기술 약어만 원문 유지할 수 있습니다."
),
"visible_field_contract": {
    "subject": "화면/피사체 칸에 노출됩니다. 촬영자가 바로 찍을 수 있는 한국어 장면 설명으로 작성합니다.",
    "shot_type": "화면/피사체 칸에 함께 노출됩니다. 클로즈업, 미디엄 샷, 하드컷처럼 한국어화된 촬영 용어로 작성합니다.",
    "camera_action": "카메라 움직임을 한국어로 작성합니다.",
    "director_note": "AI 디렉팅으로 노출됩니다. 구도, 배치, 표정/손동작, 컷 길이, 자막 위치, 전환, 효과음을 한국어 지시문으로 작성합니다.",
    "narration": "입으로 말할 수 있는 자연스러운 한국어 문장입니다.",
    "subtitle_text": "화면에 올릴 짧은 한국어 자막입니다.",
    "planning_rationale": "기획 및 산출 근거입니다. 레퍼런스 근거, 사용자 입력, scene 목적을 한국어 3문장 이상으로 설명합니다.",
    "reference_mapping": "레퍼런스 전이 규칙입니다. 무엇을 무엇으로 바꿨는지 한국어로 설명합니다.",
}
```

Also update the older `_build_generation_context_dump()` path for consistency even if v2 is currently used.

Acceptance criteria:

- No English instruction remains in visible field contract.
- The prompt payload itself reduces English steering for user-visible fields.

### P2. Add User-Facing Language Validator

File:

- `src/platform/generation/generation_llm_guide.py`

Add helpers:

```python
_USER_FACING_TOP_LEVEL_FIELDS
_USER_FACING_SCENE_STRING_FIELDS
_USER_FACING_SCENE_LIST_FIELDS
_assert_korean_user_facing_text(value, field_path)
_is_probably_english_user_facing_text(text)
_strip_allowed_non_korean_tokens(text)
```

Validation location:

- Inside `_normalize_llm_guide()` after top-level merge candidates are available, before returning guide.
- Inside `_normalize_scenes()` after each scene is normalized, before adding to `normalized`.

Suggested scene fields to validate:

```python
scene_role: optional or skip if internal role must remain English
role_purpose
shot_type
camera_action
subject
narration
subtitle_text
transition
proof_insertion
must_show[]
must_say[]
emotion_target
retention_trigger
proof_requirement
forbidden_moves[]
scene_emphasis
planning_rationale
reference_mapping
director_note
```

Recommended skip list:

- `beat_id`
- `reference_dimensions`
- internal role aliases if needed

Raise:

```python
GenerationGuideLLMError(
    "LLM user-facing text must be Korean: field=scenes[1].director_note sample=Frame the shot tightly..."
)
```

Acceptance criteria:

- Obvious English `subject` fails.
- Obvious English `director_note` fails.
- Korean sentence with `AI`, `BGM`, `USB-C`, `iPhone` passes.
- Korean sentence with URL passes.
- Empty optional fields are not checked.

### P3. Strengthen Duration Repair Prompt For Language Repair Too

Current repair prompt is named duration repair, but the existing code already uses it for `_normalize_llm_guide()` failures after the first response.

File:

- `src/agent/prompts/generation/shared/generation_filming_guide_duration_repair_prompt.yaml`

Add language repair instructions:

```text
[언어 계약]
- validation_error가 언어 문제라면 영어 user-facing 값을 한국어로 다시 작성하세요.
- JSON key, 내부 enum, 브랜드명, URL, 모델명, 짧은 약어 외의 사용자 노출 문자열은 한국어여야 합니다.
- 특히 subject, shot_type, camera_action, director_note, planning_rationale, reference_mapping은 영어 문장으로 남기지 마세요.
- 기존 의미와 촬영 지시는 유지하되, 한국어 촬영 현장 지시문으로 바꾸세요.
```

Optionally rename in docs only:

- Do not rename the file in this fix unless necessary.
- A later cleanup can rename it to `generation_filming_guide_repair_prompt.yaml`.

Acceptance criteria:

- A first invalid English response can be repaired by the existing second LLM call.
- Repair prompt does not only mention duration.

### P4. Add Unit Tests

File:

- `tests/test_generation_llm_guide.py`

Add tests:

1. `test_normalize_llm_guide_rejects_english_subject`
   - response scene subject is English sentence.
   - expect `GenerationGuideLLMError`.

2. `test_normalize_llm_guide_rejects_english_director_note`
   - director note is English paragraph.
   - expect `GenerationGuideLLMError`.

3. `test_normalize_llm_guide_allows_korean_with_technical_tokens`
   - contains `AI TTS`, `BGM`, `USB-C`, `iPhone`, URL.
   - expect success.

4. `test_build_llm_filming_guide_repairs_english_user_facing_fields`
   - mock first LLM response with English subject/director note.
   - mock repair response with Korean values.
   - assert repair prompt was called.
   - assert final guide fields are Korean.

5. `test_generation_script_markdown_has_no_obvious_english_director_instruction`
   - build script markdown from repaired Korean guide.
   - assert no phrase like `Frame the shot`, `Use natural lighting`, `Ensure the creator`.

Optional test:

6. `test_language_validator_reports_field_path`
   - ensure exception includes exact field path for debugging.

Acceptance criteria:

- Tests fail before implementation.
- Tests pass after implementation.
- Existing duration tests still pass.

### P5. Add Artifact Validation Coverage

File:

- `tests/test_artifact_validation.py`

Current `validate_generated_outputs()` checks structural quality and generation surface consistency.

Add a focused assertion if language validation belongs there:

- Reject generated output where `script_markdown` has obvious English filming instructions.

Preferred approach:

- Keep primary language validation in `generation_llm_guide.py`.
- Use artifact validation only as a defensive net against future non-LLM guide paths.

Acceptance criteria:

- If someone bypasses the LLM guide normalizer and builds an English script, test coverage catches it.

### P6. Improve Logging For Language Contract Failures

File:

- `src/platform/generation/generation_llm_guide.py`

Current `GenerationGuideLLMError` is propagated and classified.

Enhance error messages only:

- include `field_path`
- include a short redacted sample
- avoid logging full user content

Example:

```text
LLM user-facing text must be Korean: field=scenes[1].director_note sample=Frame the shot tightly on...
```

Do not add large prompt/response logging.

Acceptance criteria:

- Failure root cause is visible in Temporal logs.
- Sensitive or long content is not dumped.

### P7. Smoke Test On GPU

After implementation and local tests:

1. Commit and push `bukae-ai`.
2. GPU server:

```bash
cd /home/bukae/bukae-ai
git pull --ff-only
scripts/manage_temporal_worker.sh restart
scripts/manage_temporal_worker.sh status
```

3. Run a generation smoke through an existing or new test project.

If using a reference smoke script, inspect:

- `guideContent.filming_guide.scenes[].subject`
- `guideContent.filming_guide.scenes[].director_note`
- `scriptContent`

Pass criteria:

- No obvious English paragraph in `화면/피사체`.
- No obvious English paragraph in `감독 지시`.
- Korean narration/subtitle remains valid.
- Generation succeeds or fails explicitly with language contract error if repair cannot fix it.

### P8. Production Verification

After deployment:

Check worker logs:

```bash
grep -Ei 'generation AI activity 완료|script_preview|user-facing text must be Korean|generation_filming_guide_duration_repair_prompt' logs/bukae-ai-temporal.log
```

Expected:

- `script_preview` contains Korean subject/director note.
- If first response had English, repair prompt appears once.
- No repeated repair loop; current implementation only does one repair attempt.

Check frontend-visible generation result:

- Script table `화면/피사체` should be Korean.
- `감독 지시` should be Korean.
- `기획 및 산출 근거` should be Korean.
- `레퍼런스 매핑` should be Korean.

## 9. Risk Analysis

### Risk 1. False Positives For English Brand Names

Example:

```text
iPhone 15 Pro를 손에 들고 앱 화면을 보여줍니다.
```

Mitigation:

- Use ratio-based detection, not any-English-character detection.
- Strip URLs, model-like tokens, uppercase abbreviations, and short code-like tokens before counting.

### Risk 2. Korean Shooting Terms Are Often Loanwords

Examples:

- 클로즈업
- 미디엄 샷
- 하드컷
- 슬로우 줌인
- B-roll

Mitigation:

- Korean transliteration is allowed.
- Short English technical tokens can pass if Hangul context is present.
- Reject English sentences, not isolated terms.

### Risk 3. Repair Prompt Could Change Creative Intent

Mitigation:

- Repair prompt must say preserve original meaning, scene order, duration, and production intent.
- Only rewrite language when the structure is otherwise valid.

### Risk 4. Validator May Miss Short English Fragments

Example:

```text
Close-up
```

This may be acceptable if used as `shot_type`, but not ideal.

Mitigation:

- Prompt explicitly asks for Koreanized terms.
- Later hardening can add field-specific mapping expectations if needed.
- Do not over-block short camera terms in P0 unless they appear in full English paragraphs.

### Risk 5. Existing Tests With English Fixtures May Fail

Some tests may use English dummy values such as `Close-up`.

Mitigation:

- Update fixtures to Korean where they represent user-facing text.
- Keep internal identifiers English where appropriate.
- The failing tests are useful because they expose public-output fixtures that do not match product language contract.

## 10. Definition Of Done

Implementation is done when:

- Main generation prompt has Korean-only user-facing output contract.
- Repair prompt has Korean language repair instructions.
- Generation context visible field contract is Korean.
- `_normalize_llm_guide()` or `_normalize_scenes()` rejects obvious English user-facing text.
- Unit tests cover:
  - English subject rejection
  - English director note rejection
  - allowed Korean plus technical tokens
  - repair path for English user-facing fields
- Existing generation duration tests still pass.
- Existing planning/benchmark tests are unaffected.
- GPU worker deployed and restarted.
- A production or smoke generation result shows Korean `화면/피사체` and `감독 지시`.

## 11. Suggested Validation Commands

Local:

```bash
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_generation_llm_guide tests.test_artifact_validation
./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_benchmark_runtime tests.test_benchmark_engine_resolver tests.test_gemini_frontend_analysis_normalizer tests.test_planning_llm_engine
```

GPU:

```bash
ssh bukae-gpu "cd /home/bukae/bukae-ai && git pull --ff-only && scripts/manage_temporal_worker.sh restart && scripts/manage_temporal_worker.sh status"
ssh bukae-gpu "cd /home/bukae/bukae-ai && tail -n 200 logs/bukae-ai-temporal.log | grep -Ei 'generation AI activity 완료|script_preview|Korean|한국어|repair'"
```

## 12. Rollout Order

1. Implement prompt/context/schema-adjacent wording changes.
2. Implement language validator.
3. Add tests and update affected fixtures.
4. Run local tests.
5. Commit/push `bukae-ai`.
6. Pull/restart GPU worker.
7. Trigger or observe one generation flow.
8. Confirm script preview no longer contains English execution paragraphs.

## 13. Implementation Notes

Implemented locally on 2026-05-19:

- Main generation prompt now explicitly requires Korean for all user-facing output strings.
- Duration repair prompt now also acts as language-contract repair when the validation error is caused by English user-facing text.
- Generation context `visible_field_contract` is now Korean in both v1 and v2 context builders.
- `_normalize_llm_guide()` validates top-level user-facing guide strings.
- `_normalize_scenes()` validates scene-level user-facing strings and list fields.
- English paragraphs in fields such as `subject` and `director_note` now raise `GenerationGuideLLMError`, which triggers the existing one-shot LLM repair path.
- Validator allows mixed Korean with legitimate technical or brand tokens such as `AI TTS`, `BGM`, `USB-C`, `iPhone`, and URLs.

Local validation completed:

```bash
./venv/bin/python -m unittest tests.test_generation_llm_guide
./venv/bin/python scripts/check_agent_docs.py
./venv/bin/python -m unittest tests.test_llm_client tests.test_prompt_budgeting tests.test_benchmark_runtime tests.test_benchmark_engine_resolver tests.test_gemini_frontend_analysis_normalizer tests.test_planning_llm_engine tests.test_generation_llm_guide
./venv/bin/python -m unittest tests.test_artifact_validation tests.test_runtime_entrypoints
```

Remaining before closing:

- Observe one generation result or smoke run and verify `script_preview` has Korean `화면/피사체` and `감독 지시`.

Completion note, 2026-05-20:

- GPU worker was updated to commit `833db19`.
- LLM generation smoke passed with run id `codex-full-20260520-60s-ayRk-llm`.
- The generated `scriptContent` used Korean `화면/피사체`, `자막`, `나레이션`, and `감독 지시`.
- The generated scene subjects included:
  - `얼음이 띄워진 시원한 불닭볶음면 완성 비주얼`
  - `불닭볶음면을 평범하게 조리하는 모습`
  - `냉면육수를 붓고 계란을 올리는 조리 과정과 시식 장면`
  - `완성된 요리를 들고 저장/공유를 유도하는 모습`
- No obvious English filming instruction was present in the script preview.
