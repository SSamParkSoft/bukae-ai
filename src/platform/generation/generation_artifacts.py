from __future__ import annotations

from typing import Any


def build_script_markdown(filming_guide: dict[str, Any]) -> str:
    scenes = list(filming_guide.get("scenes", []) or [])
    document_lines = ["# 촬영가이드 & 스크립트", ""]
    for scene in scenes:
        scene_number = int(scene.get("scene_number") or 0)
        role = _string_value(scene.get("scene_role"), "scene")
        time_range = _string_value(scene.get("time_range"), "")
        document_lines.extend(
            [
                f"## Scene {scene_number} · {role} · {time_range}".strip(),
                "",
                "### 비주얼 촬영 가이드",
                f"- 화면/피사체: {_markdown_line(scene.get('subject'))}",
                f"- 샷 타입: {_markdown_line(scene.get('shot_type'))}",
                f"- 카메라: {_markdown_line(scene.get('camera_action'))}",
                f"- 전환: {_markdown_line(scene.get('transition'))}",
            ]
        )
        must_show = _normalize_string_list(scene.get("must_show"))
        if must_show:
            document_lines.append("- 필수 노출:")
            document_lines.extend(f"  - {_markdown_line(item)}" for item in must_show)
        forbidden_moves = _normalize_string_list(scene.get("forbidden_moves"))
        if forbidden_moves:
            document_lines.append("- 금지 연출:")
            document_lines.extend(f"  - {_markdown_line(item)}" for item in forbidden_moves)
        document_lines.extend(
            [
                "",
                "### 오디오 스크립트",
                f"- 나레이션: {_markdown_line(scene.get('narration') or '(무음/BGM)')}",
            ]
        )
        must_say = _normalize_string_list(scene.get("must_say"))
        if must_say:
            document_lines.append("- 필수 멘트:")
            document_lines.extend(f"  - {_markdown_line(item)}" for item in must_say)
        document_lines.extend(
            [
                "",
                "### 자막 스크립트",
                f"- 자막: {_markdown_line(scene.get('subtitle_text'))}",
                "",
                "### 기획 및 산출 근거",
                "- AI 디렉팅:",
            ]
        )
        director_note = _normalize_string_list(_split_director_note(scene.get("director_note")))
        if director_note:
            document_lines.extend(f"  - {_markdown_line(item)}" for item in director_note)
        else:
            document_lines.append("  - ")
        for label, key in (
            ("감정 목표", "emotion_target"),
            ("증거 요구사항", "proof_requirement"),
            ("증거 삽입", "proof_insertion"),
            ("레퍼런스 매핑", "reference_mapping"),
        ):
            value = _string_value(scene.get(key), "")
            if value:
                document_lines.append(f"- {label}: {_markdown_line(value)}")
        document_lines.extend(["", "---", ""])

    document_lines.extend(["# Shotlist", ""])
    rows = [
        "| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for scene in scenes:
        rows.append(
            "| {time_range} | {subject} / {shot_type} | {subtitle} | {narration} | {note} |".format(
                time_range=_markdown_cell(scene.get("time_range")),
                subject=_markdown_cell(scene.get("subject")),
                shot_type=_markdown_cell(scene.get("shot_type")),
                subtitle=_markdown_cell(scene.get("subtitle_text")),
                narration=_markdown_cell(scene.get("narration") or "(무음/BGM)"),
                note=_markdown_cell(scene.get("director_note")),
            )
        )
    document_lines.extend(rows)
    return "\n".join(document_lines).strip() + "\n"


def build_script_payload(filming_guide: dict[str, Any], script_markdown: str) -> dict[str, Any]:
    scenes = list(filming_guide.get("scenes") or [])
    delivery_strategy = dict(filming_guide.get("delivery_strategy") or {})
    beats = [
        {
            "scene_number": int(scene.get("scene_number", 0) or 0),
            "beat_id": _string_value(scene.get("beat_id"), ""),
            "scene_role": _string_value(scene.get("scene_role"), ""),
            "role_purpose": _string_value(scene.get("role_purpose"), ""),
            "time_range": _string_value(scene.get("time_range"), ""),
            "duration_sec": scene.get("duration_sec"),
            "subject": _string_value(scene.get("subject"), ""),
            "shot_type": _string_value(scene.get("shot_type"), ""),
            "camera_action": _string_value(scene.get("camera_action"), ""),
            "narration": _string_value(scene.get("narration"), ""),
            "subtitle_text": _string_value(scene.get("subtitle_text"), ""),
            "transition": _string_value(scene.get("transition"), ""),
            "reference_dimensions": list(scene.get("reference_dimensions") or []),
            "proof_insertion": _string_value(scene.get("proof_insertion"), ""),
            "must_show": list(scene.get("must_show") or []),
            "must_say": list(scene.get("must_say") or []),
            "emotion_target": _string_value(scene.get("emotion_target"), ""),
            "retention_trigger": _string_value(scene.get("retention_trigger"), ""),
            "proof_requirement": _string_value(scene.get("proof_requirement"), ""),
            "forbidden_moves": list(scene.get("forbidden_moves") or []),
            "line_budget_chars": scene.get("line_budget_chars"),
            "subtitle_budget_chars": scene.get("subtitle_budget_chars"),
            "scene_emphasis": _string_value(scene.get("scene_emphasis"), ""),
            "planning_rationale": _string_value(scene.get("planning_rationale"), ""),
            "reference_mapping": _string_value(scene.get("reference_mapping"), ""),
        }
        for scene in scenes
    ]
    narration_track = [
        {
            "scene_number": beat["scene_number"],
            "time_range": beat["time_range"],
            "text": beat["narration"],
        }
        for beat in beats
        if beat["narration"]
    ]
    subtitle_track = [
        {
            "scene_number": beat["scene_number"],
            "time_range": beat["time_range"],
            "text": beat["subtitle_text"],
        }
        for beat in beats
        if beat["subtitle_text"]
    ]
    return {
        "format_version": "scene_table.v1",
        "scene_count": len(beats),
        "hook_line": narration_track[0]["text"] if narration_track else "",
        "cta_line": narration_track[-1]["text"] if narration_track else "",
        "beats": beats,
        "narration_track": narration_track,
        "subtitle_track": subtitle_track,
        "delivery_strategy": delivery_strategy,
        "message_ladder": dict(delivery_strategy.get("message_ladder") or {}),
        "subtitle_keywords": list(delivery_strategy.get("subtitle_keywords") or []),
        "proof_bridge_lines": list(delivery_strategy.get("proof_bridge_lines") or []),
        "cta_close_variants": list(delivery_strategy.get("cta_close_variants") or []),
        "tone_anchors": list(delivery_strategy.get("tone_anchors") or []),
        "execution_guardrails": list(delivery_strategy.get("execution_guardrails") or []),
        "execution_contract": list(delivery_strategy.get("execution_contract") or []),
        "markdown_table": script_markdown,
    }


def build_output_audit_report(
    *,
    filming_guide: dict[str, Any],
    script_payload: dict[str, Any],
    generation_strategy_context: dict[str, Any],
    validation_context: dict[str, Any],
) -> dict[str, Any]:
    beats = list(script_payload.get("beats") or [])
    passed_checks: list[str] = []
    failed_checks: list[str] = []
    warnings: list[str] = []

    if any(_string_value(beat.get("scene_role"), "") == "hook" for beat in beats):
        passed_checks.append("hook_scene_present")
    else:
        failed_checks.append("hook_scene_missing")

    if any(_string_value(beat.get("scene_role"), "") == "cta" for beat in beats):
        passed_checks.append("cta_scene_present")
    else:
        failed_checks.append("cta_scene_missing")

    required_role_groups = {
        "hook": {"hook"},
        "context_problem": {"problem", "context", "context_problem"},
        "proof_story": {"demo", "proof", "story", "proof_story"},
        "cta_closing": {"cta", "closing", "cta_closing"},
    }
    present_roles = {_string_value(beat.get("scene_role"), "") for beat in beats}
    missing_role_groups = [
        group
        for group, aliases in required_role_groups.items()
        if not any(role in aliases for role in present_roles)
    ]
    if missing_role_groups:
        failed_checks.append("four_scene_role_coverage")
        warnings.append(f"누락된 핵심 Scene 역할: {', '.join(missing_role_groups)}")
    else:
        passed_checks.append("four_scene_role_coverage")

    rationale_missing = [
        str(int(beat.get("scene_number", 0) or 0))
        for beat in beats
        if not _string_value(beat.get("planning_rationale"), "")
        or not _string_value(beat.get("reference_mapping"), "")
        or not _string_value(beat.get("role_purpose"), "")
    ]
    if rationale_missing:
        failed_checks.append("scene_rationale_mapping")
        warnings.append(f"기획 근거/레퍼런스 매핑 누락 Scene: {', '.join(rationale_missing[:4])}")
    else:
        passed_checks.append("scene_rationale_mapping")

    budget_violations = []
    for beat in beats:
        scene_number = int(beat.get("scene_number", 0) or 0)
        line_budget = _safe_int(beat.get("line_budget_chars"), default=None)
        subtitle_budget = _safe_int(beat.get("subtitle_budget_chars"), default=None)
        if line_budget and len(_string_value(beat.get("narration"), "")) > line_budget:
            budget_violations.append(f"{scene_number}:narration")
        if subtitle_budget and len(_string_value(beat.get("subtitle_text"), "")) > subtitle_budget:
            budget_violations.append(f"{scene_number}:subtitle")

    if budget_violations:
        failed_checks.append("line_budget")
        warnings.append(f"예산 초과 라인: {', '.join(budget_violations[:4])}")
    else:
        passed_checks.append("line_budget")

    total_checks = len(passed_checks) + len(failed_checks)
    audit_score = round(len(passed_checks) / max(1, total_checks), 3)
    return {
        "audit_score": audit_score,
        "passed_checks": passed_checks,
        "failed_checks": failed_checks,
        "warnings": warnings,
        "coverage": {
            "scene_count": len(beats),
            "required_cut_count": int(validation_context.get("total_cuts") or 0),
        },
    }


def _normalize_string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [_string_value(item, "") for item in value if _string_value(item, "")]
    if isinstance(value, str):
        return [value] if value else []
    return []


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _safe_int(value: Any, *, default: int | None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _markdown_cell(value: Any) -> str:
    text = _string_value(value, "")
    if not text:
        return ""
    return text.replace("\n", "<br>").replace("|", "\\|")


def _markdown_line(value: Any) -> str:
    text = _string_value(value, "")
    return text.replace("\n", " ").replace("|", "\\|")


def _split_director_note(value: Any) -> list[str]:
    text = _string_value(value, "")
    if not text:
        return []
    return [
        item.strip()
        for item in text.replace("습니다. ", "습니다.\n").replace("세요. ", "세요.\n").split("\n")
        if item.strip()
    ]
