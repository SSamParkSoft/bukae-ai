from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from src.platform.planning.planning_state_payload_support import (
    _build_copy_guardrails,
    _build_persuasion_structure,
    _build_reference_selection_note,
    _build_selected_dimensions,
    _dedupe,
    _first_list_item,
    _first_non_empty,
    _non_empty_list,
    _normalize_string_values,
    _safe_int,
)


def _build_evidence_pack(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    reference_dimension_cards: list[Any],
    evidence_item_factory: Callable[..., Any],
) -> list[Any]:
    product_facts = dict(state.get("product_facts", {}) or {})
    proof_point = _first_list_item(product_facts.get("proof_points")) or "추가 근거 확보 필요"
    evidence: list[Any] = [
        evidence_item_factory(
            evidence_id="audience-fit",
            source="intake",
            insight=f"핵심 타겟은 {updated_brief.target_audience}입니다.",
            usage_rule="훅과 예시는 타겟의 실제 생활 맥락에서 시작합니다.",
        ),
        evidence_item_factory(
            evidence_id="core-promise",
            source="brief",
            insight=f"이번 영상의 핵심 약속은 '{updated_brief.core_message}'입니다.",
            usage_rule="모든 장면은 이 핵심 약속을 증명하는 데 기여해야 합니다.",
        ),
        evidence_item_factory(
            evidence_id="proof-point",
            source="product_fact_sheet",
            insight=f"가장 먼저 쓸 수 있는 증거는 '{proof_point}'입니다.",
            usage_rule="중반 proof beat에서 구체 장면이나 자막으로 이 근거를 보여줍니다.",
        ),
    ]
    for card in reference_dimension_cards[:4]:
        evidence.append(
            evidence_item_factory(
                evidence_id=f"reference-{card.dimension_id}",
                source="benchmark",
                insight=f"{card.label} 차원에서 참고할 핵심 단서는 {', '.join(card.evidence[:2]) or card.rationale}입니다.",
                usage_rule=card.application_rule,
            )
        )
    return evidence


def _build_storyboard_rewrite_plan(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    winning_angle: dict[str, Any],
    reference_dimension_cards: list[Any],
    storyboard_beat_factory: Callable[..., Any],
) -> list[Any]:
    product_facts = dict(state.get("product_facts", {}) or {})
    product_name = _first_non_empty(product_facts.get("product_name"), "상품")
    product_problem = _first_non_empty(product_facts.get("problem_statement"), "문제 맥락 정리 필요")
    proof_point = _first_non_empty(_first_list_item(product_facts.get("proof_points")), "핵심 증거")
    duration = _safe_int((state.get("filled_slots", {}) or {}).get("target_duration_sec"), default=25) or 25
    beat_templates = [
        ("hook", "첫 2초 안에 문제와 긴장감을 만든다."),
        ("problem", "타겟이 공감할 불편을 더 구체화한다."),
        ("solution", f"{product_name}을 해결 수단으로 제시한다."),
        ("proof", f"{proof_point}로 약속을 증명한다."),
        ("cta", updated_brief.cta_direction or "행동 유도를 명확히 한다."),
    ]
    if duration <= 20:
        beat_templates = [beat_templates[0], beat_templates[2], beat_templates[3], beat_templates[4]]

    beats: list[Any] = []
    for index, (beat_key, beat_goal) in enumerate(beat_templates, start=1):
        must_show = _build_beat_must_show(
            beat_key,
            product_name=product_name,
            product_problem=product_problem,
            proof_point=proof_point,
        )
        must_say = _build_beat_must_say(
            beat_key,
            updated_brief=updated_brief,
            product_problem=product_problem,
            proof_point=proof_point,
        )
        beats.append(
            storyboard_beat_factory(
                beat_id=f"beat_{index}_{beat_key}",
                beat_goal=beat_goal,
                visual_intent=_build_beat_visual_intent(
                    beat_key,
                    updated_brief=updated_brief,
                    product_name=product_name,
                    product_problem=product_problem,
                    proof_point=proof_point,
                ),
                spoken_intent=_build_beat_spoken_intent(
                    beat_key,
                    updated_brief=updated_brief,
                    product_name=product_name,
                    product_problem=product_problem,
                    winning_angle=winning_angle,
                ),
                subtitle_intent=_build_beat_subtitle_intent(
                    beat_key,
                    updated_brief=updated_brief,
                    product_problem=product_problem,
                    proof_point=proof_point,
                ),
                proof_insertion=proof_point if beat_key == "proof" else None,
                transition_rule="hard_cut" if beat_key != "cta" else "hold_and_resolve",
                reference_dimensions=_reference_dimensions_for_beat(beat_key, reference_dimension_cards),
                must_show=must_show,
                must_say=must_say,
                emotion_target=_beat_emotion_target(beat_key),
                retention_trigger=_beat_retention_trigger(beat_key),
                proof_requirement=_beat_proof_requirement(beat_key, proof_point),
                forbidden_moves=_beat_forbidden_moves(beat_key),
                line_budget_chars=_beat_line_budget(beat_key, field_name="narration"),
                subtitle_budget_chars=_beat_line_budget(beat_key, field_name="subtitle"),
            )
        )
    return beats


def _build_beat_visual_intent(
    beat_key: str,
    *,
    updated_brief: Any,
    product_name: str,
    product_problem: str,
    proof_point: str,
) -> str:
    mapping = {
        "hook": f"{product_problem}가 즉시 보이는 생활 장면 또는 표정 컷으로 시작합니다.",
        "problem": f"타겟이 {product_problem}를 반복적으로 겪는 상황을 더 명확히 보여줍니다.",
        "solution": f"{product_name} 등장 컷에서 해결의 시작이 한눈에 보이게 합니다.",
        "proof": f"{proof_point}가 실제로 느껴지는 근접 데모 컷을 넣습니다.",
        "cta": f"{updated_brief.cta_direction or '행동 유도'}가 화면에서 바로 보이게 마무리합니다.",
    }
    return mapping.get(beat_key, "핵심 메시지를 시각적으로 명확히 보여줍니다.")


def _build_beat_spoken_intent(
    beat_key: str,
    *,
    updated_brief: Any,
    product_name: str,
    product_problem: str,
    winning_angle: Mapping[str, Any],
) -> str:
    mapping = {
        "hook": f"{product_problem}를 한 문장으로 찌르며 {winning_angle.get('title', updated_brief.hook_direction or '추천 훅')} 감각을 살립니다.",
        "problem": "타겟이 왜 이 문제에 즉시 반응하는지 공감 언어로 압축합니다.",
        "solution": f"{product_name}가 문제를 어떻게 끊는지 짧고 직설적으로 설명합니다.",
        "proof": "과장 없이 구체 근거와 체감 포인트를 붙여 신뢰를 만듭니다.",
        "cta": updated_brief.cta_direction or "다음 행동을 바로 제안합니다.",
    }
    return mapping.get(beat_key, updated_brief.core_message or "핵심 메시지를 전달합니다.")


def _build_beat_subtitle_intent(
    beat_key: str,
    *,
    updated_brief: Any,
    product_problem: str,
    proof_point: str,
) -> str:
    mapping = {
        "hook": f"{product_problem}를 짧은 키워드 자막으로 먼저 박습니다.",
        "problem": "공감 포인트를 1문장 이내로 잘라 보여줍니다.",
        "solution": updated_brief.core_message or "핵심 해결 문장을 자막으로 강조합니다.",
        "proof": f"{proof_point}를 근거형 자막으로 보여줍니다.",
        "cta": updated_brief.cta_direction or "CTA 키워드를 마지막 자막으로 고정합니다.",
    }
    return mapping.get(beat_key, updated_brief.core_message or "핵심 문장을 자막으로 강조합니다.")


def _reference_dimensions_for_beat(
    beat_key: str,
    reference_dimension_cards: list[Any],
) -> list[str]:
    dimension_ids = [card.dimension_id for card in reference_dimension_cards]
    if beat_key == "hook":
        preferred = ["hook_idea", "edit_pace", "subtitle_style"]
    elif beat_key == "problem":
        preferred = ["structure", "tone"]
    elif beat_key == "solution":
        preferred = ["structure", "tone", "narration"]
    elif beat_key == "proof":
        preferred = ["proof", "subtitle_style"]
    else:
        preferred = ["cta", "structure"]
    ordered = [dimension for dimension in preferred if dimension in dimension_ids]
    return ordered or dimension_ids[:2]


def _build_filming_guide_blueprint(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    storyboard_rewrite_plan: list[Any],
    reference_dimension_cards: list[Any],
    selection_policy: dict[str, Any],
) -> dict[str, Any]:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    face_plan = _first_non_empty((state.get("filled_slots", {}) or {}).get("face_plan"), "제품/손 위주")
    must_capture_shots = [f"{beat.beat_goal}를 보여주는 핵심 샷" for beat in storyboard_rewrite_plan]
    return {
        "camera_energy": _first_non_empty(benchmark_dna.get("edit_rhythm"), updated_brief.editing_direction, "balanced"),
        "subtitle_system": _first_non_empty(benchmark_dna.get("subtitle_style"), "핵심 키워드만 강조"),
        "face_exposure": face_plan,
        "must_capture_shots": must_capture_shots,
        "editing_rules": _dedupe(
            [
                *selection_policy.get("borrow_rules", []),
                f"CTA는 {updated_brief.cta_direction}가 즉시 보이게 자막과 화면을 정렬합니다.",
            ]
        )[:6],
        "proof_focus": next((beat.proof_insertion for beat in storyboard_rewrite_plan if beat.proof_insertion), ""),
        "reference_dimensions": [card.dimension_id for card in reference_dimension_cards],
        "execution_contract": [
            {
                "beat_id": beat.beat_id,
                "must_show": list(beat.must_show),
                "must_say": list(beat.must_say),
                "emotion_target": beat.emotion_target,
                "retention_trigger": beat.retention_trigger,
                "proof_requirement": beat.proof_requirement,
                "forbidden_moves": list(beat.forbidden_moves),
            }
            for beat in storyboard_rewrite_plan
        ],
    }


def _build_script_blueprint(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    storyboard_rewrite_plan: list[Any],
    winning_angle: dict[str, Any],
) -> dict[str, Any]:
    product_facts = dict(state.get("product_facts", {}) or {})
    product_name = _first_non_empty(product_facts.get("product_name"), "상품")
    product_problem = _first_non_empty(product_facts.get("problem_statement"), "불편")
    proof_point = _first_non_empty(_first_list_item(product_facts.get("proof_points")), "핵심 장점")
    return {
        "hook_line_candidates": _dedupe(
            [
                f"{product_problem}, 아직도 그냥 참고 넘기고 있나요?",
                f"{product_name} 하나로 {updated_brief.core_message}",
                f"{winning_angle.get('title', updated_brief.hook_direction or '문제 제기형')}으로 시작하고 바로 해결 장면으로 전환",
            ]
        )[:3],
        "beat_script_outline": [
            {
                "beat_id": beat.beat_id,
                "spoken_intent": beat.spoken_intent,
                "subtitle_intent": beat.subtitle_intent,
            }
            for beat in storyboard_rewrite_plan
        ],
        "cta_variants": _dedupe(
            [
                updated_brief.cta_direction or "상세페이지 클릭 유도",
                f"지금 {product_name} 상세페이지에서 바로 확인해 보세요.",
                f"{proof_point}가 궁금하면 바로 다음 화면으로 이동하세요.",
            ]
        )[:3],
        "banned_phrases": _build_avoid_phrases(dict(state.get("claim_safety_report", {}) or {})),
        "execution_contract": [
            {
                "beat_id": beat.beat_id,
                "must_say": list(beat.must_say),
                "line_budget_chars": beat.line_budget_chars,
                "subtitle_budget_chars": beat.subtitle_budget_chars,
                "forbidden_moves": list(beat.forbidden_moves),
            }
            for beat in storyboard_rewrite_plan
        ],
    }


def _build_planning_trace(
    state: Mapping[str, Any],
    *,
    selection_policy: dict[str, Any],
    winning_angle: dict[str, Any],
    quality_scores: dict[str, float],
    approval_blockers: list[str],
) -> dict[str, Any]:
    return {
        "selection_profile": {
            "selected_dimensions": _build_selected_dimensions(state),
            "selection_note": _build_reference_selection_note(state),
            "preferred_dimensions": list(selection_policy.get("preferred_dimensions") or []),
            "avoided_dimensions": list(selection_policy.get("avoided_dimensions") or []),
            "dimension_strengths": dict(selection_policy.get("dimension_strengths") or {}),
        },
        "quality_gate": {
            "overall": quality_scores.get("overall"),
            "approval_blockers": list(approval_blockers),
        },
        "execution_contract_summary": {
            "priority_dimensions": list(selection_policy.get("priority_dimensions") or []),
            "winning_angle": str(winning_angle.get("title") or ""),
            "must_keep_count": len(list(dict(state.get("creative_brief_review", {}) or {}).get("must_keep_signals") or [])),
        },
    }


def _build_beat_must_show(
    beat_key: str,
    *,
    product_name: str,
    product_problem: str,
    proof_point: str,
) -> list[str]:
    mapping = {
        "hook": [product_problem],
        "problem": [product_problem],
        "solution": [product_name],
        "proof": [proof_point],
        "cta": [product_name, "CTA 화면"],
    }
    return _normalize_string_values(mapping.get(beat_key, []))


def _build_beat_must_say(
    beat_key: str,
    *,
    updated_brief: Any,
    product_problem: str,
    proof_point: str,
) -> list[str]:
    mapping = {
        "hook": [updated_brief.hook_direction or product_problem],
        "problem": [product_problem],
        "solution": [updated_brief.core_message],
        "proof": [proof_point],
        "cta": [updated_brief.cta_direction or "지금 바로 확인하기"],
    }
    return _normalize_string_values(mapping.get(beat_key, []))


def _beat_emotion_target(beat_key: str) -> str:
    return {
        "hook": "멈칫함",
        "problem": "공감",
        "solution": "안도감",
        "proof": "신뢰",
        "cta": "즉시 행동",
    }.get(beat_key, "이해")


def _beat_retention_trigger(beat_key: str) -> str:
    return {
        "hook": "첫 문장 충격",
        "problem": "내 얘기 같은 불편 공감",
        "solution": "문제 해결 전환",
        "proof": "왜 믿어야 하는지 증명",
        "cta": "행동 문장 고정",
    }.get(beat_key, "리듬 유지")


def _beat_proof_requirement(beat_key: str, proof_point: str) -> str | None:
    if beat_key == "proof":
        return proof_point
    if beat_key == "solution":
        return "해결 장면이 실제 사용 맥락과 연결돼야 함"
    return None


def _beat_forbidden_moves(beat_key: str) -> list[str]:
    mapping = {
        "hook": ["설명을 길게 시작하지 않는다"],
        "problem": ["문제를 두 문장 이상 반복하지 않는다"],
        "solution": ["기능만 나열하지 않는다"],
        "proof": ["근거 없는 체감 과장을 쓰지 않는다"],
        "cta": ["모호한 CTA로 닫지 않는다"],
    }
    return list(mapping.get(beat_key, []))


def _beat_line_budget(beat_key: str, *, field_name: str) -> int:
    if field_name == "subtitle":
        return {
            "hook": 16,
            "problem": 18,
            "solution": 18,
            "proof": 14,
            "cta": 16,
        }.get(beat_key, 18)
    return {
        "hook": 34,
        "problem": 36,
        "solution": 38,
        "proof": 34,
        "cta": 30,
    }.get(beat_key, 36)


def _build_quality_scores(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    clarifying_questions: list[Any],
    reference_dimension_cards: list[Any],
    evidence_pack: list[Any],
    storyboard_rewrite_plan: list[Any],
    script_blueprint: dict[str, Any],
) -> dict[str, float]:
    selected_dimensions = _build_selected_dimensions(state)
    selection_fidelity = 0.7
    if selected_dimensions:
        selection_fidelity += 0.05 * min(len(reference_dimension_cards), 4)
    if _build_reference_selection_note(state):
        selection_fidelity += 0.04

    evidence_coverage = 0.68 + (0.04 * min(len(evidence_pack), 5))
    if _first_list_item((state.get("product_facts", {}) or {}).get("proof_points")):
        evidence_coverage += 0.06

    persuasion_potential = 0.66
    if updated_brief.hook_direction:
        persuasion_potential += 0.08
    if updated_brief.core_message:
        persuasion_potential += 0.08
    if updated_brief.cta_direction:
        persuasion_potential += 0.06

    production_feasibility = 0.7
    if storyboard_rewrite_plan:
        production_feasibility += 0.06
    if len(storyboard_rewrite_plan) <= 5:
        production_feasibility += 0.05
    if (state.get("filled_slots", {}) or {}).get("target_duration_sec"):
        production_feasibility += 0.04

    originality = 0.78 + (0.02 * min(len(_build_copy_guardrails(state)), 3))
    if any(card.action == "avoid" for card in reference_dimension_cards):
        originality += 0.06

    script_readiness = 0.7
    if script_blueprint.get("hook_line_candidates"):
        script_readiness += 0.08
    if script_blueprint.get("cta_variants"):
        script_readiness += 0.06
    if len(script_blueprint.get("beat_script_outline") or []) == len(storyboard_rewrite_plan):
        script_readiness += 0.06
    if clarifying_questions:
        script_readiness -= 0.12

    scores = {
        "selection_fidelity": round(min(max(selection_fidelity, 0.0), 0.99), 2),
        "evidence_coverage": round(min(max(evidence_coverage, 0.0), 0.99), 2),
        "persuasion_potential": round(min(max(persuasion_potential, 0.0), 0.99), 2),
        "production_feasibility": round(min(max(production_feasibility, 0.0), 0.99), 2),
        "originality": round(min(max(originality, 0.0), 0.99), 2),
        "script_readiness": round(min(max(script_readiness, 0.0), 0.99), 2),
    }
    scores["overall"] = round(sum(scores.values()) / len(scores), 2)
    return scores


def _build_approval_blockers(
    state: Mapping[str, Any],
    *,
    clarifying_questions: list[Any],
    quality_scores: dict[str, float],
    reference_dimension_cards: list[Any],
) -> list[str]:
    blockers: list[str] = []
    if clarifying_questions:
        blockers.append(f"{clarifying_questions[0].title} 확인이 아직 남아 있습니다.")
    if _build_selected_dimensions(state) and not reference_dimension_cards:
        blockers.append("선택한 레퍼런스 차원이 planning 결과에 아직 반영되지 않았습니다.")
    if quality_scores.get("selection_fidelity", 0.0) < 0.85:
        blockers.append("레퍼런스 선택 반영도가 아직 부족합니다.")
    if quality_scores.get("evidence_coverage", 0.0) < 0.82:
        blockers.append("상품 근거와 벤치마크 근거를 더 촘촘하게 연결해야 합니다.")
    if quality_scores.get("script_readiness", 0.0) < 0.84:
        blockers.append("guide/script로 바로 전개할 수 있는 정도까지 구조가 덜 닫혔습니다.")
    if quality_scores.get("overall", 0.0) < 0.86:
        blockers.append("planning 품질 게이트 점수가 승인 기준에 아직 못 미칩니다.")
    return _dedupe(blockers)


def _build_avoid_phrases(claim_safety_report: Mapping[str, Any]) -> list[str]:
    risky_claims = [str(item).strip() for item in claim_safety_report.get("risky_claims", []) or [] if str(item).strip()]
    return risky_claims[:5]
