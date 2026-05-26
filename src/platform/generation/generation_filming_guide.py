from __future__ import annotations

import logging
from typing import Any

from src.platform.generation.generation_duration import DEFAULT_GENERATION_MAX_DURATION_SEC

logger = logging.getLogger("BukaeWorker")


def build_filming_guide(
    *,
    context: dict[str, Any],
    validation_context: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
) -> dict[str, Any]:
    project_brief = dict(context.get("projectBrief") or {})
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    fact_sheet = dict(context.get("productFactSheet") or {})
    product_name = _string_value(fact_sheet.get("product_name"), "상품")
    target_duration_sec = _safe_int(
        fact_sheet.get("target_duration_sec"),
        default=DEFAULT_GENERATION_MAX_DURATION_SEC,
    )
    target_duration_min_sec = _safe_int(fact_sheet.get("target_duration_min_sec"), default=None)
    target_duration_max_sec = _safe_int(fact_sheet.get("target_duration_max_sec"), default=target_duration_sec)
    target_duration_range_label = _string_value(
        fact_sheet.get("target_duration_range_label"),
        f"{target_duration_sec}초 이내",
    )
    source_total_cuts = max(1, int(validation_context.get("total_cuts") or 6))
    total_cuts = (
        4
        if _is_product_promotion_context(context=context, strategy_context=strategy_context)
        else source_total_cuts
    )
    cps = max(0.1, float(validation_context.get("cps") or 4.5))
    silence_ratio = min(0.95, max(0.0, float(validation_context.get("silence_ratio") or 0.15)))
    face_appears_in_video = bool(validation_context.get("face_appears_in_video"))
    silent_scene_count = max(0, round(total_cuts * silence_ratio))
    benchmark_scenes = list(benchmark_breakdown.get("scenes") or [])
    hook_direction = _string_value(
        project_brief.get("hook_direction"),
        benchmark_profile.get("hook_summary") or "문제 제기형",
    )
    core_message = _string_value(
        project_brief.get("core_message"),
        strategy_context.get("core_message_hint") or f"{product_name} 핵심 메시지",
    )
    cta_direction = _string_value(
        strategy_context.get("cta"),
        project_brief.get("cta_direction") or "상세페이지 클릭 유도",
    )
    storyboard_plan = list(project_brief.get("storyboard_rewrite_plan") or [])
    reference_transfer = dict(strategy_context.get("reference_transfer") or {})
    structure_transfer_events = _build_structure_transfer_events(reference_transfer)
    filming_guide_blueprint = dict(project_brief.get("filming_guide_blueprint") or {})
    script_blueprint = dict(project_brief.get("script_blueprint") or {})
    message_ladder = dict(script_blueprint.get("message_ladder") or {})
    retention_devices = _normalize_string_list(filming_guide_blueprint.get("retention_devices"))
    performance_notes = _normalize_string_list(filming_guide_blueprint.get("performance_notes"))
    subtitle_keywords = _normalize_string_list(script_blueprint.get("subtitle_keywords"))
    proof_bridge_lines = _normalize_string_list(script_blueprint.get("proof_bridge_lines"))
    cta_close_variants = _normalize_string_list(script_blueprint.get("cta_close_variants"))
    tone_anchors = _normalize_string_list(script_blueprint.get("tone_anchors"))
    execution_guardrails = _normalize_string_list(
        filming_guide_blueprint.get("execution_guardrails")
        or script_blueprint.get("execution_guardrails")
    )
    scene_emphasis = dict(filming_guide_blueprint.get("scene_emphasis") or {})
    execution_contract = list(
        filming_guide_blueprint.get("execution_contract")
        or script_blueprint.get("execution_contract")
        or []
    )

    scenes = []
    if structure_transfer_events:
        logger.info(
            "[GenerationGuide] structure transfer scene count selected: reference_scenes=%s "
            "silent_gap_beats=%s total_events=%s target_duration_sec=%s",
            len(list(reference_transfer.get("reference_timeline") or [])),
            len(list(reference_transfer.get("silent_gap_beats") or [])),
            len(structure_transfer_events),
            target_duration_sec,
        )
    elif storyboard_plan:
        script_outline = list(script_blueprint.get("beat_script_outline") or [])
        logger.info(
            "[GenerationGuide] storyboard scene count selected: benchmark_total_cuts=%s "
            "storyboard_count=%s script_outline_count=%s target_duration_sec=%s",
            source_total_cuts,
            len(storyboard_plan),
            len(script_outline),
            target_duration_sec,
        )
    beat_count = (
        len(structure_transfer_events)
        if structure_transfer_events
        else len(storyboard_plan)
        if storyboard_plan
        else total_cuts
    )
    durations = _build_scene_durations(max(1, beat_count), target_duration_sec)
    if structure_transfer_events:
        for index, duration_sec in enumerate(durations, start=1):
            event = structure_transfer_events[index - 1] if index - 1 < len(structure_transfer_events) else {}
            role = _string_value(event.get("role"), _scene_role(index=index, total=beat_count))
            is_gap = role == "silent_gap"
            reference_scene = dict(event.get("reference_scene") or {})
            narration = (
                ""
                if is_gap and _silent_gap_prefers_no_voice(strategy_context)
                else _structure_transfer_narration(
                    role=role,
                    product_name=product_name,
                    core_message=core_message,
                    cta_direction=cta_direction,
                    fact_sheet=fact_sheet,
                    reference_event=event,
                )
            )
            scenes.append(
                {
                    "scene_number": index,
                    "beat_id": _string_value(event.get("beat_id"), f"reference_scene_{index}"),
                    "scene_role": role,
                    "role_purpose": _scene_role_purpose(role),
                    "time_range": _format_time_range(sum(durations[: index - 1]), sum(durations[:index])),
                    "duration_sec": duration_sec,
                    "shot_type": "무음 전환 컷" if is_gap else _scene_shot_type(role, benchmark_dna),
                    "camera_action": "고정샷으로 호흡 유지" if is_gap else _scene_camera_action(role, benchmark_dna),
                    "subject": _structure_transfer_subject(
                        role=role,
                        product_name=product_name,
                        core_message=core_message,
                        reference_event=event,
                        fact_sheet=fact_sheet,
                    ),
                    "narration": narration,
                    "subtitle_text": _structure_transfer_subtitle(
                        role=role,
                        product_name=product_name,
                        core_message=core_message,
                        fact_sheet=fact_sheet,
                        reference_event=event,
                    ),
                    "transition": "silent_hold" if is_gap else "hard_cut" if role != "cta" else "hold",
                    "reference_dimensions": ["silent_gap"] if is_gap else [role if role != "problem" else "story"],
                    "proof_insertion": _first_list_item(fact_sheet.get("proof_points")) if role == "proof" else "",
                    "must_show": _structure_transfer_must_show(
                        role=role,
                        product_name=product_name,
                        reference_event=event,
                        fact_sheet=fact_sheet,
                    ),
                    "must_say": [] if is_gap and not narration else _normalize_string_list([narration]),
                    "emotion_target": "호흡과 기대감" if is_gap else _default_scene_emotion(role),
                    "retention_trigger": "무음 전환 호흡" if is_gap else _default_scene_retention(role),
                    "proof_requirement": _first_list_item(fact_sheet.get("proof_points")) if role == "proof" else "",
                    "forbidden_moves": _structure_transfer_forbidden_moves(is_gap=is_gap),
                    "line_budget_chars": _default_scene_line_budget(role, field_name="narration"),
                    "subtitle_budget_chars": _default_scene_line_budget(role, field_name="subtitle"),
                    "scene_emphasis": _scene_emphasis_for_role(role, scene_emphasis, retention_devices),
                    "planning_rationale": _structure_transfer_rationale(event, product_name=product_name),
                    "reference_mapping": _structure_transfer_reference_mapping(event),
                    "director_note": _structure_transfer_director_note(
                        role=role,
                        reference_scene=reference_scene,
                        strategy_context=strategy_context,
                        cps=cps,
                    ),
                }
            )
    elif storyboard_plan:
        for index, duration_sec in enumerate(durations, start=1):
            beat = storyboard_plan[index - 1] if index - 1 < len(storyboard_plan) else {}
            beat_id = _string_value(beat.get("beat_id"), f"beat_{index}")
            role = _storyboard_scene_role(beat=beat, beat_id=beat_id, index=index, total=beat_count)
            reference_scene = benchmark_scenes[index - 1] if index - 1 < len(benchmark_scenes) else {}
            script_item = script_outline[index - 1] if index - 1 < len(script_outline) else {}
            narration = _string_value(
                script_item.get("spoken_intent"),
                _string_value(beat.get("spoken_intent"), core_message),
            )
            subtitle_text = _string_value(
                script_item.get("subtitle_intent"),
                _string_value(beat.get("subtitle_intent"), core_message),
            )
            scenes.append(
                {
                    "scene_number": index,
                    "beat_id": beat_id,
                    "scene_role": role,
                    "role_purpose": _scene_role_purpose(role),
                    "time_range": _format_time_range(sum(durations[: index - 1]), sum(durations[:index])),
                    "duration_sec": duration_sec,
                    "shot_type": _scene_shot_type(role, benchmark_dna),
                    "camera_action": _scene_camera_action(role, benchmark_dna),
                    "subject": _string_value(
                        beat.get("visual_intent"),
                        _scene_subject(role, product_name, face_appears_in_video),
                    ),
                    "narration": narration,
                    "subtitle_text": subtitle_text,
                    "transition": _string_value(beat.get("transition_rule"), "hard_cut" if role != "cta" else "hold"),
                    "reference_dimensions": list(beat.get("reference_dimensions") or []),
                    "proof_insertion": _string_value(beat.get("proof_insertion"), ""),
                    "must_show": _normalize_string_list(beat.get("must_show")),
                    "must_say": _normalize_string_list(beat.get("must_say")),
                    "emotion_target": _string_value(beat.get("emotion_target"), ""),
                    "retention_trigger": _string_value(beat.get("retention_trigger"), ""),
                    "proof_requirement": _string_value(beat.get("proof_requirement"), ""),
                    "forbidden_moves": _normalize_string_list(beat.get("forbidden_moves")),
                    "line_budget_chars": _safe_int(beat.get("line_budget_chars"), default=None),
                    "subtitle_budget_chars": _safe_int(beat.get("subtitle_budget_chars"), default=None),
                    "scene_emphasis": _scene_emphasis_for_role(role, scene_emphasis, retention_devices),
                    "planning_rationale": _string_value(
                        beat.get("planning_rationale"),
                        _scene_planning_rationale(role=role, strategy_context=strategy_context),
                    ),
                    "reference_mapping": _string_value(
                        beat.get("reference_mapping"),
                        _scene_reference_mapping(role=role, benchmark_profile=benchmark_profile),
                    ),
                    "director_note": _string_value(
                        beat.get("beat_goal"),
                        _scene_director_note(
                            role=role,
                            hook_direction=hook_direction,
                            reference_scene=reference_scene,
                            strategy_context=strategy_context,
                            face_appears_in_video=face_appears_in_video,
                            cps=cps,
                        ),
                    ),
                }
            )
    else:
        for index, duration_sec in enumerate(durations, start=1):
            role = _scene_role(index=index, total=total_cuts)
            reference_scene = benchmark_scenes[index - 1] if index - 1 < len(benchmark_scenes) else {}
            narration = _build_scene_narration(
                role=role,
                index=index,
                total=total_cuts,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                silent=index > total_cuts - silent_scene_count,
            )
            subtitle_text = _build_scene_subtitle(
                role=role,
                product_name=product_name,
                core_message=core_message,
                fact_sheet=fact_sheet,
                silent=not narration,
            )
            scenes.append(
                {
                    "scene_number": index,
                    "beat_id": f"beat_{index}_{role}",
                    "scene_role": role,
                    "role_purpose": _scene_role_purpose(role),
                    "time_range": _format_time_range(sum(durations[: index - 1]), sum(durations[:index])),
                    "duration_sec": duration_sec,
                    "shot_type": _scene_shot_type(role, benchmark_dna),
                    "camera_action": _scene_camera_action(role, benchmark_dna),
                    "subject": _scene_subject(role, product_name, face_appears_in_video),
                    "narration": narration,
                    "subtitle_text": subtitle_text,
                    "transition": "hard_cut" if role != "cta" else "hold",
                    "reference_dimensions": [role] if role in {"hook", "proof", "cta"} else [],
                    "proof_insertion": _first_list_item(fact_sheet.get("proof_points")) if role == "proof" else "",
                    "must_show": _build_default_scene_must_show(role, product_name, fact_sheet),
                    "must_say": _build_default_scene_must_say(
                        role,
                        hook_direction,
                        core_message,
                        cta_direction,
                        fact_sheet,
                    ),
                    "emotion_target": _default_scene_emotion(role),
                    "retention_trigger": _default_scene_retention(role),
                    "proof_requirement": _first_list_item(fact_sheet.get("proof_points")) if role == "proof" else "",
                    "forbidden_moves": _default_scene_forbidden_moves(role),
                    "line_budget_chars": _default_scene_line_budget(role, field_name="narration"),
                    "subtitle_budget_chars": _default_scene_line_budget(role, field_name="subtitle"),
                    "scene_emphasis": _scene_emphasis_for_role(role, scene_emphasis, retention_devices),
                    "planning_rationale": _scene_planning_rationale(role=role, strategy_context=strategy_context),
                    "reference_mapping": _scene_reference_mapping(role=role, benchmark_profile=benchmark_profile),
                    "director_note": _scene_director_note(
                        role=role,
                        hook_direction=hook_direction,
                        reference_scene=reference_scene,
                        strategy_context=strategy_context,
                        face_appears_in_video=face_appears_in_video,
                        cps=cps,
                    ),
                }
            )
    if structure_transfer_events:
        _polish_structure_transfer_scene_contract(
            scenes=scenes,
            product_name=product_name,
            core_message=core_message,
            cta_direction=cta_direction,
            fact_sheet=fact_sheet,
            strategy_context=strategy_context,
            benchmark_profile=benchmark_profile,
        )
    elif _is_product_promotion_context(context=context, strategy_context=strategy_context):
        _ensure_product_promo_scene_role_coverage(scenes)
        _polish_product_promo_scene_contract(
            scenes=scenes,
            product_name=product_name,
            core_message=core_message,
            cta_direction=cta_direction,
            fact_sheet=fact_sheet,
            strategy_context=strategy_context,
            benchmark_profile=benchmark_profile,
        )
    else:
        _ensure_product_promo_scene_role_coverage(scenes)

    subtitle_density = _string_value(benchmark_profile.get("subtitle_density"), "medium")
    dominant_zone = _string_value(
        (
            ((context.get("analysisRawPayload") or {}).get("skeleton_data", {}) or {})
            .get("text_rhythm_metrics", {})
            .get("dominant_text_zone")
        ),
        "bottom",
    )
    subtitle_zone = {
        "top": "상단 안전영역 중심",
        "mid": "중앙 텍스트 포인트 최소 사용",
        "bottom": "하단 안전영역 중심",
    }.get(dominant_zone, "하단 안전영역 중심")

    return {
        "meta": {
            "target_duration_sec": target_duration_sec,
            "target_duration_min_sec": target_duration_min_sec,
            "target_duration_max_sec": target_duration_max_sec,
            "target_duration_range_label": target_duration_range_label,
            "aspect_ratio": "9:16",
            "narration_type": "직접녹음" if face_appears_in_video else "AI_TTS",
        },
        "hook_strategy": hook_direction,
        "viral_point": _string_value(
            strategy_context.get("analysis_headline"),
            benchmark_profile.get("profile_summary") or "첫 3초 리듬 유지",
        ),
        "benchmark_rationale": (
            f"레퍼런스 총 {source_total_cuts}컷의 리듬과 목표 CPS {cps:.2f}, 침묵 비율 {silence_ratio:.2f}를 참고하되 "
            f"희망 길이 {target_duration_range_label}에 맞춰 {beat_count}개 씬으로 재구성합니다. "
            f"{_string_value(benchmark_profile.get('edit_pace'), 'medium')} 템포를 재현합니다."
        ),
        "production_specs": {
            "target_cps": round(cps, 2),
            "target_silence_ratio": round(silence_ratio, 3),
            "recommended_cut_count": max(1, beat_count),
            "person_appears": face_appears_in_video,
        },
        "camera_guide": {
            "primary_angle": _string_value(
                filming_guide_blueprint.get("face_exposure"),
                "인물 중심 미디엄 샷" if face_appears_in_video else "제품/손 클로즈업 중심",
            ),
            "movement": _string_value(filming_guide_blueprint.get("camera_energy"), "빠른 하드컷과 짧은 슬라이드 무빙"),
            "face_instruction": (
                "벤치마크처럼 얼굴 반응 컷을 적절히 배치합니다."
                if face_appears_in_video
                else "얼굴/인물/표정 노출은 절대 금지하고 제품, 손, 텍스트만 사용합니다."
            ),
        },
        "layout_guide": {
            "subtitle_zone": subtitle_zone,
            "text_density": _string_value(
                filming_guide_blueprint.get("subtitle_system"),
                f"{subtitle_density} 밀도 기준으로 한 컷당 1문장 이내 유지",
            ),
        },
        "differentiation": {
            "inspired_from_reference": _string_value(
                benchmark_profile.get("profile_summary"),
                "벤치마크의 리듬과 구조",
            ),
            "unique_to_creator": _string_value(
                project_brief.get("tone_direction"),
                "현재 상품의 핵심 문제와 혜택을 기준으로 새로 작성",
            ),
            "target_audience": _string_value(
                project_brief.get("target_audience"),
                strategy_context.get("target_audience_hint") or "핵심 타겟 시청자",
            ),
            "core_message": core_message,
            "cta": cta_direction,
        },
        "delivery_strategy": {
            "visual_motif": _string_value(filming_guide_blueprint.get("visual_motif"), ""),
            "transition_motif": _string_value(filming_guide_blueprint.get("transition_motif"), ""),
            "retention_devices": retention_devices,
            "performance_notes": performance_notes,
            "scene_emphasis": scene_emphasis,
            "message_ladder": message_ladder,
            "subtitle_keywords": subtitle_keywords,
            "proof_bridge_lines": proof_bridge_lines,
            "cta_close_variants": cta_close_variants,
            "tone_anchors": tone_anchors,
            "execution_guardrails": execution_guardrails,
            "execution_contract": execution_contract,
        },
        "planning_blueprint": {
            "storyboard_rewrite_plan": storyboard_plan,
            "filming_guide_blueprint": filming_guide_blueprint,
            "script_blueprint": script_blueprint,
        },
        "scenes": scenes,
    }


def _build_scene_durations(total_cuts: int, target_duration_sec: int) -> list[float]:
    base = round(target_duration_sec / max(total_cuts, 1), 2)
    durations = [base for _ in range(total_cuts)]
    current_total = round(sum(durations), 2)
    durations[-1] = round(durations[-1] + (target_duration_sec - current_total), 2)
    return durations


def _is_product_promotion_context(*, context: dict[str, Any], strategy_context: dict[str, Any]) -> bool:
    category = _string_value(context.get("category"), "")
    video_type = _string_value(strategy_context.get("video_type"), "")
    return category == "PRODUCT_PROMOTION" or video_type == "상품홍보"


def _scene_role(*, index: int, total: int) -> str:
    if index == 1:
        return "hook"
    if index >= total:
        return "cta"
    if index <= max(2, total // 3):
        return "problem"
    if index <= max(3, (total * 2) // 3):
        return "demo"
    return "proof"


def _build_structure_transfer_events(reference_transfer: dict[str, Any]) -> list[dict[str, Any]]:
    if str(reference_transfer.get("reference_usage_mode") or "").strip() != "structure_transfer":
        return []
    timeline = [scene for scene in list(reference_transfer.get("reference_timeline") or []) if isinstance(scene, dict)]
    if not timeline:
        return []
    gaps = [gap for gap in list(reference_transfer.get("silent_gap_beats") or []) if isinstance(gap, dict)]
    gaps_by_scene: dict[int, list[dict[str, Any]]] = {}
    for gap in gaps:
        scene_number = _safe_int(gap.get("from_scene_number"), default=None)
        if scene_number is None:
            continue
        gaps_by_scene.setdefault(scene_number, []).append(gap)
    events: list[dict[str, Any]] = []
    for index, scene in enumerate(timeline, start=1):
        scene_number = _safe_int(scene.get("scene_number"), default=index) or index
        role = _normalize_scene_role(scene.get("role")) or _scene_role(index=index, total=len(timeline))
        events.append(
            {
                "type": "reference_scene",
                "beat_id": f"reference_scene_{scene_number}",
                "role": role,
                "reference_scene": scene,
            }
        )
        for gap in gaps_by_scene.get(scene_number, []):
            events.append(
                {
                    "type": "silent_gap",
                    "beat_id": str(gap.get("beat_id") or f"silent_gap_after_scene_{scene_number}"),
                    "role": "silent_gap",
                    "silent_gap": gap,
                }
            )
    return events[:16]


def _silent_gap_prefers_no_voice(strategy_context: dict[str, Any]) -> bool:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    strategy = _string_value(filled_slots.get("silent_gap_strategy"), "")
    return "멘트" not in strategy and "나레이션" not in strategy and "voiceover" not in strategy.lower()


def _structure_transfer_subject(
    *,
    role: str,
    product_name: str,
    core_message: str,
    reference_event: dict[str, Any],
    fact_sheet: dict[str, Any],
) -> str:
    if role == "silent_gap":
        return f"{product_name} 화면만 남기는 무음 전환 호흡"
    reference_scene = dict(reference_event.get("reference_scene") or {})
    visual = _string_value(reference_scene.get("visual_summary"), "")
    scene_function = _string_value(reference_scene.get("scene_function"), "")
    base = visual or scene_function or _product_promo_scene_subject(
        role=role,
        product_name=product_name,
        core_message=core_message,
        cta_direction=_string_value(fact_sheet.get("cta_goal"), "CTA"),
        fact_sheet=fact_sheet,
        strategy_context={},
    )
    return f"{product_name} 맥락으로 변환한 {base}"


def _structure_transfer_narration(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    reference_event: dict[str, Any],
) -> str:
    if role == "silent_gap":
        return ""
    reference_scene = dict(reference_event.get("reference_scene") or {})
    spoken = _string_value(reference_scene.get("spoken_transcript"), "")
    if role == "cta":
        return f"마지막은 {cta_direction}로 이어가세요."
    if spoken:
        return _budget_scene_text(
            f"{product_name}에서는 {core_message or spoken}",
            _default_scene_line_budget(role, field_name="narration"),
        )
    return _build_scene_narration(
        role=role,
        index=1,
        total=4,
        product_name=product_name,
        core_message=core_message,
        cta_direction=cta_direction,
        fact_sheet=fact_sheet,
        silent=False,
    )


def _structure_transfer_subtitle(
    *,
    role: str,
    product_name: str,
    core_message: str,
    fact_sheet: dict[str, Any],
    reference_event: dict[str, Any],
) -> str:
    if role == "silent_gap":
        return ""
    reference_scene = dict(reference_event.get("reference_scene") or {})
    text = _string_value(reference_scene.get("on_screen_text") or reference_scene.get("display_script"), "")
    if text:
        return _budget_scene_text(text, _default_scene_line_budget(role, field_name="subtitle"))
    return _build_scene_subtitle(
        role=role,
        product_name=product_name,
        core_message=core_message,
        fact_sheet=fact_sheet,
        silent=False,
    )


def _structure_transfer_must_show(
    *,
    role: str,
    product_name: str,
    reference_event: dict[str, Any],
    fact_sheet: dict[str, Any],
) -> list[str]:
    if role == "silent_gap":
        return [f"{product_name} 화면 호흡", "나레이션 없는 전환"]
    reference_scene = dict(reference_event.get("reference_scene") or {})
    return _normalize_string_list(
        [
            product_name,
            reference_scene.get("scene_function"),
            reference_scene.get("visual_summary"),
            *_build_default_scene_must_show(role, product_name, fact_sheet),
        ]
    )[:4]


def _structure_transfer_forbidden_moves(*, is_gap: bool) -> list[str]:
    if is_gap:
        return ["무음 구간에 긴 나레이션 추가 금지", "앞뒤 reference scene 병합 금지"]
    return ["레퍼런스 문구 복제 금지", "앞뒤 reference scene 병합 금지"]


def _structure_transfer_rationale(event: dict[str, Any], *, product_name: str) -> str:
    if event.get("type") == "silent_gap":
        gap = dict(event.get("silent_gap") or {})
        return (
            f"레퍼런스의 {gap.get('from')}~{gap.get('to')} 무음 전환을 {product_name} 영상에서도 "
            "호흡 beat로 보존합니다."
        )
    scene = dict(event.get("reference_scene") or {})
    return (
        f"레퍼런스 scene {scene.get('scene_number')}의 '{scene.get('scene_function') or scene.get('role')}' 기능을 "
        f"{product_name} 맥락으로 전이합니다."
    )


def _structure_transfer_reference_mapping(event: dict[str, Any]) -> str:
    if event.get("type") == "silent_gap":
        gap = dict(event.get("silent_gap") or {})
        return f"reference silent gap {gap.get('from_scene_number')}->{gap.get('to_scene_number')} preserved"
    scene = dict(event.get("reference_scene") or {})
    return (
        f"reference scene {scene.get('scene_number')} "
        f"({scene.get('time_range')}, {scene.get('scene_function') or scene.get('role')}) mapped to user subject"
    )


def _structure_transfer_director_note(
    *,
    role: str,
    reference_scene: dict[str, Any],
    strategy_context: dict[str, Any],
    cps: float,
) -> str:
    if role == "silent_gap":
        strategy = _string_value(dict(strategy_context.get("filled_slots") or {}).get("silent_gap_strategy"), "")
        return f"나레이션을 비우고 화면 전환, 손동작, 효과음만으로 호흡을 만듭니다. 전략: {strategy or '무음 유지'}"
    visual = _string_value(reference_scene.get("visual_summary"), "")
    function = _string_value(reference_scene.get("scene_function"), "")
    return f"레퍼런스의 '{function or visual}' 기능을 유지하되 상품/촬영 소재는 새로 찍습니다. 목표 CPS {cps:.1f}."


def _polish_structure_transfer_scene_contract(
    *,
    scenes: list[dict[str, Any]],
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_profile: dict[str, Any],
) -> None:
    for index, scene in enumerate(scenes):
        role = _string_value(scene.get("scene_role"), "")
        if role == "silent_gap":
            scene["role_purpose"] = _scene_role_purpose(role)
            if _silent_gap_prefers_no_voice(strategy_context):
                scene["narration"] = ""
                scene["must_say"] = []
            continue
        if index == 0:
            scene["scene_role"] = "hook"
        elif index == len(scenes) - 1:
            scene["scene_role"] = "cta"
        role = _string_value(scene.get("scene_role"), "")
        scene.setdefault("role_purpose", _scene_role_purpose(role))
        scene.setdefault("planning_rationale", _scene_planning_rationale(role=role, strategy_context=strategy_context))
        scene.setdefault("reference_mapping", _scene_reference_mapping(role=role, benchmark_profile=benchmark_profile))
        if not _string_value(scene.get("subject"), ""):
            scene["subject"] = _product_promo_scene_subject(
                role=role,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                strategy_context=strategy_context,
            )


_SCENE_ROLE_ALIASES = {
    "hook": "hook",
    "opening": "hook",
    "problem": "problem",
    "context": "problem",
    "context_problem": "problem",
    "pain": "problem",
    "proof": "proof",
    "proof_story": "proof",
    "story": "proof",
    "demo": "demo",
    "demonstration": "demo",
    "evidence": "proof",
    "solution": "demo",
    "benefit": "demo",
    "payoff": "cta",
    "cta": "cta",
    "closing": "cta",
    "close": "cta",
    "conversion": "cta",
    "silent_gap": "silent_gap",
}


def _storyboard_scene_role(*, beat: dict[str, Any], beat_id: str, index: int, total: int) -> str:
    for key in ("scene_role", "role", "beat_role"):
        role = _normalize_scene_role(beat.get(key))
        if role:
            return role
    role = _normalize_scene_role(beat_id)
    if role:
        return role
    return _scene_role(index=index, total=total)


def _normalize_scene_role(value: Any) -> str:
    normalized = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not normalized:
        return ""
    if normalized in _SCENE_ROLE_ALIASES:
        return _SCENE_ROLE_ALIASES[normalized]
    for token in reversed([part for part in normalized.split("_") if part]):
        if token in _SCENE_ROLE_ALIASES:
            return _SCENE_ROLE_ALIASES[token]
    return ""


def _ensure_product_promo_scene_role_coverage(scenes: list[dict[str, Any]]) -> None:
    if len(scenes) < 2:
        return

    total = len(scenes)
    for index, scene in enumerate(scenes):
        role = _product_promo_role_for_scene(index=index, total=total, current_role=scene.get("scene_role"))
        scene["scene_role"] = role
        scene["role_purpose"] = _scene_role_purpose(role)


def _product_promo_role_for_scene(*, index: int, total: int, current_role: Any) -> str:
    if index == 0:
        return "hook"
    if index == total - 1:
        return "cta"
    if total == 3:
        return "proof"
    if index == 1:
        return "problem"
    if index == total - 2:
        return "proof"
    normalized = _normalize_scene_role(current_role)
    return normalized if normalized and normalized not in {"hook", "cta"} else _scene_role(index=index + 1, total=total)


def _polish_product_promo_scene_contract(
    *,
    scenes: list[dict[str, Any]],
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
    benchmark_profile: dict[str, Any],
) -> None:
    seen_subjects: set[str] = set()
    total = len(scenes)
    for index, scene in enumerate(scenes):
        role = _product_promo_role_for_scene(index=index, total=total, current_role=scene.get("scene_role"))
        scene["scene_role"] = role
        scene["role_purpose"] = _scene_role_purpose(role)
        scene["reference_dimensions"] = [role if role != "problem" else "story"]
        scene["planning_rationale"] = _scene_planning_rationale(role=role, strategy_context=strategy_context)
        scene["reference_mapping"] = _scene_reference_mapping(role=role, benchmark_profile=benchmark_profile)
        subject = _string_value(scene.get("subject"), "")
        if not subject or subject in seen_subjects:
            scene["subject"] = _product_promo_scene_subject(
                role=role,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                strategy_context=strategy_context,
            )
        seen_subjects.add(_string_value(scene.get("subject"), ""))
        scene["must_show"] = _product_promo_scene_must_show(
            role=role,
            product_name=product_name,
            core_message=core_message,
            cta_direction=cta_direction,
            fact_sheet=fact_sheet,
            strategy_context=strategy_context,
        )
        scene["must_say"] = _product_promo_scene_must_say(
            role=role,
            product_name=product_name,
            core_message=core_message,
            cta_direction=cta_direction,
            fact_sheet=fact_sheet,
            strategy_context=strategy_context,
        )
        if role != "proof":
            scene["proof_insertion"] = ""
            scene["proof_requirement"] = ""
        narration = _string_value(scene.get("narration"), "")
        subtitle = _string_value(scene.get("subtitle_text"), "")
        if not narration:
            scene["narration"] = _product_promo_scene_narration(
                role=role,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                strategy_context=strategy_context,
            )
            narration = _string_value(scene.get("narration"), "")
        if not subtitle:
            scene["subtitle_text"] = _product_promo_scene_subtitle(
                role=role,
                product_name=product_name,
                core_message=core_message,
                cta_direction=cta_direction,
                fact_sheet=fact_sheet,
                strategy_context=strategy_context,
            )
            subtitle = _string_value(scene.get("subtitle_text"), "")
        if narration and subtitle and narration == subtitle:
            scene["subtitle_text"] = _build_scene_subtitle(
                role=role,
                product_name=product_name,
                core_message=core_message,
                fact_sheet=fact_sheet,
                silent=False,
            )
        line_budget = _default_scene_line_budget(role, field_name="narration")
        subtitle_budget = _default_scene_line_budget(role, field_name="subtitle")
        scene["line_budget_chars"] = line_budget
        scene["subtitle_budget_chars"] = subtitle_budget
        scene["narration"] = _budget_scene_text(scene.get("narration"), line_budget)
        scene["subtitle_text"] = _budget_scene_text(scene.get("subtitle_text"), subtitle_budget)
        scene["must_say"] = [
            _string_value(scene.get("subtitle_text"), _string_value(scene.get("narration"), ""))
        ]


def _product_promo_scene_subject(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> str:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(
        filled_slots.get("hook_point") or fact_sheet.get("core_problem"),
        "초반에 보여줄 문제/변화",
    )
    story_direction = _string_value(filled_slots.get("story_direction"), "문제 제기 후 해결")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        "실제 사용 장면",
    )
    if role == "hook":
        return f"{hook_point}가 한눈에 보이는 첫 화면 클로즈업"
    if role == "problem":
        return f"{product_name}을 기존 방식으로 소비할 때의 아쉬움과 {story_direction} 전환 장면"
    if role == "proof":
        return f"{proof_source}를 직접 보여주는 근거/시연 클로즈업"
    if role == "cta":
        return f"{cta_direction} 행동을 남기는 마지막 화면과 저장/공유 유도 자막"
    return core_message or f"{product_name} 상품홍보 장면"


def _product_promo_scene_narration(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> str:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(
        filled_slots.get("hook_point") or fact_sheet.get("core_problem"),
        "이 문제",
    )
    story_direction = _string_value(filled_slots.get("story_direction"), "문제 제기 후 해결")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        "실제 장면",
    )
    if role == "hook":
        return f"{hook_point}, 그냥 넘기면 손해입니다."
    if role == "problem":
        return f"매번 비슷하게 끝났다면, 이번에는 {story_direction} 흐름으로 보세요."
    if role == "proof":
        return f"핵심은 {core_message or product_name}. {proof_source}로 바로 보여줍니다."
    if role == "cta":
        return f"따라 해보고 싶다면 {cta_direction}."
    return core_message or product_name


def _product_promo_scene_subtitle(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> str:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(
        filled_slots.get("hook_point") or fact_sheet.get("core_problem"),
        "이 문제 아직 그대로?",
    )
    story_direction = _string_value(filled_slots.get("story_direction"), "문제 제기 후 해결")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        core_message,
    )
    if role == "hook":
        return hook_point
    if role == "problem":
        return story_direction
    if role == "proof":
        return proof_source or core_message or product_name
    if role == "cta":
        return cta_direction
    return core_message or product_name


def _product_promo_scene_must_show(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> list[str]:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(filled_slots.get("hook_point") or fact_sheet.get("core_problem"), "초반 문제")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        "실제 사용 장면",
    )
    if role == "hook":
        return [_budget_scene_text(hook_point, 18)]
    if role == "problem":
        return [_budget_scene_text(product_name, 18)]
    if role == "proof":
        return [_budget_scene_text(proof_source, 18)]
    if role == "cta":
        return [_budget_scene_text(cta_direction, 18)]
    return [_budget_scene_text(core_message or product_name, 18)]


def _product_promo_scene_must_say(
    *,
    role: str,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    strategy_context: dict[str, Any],
) -> list[str]:
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(filled_slots.get("hook_point") or fact_sheet.get("core_problem"), "초반 문제")
    story_direction = _string_value(filled_slots.get("story_direction"), "문제 제기 후 해결")
    proof_source = _string_value(
        filled_slots.get("proof_source") or _first_list_item(fact_sheet.get("proof_points")),
        core_message or product_name,
    )
    if role == "hook":
        return [_budget_scene_text(hook_point, _default_scene_line_budget(role, field_name="subtitle"))]
    if role == "problem":
        return [_budget_scene_text(story_direction, _default_scene_line_budget(role, field_name="narration"))]
    if role == "proof":
        return [
            _budget_scene_text(
                proof_source or core_message,
                _default_scene_line_budget(role, field_name="subtitle"),
            )
        ]
    if role == "cta":
        return [_budget_scene_text(cta_direction, _default_scene_line_budget(role, field_name="subtitle"))]
    return [_budget_scene_text(core_message or product_name, 18)]


def _budget_scene_text(value: Any, budget: int) -> str:
    text = _string_value(value, "")
    if not text or budget <= 0 or len(text) <= budget:
        return text
    for separator in (" / ", ". ", " - ", " 그리고 ", " 하지만 "):
        if separator in text:
            candidate = text.split(separator, 1)[0].strip()
            if candidate and len(candidate) <= budget:
                return candidate
    if budget <= 1:
        return text[:budget]
    return text[: budget - 1].rstrip() + "…"


def _scene_role_purpose(role: str) -> str:
    role = str(role or "").strip()
    if role == "silent_gap":
        return "레퍼런스의 말 없는 전환 호흡과 시선 유지"
    if role == "hook":
        return "초반 이탈 방지와 가장 강한 포인트 제시"
    if role in {"problem", "context", "context_problem"}:
        return "상황 설명, 문제 제기, 공감 유도"
    if role in {"demo", "proof", "story", "proof_story"}:
        return "과정, 근거, 변화, 제품 장점 제시"
    if role in {"cta", "closing", "cta_closing"}:
        return "댓글, 팔로우, 구매, 저장 등 행동 유도와 메시지 마무리"
    return "레퍼런스 구조를 상품홍보 흐름에 맞게 연결"


def _scene_planning_rationale(*, role: str, strategy_context: dict[str, Any]) -> str:
    product_facts = dict(strategy_context.get("product_facts") or {})
    product_name = _string_value(product_facts.get("product_name"), "제품")
    filled_slots = dict(strategy_context.get("filled_slots") or {})
    hook_point = _string_value(filled_slots.get("hook_point") or product_facts.get("core_problem"), "")
    story_direction = _string_value(filled_slots.get("story_direction"), "")
    core_message = _string_value(filled_slots.get("core_message") or product_facts.get("summary"), "")
    cta_goal = _string_value(filled_slots.get("cta_goal") or product_facts.get("cta_goal"), "")
    if role == "hook":
        return f"레퍼런스의 초반 정지 구조를 적용해 {product_name}의 첫 장면에 '{hook_point or '가장 강한 문제/변화'}'를 배치합니다."
    if role in {"problem", "context", "context_problem"}:
        return f"사용자 입력의 문제 맥락을 '{story_direction or '문제 제기 후 해결'}' 흐름으로 풀어 제품 사용 이유를 만듭니다."
    if role in {"demo", "proof", "story", "proof_story"}:
        return f"'{core_message or '핵심 메시지'}'가 주장으로 끝나지 않도록 실제 사용 장면이나 근거 컷으로 신뢰를 만듭니다."
    if role in {"cta", "closing", "cta_closing"}:
        return f"레퍼런스의 마무리 행동 유도 구조를 '{cta_goal or '하나의 CTA'}'로 좁혀 전환을 분명히 합니다."
    return "레퍼런스의 작동 원리를 현재 상품홍보 목적에 맞게 변환합니다."


def _scene_reference_mapping(*, role: str, benchmark_profile: dict[str, Any]) -> str:
    hook = _string_value(benchmark_profile.get("hook_summary"), "")
    structure = _string_value(benchmark_profile.get("structure_summary"), "")
    cta = _string_value(benchmark_profile.get("cta_summary"), "")
    if role == "hook":
        return hook or "레퍼런스의 초반 후킹 구조를 제품 변화/문제 제기로 변환"
    if role in {"problem", "context", "context_problem"}:
        return structure or "레퍼런스의 상황 제시 구조를 상품홍보 문제 제기로 변환"
    if role in {"demo", "proof", "story", "proof_story"}:
        return structure or "레퍼런스의 근거/전개 구조를 제품 사용 장면으로 변환"
    if role in {"cta", "closing", "cta_closing"}:
        return cta or "레퍼런스의 마무리 반응 유도 구조를 상품 CTA로 변환"
    return "레퍼런스 문구가 아니라 구조만 상품홍보 목적에 맞게 차용"


def _build_scene_narration(
    *,
    role: str,
    index: int,
    total: int,
    product_name: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
    silent: bool,
) -> str:
    if silent:
        return ""
    product_problem = _string_value(fact_sheet.get("core_problem"), "불편")
    proof_point = _first_list_item(fact_sheet.get("proof_points")) or _string_value(
        fact_sheet.get("one_line_intro"),
        core_message,
    )
    if role == "hook":
        return f"{product_problem}, 아직도 그냥 참고 계신가요?"
    if role == "problem":
        return f"{product_name}는 이 문제를 짧고 분명하게 해결하는 데 초점을 둡니다."
    if role == "demo":
        return f"{core_message or product_name}를 화면에서 바로 이해되게 보여줍니다."
    if role == "proof":
        return f"{proof_point} 같은 근거를 한 컷씩 압축해 신뢰를 만듭니다."
    if index == total:
        return f"이제 {cta_direction}로 자연스럽게 이어가세요."
    return core_message


def _build_scene_subtitle(
    *,
    role: str,
    product_name: str,
    core_message: str,
    fact_sheet: dict[str, Any],
    silent: bool,
) -> str:
    if silent:
        return ""
    if role == "hook":
        return _string_value(fact_sheet.get("core_problem"), "이 문제 아직 그대로 두시나요?")
    if role == "demo":
        return core_message or f"{product_name} 핵심 장점"
    if role == "proof":
        return _first_list_item(fact_sheet.get("proof_points")) or "핵심 근거 한 줄"
    if role == "cta":
        return _string_value(fact_sheet.get("cta_goal"), "지금 확인하기")
    return product_name


def _scene_shot_type(role: str, benchmark_dna: dict[str, Any]) -> str:
    if role == "hook":
        return "익스트림 클로즈업"
    if role == "cta":
        return "미디엄 샷"
    if _string_value(benchmark_dna.get("face_presence_model"), "") == "face-led":
        return "미디엄 클로즈업"
    return "클로즈업"


def _scene_camera_action(role: str, benchmark_dna: dict[str, Any]) -> str:
    if role == "hook":
        return "빠른 줌인"
    if role == "proof":
        return "고정샷 후 하드컷"
    if _string_value(benchmark_dna.get("edit_rhythm"), "").startswith("fast"):
        return "짧은 슬라이드 무빙"
    return "고정샷"


def _scene_subject(role: str, product_name: str, face_appears_in_video: bool) -> str:
    if face_appears_in_video and role in {"hook", "cta"}:
        return f"{product_name} 사용하는 인물"
    if role == "proof":
        return f"{product_name} 핵심 기능 클로즈업"
    return f"{product_name} 제품/손 디테일"


def _scene_emphasis_for_role(role: str, scene_emphasis: dict[str, Any], retention_devices: list[str]) -> str:
    explicit = _string_value(scene_emphasis.get(role), "")
    if explicit:
        return explicit
    if role == "hook" and retention_devices:
        return retention_devices[0]
    if role == "proof" and len(retention_devices) >= 2:
        return retention_devices[1]
    if role == "cta" and retention_devices:
        return retention_devices[-1]
    return ""


def _build_default_scene_must_show(role: str, product_name: str, fact_sheet: dict[str, Any]) -> list[str]:
    if role == "hook":
        return [_string_value(fact_sheet.get("core_problem"), "핵심 문제")]
    if role == "proof":
        return [_first_list_item(fact_sheet.get("proof_points")) or f"{product_name} proof"]
    if role == "cta":
        return [product_name, _string_value(fact_sheet.get("cta_goal"), "CTA")]
    return [product_name]


def _build_default_scene_must_say(
    role: str,
    hook_direction: str,
    core_message: str,
    cta_direction: str,
    fact_sheet: dict[str, Any],
) -> list[str]:
    if role == "hook":
        return [hook_direction]
    if role == "proof":
        return [_first_list_item(fact_sheet.get("proof_points")) or core_message]
    if role == "cta":
        return [cta_direction]
    return [core_message]


def _default_scene_emotion(role: str) -> str:
    return {
        "hook": "멈칫함",
        "problem": "공감",
        "demo": "이해",
        "proof": "신뢰",
        "cta": "즉시 행동",
    }.get(role, "이해")


def _default_scene_retention(role: str) -> str:
    return {
        "hook": "첫 문장 체류",
        "problem": "문제 공감",
        "demo": "해결 전환",
        "proof": "증거 납득",
        "cta": "행동 문장 고정",
    }.get(role, "리듬 유지")


def _default_scene_forbidden_moves(role: str) -> list[str]:
    return {
        "hook": ["길게 설명하지 않는다"],
        "problem": ["문제를 반복만 하지 않는다"],
        "demo": ["장점만 나열하지 않는다"],
        "proof": ["근거 없는 과장을 하지 않는다"],
        "cta": ["모호한 행동 유도로 닫지 않는다"],
    }.get(role, ["generic 문장으로 채우지 않는다"])


def _default_scene_line_budget(role: str, *, field_name: str) -> int:
    if field_name == "subtitle":
        return {"hook": 16, "problem": 18, "demo": 18, "proof": 14, "cta": 16}.get(role, 18)
    return {"hook": 34, "problem": 36, "demo": 38, "proof": 34, "cta": 30}.get(role, 36)


def _scene_director_note(
    *,
    role: str,
    hook_direction: str,
    reference_scene: dict[str, Any],
    strategy_context: dict[str, Any],
    face_appears_in_video: bool,
    cps: float,
) -> str:
    scene_point = _string_value(reference_scene.get("scene_point"), "")
    if role == "hook":
        return f"{hook_direction}을 첫 컷에서 명확히 보이게 하고 {cps:.1f} CPS 리듬을 넘기지 않습니다."
    if role == "proof":
        return scene_point or "근거 컷은 자막 한 줄과 기능 디테일을 동시에 보여줍니다."
    if role == "cta":
        return "마지막 컷은 행동 유도 문장을 크게 남기고 1초 이상 홀드합니다."
    if not face_appears_in_video:
        return "얼굴 대신 제품, 손, 텍스트 교차 컷으로만 리듬을 유지합니다."
    return _string_value(strategy_context.get("tone_rule"), "짧은 문장과 빠른 행동 단위로 장면을 설계합니다.")


def _format_time_range(start_sec: float, end_sec: float) -> str:
    return f"{_format_timestamp(start_sec)}~{_format_timestamp(end_sec)}"


def _format_timestamp(value: float) -> str:
    total = max(0.0, value)
    minutes = int(total // 60)
    seconds = total - (minutes * 60)
    return f"{minutes:02d}:{seconds:05.2f}"


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        _strip_internal_context_markers(str(item).strip())
        for item in value
        if item is not None and _strip_internal_context_markers(str(item).strip())
    ]


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for item in values:
        text = _string_value(item, "")
        if text:
            return text
    return ""


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = _strip_internal_context_markers(str(value).strip())
    return text if text else fallback


def _strip_internal_context_markers(text: str) -> str:
    if not text:
        return ""
    if "사용자 답변:" in text:
        answer = text.split("사용자 답변:", 1)[1]
        for marker in (" / 질문 의도:", " / 대상 슬롯:", " / 질문 맥락:"):
            answer = answer.split(marker, 1)[0]
        text = answer.strip()
    for marker in ("질문 맥락:", "질문 의도:", "대상 슬롯:"):
        text = text.replace(marker, "").strip()
    return " ".join(text.split())


def _safe_int(value: Any, *, default: int | None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
