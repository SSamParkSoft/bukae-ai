# Reference Visual Directing Policy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 레퍼런스 템플릿 기반 촬영가이드와 AI 디렉팅이 원본 소재/인물/장소/사건 단어를 복사하지 않고, 사용자가 수정한 `finalScript`를 기준으로 촬영감독식 비주얼 지시를 만들게 한다.

**Architecture:** 레퍼런스 템플릿 준비 단계에서는 `visualReference`를 원본 내용이 아닌 촬영 문법 패턴으로 제한한다. 생성 단계에서는 `visualReference`를 최종 촬영 지시가 아니라 `reference visual pattern`으로 격하하고, `finalScript`와 `sceneCore`를 기준으로 `subject`, `must_show`, `director_note`를 만든다. 마지막 AI 디렉팅 LLM은 대사/자막을 바꾸지 않되, 원본 고유어를 금지하고 촬영 구도/리듬/피사체/리액션 중심 코멘트만 보강한다.

**Tech Stack:** Python 3.12, pytest, Gemini structured JSON prompts, existing Bukae AI reference template runtime.

---

## Files

- Modify: `src/agent/prompts/generation/shared/reference_template_preparation_prompt.yaml`
  - `visualReference` 필드 정의를 “원본 상황/고유 단어”가 아니라 “촬영 문법”으로 제한한다.
- Modify: `src/platform/generation/reference_template_filming_guide_builder.py`
  - `visualReference`를 그대로 `subject`, `must_show`, `director_note`로 노출하지 않도록 변환 계층을 추가한다.
  - `finalScript`와 `sceneCore` 중심의 촬영 지시를 생성한다.
  - 마지막 AI 디렉팅 prompt에 원본 고유 소재 금지 정책을 추가한다.
- Modify: `tests/test_reference_template.py`
  - 레퍼런스 고유어가 촬영가이드에 남지 않는 회귀 테스트를 추가한다.
  - 마지막 AI 디렉팅 prompt가 사용자 스크립트 기준/촬영문법 전이 기준을 포함하는지 검증한다.
- Optional verify only: `apps/bukae_analyze/lib/services/mappers/generationMapper.ts`
  - 프론트는 AI 서버의 `subject`, `must_show`, `director_note`를 표시만 하므로 코드 수정 대상이 아니다.

---

## Task 1: Preparation Prompt 정책 수정

**Files:**
- Modify: `src/agent/prompts/generation/shared/reference_template_preparation_prompt.yaml`
- Test: `tests/test_reference_template.py`

- [ ] **Step 1: Add a prompt regression test**

Add a test near existing prompt/schema tests in `tests/test_reference_template.py`.

```python
def test_reference_template_preparation_prompt_treats_visual_reference_as_filming_pattern(self):
    prompt = Path("src/agent/prompts/generation/shared/reference_template_preparation_prompt.yaml").read_text(
        encoding="utf-8"
    )

    assert "레퍼런스의 촬영 문법" in prompt
    assert "원본 인물명/관계명/장소명/가격/메뉴/제품명/사건명" in prompt
    assert "subjectFocus" in prompt
    assert "말하는 인물, 반응하는 인물, 손동작, 제품 디테일" in prompt
    assert "사용자가 쓴 대사에서 실제로 찍을 대상은 생성 단계에서 다시 정합니다" in prompt
```

- [ ] **Step 2: Run the targeted test and verify it fails**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_reference_template.py::ReferenceTemplateTest::test_reference_template_preparation_prompt_treats_visual_reference_as_filming_pattern -q
```

Expected: FAIL because the new policy phrases are not in the prompt yet.

- [ ] **Step 3: Update the prompt wording**

In `src/agent/prompts/generation/shared/reference_template_preparation_prompt.yaml`, change the `visualReference` contract and important principles to include this exact policy:

```yaml
    - visualReference.visualRole: 이 scene의 시각적 역할. 원본 사건 설명이 아니라 "갈등 시작을 정면 발화로 보여줌", "상대 반응을 짧게 받음"처럼 촬영 기능으로 씁니다.
    - visualReference.subjectFocus: 원본 인물/관계명이 아니라 화면상 피사체 유형. 예: 말하는 인물, 반응하는 인물, 손동작, 제품 디테일
    - visualReference.shotComposition: 원본 장소/상황명이 아니라 구도. 예: 정면 투샷, 손 클로즈업, 대상 중앙 고정
    - visualReference.cameraDistance: 카메라 거리/샷 크기
    - visualReference.cameraMovement: 카메라 움직임
    - visualReference.keyAction: 원본 사건이 아니라 촬영 가능한 화면 행동. 예: 정면 발화, 리액션 컷, 손으로 가리키기
    - visualReference.pacingNote: 컷 리듬과 길이 힌트
    - visualReference.avoidCopyingSpecifics: 그대로 복사하면 안 되는 원본 고유 시각/소재 요소
```

Also add this under `[중요 원칙]`:

```yaml
  - visualReference는 레퍼런스의 촬영 문법만 담습니다. 원본 인물명/관계명/장소명/가격/메뉴/제품명/사건명을 촬영 지시처럼 쓰지 마세요.
  - 사용자가 쓴 대사에서 실제로 찍을 대상은 생성 단계에서 다시 정합니다. preparation에서는 구도, 거리, 움직임, 컷 리듬, 리액션 구조만 안정적으로 넘깁니다.
  - 예: "손님과 사장"보다 "요구하는 인물과 반응하는 인물을 번갈아 보여주는 투샷", "순옥이"보다 "권위를 빌리는 대사를 정면 발화로 보여줌"처럼 씁니다.
```

- [ ] **Step 4: Run the prompt test and verify it passes**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_reference_template.py::ReferenceTemplateTest::test_reference_template_preparation_prompt_treats_visual_reference_as_filming_pattern -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
cd /Users/phw/bukae-ai
git add src/agent/prompts/generation/shared/reference_template_preparation_prompt.yaml tests/test_reference_template.py
git commit -m "[bukae-ai] feat: 레퍼런스 비주얼 분석 정책 정리"
```

---

## Task 2: Builder에서 원본 고유어가 촬영가이드로 새지 않게 차단

**Files:**
- Modify: `src/platform/generation/reference_template_filming_guide_builder.py`
- Test: `tests/test_reference_template.py`

- [ ] **Step 1: Add a failing generation regression test**

Add a test in `tests/test_reference_template.py` near existing reference template generation tests.

```python
def test_reference_template_filming_guide_removes_source_specific_visual_words(self):
    context = {
        "analysisRawPayload": {
            "generation_validation_context": {
                "cps": 8.0,
                "silence_ratio": 0.1,
            }
        },
        "referenceTemplate": {
            "selectedCreationMode": "reference_template",
            "adaptedScenes": [
                {
                    "sceneNumber": 1,
                    "role": "hook",
                    "timeRange": "00:00 - 00:05",
                    "sceneCore": "무리한 요구가 시작되는 순간을 보여준다",
                    "referenceScript": "나 순옥이 친구인데 할인 없어요?",
                    "finalScript": "이 신발 오늘 바로 수선 가능해요?",
                    "note": {
                        "sceneRole": "요구가 시작되는 훅",
                        "referenceDevice": "권위를 빌려 요구를 시작하는 장치",
                        "adaptationGuidance": "사용자가 쓴 새 대사의 상황을 기준으로 촬영한다",
                        "sourceSpecificElements": ["순옥이", "손님", "사장", "할인"],
                    },
                    "visualReference": {
                        "visualRole": "요구하는 인물과 당황한 상대를 번갈아 보여주는 장면",
                        "subjectFocus": "손님과 사장",
                        "shotComposition": "음식점 계산대 앞 정면 투샷",
                        "cameraDistance": "허리 위 미디엄 샷",
                        "cameraMovement": "대사 끝에 상대 반응으로 짧게 컷",
                        "keyAction": "손님이 뻔뻔하게 할인 요구",
                        "pacingNote": "대사 직후 0.5초 리액션 컷",
                        "avoidCopyingSpecifics": ["순옥이", "손님", "사장", "음식점", "할인"],
                    },
                }
            ],
        },
    }

    result = render_generation_result(context)
    scene = result["guideContent"]["filming_guide"]["scenes"][0]
    joined = " ".join(
        [
            str(scene.get("subject", "")),
            " ".join(scene.get("must_show", []) or []),
            str(scene.get("director_note", "")),
            str(scene.get("planning_rationale", "")),
            str(scene.get("reference_mapping", "")),
        ]
    )

    assert scene["narration"] == "이 신발 오늘 바로 수선 가능해요?"
    assert scene["subtitle_text"] == "이 신발 오늘 바로 수선 가능해요?"
    assert "순옥이" not in joined
    assert "음식점" not in joined
    assert "할인" not in joined
    assert "손님과 사장" not in joined
    assert "촬영 문법" in scene["reference_mapping"]
    assert any("말하는 인물" in item or "반응" in item for item in scene["must_show"])
```

If imports are missing, add:

```python
from src.platform.generation.generation_runtime import render_generation_result
```

- [ ] **Step 2: Run the targeted test and verify it fails**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_reference_template.py::ReferenceTemplateTest::test_reference_template_filming_guide_removes_source_specific_visual_words -q
```

Expected: FAIL because `subject_focus`, `key_action`, or `shot_composition` currently leak source-specific words into output.

- [ ] **Step 3: Add source-specific filtering helpers**

In `src/platform/generation/reference_template_filming_guide_builder.py`, add helper functions near the existing string helper section:

```python
def _source_specific_terms_from_scene(scene: dict[str, Any], visual_reference: dict[str, Any], note: dict[str, Any]) -> list[str]:
    values: list[str] = []
    values.extend(_string_value(item, "") for item in list(visual_reference.get("avoidCopyingSpecifics") or visual_reference.get("avoid_copying_specifics") or []))
    values.extend(_string_value(item, "") for item in list(note.get("sourceSpecificElements") or note.get("source_specific_elements") or []))
    reference_script = _string_value(scene.get("referenceScript") or scene.get("reference_script"), "")
    final_script = _string_value(scene.get("finalScript") or scene.get("final_script"), "")
    for term in _extract_candidate_source_specific_terms(reference_script):
        if term and term not in final_script:
            values.append(term)
    return _dedupe_nonempty(values)


def _dedupe_nonempty(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in values:
        value = _string_value(raw, "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _extract_candidate_source_specific_terms(text: str) -> list[str]:
    terms: list[str] = []
    for token in re.findall(r"[가-힣A-Za-z0-9]{2,}", text or ""):
        if token.endswith(("원", "명", "개")) or token in {"손님", "사장", "직원", "할인", "환불"}:
            terms.append(token)
    return terms[:12]


def _remove_source_specific_terms(text: str, terms: list[str]) -> str:
    result = _string_value(text, "")
    for term in terms:
        if term:
            result = result.replace(term, "").strip()
    return " ".join(result.split())
```

Add `import re` at the top of the file.

- [ ] **Step 4: Convert visualReference to filming pattern before output**

In `_build_adapted_scene_filming_guide`, after `avoid_copying` is built, compute:

```python
source_specific_terms = _source_specific_terms_from_scene(scene, visual_reference, note)
visual_role_pattern = _remove_source_specific_terms(visual_role, source_specific_terms)
subject_focus_pattern = _remove_source_specific_terms(subject_focus, source_specific_terms)
shot_composition_pattern = _remove_source_specific_terms(shot_composition, source_specific_terms)
key_action_pattern = _remove_source_specific_terms(key_action, source_specific_terms)
```

Then replace the output fields:

```python
must_show = [
    item for item in [
        _script_driven_subject_hint(final_script, scene_core),
        _visual_pattern_hint("구도", shot_composition_pattern),
        _visual_pattern_hint("행동", key_action_pattern),
        _visual_pattern_hint("리듬", pacing_note),
    ] if item
][:4]
```

Add these helpers:

```python
def _script_driven_subject_hint(final_script: str, scene_core: str) -> str:
    if "?" in final_script:
        return "말하는 인물의 질문과 상대 반응이 함께 보이게 촬영"
    if scene_core:
        return f"{scene_core}가 화면 행동으로 드러나게 촬영"
    if final_script:
        return "사용자가 쓴 대사의 핵심 대상과 반응을 촬영"
    return "사용자가 수정한 대사에 맞는 핵심 장면"


def _visual_pattern_hint(label: str, value: str) -> str:
    text = _string_value(value, "")
    return f"레퍼런스 {label} 패턴: {text}" if text else ""
```

Use pattern variables in `director_note_parts`:

```python
director_note_parts = [
    _script_driven_subject_hint(final_script, scene_core),
    f"구도는 {shot_composition_pattern}의 화면 문법만 참고합니다." if shot_composition_pattern else "",
    f"카메라 거리는 {camera_distance}로 시작합니다." if camera_distance else "",
    f"움직임은 {camera_movement}를 사용합니다." if camera_movement else "",
    f"화면 행동은 {key_action_pattern} 구조만 참고하고, 실제 대상은 사용자 대사 기준으로 정합니다." if key_action_pattern else "",
    f"컷 리듬은 {pacing_note}를 기준으로 맞춥니다." if pacing_note else "",
    "원본 고유 인물, 장소, 가격, 메뉴, 제품명, 사건명은 촬영 지시에 쓰지 마세요.",
]
```

Set the generated scene fields:

```python
"subject": _script_driven_subject_hint(final_script, scene_core),
"planning_rationale": (
    f"이 장면은 레퍼런스 Scene {scene_number}의 '{scene_core or role}' 역할을 유지하되 "
    f"사용자가 Step3에서 확정한 대사 '{final_script or reference_script}'를 촬영 내용의 기준으로 사용합니다. "
    "레퍼런스 원본 소재가 아니라 구도, 거리, 움직임, 컷 리듬만 촬영 문법으로 전이합니다."
),
"reference_mapping": (
    f"레퍼런스의 {reference_device or scene_core or 'scene 구조'}에서 내용 단어는 제거하고 "
    "촬영 문법만 사용자 대사의 장면으로 옮깁니다."
),
```

Also update guide-level copy:

```python
"benchmark_rationale": "레퍼런스 템플릿 모드에서는 사용자가 수정한 scene script를 촬영 내용의 정본으로 사용하고, visualReference는 촬영 문법 힌트로만 사용합니다.",
"camera_guide": {
    "primary_angle": "사용자 finalScript 기준 피사체, 레퍼런스 visualReference는 구도/리듬 힌트",
    "movement": "원본 단어가 아니라 레퍼런스 촬영 구조와 컷 리듬을 전이",
    "face_instruction": "사용자 소재와 출연 가능 범위에 맞춰 피사체/표정을 대체합니다.",
},
```

- [ ] **Step 5: Run the regression test and verify it passes**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_reference_template.py::ReferenceTemplateTest::test_reference_template_filming_guide_removes_source_specific_visual_words -q
```

Expected: PASS.

- [ ] **Step 6: Commit**

Run:

```bash
cd /Users/phw/bukae-ai
git add src/platform/generation/reference_template_filming_guide_builder.py tests/test_reference_template.py
git commit -m "[bukae-ai] feat: 레퍼런스 촬영가이드 고유어 제거"
```

---

## Task 3: 마지막 AI 디렉팅 LLM 프롬프트를 촬영감독식으로 재정의

**Files:**
- Modify: `src/platform/generation/reference_template_filming_guide_builder.py`
- Test: `tests/test_reference_template.py`

- [ ] **Step 1: Add a prompt payload test**

Add a test near existing async director comment tests.

```python
def test_reference_template_director_comment_prompt_prioritizes_final_script_and_filming_language(self):
    from src.platform.generation.reference_template_filming_guide_builder import (
        _reference_template_director_comment_prompt,
    )

    filming_guide = {
        "scenes": [
            {
                "scene_number": 1,
                "scene_role": "hook",
                "time_range": "00:00 - 00:05",
                "subject": "말하는 인물의 질문과 상대 반응이 함께 보이게 촬영",
                "shot_type": "허리 위 미디엄 샷",
                "camera_action": "대사 끝에 상대 반응으로 짧게 컷",
                "transition": "바로 다음 장면으로 전환",
                "must_show": ["말하는 인물", "반응 컷"],
                "narration": "이 신발 오늘 바로 수선 가능해요?",
                "subtitle_text": "이 신발 오늘 바로 수선 가능해요?",
                "director_note": "기존 코멘트",
                "planning_rationale": "기존 근거",
                "reference_mapping": "기존 매핑",
            }
        ]
    }
    reference_template = {
        "slots": [],
        "replacementDirectives": [
            {"originalText": "순옥이", "replacementText": ""},
            {"originalText": "손님", "replacementText": ""},
        ],
    }

    prompt = _reference_template_director_comment_prompt(
        filming_guide=filming_guide,
        reference_template=reference_template,
    )

    assert "finalScript 기준" in prompt
    assert "원본 고유 소재 단어" in prompt
    assert "촬영감독" in prompt
    assert "구도, 거리, 움직임, 컷 리듬, 자막 호흡" in prompt
    assert "레퍼런스 내용을 재현하지 마세요" in prompt
```

- [ ] **Step 2: Run the test and verify it fails**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_reference_template.py::ReferenceTemplateTest::test_reference_template_director_comment_prompt_prioritizes_final_script_and_filming_language -q
```

Expected: FAIL because current prompt says “원본 레퍼런스의 비주얼 역할을 유지”.

- [ ] **Step 3: Update the prompt payload and instructions**

In `_reference_template_director_comment_prompt`, change the instruction payload:

```python
"instruction": {
    "goal": "씬별 AI 촬영감독 코멘트를 작성합니다.",
    "source_of_content": "finalScript 기준으로 실제 찍을 대상/행동/감정을 해석합니다.",
    "reference_usage": "레퍼런스는 구도, 거리, 움직임, 컷 리듬, 자막 호흡만 참고합니다.",
    "do_not_copy": "원본 고유 소재 단어, 인물명, 관계명, 장소명, 가격, 메뉴, 제품명, 사건명을 촬영 지시에 재사용하지 않습니다.",
    "keep_unchanged": ["narration", "subtitle_text", "transition"],
    "write": ["director_note", "planning_rationale", "reference_mapping", "emotion_target"],
    "tone": "촬영감독이 촬영자에게 직접 말하듯 구체적이고 실행 가능한 한국어",
},
```

In the returned prompt text, replace the current lines with:

```python
return (
    "아래 JSON을 보고 scenes 배열만 JSON schema에 맞춰 반환하세요. "
    "각 directorNote는 피사체, 구도, 손동작/표정, 자막 위치, 컷 길이, 전환 감각 중 최소 3가지를 포함하세요. "
    "이 작업은 레퍼런스 내용을 재현하지 마세요. finalScript 기준으로 실제 찍을 대상/행동/감정을 먼저 해석하세요. "
    "레퍼런스는 구도, 거리, 움직임, 컷 리듬, 자막 호흡 같은 촬영 문법만 참고하세요. "
    "원본 고유 소재 단어, 인물명, 관계명, 장소명, 가격, 메뉴, 제품명, 사건명을 촬영 지시에 재사용하지 마세요. "
    "subject, shotType, cameraAction에 원본 내용이 남아 있어도 그대로 반복하지 말고 촬영감독식 일반 지시로 바꿔 설명하세요. "
    "replacementDirectives의 originalText는 원본 레퍼런스 표현이므로 절대 다시 쓰지 마세요. "
    "planningRationale은 사용자가 쓴 대사가 이 장면에서 어떤 화면으로 보여야 하는지와 레퍼런스 촬영 문법을 연결해 1-2문장으로 설명하세요. "
    "referenceMapping은 원본 장면의 내용이 아니라 어떤 촬영 작동 원리를 새 대사로 옮겼는지 짧게 쓰세요. "
    "emotionTarget은 시청자가 받아야 할 감정을 짧게 쓰세요.\n\n"
    f"{json.dumps(payload, ensure_ascii=False, sort_keys=True)}"
)
```

- [ ] **Step 4: Run the prompt payload test and verify it passes**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_reference_template.py::ReferenceTemplateTest::test_reference_template_director_comment_prompt_prioritizes_final_script_and_filming_language -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
cd /Users/phw/bukae-ai
git add src/platform/generation/reference_template_filming_guide_builder.py tests/test_reference_template.py
git commit -m "[bukae-ai] feat: 레퍼런스 AI 디렉팅 문법 전이 강화"
```

---

## Task 4: Existing generation LLM contract 문구 정렬

**Files:**
- Modify: `src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml`
- Modify: `src/platform/generation/generation_llm_guide.py`
- Test: `tests/test_generation_llm_guide.py`

- [ ] **Step 1: Add a contract test**

Add a test in `tests/test_generation_llm_guide.py`.

```python
def test_reference_template_contract_describes_visual_reference_as_filming_pattern_only(self):
    reference_template = {
        "adaptedScenes": [
            {
                "sceneNumber": 1,
                "sceneCore": "질문으로 훅을 만든다",
                "finalScript": "오늘 바로 고칠 수 있나요?",
                "visualReference": {
                    "subjectFocus": "말하는 인물",
                    "shotComposition": "정면 투샷",
                    "cameraDistance": "미디엄 샷",
                    "cameraMovement": "짧은 반응 컷",
                    "keyAction": "질문 후 반응",
                    "pacingNote": "빠른 컷",
                    "avoidCopyingSpecifics": ["순옥이"],
                },
            }
        ]
    }

    contract = _build_reference_template_contract(reference_template)

    assert contract["mode"] == "reference_template"
    assert "visualReference is a filming-pattern hint" in contract["instruction"]
    assert any("Do not treat visualReference as source content" in rule for rule in contract["strict_rules"])
```

If `_build_reference_template_contract` is not imported in the test module, add:

```python
from src.platform.generation.generation_llm_guide import _build_reference_template_contract
```

- [ ] **Step 2: Run the test and verify it fails**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_generation_llm_guide.py::GenerationLLMGuideTest::test_reference_template_contract_describes_visual_reference_as_filming_pattern_only -q
```

Expected: FAIL because the current instruction says “reference visual structure” and “subject focus, composition, action, camera, and pacing”.

- [ ] **Step 3: Update general LLM reference template contract**

In `src/platform/generation/generation_llm_guide.py`, update `_build_reference_template_contract` adapted-scenes branch:

```python
"instruction": (
    "Use adaptedScenes as the source of truth for scene order and finalScript. "
    "visualReference is a filming-pattern hint only: composition, distance, movement, cut rhythm, reaction structure, and subtitle breathing. "
    "Do not infer content, characters, places, props, or events from source-specific visual words."
),
```

Update strict rules:

```python
"Use adaptedScenes[].finalScript as the content source for that scene.",
"Use adaptedScenes[].sceneCore for story role, not source-specific wording.",
"Do not treat visualReference as source content; use it only as filming-pattern hints.",
"Do not copy source-specific names, relationships, places, products, props, prices, menus, or events listed in avoidCopyingSpecifics.",
```

- [ ] **Step 4: Align prompt wording**

In `src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml`, replace reference template lines with:

```yaml
  - generation_contract.reference_template_contract.mode가 `reference_template`이면 사용자가 Step3에서 수정한 adaptedScenes[].finalScript를 촬영 내용의 정본으로 사용합니다. visualReference는 구도, 거리, 움직임, 컷 리듬, 자막 호흡 같은 촬영 문법 힌트일 뿐입니다.
  - reference_template_contract.mode가 `reference_template`이면 reference template scene 순서와 adaptedScenes[].finalScript를 우선하고, visualReference의 원본 소재/인물/장소/사건은 복사하지 마세요.
  - reference_template_contract를 사용할 때 비주얼 촬영가이드는 원본 단어 치환이 아니라 사용자가 쓴 대사를 촬영감독식 화면 지시로 바꾸는 작업입니다.
```

- [ ] **Step 5: Run the contract test and prompt bundle tests**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_generation_llm_guide.py::GenerationLLMGuideTest::test_reference_template_contract_describes_visual_reference_as_filming_pattern_only tests/test_prompt_bundle_layout.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit**

Run:

```bash
cd /Users/phw/bukae-ai
git add src/platform/generation/generation_llm_guide.py src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml tests/test_generation_llm_guide.py
git commit -m "[bukae-ai] feat: 레퍼런스 촬영 문법 계약 정렬"
```

---

## Task 5: Full verification

**Files:**
- Verify: `src/platform/generation/reference_template_filming_guide_builder.py`
- Verify: `src/platform/reference_template/runtime.py`
- Verify: `src/agent/prompts/generation/shared/reference_template_preparation_prompt.yaml`
- Verify: `src/agent/prompts/generation/shared/generation_filming_guide_prompt.yaml`

- [ ] **Step 1: Run focused tests**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m pytest tests/test_reference_template.py tests/test_generation_llm_guide.py -q
```

Expected: all tests pass.

- [ ] **Step 2: Run compile check**

Run:

```bash
cd /Users/phw/bukae-ai
/Users/phw/bukae-ai/venv/bin/python -m py_compile src/platform/generation/reference_template_filming_guide_builder.py src/platform/generation/generation_llm_guide.py
```

Expected: command exits with code 0.

- [ ] **Step 3: Inspect git diff for accidental frontend/backend scope**

Run:

```bash
cd /Users/phw/bukae-ai
git diff --stat HEAD~4..HEAD
```

Expected: only AI repo files changed, limited to prompts, generation builder, and tests.

- [ ] **Step 4: Final commit if verification-only fixes were needed**

If verification required additional edits, commit them:

```bash
cd /Users/phw/bukae-ai
git add src tests
git commit -m "[bukae-ai] feat: 레퍼런스 촬영가이드 검증 보강"
```

If no edits were needed, do not create an empty commit.

---

## Expected Behavior After Completion

- 비주얼 촬영가이드에는 `순옥이`, `5만 2천원`, `육수통`, `매실`, `오미자`, `손님`, `사장님`, `환불`처럼 원본 영상에만 묶인 단어가 촬영 지시처럼 나오지 않는다.
- 사용자가 textarea에서 바꾼 `finalScript`가 “무엇을 찍을지”의 기준이 된다.
- 레퍼런스 영상은 “무엇을 말하는지”가 아니라 “어떻게 보여주는지”의 기준이 된다.
- AI 디렉팅은 레퍼런스 설명이 아니라 촬영감독 코멘트처럼 나온다.
- 프론트/백엔드는 기존 shape을 그대로 받으므로 별도 contract 변경 없이 동작한다.

## Self-Review

- Spec coverage: 레퍼런스 고유 단어 제거, finalScript 우선, visualReference 촬영문법화, 마지막 AI 디렉팅 문구 변경을 각각 Task 1-4에 배치했다.
- Placeholder scan: TBD/TODO/나중에 같은 미정 표현 없음.
- Type consistency: 기존 `sceneAdaptationDrafts`, `adaptedScenes`, `visualReference`, `finalScript`, `director_note`, `planning_rationale`, `reference_mapping` 필드명을 유지했다.
