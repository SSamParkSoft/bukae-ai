from __future__ import annotations

import ast
import json
import re
from typing import Any

from src.agent.llm_client import llm_client
from src.platform.benchmark.visual_motion_analysis import compact_visual_motion_beats
from src.utils.settings import settings


class ReferenceTemplateFilmingGuideBuilder:
    def build(
        self,
        strategy_context: dict[str, Any],
        *,
        validation_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return _build_reference_template_filming_guide(
            strategy_context,
            validation_context=validation_context,
        )

    async def enrich_director_comments_async(
        self,
        *,
        filming_guide: dict[str, Any],
        reference_template: dict[str, Any],
        visual_motion_analysis: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await _enrich_reference_template_director_comments_async(
            filming_guide=filming_guide,
            reference_template=reference_template,
            visual_motion_analysis=visual_motion_analysis,
        )


def _build_reference_template_filming_guide(
    strategy_context: dict[str, Any],
    *,
    validation_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    reference_template = dict(strategy_context.get("reference_template") or {})
    if reference_template.get("selectedCreationMode") != "reference_template":
        return {}
    adapted_scenes = [scene for scene in list(reference_template.get("adaptedScenes") or []) if isinstance(scene, dict)]
    if adapted_scenes:
        return _build_adapted_scene_filming_guide(
            adapted_scenes,
            validation_context=validation_context,
        )
    display_summary = dict(reference_template.get("displayFrameworkSummary") or {})
    scenes = [scene for scene in list(display_summary.get("scenes") or []) if isinstance(scene, dict)]
    if not scenes:
        return {}

    slots = {str(slot.get("slotId") or ""): dict(slot) for slot in list(reference_template.get("slots") or []) if isinstance(slot, dict)}
    replacement_directives = _reference_template_replacement_directives(reference_template)
    context_transform_rules = _reference_template_context_transform_rules(reference_template)
    generated_scenes = []
    for index, scene in enumerate(scenes, start=1):
        scene_number = _positive_int(scene.get("sceneNumber"), index)
        source_scene_ids = _text_list(scene.get("sourceSceneIds") or scene.get("source_scene_ids"))
        if not source_scene_ids:
            source_scene_ids = [_string_value(scene.get("sceneId"), f"reference_scene_{scene_number}")]
        source_time_range = _string_value(
            scene.get("sourceTimeRange") or scene.get("source_time_range"),
            "",
        )
        start_sec, end_sec = _parse_time_range(scene.get("timeRange"), fallback_start=sum(
            float(item.get("duration_sec") or 0.0) for item in generated_scenes
        ))
        duration_sec = round(max(0.5, end_sec - start_sec), 2)
        role = _string_value(scene.get("role"), "reference_scene")
        scene_slot_ids = list(scene.get("slotIds") or [])
        scene_context_rules = _context_transform_rules_for_scene(
            context_transform_rules,
            scene_slot_ids=scene_slot_ids,
        )
        visual_summary = _correct_korean_particles(_apply_template_slot_values(
            _string_value(scene.get("visualSummary"), ""),
            scene_slot_ids=scene_slot_ids,
            slots=slots,
        ))
        visual_summary = _apply_replacement_directives_to_text(visual_summary, replacement_directives)
        visual_summary = _apply_context_transform_rules_to_text(visual_summary, scene_context_rules)
        narration = _correct_korean_particles(_apply_template_slot_values(
            _string_value(scene.get("spokenTranscript"), ""),
            scene_slot_ids=scene_slot_ids,
            slots=slots,
        ))
        narration = _apply_replacement_directives_to_text(narration, replacement_directives)
        narration = _apply_context_transform_rules_to_text(narration, scene_context_rules)
        subtitle = _correct_korean_particles(_apply_template_slot_values(
            _string_value(scene.get("subtitle"), ""),
            scene_slot_ids=scene_slot_ids,
            slots=slots,
        ))
        subtitle = _apply_replacement_directives_to_text(subtitle, replacement_directives)
        subtitle = _apply_context_transform_rules_to_text(subtitle, scene_context_rules)
        transform_note = (
            _reference_template_transform_note(scene_context_rules)
            if visual_summary and not _is_script_like_visual_summary(visual_summary, subtitle, narration)
            else ""
        )
        subject = _reference_template_visual_subject(
            scene_number=scene_number,
            visual_summary=visual_summary,
            subtitle=subtitle,
            narration=narration,
        )
        shot_type = _infer_reference_shot_type(visual_summary)
        camera_action = _infer_reference_camera_action(visual_summary)
        generated_scenes.append(
            {
                "scene_number": scene_number,
                "source_scene_ids": source_scene_ids,
                "source_time_range": source_time_range,
                "beat_id": _string_value(scene.get("sceneId"), f"reference_scene_{scene_number}"),
                "scene_role": role or "reference_scene",
                "role_purpose": f"레퍼런스 Scene {scene_number}의 자막과 화면 흐름을 유지합니다.",
                "time_range": _format_time_range(start_sec, end_sec),
                "duration_sec": duration_sec,
                "shot_type": shot_type,
                "camera_action": camera_action,
                "subject": subject,
                "narration": narration,
                "subtitle_text": subtitle,
                "transition": _reference_template_transition_label(scene),
                "reference_dimensions": ["reference_template"],
                "proof_insertion": "",
                "must_show": _reference_template_must_show(subject, visual_summary, subtitle, narration, transform_note),
                "must_say": [narration] if narration else [],
                "emotion_target": "레퍼런스와 같은 장면 감정 유지",
                "retention_trigger": subtitle or narration or "레퍼런스 자막 흐름 유지",
                "proof_requirement": "",
                "forbidden_moves": ["레퍼런스에 없는 새 장면 추가 금지", "사용자가 입력하지 않은 슬롯 재작성 금지"],
                "line_budget_chars": max(24, len(narration) + 8) if narration else 42,
                "subtitle_budget_chars": max(16, len(subtitle) + 6) if subtitle else 24,
                "scene_emphasis": role or "reference_template",
                "planning_rationale": (
                    f"이 장면은 레퍼런스의 {scene_number}번 scene 순서와 시간대를 그대로 사용합니다. "
                    "자막과 나레이션은 사용자가 입력한 가변영역만 치환한 정본을 사용합니다. "
                    "촬영가이드는 기존 분석의 visualSummary를 바탕으로 하되 사용자 치환 소재의 새 맥락으로 재해석합니다."
                ),
                "reference_mapping": (
                    f"reference scene {scene_number}의 visualSummary, subtitle, spokenTranscript를 "
                    "사용자 슬롯 값과 비주얼 맥락 변환 규칙을 적용한 템플릿 scene으로 매핑합니다."
                ),
                "director_note": _reference_template_director_note(
                    visual_summary=visual_summary,
                    subtitle=subtitle,
                    narration=narration,
                    transform_note=transform_note,
                ),
            }
        )

    validation_context = dict(validation_context or {})
    target_duration_sec = _reference_template_timeline_end(generated_scenes)
    return _apply_replacement_directives_to_filming_guide({
        "meta": {
            "target_duration_sec": target_duration_sec,
            "aspect_ratio": "9:16",
            "narration_type": "레퍼런스 템플릿",
        },
        "hook_strategy": _string_value(generated_scenes[0].get("narration") or generated_scenes[0].get("subtitle_text"), ""),
        "viral_point": "레퍼런스 자막/씬 프레임워크를 유지하고 가변영역만 치환합니다.",
        "benchmark_rationale": "레퍼런스 템플릿 모드에서는 scene outline과 치환 결과를 정본으로 사용합니다.",
        "camera_guide": {
            "primary_angle": "레퍼런스 visualSummary 기준",
            "movement": "원본 scene 흐름을 보존하는 컷 구성",
            "face_instruction": "원본 장면의 출연/비출연 맥락을 따릅니다.",
        },
        "layout_guide": {
            "subtitle_zone": "레퍼런스 자막 위치를 우선하고, 정보가 길면 하단 중앙에 배치합니다.",
            "text_density": "원본 자막 길이를 유지합니다.",
        },
        "differentiation": {},
        "delivery_strategy": {},
        "production_specs": {
            "recommended_cut_count": len(generated_scenes),
            "target_cps": float(validation_context.get("cps") or 0.0),
            "target_silence_ratio": float(validation_context.get("silence_ratio") or 0.0),
        },
        "scenes": generated_scenes,
    }, replacement_directives)


def _build_adapted_scene_filming_guide(
    adapted_scenes: list[dict[str, Any]],
    *,
    validation_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    generated_scenes = []
    cursor = 0.0
    for index, scene in enumerate(adapted_scenes, start=1):
        scene_number = index
        source_scene_number = _positive_int(scene.get("sceneNumber") or scene.get("scene_number"), index)
        source_scene_ids = _text_list(scene.get("sourceSceneIds") or scene.get("source_scene_ids"))
        if not source_scene_ids:
            source_scene_ids = [f"reference_scene_{source_scene_number}"]
        source_time_range = _string_value(
            scene.get("sourceTimeRange") or scene.get("source_time_range"),
            "",
        )
        start_sec, end_sec = _parse_time_range(
            scene.get("timeRange") or scene.get("time_range"),
            fallback_start=cursor,
        )
        duration_sec = round(max(0.5, end_sec - start_sec), 2)
        cursor = end_sec
        role = _string_value(scene.get("role"), "reference_scene")
        final_script = _string_value(scene.get("finalScript") or scene.get("final_script"), "")
        reference_script = _string_value(scene.get("referenceScript") or scene.get("reference_script"), "")
        overlay_text = _text_list(scene.get("overlayText") or scene.get("overlay_text") or [])
        scene_core = _string_value(scene.get("sceneCore") or scene.get("scene_core"), "")
        note = dict(scene.get("note") or {})
        visual_reference = dict(scene.get("visualReference") or scene.get("visual_reference") or {})
        subject_focus = _string_value(visual_reference.get("subjectFocus") or visual_reference.get("subject_focus"), "")
        shot_composition = _string_value(visual_reference.get("shotComposition") or visual_reference.get("shot_composition"), "")
        camera_distance = _string_value(visual_reference.get("cameraDistance") or visual_reference.get("camera_distance"), "")
        camera_movement = _string_value(visual_reference.get("cameraMovement") or visual_reference.get("camera_movement"), "")
        key_action = _string_value(visual_reference.get("keyAction") or visual_reference.get("key_action"), "")
        pacing_note = _string_value(visual_reference.get("pacingNote") or visual_reference.get("pacing_note"), "")
        visual_role = _string_value(visual_reference.get("visualRole") or visual_reference.get("visual_role"), "")
        avoid_copying = [
            _string_value(item, "")
            for item in list(visual_reference.get("avoidCopyingSpecifics") or visual_reference.get("avoid_copying_specifics") or [])
        ]
        avoid_copying = [item for item in avoid_copying if item]
        adaptation_guidance = _string_value(note.get("adaptationGuidance") or note.get("adaptation_guidance"), "")
        reference_device = _string_value(note.get("referenceDevice") or note.get("reference_device"), "")
        source_specific_terms = _source_specific_terms_from_scene(scene, visual_reference, note)
        visual_role_pattern = _remove_source_specific_terms(visual_role, source_specific_terms)
        subject_focus_pattern = _remove_source_specific_terms(subject_focus, source_specific_terms)
        shot_composition_pattern = _remove_source_specific_terms(shot_composition, source_specific_terms)
        key_action_pattern = _remove_source_specific_terms(key_action, source_specific_terms)
        must_show = [
            item for item in [
                _script_driven_subject_hint(final_script, scene_core),
                _visual_pattern_hint("피사체", subject_focus_pattern),
                _visual_pattern_hint("구도", shot_composition_pattern),
                _visual_pattern_hint("행동", key_action_pattern),
                _visual_pattern_hint("리듬", pacing_note),
            ] if item
        ][:4]
        if not must_show:
            must_show = [scene_core or final_script or "사용자가 수정한 대사에 맞는 핵심 장면"]
        forbidden_moves = ["원본 대사를 그대로 복제하지 않기"]
        forbidden_moves.extend([f"원본 고유 요소 '{item}' 그대로 복사 금지" for item in avoid_copying[:3]])
        shot_instruction = _script_based_shot_instruction(
            final_script=final_script,
            scene_core=scene_core,
            must_show=must_show,
        )
        director_note_parts = [
            _script_driven_subject_hint(final_script, scene_core),
            f"피사체는 {subject_focus_pattern} 화면 문법만 참고하고 실제 대상은 사용자 대사 기준으로 정합니다." if subject_focus_pattern else "",
            f"구도는 사용자 대사의 핵심 대상이 먼저 읽히도록 배치하고, 레퍼런스의 화면 질서만 참고합니다.",
            f"움직임은 {camera_movement}를 사용합니다." if camera_movement else "",
            f"화면 행동은 {key_action_pattern} 구조만 참고하고, 실제 대상은 사용자 대사 기준으로 정합니다." if key_action_pattern else "",
            f"컷 리듬은 {pacing_note}를 기준으로 맞춥니다." if pacing_note else "",
            "원본 고유 인물, 장소, 가격, 메뉴, 제품명, 사건명은 촬영 지시에 쓰지 마세요.",
        ]
        director_note = " ".join(part for part in director_note_parts if part)
        generated_scenes.append(
            {
                "scene_number": scene_number,
                "source_scene_number": source_scene_number,
                "source_scene_ids": source_scene_ids,
                "source_time_range": source_time_range,
                "beat_id": f"adapted_scene_{scene_number}",
                "scene_role": role or "reference_scene",
                "role_purpose": scene_core or _string_value(note.get("sceneRole") or note.get("scene_role"), "레퍼런스 scene 역할 유지"),
                "time_range": _format_time_range(start_sec, end_sec),
                "duration_sec": duration_sec,
                "shot_type": shot_instruction,
                "camera_action": camera_movement or _infer_reference_camera_action(pacing_note),
                "subject": _script_driven_subject_hint(final_script, scene_core),
                "narration": final_script,
                "subtitle_text": final_script,
                "overlay_text": overlay_text,
                "transition": _reference_template_transition_label(scene),
                "reference_dimensions": ["reference_template", "scene_adaptation"],
                "proof_insertion": "",
                "must_show": must_show,
                "must_say": [final_script] if final_script else [],
                "emotion_target": scene_core or "레퍼런스 scene 역할을 내 영상 맥락으로 전환",
                "retention_trigger": final_script or scene_core or "사용자가 수정한 scene 대사",
                "proof_requirement": "",
                "forbidden_moves": forbidden_moves,
                "line_budget_chars": max(24, len(final_script) + 8) if final_script else 42,
                "subtitle_budget_chars": max(16, len(final_script) + 6) if final_script else 24,
                "scene_emphasis": role or "reference_template",
                "planning_rationale": (
                    f"이 장면은 레퍼런스 Scene {source_scene_number}의 '{scene_core or role}' 역할을 유지하되 "
                    f"사용자가 Step3에서 확정한 대사 '{final_script or reference_script}'를 촬영 내용의 기준으로 사용합니다. "
                    "레퍼런스 원본 소재가 아니라 구도, 거리, 움직임, 컷 리듬만 촬영 문법으로 전이합니다."
                ),
                "reference_mapping": (
                    f"레퍼런스의 {reference_device or scene_core or 'scene 구조'}에서 내용 단어는 제거하고 "
                    "촬영 문법만 사용자 대사의 장면으로 옮깁니다."
                ),
                "director_note": director_note,
            }
        )

    validation_context = dict(validation_context or {})
    target_duration_sec = _reference_template_timeline_end(generated_scenes)
    return {
        "meta": {
            "target_duration_sec": target_duration_sec,
            "aspect_ratio": "9:16",
            "narration_type": "레퍼런스 씬 각색",
        },
        "hook_strategy": _string_value(generated_scenes[0].get("narration") or generated_scenes[0].get("subtitle_text"), ""),
        "viral_point": "레퍼런스 scene 역할과 촬영 구조를 사용자 대사에 맞는 콘티로 전환합니다.",
        "benchmark_rationale": "레퍼런스 템플릿 모드에서는 사용자가 수정한 scene script를 촬영 내용의 정본으로 사용하고, visualReference는 촬영 문법 힌트로만 사용합니다.",
        "camera_guide": {
            "primary_angle": "사용자 finalScript 기준 피사체, 레퍼런스 visualReference는 구도/리듬 힌트",
            "movement": "원본 단어가 아니라 레퍼런스 촬영 구조와 컷 리듬을 전이",
            "face_instruction": "사용자 소재와 출연 가능 범위에 맞춰 피사체/표정을 대체합니다.",
        },
        "layout_guide": {
            "subtitle_zone": "대사가 길면 하단 중앙에 짧게 나누어 배치하고, 고정자막은 별도 고정 표시물로 관리합니다.",
            "text_density": "사용자가 수정한 scene 대사를 읽기 쉬운 단위로 분리합니다.",
        },
        "differentiation": {},
        "delivery_strategy": {},
        "production_specs": {
            "recommended_cut_count": len(generated_scenes),
            "target_cps": float(validation_context.get("cps") or 0.0),
            "target_silence_ratio": float(validation_context.get("silence_ratio") or 0.0),
        },
        "scenes": generated_scenes,
    }


def _text_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item or "").strip()]


def _reference_template_timeline_end(scenes: list[dict[str, Any]]) -> float:
    """Return the canonical source timeline end without fitting or resegmenting scenes."""
    timeline_end = 0.0
    for scene in scenes:
        _, end_sec = _parse_time_range(scene.get("time_range"), fallback_start=timeline_end)
        timeline_end = max(timeline_end, end_sec)
    return round(timeline_end, 2)


def _reference_template_replacement_directives(reference_template: dict[str, Any]) -> list[dict[str, str]]:
    directives = []
    for raw in list(reference_template.get("replacementDirectives") or []):
        if not isinstance(raw, dict):
            continue
        original_text = _string_value(raw.get("originalText") or raw.get("original_text"), "")
        replacement_text = _string_value(raw.get("replacementText") or raw.get("replacement_text"), "")
        if not original_text or not replacement_text or original_text == replacement_text:
            continue
        directives.append(
            {
                "slotId": _string_value(raw.get("slotId") or raw.get("slot_id"), ""),
                "label": _string_value(raw.get("label"), ""),
                "originalText": original_text,
                "replacementText": replacement_text,
            }
        )
    return directives


def _reference_template_context_transform_rules(reference_template: dict[str, Any]) -> list[dict[str, str]]:
    rules: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def add_rule(*, slot_id: str, label: str, original_text: str, replacement_text: str, source: str) -> None:
        original = _string_value(original_text, "")
        replacement = _string_value(replacement_text, "")
        if not original or not replacement or original == replacement:
            return
        key = (slot_id, original, replacement)
        if key in seen:
            return
        seen.add(key)
        rules.append(
            {
                "slotId": slot_id,
                "label": label,
                "originalText": original,
                "replacementText": replacement,
                "source": source,
                "visualInstruction": (
                    f"원본 비주얼의 '{original}' 역할을 새 영상에서는 '{replacement}' 맥락으로 재해석하세요."
                ),
            }
        )

    for slot in list(reference_template.get("slots") or []):
        if not isinstance(slot, dict):
            continue
        add_rule(
            slot_id=_string_value(slot.get("slotId"), ""),
            label=_string_value(slot.get("label"), ""),
            original_text=_string_value(slot.get("originalText"), ""),
            replacement_text=_string_value(slot.get("value"), ""),
            source="slot_value",
        )
    for directive in _reference_template_replacement_directives(reference_template):
        add_rule(
            slot_id=_string_value(directive.get("slotId"), ""),
            label=_string_value(directive.get("label"), ""),
            original_text=_string_value(directive.get("originalText"), ""),
            replacement_text=_string_value(directive.get("replacementText"), ""),
            source="replacement_directive",
        )
    return rules


def _context_transform_rules_for_scene(
    rules: list[dict[str, str]],
    *,
    scene_slot_ids: list[Any],
) -> list[dict[str, str]]:
    slot_ids = {str(slot_id) for slot_id in scene_slot_ids if str(slot_id)}
    if not slot_ids:
        return rules[:8]
    scene_rules = [
        rule for rule in rules
        if not rule.get("slotId") or rule.get("slotId") in slot_ids
    ]
    return scene_rules[:8]


def _context_transform_rules_by_scene_number(
    reference_template: dict[str, Any],
    rules: list[dict[str, str]],
) -> dict[int, list[dict[str, str]]]:
    display_summary = dict(reference_template.get("displayFrameworkSummary") or {})
    result: dict[int, list[dict[str, str]]] = {}
    for index, scene in enumerate(list(display_summary.get("scenes") or []), start=1):
        if not isinstance(scene, dict):
            continue
        scene_number = _positive_int(scene.get("sceneNumber"), index)
        result[scene_number] = _context_transform_rules_for_scene(
            rules,
            scene_slot_ids=list(scene.get("slotIds") or []),
        )
    return result


def _apply_context_transform_rules_to_text(text: str, rules: list[dict[str, str]]) -> str:
    result = text
    for rule in rules:
        result = _replace_literal_outside_existing_replacement(
            result,
            original_text=_string_value(rule.get("originalText"), ""),
            replacement_text=_string_value(rule.get("replacementText"), ""),
        )
    return result


def _reference_template_transform_note(rules: list[dict[str, str]]) -> str:
    replacements = [
        str(rule.get("replacementText") or "")
        for rule in rules
        if rule.get("replacementText")
    ]
    if not replacements:
        return ""
    return "새 비주얼 맥락: " + ", ".join(dict.fromkeys(replacements[:4]))


def _apply_replacement_directives_to_text(text: str, directives: list[dict[str, str]]) -> str:
    result = text
    for directive in directives:
        original_text = directive.get("originalText") or ""
        replacement_text = directive.get("replacementText") or ""
        if original_text and replacement_text:
            result = _replace_literal_outside_existing_replacement(
                result,
                original_text=original_text,
                replacement_text=replacement_text,
            )
    return result


def _apply_replacement_directives_to_value(value: Any, directives: list[dict[str, str]]) -> Any:
    if isinstance(value, str):
        return _apply_replacement_directives_to_text(value, directives)
    if isinstance(value, list):
        return [_apply_replacement_directives_to_value(item, directives) for item in value]
    return value


def _apply_replacement_directives_to_filming_guide(
    filming_guide: dict[str, Any],
    directives: list[dict[str, str]],
) -> dict[str, Any]:
    if not directives:
        return filming_guide
    updated = dict(filming_guide)
    updated["scenes"] = [
        {
            key: _apply_replacement_directives_to_value(value, directives)
            for key, value in scene.items()
        }
        if isinstance(scene, dict)
        else scene
        for scene in list(filming_guide.get("scenes") or [])
    ]
    return updated


def _apply_template_slot_values(text: str, *, scene_slot_ids: list[Any], slots: dict[str, dict[str, Any]]) -> str:
    result = text
    ordered_slot_ids = [str(raw_slot_id) for raw_slot_id in scene_slot_ids]
    ordered_slot_ids.extend(slot_id for slot_id in slots.keys() if slot_id not in ordered_slot_ids)
    for raw_slot_id in ordered_slot_ids:
        slot = slots.get(str(raw_slot_id))
        if not slot:
            continue
        value = _string_value(slot.get("value"), "")
        if not value:
            continue
        label = _string_value(slot.get("label"), "")
        original_text = _string_value(slot.get("originalText"), "")
        if label:
            result = result.replace(f"[{label}]", value)
        if original_text:
            result = _replace_literal_outside_existing_replacement(
                result,
                original_text=original_text,
                replacement_text=value,
            )
    return result


def _replace_literal_outside_existing_replacement(
    text: str,
    *,
    original_text: str,
    replacement_text: str,
) -> str:
    if not original_text or not replacement_text:
        return text
    if original_text not in replacement_text:
        return _replace_literal_and_spacing_variant(text, original_text, replacement_text)

    protected: list[str] = []

    def protect(match: re.Match[str]) -> str:
        protected.append(match.group(0))
        return f"__BUKAE_REPLACEMENT_{len(protected) - 1}__"

    result = re.sub(re.escape(replacement_text), protect, text)
    result = _replace_literal_and_spacing_variant(result, original_text, replacement_text)
    for index, value in enumerate(protected):
        result = result.replace(f"__BUKAE_REPLACEMENT_{index}__", value)
    return result


def _replace_literal_and_spacing_variant(text: str, original_text: str, replacement_text: str) -> str:
    result = text.replace(original_text, replacement_text)
    compact_original = re.sub(r"\s+", "", original_text)
    if len(compact_original) < 2:
        return result
    pattern = r"\s*".join(re.escape(char) for char in compact_original)
    return re.sub(pattern, replacement_text, result)


def _correct_korean_particles(text: str) -> str:
    replacements = [
        ("를", "을"),
        ("가", "이"),
        ("는", "은"),
        ("와", "과"),
    ]
    result = text
    for vowel_particle, consonant_particle in replacements:
        result = re.sub(
            rf"([가-힣]){vowel_particle}\b",
            lambda match: f"{match.group(1)}{vowel_particle if _has_jongseong(match.group(1)) is False else consonant_particle}",
            result,
        )
        result = re.sub(
            rf"([가-힣]){consonant_particle}\b",
            lambda match: f"{match.group(1)}{consonant_particle if _has_jongseong(match.group(1)) else vowel_particle}",
            result,
        )
    result = re.sub(
        r"([가-힣])으로\b",
        lambda match: f"{match.group(1)}{'으로' if _has_jongseong(match.group(1)) and _jongseong_index(match.group(1)) != 8 else '로'}",
        result,
    )
    return result


def _has_jongseong(char: str) -> bool:
    return _jongseong_index(char) != 0


def _jongseong_index(char: str) -> int:
    code = ord(char) - ord("가")
    if code < 0 or code > 11171:
        return 0
    return code % 28


def _parse_time_range(value: Any, *, fallback_start: float) -> tuple[float, float]:
    text = _string_value(value, "")
    numbers = re.findall(r"(\d+(?:\.\d+)?)s", text)
    if len(numbers) >= 2:
        start = float(numbers[0])
        end = float(numbers[1])
        return start, end if end > start else start + 1.0
    mmss = re.findall(r"(\d{1,2}):(\d{2})", text)
    if len(mmss) >= 2:
        start = int(mmss[0][0]) * 60 + int(mmss[0][1])
        end = int(mmss[1][0]) * 60 + int(mmss[1][1])
        return float(start), float(end if end > start else start + 1)
    return fallback_start, fallback_start + 3.0


def _format_time_range(start_sec: float, end_sec: float) -> str:
    return f"{round(start_sec, 1)}s - {round(end_sec, 1)}s"


def _positive_int(value: Any, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return number if number > 0 else fallback


def _infer_reference_shot_type(visual_summary: str) -> str:
    text = visual_summary.lower()
    if "클로즈" in text or "표정" in visual_summary or "얼굴" in visual_summary:
        return "얼굴이나 표정이 읽히도록 가까운 거리에서 촬영"
    if "손" in visual_summary or "제품" in visual_summary or "물건" in visual_summary:
        return "손동작이나 대상의 디테일이 보이도록 가까이 촬영"
    if "화면" in visual_summary or "자막" in visual_summary:
        return "화면 정보와 자막이 읽히도록 정면 중심으로 촬영"
    return "레퍼런스의 피사체 배치와 거리감을 참고해 촬영"


def _infer_reference_camera_action(visual_summary: str) -> str:
    if "움직" in visual_summary or "이동" in visual_summary:
        return "피사체 움직임을 따라가며 안정적으로 촬영"
    if "줌" in visual_summary:
        return "필요한 정보가 커지도록 천천히 줌 움직임 사용"
    return "카메라를 크게 움직이지 않고 피사체가 잘 보이게 유지"


_FORBIDDEN_SHOT_JARGON_PATTERN = re.compile(
    r"익스트림\s*클로즈\s*업|익스트림\s*클로즈업|클로즈\s*업|클로즈업|바스트\s*샷|바스트샷|"
    r"웨이스트\s*샷|웨이스트샷|미디엄\s*클로즈\s*업|미디엄\s*클로즈업|미디엄\s*샷|미디엄샷|"
    r"풀\s*샷|풀샷|와이드\s*샷|와이드샷|디테일\s*샷|디테일샷|롱\s*샷|롱샷",
    re.IGNORECASE,
)


def _contains_forbidden_shot_jargon(value: str) -> bool:
    return bool(_FORBIDDEN_SHOT_JARGON_PATTERN.search(_string_value(value, "")))


def _script_based_shot_instruction(
    *,
    final_script: str,
    scene_core: str,
    must_show: list[str],
) -> str:
    script = _string_value(final_script, "")
    core = _string_value(scene_core, "")
    visible_target = _script_driven_subject_hint(script, core)
    if script:
        return f"{visible_target}이 대사 '{script}'의 의미와 함께 바로 이해되도록 촬영"
    if core:
        return f"{visible_target}이 장면 목적 '{core}'와 함께 바로 이해되도록 촬영"
    for item in must_show:
        cleaned = _string_value(item, "")
        if cleaned:
            return f"{cleaned}이 화면에서 먼저 이해되도록 촬영"
    return "사용자가 정한 장면 목적이 화면에서 먼저 이해되도록 촬영"


def _reference_template_visual_subject(
    *,
    scene_number: int,
    visual_summary: str,
    subtitle: str,
    narration: str,
) -> str:
    if visual_summary and not _is_script_like_visual_summary(visual_summary, subtitle, narration):
        return visual_summary
    return f"레퍼런스 {scene_number}번 장면의 화면 구도와 피사체 배치"


def _is_script_like_visual_summary(visual_summary: str, subtitle: str, narration: str) -> bool:
    visual = _normalized_compare_text(visual_summary)
    if not visual:
        return True
    script_candidates = [_normalized_compare_text(subtitle), _normalized_compare_text(narration)]
    return any(
        candidate and (visual == candidate or _text_similarity(visual, candidate) >= 0.86)
        for candidate in script_candidates
    )


def _reference_template_must_show(subject: str, visual_summary: str, subtitle: str, narration: str, transform_note: str = "") -> list[str]:
    values = [subject]
    if visual_summary and visual_summary != subject and not _is_script_like_visual_summary(visual_summary, subtitle, narration):
        values.append(visual_summary)
    if transform_note:
        values.append(transform_note)
    return values[:3]


def _normalized_compare_text(value: Any) -> str:
    return re.sub(r"[\s\W_]+", "", _string_value(value, "").lower(), flags=re.UNICODE)


def _text_similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if len(left) < 3 or len(right) < 3:
        return 1.0 if left == right else 0.0
    left_grams = {left[index:index + 3] for index in range(len(left) - 2)}
    right_grams = {right[index:index + 3] for index in range(len(right) - 2)}
    if not left_grams or not right_grams:
        return 0.0
    return len(left_grams & right_grams) / len(left_grams | right_grams)


def _reference_template_transition_label(scene: dict[str, Any]) -> str:
    transition = scene.get("transition")
    if isinstance(transition, dict):
        label = _string_value(transition.get("label"), "")
        if label:
            return label
        transition_type = _string_value(transition.get("type"), "")
        return {
            "cut": "바로 다음 장면으로 전환",
            "jump_cut": "같은 구도에서 시간을 건너뛰듯 끊어 전환",
            "match_cut": "비슷한 구도/동작/형태를 맞춰 전환",
            "fade": "서서히 사라지거나 나타나며 전환",
            "dissolve": "두 장면이 겹치며 전환",
            "slide": "화면이 밀리듯 전환",
            "wipe": "화면을 쓸고 지나가듯 전환",
            "zoom": "줌 움직임으로 전환",
            "whip_pan": "빠른 카메라 회전/모션 블러로 전환",
            "flash": "번쩍이는 빛으로 전환",
            "glitch": "화면 깨짐/노이즈 효과로 전환",
            "mask": "물체가 화면을 가렸다가 다음 장면으로 전환",
            "hold": "같은 화면 유지 후 전환",
            "unknown": "전환 방식 판단 불가",
        }.get(transition_type, "전환 방식 판단 불가")
    return "바로 다음 장면으로 전환"


async def _enrich_reference_template_director_comments_async(
    *,
    filming_guide: dict[str, Any],
    reference_template: dict[str, Any],
    visual_motion_analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scenes = [scene for scene in list(filming_guide.get("scenes") or []) if isinstance(scene, dict)]
    if not scenes:
        return filming_guide
    try:
        response = await llm_client.generate_json_structured_async(
            system_instruction=(
                "당신은 숏폼 레퍼런스 영상을 실제 촬영 가능한 가이드로 번역하는 촬영감독입니다. "
                "최종 자막과 나레이션은 절대 다시 쓰지 말고, 촬영자가 이해할 수 있는 코멘트만 작성합니다."
            ),
            prompt=_reference_template_director_comment_prompt(
                filming_guide=filming_guide,
                reference_template=reference_template,
                visual_motion_analysis=visual_motion_analysis,
            ),
            schema=_reference_template_director_comment_schema(),
            route="quality",
            model_name=settings.generation_guide_model_name,
            temperature=0.25,
            prompt_name="reference_template_director_comment_prompt",
        )
    except Exception:
        return filming_guide
    comments_by_scene = _reference_template_director_comments_by_scene(response)
    if not comments_by_scene:
        return filming_guide
    replacement_directives = _reference_template_replacement_directives(reference_template)
    enriched = dict(filming_guide)
    enriched["scenes"] = [
        _merge_reference_template_director_comment(scene, comments_by_scene)
        if isinstance(scene, dict)
        else scene
        for scene in list(filming_guide.get("scenes") or [])
    ]
    return _apply_replacement_directives_to_filming_guide(enriched, replacement_directives)


def _reference_template_director_comment_prompt(
    *,
    filming_guide: dict[str, Any],
    reference_template: dict[str, Any],
    visual_motion_analysis: dict[str, Any] | None = None,
) -> str:
    context_transform_rules = _reference_template_context_transform_rules(reference_template)
    context_rules_by_scene_number = _context_transform_rules_by_scene_number(
        reference_template,
        context_transform_rules,
    )
    payload = {
        "instruction": {
            "goal": "씬별 AI 촬영감독 코멘트를 작성합니다.",
            "source_of_content": "finalScript 기준으로 실제 찍을 대상/행동/감정을 해석합니다.",
            "reference_usage": "레퍼런스는 구도, 거리, 움직임, 컷 리듬, 자막 호흡만 참고합니다.",
            "do_not_copy": "원본 고유 소재 단어, 인물명, 관계명, 장소명, 가격, 메뉴, 제품명, 사건명을 촬영 지시에 재사용하지 않습니다.",
            "keep_unchanged": ["narration", "subtitle_text", "transition"],
            "write": ["shot_type", "director_note", "planning_rationale", "reference_mapping", "emotion_target"],
            "tone": "촬영감독이 촬영자에게 직접 말하듯 구체적이고 실행 가능한 한국어",
        },
        "slotValues": [
            {
                "label": _string_value(slot.get("label"), ""),
                "originalText": _string_value(slot.get("originalText"), ""),
                "value": _string_value(slot.get("value"), ""),
            }
            for slot in list(reference_template.get("slots") or [])
            if isinstance(slot, dict)
        ],
        "replacementDirectives": [
            {
                "originalText": directive["originalText"],
                "replacementText": directive["replacementText"],
            }
            for directive in _reference_template_replacement_directives(reference_template)
        ],
        "contextTransformRules": context_transform_rules,
        "visualMotionSignals": compact_visual_motion_beats(visual_motion_analysis),
        "scenes": [
            {
                "sceneNumber": scene.get("scene_number"),
                "role": scene.get("scene_role"),
                "timeRange": scene.get("time_range"),
                "subject": scene.get("subject"),
                "shotType": scene.get("shot_type"),
                "cameraAction": scene.get("camera_action"),
                "transition": scene.get("transition"),
                "mustShow": scene.get("must_show"),
                "finalScript": scene.get("narration") or scene.get("subtitle_text"),
                "narration": scene.get("narration"),
                "subtitleText": scene.get("subtitle_text"),
                "currentDirectorNote": scene.get("director_note"),
                "currentPlanningRationale": scene.get("planning_rationale"),
                "currentReferenceMapping": scene.get("reference_mapping"),
                "contextTransformRules": context_rules_by_scene_number.get(
                    _positive_int(scene.get("scene_number"), 0),
                    [],
                ),
            }
            for scene in list(filming_guide.get("scenes") or [])
            if isinstance(scene, dict)
        ],
    }
    return (
        "아래 JSON을 보고 scenes 배열만 JSON schema에 맞춰 반환하세요. "
        "shotType은 롱샷, 풀샷, 바스트샷, 클로즈업, 미디엄샷 같은 촬영 용어를 쓰지 말고 finalScript에서 무엇을 보여줘야 하는지 기준으로 한 문장 촬영 지시로 쓰세요. "
        "각 directorNote는 촬영 현장에서 줄 수 있는 표정, 시선, 손동작, 몸 방향, 리액션 타이밍, 감정 톤, 미세 행동을 중심으로 쓰세요. "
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


def _reference_template_director_comment_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "scenes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "sceneNumber": {"type": "integer"},
                        "shotType": {"type": "string"},
                        "directorNote": {"type": "string"},
                        "planningRationale": {"type": "string"},
                        "referenceMapping": {"type": "string"},
                        "emotionTarget": {"type": "string"},
                    },
                    "required": [
                        "sceneNumber",
                        "shotType",
                        "directorNote",
                        "planningRationale",
                        "referenceMapping",
                        "emotionTarget",
                    ],
                },
            }
        },
        "required": ["scenes"],
    }


def _reference_template_director_comments_by_scene(response: dict[str, Any]) -> dict[int, dict[str, str]]:
    result: dict[int, dict[str, str]] = {}
    for raw in list(response.get("scenes") or []):
        if not isinstance(raw, dict):
            continue
        scene_number = _positive_int(raw.get("sceneNumber") or raw.get("scene_number"), 0)
        if scene_number <= 0:
            continue
        result[scene_number] = {
            "shot_type": _string_value(raw.get("shotType") or raw.get("shot_type"), ""),
            "director_note": _string_value(raw.get("directorNote") or raw.get("director_note"), ""),
            "planning_rationale": _string_value(raw.get("planningRationale") or raw.get("planning_rationale"), ""),
            "reference_mapping": _string_value(raw.get("referenceMapping") or raw.get("reference_mapping"), ""),
            "emotion_target": _string_value(raw.get("emotionTarget") or raw.get("emotion_target"), ""),
        }
    return result


def _merge_reference_template_director_comment(
    scene: dict[str, Any],
    comments_by_scene: dict[int, dict[str, str]],
) -> dict[str, Any]:
    scene_number = _positive_int(scene.get("scene_number"), 0)
    comment = comments_by_scene.get(scene_number)
    if not comment:
        return scene
    updated = dict(scene)
    for key in ("shot_type", "director_note", "planning_rationale", "reference_mapping", "emotion_target"):
        value = _string_value(comment.get(key), "")
        if _contains_forbidden_shot_jargon(value):
            continue
        if value:
            updated[key] = value
    return updated


def _reference_template_director_note(*, visual_summary: str, subtitle: str, narration: str, transform_note: str = "") -> str:
    visual = visual_summary or "원본 레퍼런스와 같은 화면 구도"
    line = subtitle or narration
    subtitle_note = f"자막은 '{line}' 문장이 읽히도록 원본과 같은 위치와 호흡으로 고정합니다." if line else "자막은 원본과 같은 위치와 호흡으로 고정합니다."
    transform_sentence = f" {transform_note}." if transform_note else ""
    return (
        f"{visual}을 기준으로 피사체 배치와 컷 길이를 맞춥니다. "
        f"{transform_sentence}"
        f"{subtitle_note} "
        "새 장면을 추가하지 말고, 사용자 입력으로 치환된 소재만 화면 안에서 바꿔 촬영하세요."
    )


def _source_specific_terms_from_scene(scene: dict[str, Any], visual_reference: dict[str, Any], note: dict[str, Any]) -> list[str]:
    values: list[str] = []
    values.extend(
        _string_value(item, "")
        for item in list(visual_reference.get("avoidCopyingSpecifics") or visual_reference.get("avoid_copying_specifics") or [])
    )
    values.extend(
        _string_value(item, "")
        for item in list(note.get("sourceSpecificElements") or note.get("source_specific_elements") or [])
    )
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



def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, list):
        text = " ".join(_string_value(item, "") for item in value).strip()
        return text if text else fallback
    text = _unwrap_stringified_list(str(value).strip())
    return text if text else fallback


def _unwrap_stringified_list(text: str) -> str:
    if not (text.startswith("[") and text.endswith("]")):
        return text
    try:
        parsed = ast.literal_eval(text)
    except (SyntaxError, ValueError):
        return text
    if not isinstance(parsed, list):
        return text
    return " ".join(_string_value(item, "") for item in parsed).strip()
