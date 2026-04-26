from __future__ import annotations

from typing import Any

from src.agent.interview_slots import slot_label
from src.platform.planning.pt1_question_profiles import PRODUCT_PROMOTION_REQUIRED_SLOTS

DETAIL_PRIORITY = [
    "proof_source",
    "main_benefit",
    "viewer_problem",
    "target_audience",
    "cta_goal",
    "benchmark_transfer_intent",
    "production_constraints",
    "core_subject",
]

DETAIL_CRITICAL_SLOTS = {
    "proof_source",
    "main_benefit",
    "viewer_problem",
    "cta_goal",
    "production_constraints",
}


def select_pt2_detail_questions(
    *,
    missing_slots: list[str],
    blocking_slots: set[str],
    weak_slots: set[str],
    slot_readiness: dict[str, Any],
    answer_counts: dict[str, int],
    filled_slots: dict[str, Any] | None = None,
    max_questions_per_slot: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    gaps: list[dict[str, Any]] = []
    exhausted_slots: list[str] = []
    seen_slots: set[str] = set()
    filled = dict(filled_slots or {})

    for slot in DETAIL_PRIORITY:
        if slot not in PRODUCT_PROMOTION_REQUIRED_SLOTS or slot in seen_slots:
            continue
        slot_item = dict(slot_readiness.get(slot) or {})
        score = _safe_int(slot_item.get("score"), default=0)
        severity = _gap_severity(
            slot=slot,
            score=score,
            missing_slots=missing_slots,
            blocking_slots=blocking_slots,
            weak_slots=weak_slots,
        )
        if not severity:
            continue

        answer_count = _safe_int(answer_counts.get(slot), default=0)
        if _is_pt2_weak_gap_already_actionable(slot=slot, score=score, severity=severity, answer_count=answer_count):
            continue
        if _is_production_constraint_covered_by_proof(
            slot=slot,
            score=score,
            severity=severity,
            slot_readiness=slot_readiness,
            filled_slots=filled,
        ):
            continue
        if answer_count >= max_questions_per_slot:
            exhausted_slots.append(slot)
            continue

        seen_slots.add(slot)
        gaps.append(
            {
                "slot": slot,
                "severity": severity,
                "score": score,
                "answer_count": answer_count,
                "reason": str(slot_item.get("reason") or "").strip(),
                "question": detail_question_for_slot(slot, severity=severity),
                "reference_insight": reference_insight_for_slot(slot),
            }
        )

    return gaps, exhausted_slots


def _is_pt2_weak_gap_already_actionable(
    *,
    slot: str,
    score: int,
    severity: str,
    answer_count: int,
) -> bool:
    if severity != "weak" or score < 2 or answer_count < 1:
        return False
    # PT2 is not a creative-direction workshop. Once the user gives one usable
    # answer for these slots, the planner should infer the remaining framing.
    return slot in {
        "proof_source",
        "main_benefit",
        "viewer_problem",
        "benchmark_transfer_intent",
        "production_constraints",
    }


def _is_production_constraint_covered_by_proof(
    *,
    slot: str,
    score: int,
    severity: str,
    slot_readiness: dict[str, Any],
    filled_slots: dict[str, Any],
) -> bool:
    if slot != "production_constraints" or severity == "blocking" and score <= 0:
        return False
    proof_item = dict(slot_readiness.get("proof_source") or {})
    proof_score = _safe_int(proof_item.get("score"), default=0)
    proof_text = " ".join(
        str(value or "")
        for value in (
            filled_slots.get("proof_source"),
            filled_slots.get("product_proof"),
            filled_slots.get("shoot_environment"),
            proof_item.get("value_preview"),
            proof_item.get("reason"),
        )
    )
    return proof_score >= 2 and _looks_like_shootable_proof(proof_text)


def _looks_like_shootable_proof(value: str) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return False
    scene_terms = [
        "식탁",
        "바닥",
        "거실",
        "주방",
        "책상",
        "소파",
        "아래",
        "위",
        "먼지",
        "가루",
        "머리카락",
        "반려동물",
        "털",
        "흡입",
        "제거",
        "전후",
        "비교",
        "테스트",
        "데모",
        "장면",
        "촬영",
        "왕복",
    ]
    return sum(1 for term in scene_terms if term in text) >= 2


def _gap_severity(
    *,
    slot: str,
    score: int,
    missing_slots: list[str],
    blocking_slots: set[str],
    weak_slots: set[str],
) -> str | None:
    if slot in blocking_slots or score <= 1:
        return "blocking"
    if slot in weak_slots or (slot in missing_slots and score <= 2) or (score == 2 and slot in DETAIL_CRITICAL_SLOTS):
        return "weak"
    return None


def detail_question_for_slot(slot: str, *, severity: str) -> str:
    prompts = {
        "core_subject": "상품명, 모델명, 가격대, 핵심 기능을 기획에 바로 쓸 수 있게 더 구체적으로 알려주세요.",
        "target_audience": "이 영상을 보고 바로 반응해야 하는 사람을 한 부류로 더 좁혀 주세요. 어떤 상황의 사람인가요?",
        "viewer_problem": "그 사람이 실제로 겪는 불편을 한 장면으로 떠오를 정도로 구체적으로 설명해 주세요.",
        "main_benefit": "이 상품을 꼭 선택해야 하는 핵심 장점 한 가지를 일반론 말고 설득 포인트 중심으로 말해 주세요.",
        "proof_source": "그 장점을 믿게 만들 실제 장면, 비교, 수치, 후기 중 무엇을 보여줄 수 있는지 구체적으로 알려주세요.",
        "cta_goal": "영상 마지막에 사용자가 실제로 어떤 행동을 하길 원하는지 한 가지로 정해 주세요.",
        "benchmark_transfer_intent": "벤치마킹 영상의 어떤 구조를 우리 영상에 가져오고 싶은지 한 문장으로 정리해 주세요.",
        "production_constraints": "실제로 촬영할 수 없는 조건이 있다면 장소, 인물 노출, 사용 가능한 소스 기준으로 알려주세요.",
    }
    base = prompts.get(slot) or f"{slot_label(slot)}을(를) 더 구체적으로 설명해 주세요."
    if severity == "blocking":
        return base
    return f"{base} 지금 값은 방향은 맞지만 디테일이 부족합니다."


def reference_insight_for_slot(slot: str) -> str:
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


def _safe_int(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
