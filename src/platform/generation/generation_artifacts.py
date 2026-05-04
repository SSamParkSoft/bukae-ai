from __future__ import annotations

import json
from typing import Any


def build_script_markdown(filming_guide: dict[str, Any]) -> str:
    rows = [
        "| 타임라인 | 화면/피사체 | 자막 | 나레이션 | 감독 지시 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for scene in filming_guide.get("scenes", []) or []:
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
    return "\n".join(rows)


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
    rendered_text = "\n".join(
        [
            json.dumps(filming_guide, ensure_ascii=False),
            json.dumps(script_payload, ensure_ascii=False),
        ]
    )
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

    selection_policy = generation_strategy_context.get("selection_policy", {}) or {}
    priority_dimensions = list(selection_policy.get("priority_dimensions") or [])
    product_facts = generation_strategy_context.get("product_facts", {}) or {}
    requires_proof = bool(priority_dimensions and "proof" in priority_dimensions) or bool(
        product_facts.get("proof_points")
    )
    if requires_proof:
        proof_present = any(
            _string_value(beat.get("scene_role"), "") == "proof"
            or _string_value(beat.get("proof_insertion"), "")
            or _string_value(beat.get("proof_requirement"), "")
            for beat in beats
        )
        if proof_present:
            passed_checks.append("proof_scene_present")
        else:
            failed_checks.append("proof_scene_missing")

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

    must_show_missing = []
    must_say_missing = []
    budget_violations = []
    forbidden_violations = []
    for beat in beats:
        scene_number = int(beat.get("scene_number", 0) or 0)
        scene_text = " ".join(
            [
                _string_value(beat.get("subject"), ""),
                _string_value(beat.get("narration"), ""),
                _string_value(beat.get("subtitle_text"), ""),
            ]
        )
        for token in beat.get("must_show", []) or []:
            token_text = _string_value(token, "")
            if token_text and token_text not in scene_text:
                must_show_missing.append(f"{scene_number}:{token_text}")
        for token in beat.get("must_say", []) or []:
            token_text = _string_value(token, "")
            if token_text and token_text not in scene_text:
                must_say_missing.append(f"{scene_number}:{token_text}")
        line_budget = _safe_int(beat.get("line_budget_chars"), default=None)
        subtitle_budget = _safe_int(beat.get("subtitle_budget_chars"), default=None)
        if line_budget and len(_string_value(beat.get("narration"), "")) > line_budget:
            budget_violations.append(f"{scene_number}:narration")
        if subtitle_budget and len(_string_value(beat.get("subtitle_text"), "")) > subtitle_budget:
            budget_violations.append(f"{scene_number}:subtitle")
        for forbidden in beat.get("forbidden_moves", []) or []:
            forbidden_text = _string_value(forbidden, "")
            forbidden_keywords = _extract_audit_keywords(forbidden_text)
            if forbidden_text and forbidden_keywords and all(keyword in scene_text for keyword in forbidden_keywords):
                forbidden_violations.append(f"{scene_number}:{forbidden_text}")

    if must_show_missing:
        failed_checks.append("must_show_coverage")
        warnings.append(f"누락된 must_show: {', '.join(must_show_missing[:4])}")
    else:
        passed_checks.append("must_show_coverage")

    if must_say_missing:
        failed_checks.append("must_say_coverage")
        warnings.append(f"누락된 must_say: {', '.join(must_say_missing[:4])}")
    else:
        passed_checks.append("must_say_coverage")

    if budget_violations:
        failed_checks.append("line_budget")
        warnings.append(f"예산 초과 라인: {', '.join(budget_violations[:4])}")
    else:
        passed_checks.append("line_budget")

    if forbidden_violations:
        failed_checks.append("forbidden_moves")
        warnings.append(f"금지 규칙 위반 가능성: {', '.join(forbidden_violations[:4])}")
    else:
        passed_checks.append("forbidden_moves")

    product_facts = dict(generation_strategy_context.get("product_facts", {}) or {})
    fact_tokens = _dedupe(
        [
            _string_value(product_facts.get("product_name"), ""),
            _first_list_item(product_facts.get("primary_benefits")),
            _first_list_item(product_facts.get("proof_points")),
        ]
    )
    if any(token and token in rendered_text for token in fact_tokens):
        passed_checks.append("product_fact_surface")
    else:
        failed_checks.append("product_fact_surface")

    generic_risk_terms = ["좋아요", "한 번 써보세요", "추천합니다"]
    generic_hits = [term for term in generic_risk_terms if term and term in rendered_text]
    if generic_hits:
        warnings.append(f"generic phrase risk: {', '.join(generic_hits)}")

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
            "fact_tokens_checked": fact_tokens,
        },
    }


def _normalize_string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [_string_value(item, "") for item in value if _string_value(item, "")]
    if isinstance(value, str):
        return [value] if value else []
    return []


def _extract_audit_keywords(text: str) -> list[str]:
    tokens = [token.strip() for token in text.replace("/", " ").replace(",", " ").split()]
    stopwords = {"금지", "주의", "장면", "구도", "표현", "사용", "노출"}
    return [
        token
        for token in tokens
        if len(token) >= 2 and token not in stopwords
    ]


def _first_list_item(values: Any) -> str:
    if isinstance(values, list):
        for item in values:
            text = _string_value(item, "")
            if text:
                return text
    if isinstance(values, str):
        return values
    return ""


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


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = _string_value(value, "")
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _markdown_cell(value: Any) -> str:
    text = _string_value(value, "")
    if not text:
        return ""
    return text.replace("\n", "<br>").replace("|", "\\|")
