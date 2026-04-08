from __future__ import annotations

from typing import Any

from src.platform.category_profiles import planning_required_slots_for_category, video_type_label_from_category
from src.platform.generation_context import (
    to_claim_safety_report,
    to_generation_product_facts,
    to_legacy_creative_brief,
)


def build_planning_bridge_state(
    context: dict[str, Any],
    *,
    planning_mode: str,
    force_ready: bool,
) -> dict[str, Any]:
    fact_sheet = dict(context.get("productFactSheet") or {})
    benchmark_profile = dict(context.get("benchmarkProfile") or {})
    benchmark_dna = dict(context.get("benchmarkDna") or {})
    risk_report = dict(context.get("benchmarkRiskReport") or {})
    intake_context = dict(context.get("intakeContext") or {})
    latest_brief = dict(context.get("latestBrief") or {})
    messages = list(context.get("messages") or [])
    analysis_raw_payload = dict(context.get("analysisRawPayload") or {})
    deep_dive_analysis = dict(analysis_raw_payload.get("deep_dive_analysis") or {})
    latest_generation_feedback = dict(context.get("latestGenerationFeedback") or {})
    revision_focus = _build_revision_focus(
        messages=messages,
        latest_generation_feedback=latest_generation_feedback,
        planning_mode=planning_mode,
    )

    product_name = _string_value(fact_sheet.get("product_name"), "")
    target_audience = _string_value(fact_sheet.get("target_customer"), "")
    core_message = _string_value(fact_sheet.get("one_line_intro"), "")
    product_problem = _string_value(fact_sheet.get("core_problem"), "")
    product_proof = _first_list_item(fact_sheet.get("proof_points"))
    cta_intent = _string_value(fact_sheet.get("cta_goal"), "")
    style_preference = _string_value(benchmark_profile.get("profile_summary"), "")

    project_brief = dict(latest_brief.get("project_brief") or {})
    filled_slots = {
        "product_name": product_name,
        "target_audience": target_audience or _string_value(project_brief.get("target_audience"), ""),
        "core_message": core_message or _string_value(project_brief.get("core_message"), ""),
        "product_problem": product_problem,
        "product_proof": product_proof,
        "cta_intent": cta_intent or _string_value(project_brief.get("cta_direction"), ""),
        "style_preference": style_preference or _string_value(project_brief.get("tone_direction"), ""),
        "face_plan": _string_value(fact_sheet.get("face_exposure_plan"), ""),
        "narration_type": _string_value(fact_sheet.get("narration_style"), ""),
        "target_duration_sec": fact_sheet.get("target_duration_sec"),
        "product_url": _string_value(fact_sheet.get("product_url"), ""),
    }
    filled_slots = {key: value for key, value in filled_slots.items() if value not in (None, "")}

    candidate_angles = _build_candidate_angle_summaries(
        product_name=product_name,
        target_audience=target_audience,
        benchmark_profile=benchmark_profile,
        benchmark_dna=benchmark_dna,
        project_brief=project_brief,
        fact_sheet=fact_sheet,
        revision_focus=revision_focus,
    )

    category = _string_value(context.get("category"), "PRODUCT_PROMOTION")
    required_slots = planning_required_slots_for_category(category, force_ready=force_ready)
    missing_slots = [slot for slot in required_slots if not filled_slots.get(slot)]
    open_decisions = [] if force_ready else _build_open_decisions(missing_slots)

    if planning_mode in {"revise", "refresh"} and _string_value(revision_focus.get("combined_note"), ""):
        project_brief["revision_note"] = _string_value(revision_focus.get("combined_note"), "")

    creative_brief = to_legacy_creative_brief(project_brief, fact_sheet)
    product_info = {
        "category": category,
        "client_request": _string_value(intake_context.get("raw_input_summary"), core_message or product_problem),
        "reference_url": _string_value(fact_sheet.get("product_url"), ""),
        "user_id": None,
        "locale": "ko-KR",
        "timezone": "Asia/Seoul",
    }
    planning_llm_context = build_planning_llm_context_summary(
        benchmark_profile=benchmark_profile,
        benchmark_dna=benchmark_dna,
        analysis_raw_payload=analysis_raw_payload,
        deep_dive_analysis=deep_dive_analysis,
        latest_generation_feedback=latest_generation_feedback,
        revision_focus=revision_focus,
    )
    return {
        "project_id": _string_value(context.get("projectId"), "project"),
        "planning_session_id": context.get("planningSessionId"),
        "planning_mode": planning_mode,
        "current_stage": _string_value(context.get("currentStep"), "PLANNING"),
        "video_type": video_type_label_from_category(category),
        "product_info": product_info,
        "product_facts": to_generation_product_facts(fact_sheet),
        "reference_selection": _build_runtime_reference_selection(context),
        "creative_brief": creative_brief,
        "creative_brief_review": _build_creative_brief_review(
            benchmark_profile=benchmark_profile,
            benchmark_dna=benchmark_dna,
            project_brief=project_brief,
            fact_sheet=fact_sheet,
            planning_mode=planning_mode,
            latest_generation_feedback=latest_generation_feedback,
            revision_focus=revision_focus,
        ),
        "benchmark_dna": benchmark_dna,
        "analysis_evidence_summary": dict(analysis_raw_payload.get("analysis_evidence_summary") or {}),
        "deep_dive_analysis": deep_dive_analysis,
        "claim_safety_report": to_claim_safety_report(risk_report),
        "latest_generation_feedback": latest_generation_feedback,
        "revision_focus": revision_focus,
        "planning_llm_context": planning_llm_context,
        "skeleton_data": {
            **dict(analysis_raw_payload.get("skeleton_data") or {}),
            "benchmark_profile": benchmark_profile,
            "benchmark_breakdown": dict(analysis_raw_payload.get("benchmark_breakdown") or {}),
            "deep_dive_analysis": deep_dive_analysis,
        },
        "filled_slots": filled_slots,
        "required_slots": [] if force_ready else required_slots,
        "candidate_angles": candidate_angles,
        "decision_cards": _build_decision_cards(open_decisions),
        "open_decisions": open_decisions,
        "current_question": None,
        "current_target_slots": [open_decisions[0]["slot"]] if open_decisions else [],
        "chat_history": messages,
        "ready_for_approval": force_ready and not missing_slots,
        "planning_status": "READY_FOR_APPROVAL" if force_ready and not missing_slots else None,
        "brief_review_feedback": _string_value(revision_focus.get("combined_note"), "") if planning_mode == "revise" else None,
    }


def build_planning_llm_context_summary(
    *,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    analysis_raw_payload: dict[str, Any],
    deep_dive_analysis: dict[str, Any],
    latest_generation_feedback: dict[str, Any],
    revision_focus: dict[str, Any],
) -> dict[str, Any]:
    benchmark_breakdown = dict(analysis_raw_payload.get("benchmark_breakdown") or {})
    analysis_evidence_summary = dict(analysis_raw_payload.get("analysis_evidence_summary") or {})
    benchmark_summary = summarize_benchmark_breakdown_for_planning(
        benchmark_profile=benchmark_profile,
        benchmark_dna=benchmark_dna,
        benchmark_breakdown=benchmark_breakdown,
    )
    deep_dive_summary = summarize_deep_dive_for_planning(deep_dive_analysis)
    generation_feedback_summary = summarize_generation_feedback_for_planning(latest_generation_feedback)
    revision_focus_summary = summarize_revision_focus_for_planning(revision_focus)
    analysis_evidence_compact = summarize_analysis_evidence_for_planning(analysis_evidence_summary)
    return {
        "benchmark_summary": benchmark_summary,
        "benchmark_scene_summary": benchmark_summary.get("scene_summary", {}),
        "analysis_evidence_summary": analysis_evidence_compact,
        "deep_dive_summary": deep_dive_summary,
        "generation_feedback_summary": generation_feedback_summary,
        "revision_focus_summary": revision_focus_summary,
        "token_budget_report": {
            "benchmark_scene_count": int(benchmark_summary.get("scene_summary", {}).get("scene_count", 0) or 0),
            "deep_dive_takeaway_count": len(list(deep_dive_summary.get("applied_takeaways") or [])),
            "feedback_target_count": len(list(revision_focus_summary.get("carryover_targets") or [])),
        },
    }


def merge_planning_state(state: dict[str, Any], llm_updates: dict[str, Any]) -> dict[str, Any]:
    merged = dict(state)
    for key in ("candidate_angles", "planning_llm_artifacts"):
        if key in llm_updates:
            merged[key] = llm_updates[key]

    if "creative_brief_review" in llm_updates:
        merged["creative_brief_review"] = {
            **dict(state.get("creative_brief_review", {}) or {}),
            **dict(llm_updates.get("creative_brief_review", {}) or {}),
        }

    if "reference_selection" in llm_updates:
        merged["reference_selection"] = {
            **dict(state.get("reference_selection", {}) or {}),
            **dict(llm_updates.get("reference_selection", {}) or {}),
        }
    return merged


def build_planning_assistant_message(planning_status: str, ready_for_approval: bool, planning_summary: str) -> str:
    if ready_for_approval or planning_status == "READY_FOR_APPROVAL":
        return "기획과 브리프를 승인 가능한 수준으로 정리했습니다. 브리프 검토로 넘어가면 됩니다."
    return f"planning 결과를 갱신했습니다. {planning_summary}"


def _build_runtime_reference_selection(context: dict[str, Any]) -> dict[str, Any]:
    selected_dimensions = [
        str(item).strip() for item in list(context.get("selectedDimensions") or []) if str(item).strip()
    ]
    preferred_dimensions = [
        str(item).strip() for item in list(context.get("preferredDimensions") or []) if str(item).strip()
    ] or list(selected_dimensions)
    avoided_dimensions = [
        str(item).strip() for item in list(context.get("avoidedDimensions") or []) if str(item).strip()
    ]
    explicit_priorities = dict(context.get("dimensionPriorities") or {})
    explicit_strengths = dict(context.get("dimensionStrengths") or {})
    selection_notes = _string_value(context.get("selectionNotes"), "")
    return {
        "selected_dimensions": selected_dimensions,
        "selection_notes": selection_notes,
        "preferred_dimensions": [item for item in preferred_dimensions if item not in avoided_dimensions],
        "avoided_dimensions": [item for item in avoided_dimensions if item not in preferred_dimensions],
        "dimension_priorities": {
            str(key): int(value)
            for key, value in explicit_priorities.items()
            if str(key).strip() and _safe_int(value, default=None) is not None
        } or {dimension: index for index, dimension in enumerate(selected_dimensions, start=1)},
        "dimension_strengths": {
            str(key): _normalize_strength_label(value)
            for key, value in explicit_strengths.items()
            if str(key).strip()
        } or {
            dimension: ("high" if index <= 2 and "강하게" in selection_notes else "medium")
            for index, dimension in enumerate(selected_dimensions, start=1)
        },
        "selection_rationale_cards": list(context.get("selectionRationaleCards") or []),
    }


def _build_candidate_angle_summaries(
    *,
    product_name: str,
    target_audience: str,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    project_brief: dict[str, Any],
    fact_sheet: dict[str, Any],
    revision_focus: dict[str, Any] | None = None,
) -> list[str]:
    hook_model = _string_value(project_brief.get("hook_direction"), benchmark_dna.get("hook_model") or "문제 제기형 훅")
    proof_point = _first_list_item(fact_sheet.get("proof_points")) or _string_value(fact_sheet.get("one_line_intro"), "핵심 장점")
    product_problem = _string_value(fact_sheet.get("core_problem"), "고객의 불편")
    cta_goal = _string_value(fact_sheet.get("cta_goal"), "행동 유도")
    product_name = product_name or "상품"
    target_audience = target_audience or _string_value(benchmark_profile.get("target_audience_guess"), "핵심 타겟 시청자")
    candidates = [
        f"{hook_model}을 앞세워 {target_audience}이 겪는 '{product_problem}'를 먼저 보여준 뒤 {product_name} 해결 컷으로 전환",
        f"{product_name}의 '{proof_point}'를 첫 데모 컷에서 바로 드러내고 {cta_goal}로 연결",
        f"{_string_value(benchmark_profile.get('profile_summary'), '벤치마크 리듬')}을 유지하되 카피와 장면 문맥은 우리 제품에 맞게 재작성",
    ]
    revision_targets = _normalize_string_list((revision_focus or {}).get("carryover_targets"))
    if revision_targets:
        candidates.insert(
            0,
            f"직전 generation 검수에서 지적된 '{revision_targets[0]}'를 먼저 해소하면서도 레퍼런스 구조는 유지하는 보정형 angle",
        )
    return _dedupe(candidates)[:4]


def _build_open_decisions(missing_slots: list[str]) -> list[dict[str, Any]]:
    question_map = {
        "product_name": "상품명을 확정해야 훅과 자막을 실제 제품 기준으로 재작성할 수 있습니다.",
        "target_audience": "누구에게 꽂히는 영상인지 정해야 훅과 소구점이 선명해집니다.",
        "core_message": "영상 끝에 시청자가 기억해야 할 핵심 메시지가 필요합니다.",
        "cta_intent": "영상 마지막 행동 유도 방향을 정해야 CTA가 또렷해집니다.",
        "product_problem": "상품이 해결하는 핵심 불편이 있어야 공감형 훅을 설계할 수 있습니다.",
        "product_proof": "숫자, 기능, 후기 같은 근거가 있어야 데모와 proof 컷이 살아납니다.",
    }
    return [
        {
            "slot": slot,
            "question": question_map.get(slot, f"{slot} 결정을 내려야 합니다."),
            "reason": question_map.get(slot, f"{slot} 결정을 내려야 합니다."),
            "priority": index + 1,
        }
        for index, slot in enumerate(missing_slots)
    ]


def _build_decision_cards(open_decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cards = []
    for item in open_decisions[:4]:
        slot = _string_value(item.get("slot"), "planning")
        reason = _string_value(item.get("reason"), f"{slot} 결정 필요")
        cards.append(
            {
                "decision_id": f"decision:{slot}",
                "slot": slot,
                "goal": reason,
                "why_needed": reason,
                "status": "needs_input",
            }
        )
    return cards


def _build_creative_brief_review(
    *,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    project_brief: dict[str, Any],
    fact_sheet: dict[str, Any],
    planning_mode: str,
    latest_generation_feedback: dict[str, Any] | None = None,
    revision_focus: dict[str, Any] | None = None,
) -> dict[str, Any]:
    latest_generation_feedback = latest_generation_feedback or {}
    revision_focus = revision_focus or {}
    generation_quality_review = dict(latest_generation_feedback.get("generation_quality_review") or {})
    selected_variant_summary = dict(latest_generation_feedback.get("selected_variant_summary") or {})
    corrective_actions = _normalize_string_list(generation_quality_review.get("corrective_actions"))
    risk_flags = _normalize_string_list(generation_quality_review.get("risk_flags"))
    reviewer_verdict = _string_value(generation_quality_review.get("verdict"), "")
    selected_variant_focus = _string_value(selected_variant_summary.get("focus"), "")
    proposed_summary = ""
    if planning_mode == "revise" and reviewer_verdict:
        proposed_summary = f"직전 generation reviewer verdict를 반영해 '{reviewer_verdict}' 보완 방향으로 수정합니다."
    elif planning_mode == "revise":
        proposed_summary = "기존 브리프를 기준으로 수정 포인트를 반영했습니다."

    return {
        "audience_frame": _string_value(project_brief.get("target_audience"), fact_sheet.get("target_customer") or ""),
        "core_promise": _string_value(project_brief.get("core_message"), fact_sheet.get("one_line_intro") or ""),
        "hook_line": _string_value(project_brief.get("hook_direction"), benchmark_dna.get("hook_model") or ""),
        "final_angle": _string_value(project_brief.get("hook_direction"), benchmark_profile.get("hook_summary") or ""),
        "tone_direction": _string_value(project_brief.get("tone_direction"), benchmark_profile.get("profile_summary") or ""),
        "shot_focus": _string_value(benchmark_dna.get("proof_style"), benchmark_profile.get("subtitle_style_summary") or ""),
        "must_keep_signals": _dedupe(
            [
                _string_value(benchmark_dna.get("edit_rhythm"), ""),
                "문제-해결 구조 유지",
                selected_variant_focus,
            ]
        ),
        "differentiation_note": (
            f"{selected_variant_focus} 쪽 강점은 유지하되 카피와 제품 맥락은 현재 프로젝트 기준으로 다시 작성"
            if selected_variant_focus
            else "카피와 제품 맥락은 현재 프로젝트 기준으로 다시 작성"
        ),
        "proposed_summary": proposed_summary,
        "risk_checks": _dedupe(
            [
                *([item for item in (project_brief.get("risk_memo") or [])[:3]] if isinstance(project_brief.get("risk_memo"), list) else []),
                *corrective_actions[:3],
                *risk_flags[:2],
            ]
        ),
        "reviewer_verdict": reviewer_verdict,
        "reviewer_corrective_actions": corrective_actions[:4],
        "selected_variant_focus": selected_variant_focus,
        "revision_focus_summary": _string_value(revision_focus.get("summary"), ""),
    }


def _build_revision_focus(
    *,
    messages: list[dict[str, Any]],
    latest_generation_feedback: dict[str, Any],
    planning_mode: str,
) -> dict[str, Any]:
    user_revision_note = _extract_revision_note(messages)
    generation_quality_review = dict(latest_generation_feedback.get("generation_quality_review") or {})
    selected_variant_summary = dict(latest_generation_feedback.get("selected_variant_summary") or {})
    corrective_actions = _normalize_string_list(generation_quality_review.get("corrective_actions"))
    risk_flags = _normalize_string_list(generation_quality_review.get("risk_flags"))
    reviewer_verdict = _string_value(generation_quality_review.get("verdict"), "")
    selected_variant_focus = _string_value(selected_variant_summary.get("focus"), "")
    carryover_targets = _dedupe(
        [
            *corrective_actions[:4],
            *risk_flags[:2],
            reviewer_verdict,
        ]
    )
    summary_parts = []
    if user_revision_note:
        summary_parts.append(f"사용자 수정 요청: {user_revision_note}")
    if reviewer_verdict:
        summary_parts.append(f"직전 generation reviewer verdict: {reviewer_verdict}")
    if corrective_actions:
        summary_parts.append(f"보완 포인트: {'; '.join(corrective_actions[:3])}")
    combined_note = " / ".join(summary_parts).strip()
    revision_goal = (
        reviewer_verdict
        or (f"선택된 variant의 '{selected_variant_focus}' 강점을 유지하면서 보완 포인트를 해결" if selected_variant_focus else "")
        or (f"사용자 수정 요청 '{user_revision_note}'을 반영" if user_revision_note else "")
        or ""
    )
    return {
        "planning_mode": planning_mode,
        "user_revision_note": user_revision_note,
        "reviewer_verdict": reviewer_verdict,
        "corrective_actions": corrective_actions,
        "risk_flags": risk_flags,
        "selected_variant_focus": selected_variant_focus,
        "variant_scorecard": list(latest_generation_feedback.get("variant_scorecard") or []),
        "carryover_targets": carryover_targets,
        "revision_goal": revision_goal,
        "summary": combined_note or reviewer_verdict or user_revision_note or "",
        "combined_note": combined_note or user_revision_note or reviewer_verdict or "",
    }


def summarize_benchmark_breakdown_for_planning(
    *,
    benchmark_profile: dict[str, Any],
    benchmark_dna: dict[str, Any],
    benchmark_breakdown: dict[str, Any],
) -> dict[str, Any]:
    scenes = list(benchmark_breakdown.get("scenes") or [])
    representative_scenes: list[dict[str, Any]] = []
    seen_roles: set[str] = set()
    for scene in scenes:
        role = _string_value(scene.get("scene_role"), "")
        if not role or role in seen_roles:
            continue
        seen_roles.add(role)
        representative_scenes.append(
            {
                "role": role,
                "summary": _string_value(
                    scene.get("summary"),
                    _string_value(scene.get("narrative"), _string_value(scene.get("visual_summary"), "")),
                ),
                "subtitle": _string_value(scene.get("subtitle_summary"), ""),
            }
        )
        if len(representative_scenes) >= 5:
            break
    return {
        "profile_summary": _string_value(benchmark_profile.get("profile_summary"), ""),
        "hook_summary": _string_value(benchmark_profile.get("hook_summary"), ""),
        "target_audience_guess": _string_value(benchmark_profile.get("target_audience_guess"), ""),
        "hook_model": _string_value(benchmark_dna.get("hook_model"), ""),
        "edit_rhythm": _string_value(benchmark_dna.get("edit_rhythm"), ""),
        "scene_summary": {
            "scene_count": len(scenes),
            "representative_scenes": representative_scenes,
        },
    }


def summarize_deep_dive_for_planning(deep_dive_analysis: dict[str, Any]) -> dict[str, Any]:
    final_deep_dive = dict(deep_dive_analysis.get("final_deep_dive") or {})
    trend_overlay = dict(deep_dive_analysis.get("trend_overlay") or {})
    analysis_summary = _string_value(final_deep_dive.get("analysis_summary_long"), "")
    if len(analysis_summary) > 600:
        analysis_summary = analysis_summary[:597] + "..."
    trend_notes = _dedupe(
        [
            _string_value(trend_overlay.get("trend_summary"), ""),
            _string_value(trend_overlay.get("hook_trend_context"), ""),
            _string_value(trend_overlay.get("editing_trend_context"), ""),
            _string_value(trend_overlay.get("cta_trend_context"), ""),
        ]
    )[:3]
    return {
        "summary": analysis_summary,
        "applied_takeaways": _normalize_string_list(final_deep_dive.get("applied_takeaways"))[:5],
        "trend_notes": trend_notes,
    }


def summarize_generation_feedback_for_planning(latest_generation_feedback: dict[str, Any]) -> dict[str, Any]:
    generation_quality_review = dict(latest_generation_feedback.get("generation_quality_review") or {})
    selected_variant_summary = dict(latest_generation_feedback.get("selected_variant_summary") or {})
    variant_scorecard = list(latest_generation_feedback.get("variant_scorecard") or [])
    condensed_scorecard = [
        {
            "variant_id": _string_value(item.get("variant_id"), ""),
            "overall_score": item.get("overall_score"),
            "approved": bool(item.get("approved", False)),
            "verdict": _string_value(item.get("verdict"), ""),
        }
        for item in variant_scorecard[:3]
    ]
    return {
        "reviewer_verdict": _string_value(generation_quality_review.get("verdict"), ""),
        "corrective_actions": _normalize_string_list(generation_quality_review.get("corrective_actions"))[:4],
        "risk_flags": _normalize_string_list(generation_quality_review.get("risk_flags"))[:3],
        "selected_variant_focus": _string_value(selected_variant_summary.get("focus"), ""),
        "variant_scorecard": condensed_scorecard,
    }


def summarize_revision_focus_for_planning(revision_focus: dict[str, Any]) -> dict[str, Any]:
    return {
        "summary": _string_value(revision_focus.get("summary"), ""),
        "reviewer_verdict": _string_value(revision_focus.get("reviewer_verdict"), ""),
        "selected_variant_focus": _string_value(revision_focus.get("selected_variant_focus"), ""),
        "carryover_targets": _normalize_string_list(revision_focus.get("carryover_targets"))[:3],
        "revision_goal": _string_value(revision_focus.get("revision_goal"), ""),
    }


def summarize_analysis_evidence_for_planning(analysis_evidence_summary: dict[str, Any]) -> dict[str, Any]:
    summary = _string_value(analysis_evidence_summary.get("headline"), "")
    if len(summary) > 400:
        summary = summary[:397] + "..."
    supporting_points = _normalize_string_list(analysis_evidence_summary.get("key_points"))[:5]
    if not supporting_points:
        supporting_points = _dedupe(
            [
                _string_value(analysis_evidence_summary.get("hook_summary"), ""),
                _string_value(analysis_evidence_summary.get("proof_summary"), ""),
                _string_value(analysis_evidence_summary.get("cta_summary"), ""),
            ]
        )[:3]
    return {
        "headline": summary,
        "key_points": supporting_points,
    }


def _extract_revision_note(messages: list[dict[str, Any]]) -> str | None:
    if not messages:
        return None
    latest_text = _string_value(messages[-1].get("content"), "")
    return latest_text or None


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return _dedupe([str(item).strip() for item in value if item is not None and str(item).strip()])


def _normalize_strength_label(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"soft", "light", "low"}:
        return "low"
    if normalized in {"strong", "hard", "high", "critical"}:
        return "high"
    return "medium"


def _first_list_item(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for value in values:
        normalized = str(value).strip()
        if normalized:
            return normalized
    return ""


def _string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    normalized = str(value).strip()
    return normalized or fallback


def _safe_int(value: Any, *, default: int | None) -> int | None:
    try:
        return int(value)
    except Exception:
        return default


def _dedupe(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    return seen
