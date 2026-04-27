from __future__ import annotations

from typing import Any

from src.platform.planning.pt2_question_selector import select_pt2_detail_questions


def build_pt2_detail_gap_state(
    *,
    canonical_slot_state: dict[str, Any],
    slot_readiness: dict[str, Any],
    planning_readiness: dict[str, Any],
    pt2_answer_counts: dict[str, int] | None = None,
    max_questions_per_slot: int = 2,
) -> dict[str, Any]:
    missing_slots = _normalize_string_list(canonical_slot_state.get("missing_slots"))
    blocking_slots = set(_normalize_string_list(planning_readiness.get("blocking_slots")))
    weak_slots = set(_normalize_string_list(planning_readiness.get("weak_slots")))
    answer_counts = dict(pt2_answer_counts or {})
    can_generate_filming_guide = bool(planning_readiness.get("can_generate_filming_guide"))
    if can_generate_filming_guide and not blocking_slots:
        return {
            "gaps": [],
            "next_question": None,
            "is_sufficient": True,
            "answered_counts": answer_counts,
            "exhausted_slots": [],
            "remaining_gap_count": 0,
            "max_questions_per_slot": max_questions_per_slot,
            "completion_reason": "filming_guide_ready_without_blocking_slots",
        }

    gaps, exhausted_slots = select_pt2_detail_questions(
        missing_slots=missing_slots,
        blocking_slots=blocking_slots,
        weak_slots=weak_slots,
        slot_readiness=slot_readiness,
        answer_counts=answer_counts,
        filled_slots=dict(canonical_slot_state.get("filled_slots") or {}),
        max_questions_per_slot=max_questions_per_slot,
    )

    next_gap = gaps[0] if gaps else None
    return {
        "gaps": gaps,
        "next_question": next_gap,
        "is_sufficient": not gaps and (can_generate_filming_guide or bool(exhausted_slots)),
        "answered_counts": answer_counts,
        "exhausted_slots": exhausted_slots,
        "remaining_gap_count": len(gaps),
        "max_questions_per_slot": max_questions_per_slot,
    }


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        value = [value]
    result: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _safe_int(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
