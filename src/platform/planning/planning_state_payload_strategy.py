from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from src.platform.planning.planning_state_payload_support import (
    _DIMENSION_LABELS,
    _DIMENSION_PRIORITIES,
    _build_copy_guardrails,
    _build_persuasion_structure,
    _build_reference_selection_note,
    _build_reference_selection_profile,
    _build_selected_dimensions,
    _dedupe,
    _first_list_item,
    _first_non_empty,
    _non_empty_list,
)


def _build_reference_dimension_cards(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    reference_dimension_card_factory: Callable[..., Any],
) -> list[Any]:
    selected_dimensions = _build_selected_dimensions(state)
    selection_note = _build_reference_selection_note(state)
    cards: list[Any] = []
    for dimension_id in selected_dimensions[:6]:
        label = _DIMENSION_LABELS.get(dimension_id, dimension_id.replace("_", " ").title())
        evidence = _build_dimension_evidence(dimension_id, state, updated_brief=updated_brief)
        cards.append(
            reference_dimension_card_factory(
                dimension_id=dimension_id,
                label=label,
                action=_derive_dimension_action(dimension_id, selection_note),
                priority=_DIMENSION_PRIORITIES.get(dimension_id, len(cards) + 1),
                rationale=_build_dimension_rationale(dimension_id, state, updated_brief=updated_brief),
                evidence=evidence,
                application_rule=_build_dimension_application_rule(dimension_id, state, updated_brief=updated_brief),
                copy_risk=_build_dimension_copy_risk(dimension_id, state),
            )
        )
    return sorted(cards, key=lambda item: (item.priority, item.dimension_id))


def _build_selection_policy(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    reference_dimension_cards: list[Any],
) -> dict[str, Any]:
    selection_profile = _build_reference_selection_profile(state)
    selection_note = selection_profile["selection_notes"]
    borrow_rules = [
        f"{card.label}: {card.application_rule}"
        for card in reference_dimension_cards
        if card.action in {"keep", "adapt"}
    ]
    adapt_rules = [
        f"{card.label}: {card.rationale}"
        for card in reference_dimension_cards
        if card.action == "adapt"
    ]
    avoid_rules = _dedupe(
        [
            *[f"{card.label}: {card.copy_risk}" for card in reference_dimension_cards if card.action == "avoid"],
            *_build_copy_guardrails(state),
        ]
    )
    return {
        "priority_dimensions": [card.dimension_id for card in reference_dimension_cards[:4]],
        "preferred_dimensions": list(selection_profile["preferred_dimensions"]),
        "avoided_dimensions": list(selection_profile["avoided_dimensions"]),
        "dimension_priorities": dict(selection_profile["dimension_priorities"]),
        "dimension_strengths": dict(selection_profile["dimension_strengths"]),
        "selection_rationale_cards": list(selection_profile["selection_rationale_cards"]),
        "transfer_principle": (
            f"{updated_brief.core_message}를 중심으로 레퍼런스의 구조와 리듬은 유지하되 "
            "표현과 제품 맥락은 현재 프로젝트 기준으로 다시 쓴다."
        ),
        "note_interpretation": selection_note,
        "borrow_rules": borrow_rules,
        "adapt_rules": adapt_rules,
        "avoid_rules": avoid_rules,
        "originality_rule": "레퍼런스의 장면 문맥과 문장을 복제하지 않고 기능적 원리만 차용한다.",
    }


def _build_angle_scorecard(
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
    candidate_angles: list[Any],
    reference_dimension_cards: list[Any],
    angle_score_factory: Callable[..., Any],
) -> tuple[list[Any], dict[str, Any]]:
    selected_dimensions = {card.dimension_id for card in reference_dimension_cards}
    proof_available = bool(_first_list_item((state.get("product_facts", {}) or {}).get("proof_points")))
    scored: list[Any] = []
    for index, angle in enumerate(candidate_angles, start=1):
        text = f"{angle.title} {angle.summary}".lower()
        selection_fit = 0.72 + (0.04 * min(len(selected_dimensions), 4))
        if "문제" in text and "문제" in (updated_brief.hook_direction or ""):
            selection_fit += 0.06
        if "proof" in text or "데모" in text:
            selection_fit += 0.03

        product_fit = 0.7
        if updated_brief.target_audience:
            product_fit += 0.08
        if updated_brief.core_message:
            product_fit += 0.08
        if proof_available:
            product_fit += 0.06

        originality = 0.82 if _build_copy_guardrails(state) else 0.72
        if any(card.action == "avoid" for card in reference_dimension_cards):
            originality += 0.05

        persuasion = 0.68
        if updated_brief.hook_direction:
            persuasion += 0.08
        if updated_brief.cta_direction:
            persuasion += 0.08
        if proof_available:
            persuasion += 0.06

        production = 0.72
        if (state.get("filled_slots", {}) or {}).get("target_duration_sec"):
            production += 0.06
        if (state.get("filled_slots", {}) or {}).get("face_plan"):
            production += 0.03
        if (state.get("filled_slots", {}) or {}).get("narration_type"):
            production += 0.03

        scores = {
            "selection_fidelity": round(min(selection_fit, 0.98), 2),
            "product_fit": round(min(product_fit, 0.98), 2),
            "originality": round(min(originality, 0.98), 2),
            "persuasion": round(min(persuasion, 0.98), 2),
            "production_feasibility": round(min(production, 0.98), 2),
        }
        overall = round(sum(scores.values()) / len(scores), 2)
        scored.append(
            angle_score_factory(
                angle_id=angle.angle_id,
                title=angle.title,
                scores=scores,
                overall=overall,
                recommended=index == 1,
                verdict=(
                    f"{updated_brief.target_audience} 타겟에 맞고 "
                    f"{_DIMENSION_LABELS.get(next(iter(selected_dimensions), 'structure'), '핵심 차원')} 반영도가 높습니다."
                ),
            )
        )

    if not scored:
        fallback = angle_score_factory(
            angle_id="angle_1",
            title="기본 기획 방향",
            scores={
                "selection_fidelity": 0.8,
                "product_fit": 0.8,
                "originality": 0.85,
                "persuasion": 0.78,
                "production_feasibility": 0.8,
            },
            overall=0.81,
            recommended=True,
            verdict="기본 브리프를 기준으로 안전하게 발전시킬 수 있는 방향입니다.",
        )
        scored = [fallback]

    winner = max(scored, key=lambda item: (item.overall, item.scores.get("selection_fidelity", 0.0)))
    winning_angle = {
        "angle_id": winner.angle_id,
        "title": winner.title,
        "overall": winner.overall,
        "score_breakdown": winner.scores,
        "selected_dimensions": [card.dimension_id for card in reference_dimension_cards[:4]],
        "summary": next(
            (angle.summary for angle in candidate_angles if angle.angle_id == winner.angle_id),
            winner.verdict,
        ),
    }
    return scored, winning_angle


def _build_dimension_evidence(
    dimension_id: str,
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
) -> list[str]:
    benchmark_profile = dict((state.get("skeleton_data", {}) or {}).get("benchmark_profile", {}) or {})
    if not benchmark_profile:
        benchmark_profile = dict(state.get("benchmark_profile", {}) or {})
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    product_facts = dict(state.get("product_facts", {}) or {})
    evidence_map = {
        "structure": _non_empty_list(
            " > ".join(_build_persuasion_structure(benchmark_dna)),
            benchmark_dna.get("story_arc"),
            updated_brief.editing_direction,
        ),
        "hook_idea": _non_empty_list(
            benchmark_profile.get("hook_summary"),
            benchmark_dna.get("hook_model"),
            updated_brief.hook_direction,
        ),
        "edit_pace": _non_empty_list(
            benchmark_dna.get("edit_rhythm"),
            updated_brief.editing_direction,
        ),
        "subtitle_style": _non_empty_list(
            benchmark_dna.get("subtitle_style"),
            benchmark_dna.get("subtitle_density"),
        ),
        "tone": _non_empty_list(
            updated_brief.tone_direction,
            dict(state.get("creative_brief", {}) or {}).get("style_preference"),
        ),
        "cta": _non_empty_list(
            updated_brief.cta_direction,
            benchmark_dna.get("cta_style"),
        ),
        "proof": _non_empty_list(
            _first_list_item(product_facts.get("proof_points")),
            benchmark_dna.get("proof_style"),
        ),
        "narration": _non_empty_list(
            product_facts.get("narration_style"),
            benchmark_profile.get("narration_mode"),
        ),
    }
    return evidence_map.get(dimension_id, ["기본 레퍼런스 단서"])[:3]


def _derive_dimension_action(dimension_id: str, selection_note: str) -> str:
    note = selection_note.lower()
    if any(token in note for token in ["피하고", "금지", "avoid", "카피", "과하게"]):
        if dimension_id in {"subtitle_style", "tone"}:
            return "avoid"
    if dimension_id in {"structure", "edit_pace"}:
        return "keep"
    return "adapt"


def _build_dimension_rationale(
    dimension_id: str,
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
) -> str:
    target_audience = updated_brief.target_audience or "핵심 타겟"
    product_name = _first_non_empty((state.get("product_facts", {}) or {}).get("product_name"), "상품")
    rationale_map = {
        "structure": f"{target_audience}이 메시지를 빠르게 이해하려면 문제-해결-증거-CTA 구조를 유지하는 편이 유리합니다.",
        "hook_idea": f"{product_name}의 핵심 문제를 첫 순간에 끌어올려야 스크롤을 멈출 가능성이 높아집니다.",
        "edit_pace": "초반 템포를 유지해야 벤치마크에서 작동하던 집중 곡선을 재현할 수 있습니다.",
        "subtitle_style": "짧고 강한 자막 패턴을 유지해야 핵심 메시지가 무음 시청에서도 전달됩니다.",
        "tone": f"{target_audience}에게 맞는 말투와 온도를 유지해야 공감과 설득이 같이 살아납니다.",
        "cta": "마지막 행동 유도가 약하면 전환 손실이 커지므로 CTA 설계를 따로 닫아야 합니다.",
        "proof": "상품 증거를 중반에 배치해야 훅이 단순 주장으로 끝나지 않습니다.",
        "narration": "나레이션 방식이 확정돼야 컷 길이와 자막량을 맞출 수 있습니다.",
    }
    return rationale_map.get(dimension_id, "레퍼런스 차원을 현재 프로젝트에 맞게 재해석해야 합니다.")


def _build_dimension_application_rule(
    dimension_id: str,
    state: Mapping[str, Any],
    *,
    updated_brief: Any,
) -> str:
    product_name = _first_non_empty((state.get("product_facts", {}) or {}).get("product_name"), "상품")
    proof_point = _first_non_empty(_first_list_item((state.get("product_facts", {}) or {}).get("proof_points")), "핵심 장점")
    rules = {
        "structure": "첫 장면은 문제, 중반은 해결과 proof, 마지막은 CTA로 닫는 구조를 유지합니다.",
        "hook_idea": f"훅은 '{updated_brief.hook_direction}'를 유지하되 제품 문장은 {product_name} 기준으로 새로 씁니다.",
        "edit_pace": "컷 길이는 짧게 유지하되 정보가 필요한 proof 장면만 반 박자 더 잡습니다.",
        "subtitle_style": "자막은 키워드 중심으로 짧게 쓰고 레퍼런스 문장은 직접 재사용하지 않습니다.",
        "tone": f"톤은 '{updated_brief.tone_direction or '생활 밀착형'}'을 유지하되 과장 표현은 줄입니다.",
        "cta": f"CTA는 '{updated_brief.cta_direction}'가 화면과 나레이션에 동시에 보이게 합니다.",
        "proof": f"'{proof_point}'를 보여주는 장면과 자막을 같은 beat에 묶어 증거 체감도를 높입니다.",
        "narration": "나레이션 길이는 자막보다 약간 길게 두고 핵심 키워드는 자막으로 재강조합니다.",
    }
    return rules.get(dimension_id, "레퍼런스의 기능적 원리만 참고하고 현재 상품 맥락으로 재작성합니다.")


def _build_dimension_copy_risk(dimension_id: str, state: Mapping[str, Any]) -> str:
    benchmark_dna = dict(state.get("benchmark_dna", {}) or {})
    if benchmark_dna.get("public_figure_context"):
        return "공인/인물 연상 리스크가 있어 분위기만 참고하고 장면·문구는 새로 설계해야 합니다."
    if dimension_id in {"subtitle_style", "hook_idea", "tone"}:
        return "문장 단위 재사용 위험이 높아 같은 의미라도 표현은 반드시 새로 써야 합니다."
    return "구조와 리듬은 차용 가능하지만 장면 순서와 문구는 1:1 복제하면 안 됩니다."
