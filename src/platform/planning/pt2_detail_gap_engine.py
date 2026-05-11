from __future__ import annotations

from typing import Any

def build_pt2_detail_gap_state(
    *,
    canonical_slot_state: dict[str, Any],
    slot_readiness: dict[str, Any],
    planning_readiness: dict[str, Any],
    pt2_answer_counts: dict[str, int] | None = None,
    max_questions_per_slot: int | None = None,
) -> dict[str, Any]:
    answer_counts = dict(pt2_answer_counts or {})
    next_action = str(planning_readiness.get("next_action") or "").strip().lower()
    finalize_ready = bool(planning_readiness.get("finalize_ready"))
    if next_action not in {"proceed", "ask_one", "blocked"}:
        raise ValueError("planning_readiness.next_action must be proceed, ask_one, or blocked")
    if next_action == "proceed" and not finalize_ready:
        raise ValueError("planning_readiness.next_action=proceed requires finalize_ready=true")
    if next_action != "proceed" and finalize_ready:
        raise ValueError("planning_readiness.next_action conflicts with finalize_ready=true")
    if next_action == "proceed" and finalize_ready:
        return {
            "gaps": [],
            "next_question": None,
            "is_sufficient": True,
            "answered_counts": answer_counts,
            "exhausted_slots": [],
            "remaining_gap_count": 0,
            "max_questions_per_slot": max_questions_per_slot,
            "completion_reason": "llm_next_action_proceed",
            "next_action": "proceed",
        }

    llm_next_question = dict(planning_readiness.get("next_question") or {})
    if next_action in {"ask_one", "blocked"} and llm_next_question:
        next_gap = _normalize_next_question(llm_next_question, fallback_slot=planning_readiness.get("highest_value_question_slot"))
        _validate_next_question_card(next_gap)
        return {
            "gaps": [next_gap],
            "next_question": next_gap,
            "is_sufficient": False,
            "answered_counts": answer_counts,
            "exhausted_slots": [],
            "remaining_gap_count": 1,
            "max_questions_per_slot": max_questions_per_slot,
            "next_action": next_action,
        }
    if next_action in {"ask_one", "blocked"}:
        raise ValueError("planning_readiness.next_question is required when next_action asks a PT2 question")


def _safe_int(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalize_next_question(value: dict[str, Any], *, fallback_slot: Any = None) -> dict[str, Any]:
    slot = str(value.get("slot") or value.get("slot_key") or value.get("slotKey") or fallback_slot or "").strip()
    question = str(value.get("question") or "").strip()
    options = value.get("options") if isinstance(value.get("options"), list) else []
    return {
        "slot": slot,
        "slot_key": slot,
        "question_id": str(value.get("question_id") or value.get("questionId") or f"pt2_q_{slot}").strip(),
        "title": str(value.get("title") or "").strip(),
        "question": question,
        "reference_insight": str(value.get("reference_insight") or value.get("referenceInsight") or "").strip(),
        "reference_application": str(
            value.get("reference_application") or value.get("referenceApplication") or ""
        ).strip(),
        "reason": str(value.get("reason") or value.get("reason_why_asked") or value.get("reasonWhyAsked") or "").strip(),
        "reason_why_asked": str(
            value.get("reason_why_asked") or value.get("reasonWhyAsked") or value.get("reason") or ""
        ).strip(),
        "response_type": str(
            value.get("response_type") or value.get("responseType") or value.get("question_type") or "single_select_with_custom"
        ).strip(),
        "options": options,
        "allow_custom": value.get("allow_custom", value.get("allowCustom", True)) is not False,
        "custom_placeholder": str(
            value.get("custom_placeholder") or value.get("customPlaceholder") or "직접 입력"
        ).strip(),
        "required": value.get("required", True) is not False,
        "priority": _safe_int(value.get("priority"), default=1),
        "question_axis": str(value.get("question_axis") or value.get("questionAxis") or "").strip(),
        "question_source": str(value.get("question_source") or value.get("source") or "llm_readiness").strip(),
    }


def _validate_next_question_card(question: dict[str, Any]) -> None:
    slot = str(question.get("slot") or question.get("slot_key") or "").strip()
    text = str(question.get("question") or "").strip()
    response_type = str(question.get("response_type") or "").strip()
    options = question.get("options") if isinstance(question.get("options"), list) else []
    if not slot or not text:
        raise ValueError("planning_readiness.next_question requires slot and question")
    if "이 레퍼런스의 성공 구조는" not in text or "이걸" not in text:
        raise ValueError("planning_readiness.next_question must use the reference-to-user template")
    if response_type != "single_select_with_custom":
        raise ValueError("planning_readiness.next_question must be single_select_with_custom")
    if question.get("allow_custom") is not True:
        raise ValueError("planning_readiness.next_question.allow_custom must be true")
    if len(options) < 3 or len(options) > 5:
        raise ValueError("planning_readiness.next_question requires 3 to 5 options")
