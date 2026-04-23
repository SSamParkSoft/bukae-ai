from __future__ import annotations

from typing import Any

from src.agent.interview_slots import slot_label
from src.platform.planning.pt1_question_profiles import PRODUCT_PROMOTION_REQUIRED_SLOTS

_DETAIL_PRIORITY = [
    "proof_source",
    "main_benefit",
    "viewer_problem",
    "target_audience",
    "cta_goal",
    "benchmark_transfer_intent",
    "production_constraints",
    "core_subject",
]

_DETAIL_CRITICAL_SLOTS = {
    "proof_source",
    "main_benefit",
    "viewer_problem",
    "cta_goal",
    "production_constraints",
}


def build_pt2_detail_gap_state(
    *,
    canonical_slot_state: dict[str, Any],
    slot_readiness: dict[str, Any],
    planning_readiness: dict[str, Any],
) -> dict[str, Any]:
    missing_slots = _normalize_string_list(canonical_slot_state.get("missing_slots"))
    blocking_slots = set(_normalize_string_list(planning_readiness.get("blocking_slots")))
    weak_slots = set(_normalize_string_list(planning_readiness.get("weak_slots")))
    gaps: list[dict[str, Any]] = []
    seen_slots: set[str] = set()

    for slot in _DETAIL_PRIORITY:
        if slot not in PRODUCT_PROMOTION_REQUIRED_SLOTS or slot in seen_slots:
            continue
        slot_item = dict(slot_readiness.get(slot) or {})
        score = _safe_int(slot_item.get("score"), default=0)
        if slot in blocking_slots or score <= 1:
            severity = "blocking"
        elif slot in weak_slots or (slot in missing_slots and score <= 2) or (score == 2 and slot in _DETAIL_CRITICAL_SLOTS):
            severity = "weak"
        else:
            continue
        seen_slots.add(slot)
        gaps.append(
            {
                "slot": slot,
                "severity": severity,
                "score": score,
                "reason": str(slot_item.get("reason") or "").strip(),
                "question": _detail_question_for_slot(slot, severity=severity),
                "reference_insight": _reference_insight_for_slot(slot),
            }
        )

    next_gap = gaps[0] if gaps else None
    return {
        "gaps": gaps,
        "next_question": next_gap,
        "is_sufficient": not gaps and bool(planning_readiness.get("can_generate_filming_guide")),
    }


def _detail_question_for_slot(slot: str, *, severity: str) -> str:
    prompts = {
        "core_subject": "상품명, 모델명, 가격대, 핵심 기능을 기획에 바로 쓸 수 있게 더 구체적으로 알려주세요.",
        "target_audience": "이 영상을 보고 바로 반응해야 하는 사람을 한 부류로 더 좁혀 주세요. 어떤 상황의 사람인가요?",
        "viewer_problem": "그 사람이 실제로 겪는 불편을 한 장면으로 떠오를 정도로 구체적으로 설명해 주세요.",
        "main_benefit": "이 상품을 꼭 선택해야 하는 핵심 장점 한 가지를 일반론 말고 설득 포인트 중심으로 말해 주세요.",
        "proof_source": "그 장점을 믿게 만들 실제 장면, 비교, 수치, 후기 중 무엇을 보여줄 수 있는지 구체적으로 알려주세요.",
        "cta_goal": "영상 마지막에 사용자가 실제로 어떤 행동을 하길 원하는지 한 가지로 정해 주세요.",
        "benchmark_transfer_intent": "벤치마킹 영상의 어떤 구조를 우리 영상에 가져오고 싶은지 한 문장으로 정리해 주세요.",
        "production_constraints": "지금 촬영 가능한 장소, 인물 노출 여부, 사용 가능한 소스와 제약을 구체적으로 알려주세요.",
    }
    base = prompts.get(slot) or f"{slot_label(slot)}을(를) 더 구체적으로 설명해 주세요."
    if severity == "blocking":
        return base
    return f"{base} 지금 값은 방향은 맞지만 디테일이 부족합니다."


def _reference_insight_for_slot(slot: str) -> str:
    insights = {
        "target_audience": "타겟이 좁아야 훅 문장이 강해집니다.",
        "viewer_problem": "문제가 선명해야 초반 스크롤 정지가 걸립니다.",
        "main_benefit": "장점이 추상적이면 설득 포인트가 약해집니다.",
        "proof_source": "근거 장면이 있어야 광고처럼 보이지 않습니다.",
        "cta_goal": "행동 유도가 구체적이어야 영상이 닫힙니다.",
        "benchmark_transfer_intent": "레퍼런스 차용 방식이 선명해야 구조 적용이 흔들리지 않습니다.",
        "production_constraints": "촬영 제약이 명확해야 실행 가능한 가이드가 나옵니다.",
        "core_subject": "상품 정보가 구체적이어야 장면과 카피가 선명해집니다.",
    }
    return insights.get(slot) or f"{slot_label(slot)}의 디테일이 기획안 품질을 좌우합니다."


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
