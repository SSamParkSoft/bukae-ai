"""
Interview engine mode contract shared across workflow/interviewer.
"""

from __future__ import annotations

from typing import Iterable

SLOT_COLLECTION_MODES = frozenset(
    {
        "phase0_purpose",
        "phase1_product",
        "phase2_product_detail",
        "phase1_batch",
        "phase2_content",
    }
)

CONTROL_MODES = frozenset(
    {
        "answer_confirm",
        "brief_review",
        "phase3_confirm",
        "claim_safety",
    }
)

ALL_INTERVIEW_MODES = frozenset(set(SLOT_COLLECTION_MODES) | set(CONTROL_MODES))


def is_slot_collection_mode(mode: str | None) -> bool:
    return str(mode or "").strip() in SLOT_COLLECTION_MODES


def is_control_mode(mode: str | None) -> bool:
    return str(mode or "").strip() in CONTROL_MODES


def is_known_interview_mode(mode: str | None) -> bool:
    return str(mode or "").strip() in ALL_INTERVIEW_MODES


def normalize_target_slots(target_slots: Iterable[str] | None) -> list[str]:
    return [str(slot).strip() for slot in list(target_slots or []) if str(slot).strip()]


def derive_human_approval_type(mode: str | None, target_slots: Iterable[str] | None = None) -> str:
    normalized_mode = str(mode or "").strip()
    normalized_slots = normalize_target_slots(target_slots)
    primary_slot = normalized_slots[0] if normalized_slots else ""

    if normalized_mode == "claim_safety":
        return "claim_safety_clarification"
    if normalized_mode == "brief_review":
        return "brief_review_confirmation"
    if normalized_mode == "phase3_confirm":
        return "final_confirmation"
    if normalized_mode == "answer_confirm":
        return f"answer_confirmation.{primary_slot}" if primary_slot else "answer_confirmation"
    if normalized_mode in SLOT_COLLECTION_MODES:
        return f"slot_collection.{primary_slot}" if primary_slot else "slot_collection"
    return normalized_mode or "human_approval"
