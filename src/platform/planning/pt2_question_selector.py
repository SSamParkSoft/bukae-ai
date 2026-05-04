from __future__ import annotations

from typing import Any

from src.agent.interview_slots import slot_label
DETAIL_PRIORITY = [
    "proof_source",
    "main_benefit",
    "core_message",
    "target_reaction",
    "viewer_problem",
    "hook_point",
    "target_audience",
    "cta_goal",
    "benchmark_transfer_intent",
    "story_direction",
    "production_constraints",
    "core_subject",
]

DETAIL_ELIGIBLE_SLOTS = set(DETAIL_PRIORITY)

DETAIL_CRITICAL_SLOTS = {
    "proof_source",
    "main_benefit",
    "target_reaction",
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
        if slot not in DETAIL_ELIGIBLE_SLOTS or slot in seen_slots:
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
        if _is_pt2_gap_already_actionable(
            slot=slot,
            score=score,
            answer_count=answer_count,
            slot_readiness=slot_readiness,
            filled_slots=filled,
        ):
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


def _is_pt2_gap_already_actionable(
    *,
    slot: str,
    score: int,
    answer_count: int,
    slot_readiness: dict[str, Any],
    filled_slots: dict[str, Any],
) -> bool:
    if answer_count < 1:
        return False
    # PT2 is not a creative-direction workshop. Once the LLM evaluator marks a
    # user answer usable, the planner should infer adjacent framing instead of
    # asking the user to write the director/copywriter layer.
    if score >= 2 and slot in {
        "target_audience",
        "viewer_problem",
        "main_benefit",
        "target_reaction",
        "proof_source",
        "cta_goal",
        "benchmark_transfer_intent",
        "production_constraints",
    }:
        return True
    if slot in {
        "proof_source",
        "main_benefit",
        "viewer_problem",
        "benchmark_transfer_intent",
        "production_constraints",
    }:
        return _is_core_story_context_actionable(slot_readiness=slot_readiness, filled_slots=filled_slots)
    return False


def _is_core_story_context_actionable(
    *,
    slot_readiness: dict[str, Any],
    filled_slots: dict[str, Any],
) -> bool:
    proof_item = dict(slot_readiness.get("proof_source") or {})
    proof_score = _safe_int(proof_item.get("score"), default=0)
    proof_text = " ".join(
        str(value or "")
        for value in (
            filled_slots.get("proof_source"),
            filled_slots.get("product_proof"),
            filled_slots.get("shoot_environment"),
            filled_slots.get("pt2_context_evidence"),
            proof_item.get("value_preview"),
            proof_item.get("reason"),
        )
    )
    if proof_score < 2 or not _looks_like_shootable_proof(proof_text):
        return False
    benefit_problem_text = " ".join(
        str(value or "")
        for value in (
            filled_slots.get("main_benefit"),
            filled_slots.get("viewer_problem"),
            filled_slots.get("product_problem"),
            filled_slots.get("core_message"),
            filled_slots.get("pt2_context_evidence"),
        )
    )
    return _looks_like_user_pain_or_benefit(benefit_problem_text)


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


def _looks_like_user_pain_or_benefit(value: str) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return False
    terms = [
        "번거",
        "귀찮",
        "편",
        "시간",
        "스트레스",
        "손",
        "닿",
        "허리",
        "직접",
        "매번",
        "반복",
        "해방",
        "쓸어",
        "청소",
    ]
    return any(term in text for term in terms)


def _gap_severity(
    *,
    slot: str,
    score: int,
    missing_slots: list[str],
    blocking_slots: set[str],
    weak_slots: set[str],
) -> str | None:
    if slot in blocking_slots:
        return "blocking"
    if slot in weak_slots:
        return "weak"
    if slot in missing_slots and score <= 1:
        return "blocking" if slot in DETAIL_CRITICAL_SLOTS else "weak"
    if (slot in missing_slots and score <= 2) or (score == 2 and slot in DETAIL_CRITICAL_SLOTS):
        return "weak"
    return None


def detail_question_for_slot(slot: str, *, severity: str) -> str:
    prompts = {
        "core_subject": "레퍼런스 구조를 상품홍보로 바꾸려면 대상이 선명해야 합니다. 상품명, 모델명, 가격대, 핵심 기능을 기획에 바로 쓸 수 있게 알려주세요.",
        "target_audience": "레퍼런스는 특정 시청자의 반응을 노립니다. 이 상품에 바로 반응할 사람은 바쁜 직장인, 반려동물 가구, 아이 있는 집, 허리 숙이기 힘든 사람 중 어디에 가장 가까운가요?",
        "viewer_problem": "레퍼런스는 초반에 문제를 먼저 찔러 시선을 잡습니다. 이 상품홍보에서 먼저 보여줄 불편은 시간 낭비, 몸을 숙이는 동작, 반복 청소 중 무엇에 가장 가까운가요?",
        "main_benefit": "레퍼런스는 한 가지 메시지를 반복해 기억시킵니다. 이 상품에서 남길 변화는 편리함, 시간 절약, 더 깨끗한 청소 중 무엇에 가장 가까운가요?",
        "target_reaction": "레퍼런스는 공감, 신뢰, 구매 욕구 같은 반응을 유도합니다. 이 영상에서 가장 만들고 싶은 반응은 구매 욕구, 신뢰, 공감, 저장/비교 욕구 중 무엇인가요?",
        "proof_source": "레퍼런스는 말보다 화면 근거로 설득합니다. 그 장점을 믿게 만들 실제 장면, 비교, 수치, 후기 중 무엇을 보여줄 수 있나요?",
        "cta_goal": "레퍼런스는 마지막 행동 유도가 분명할수록 전환이 좋아집니다. 영상 마지막에 사용자가 실제로 어떤 행동을 하길 원하는지 한 가지로 정해 주세요.",
        "benchmark_transfer_intent": "레퍼런스의 문구가 아니라 구조를 가져와야 합니다. 가져올 요소는 훅, 전후 비교, 빠른 컷 전환, 자막 톤 중 무엇에 가장 가까운가요?",
        "production_constraints": "레퍼런스 구조를 실제 촬영으로 바꾸려면 제약이 필요합니다. 촬영할 수 없는 조건이 있다면 장소, 인물 노출, 사용 가능한 소스 기준으로 알려주세요.",
    }
    base = prompts.get(slot) or f"{slot_label(slot)}을(를) 더 구체적으로 설명해 주세요."
    if severity == "blocking":
        return base
    return f"{base} 지금 값은 방향은 맞지만 디테일이 부족합니다."


def reference_insight_for_slot(slot: str) -> str:
    insights = {
        "target_audience": "레퍼런스의 반응 유도 구조는 타겟이 좁을수록 강해집니다.",
        "viewer_problem": "레퍼런스의 훅 구조는 상품이 해결할 문제가 선명할수록 초반 이탈을 줄입니다.",
        "main_benefit": "레퍼런스의 메시지 반복 구조는 제품 변화가 구체적일수록 설득력이 생깁니다.",
        "target_reaction": "레퍼런스의 반응 유도 구조는 원하는 감정과 행동이 선명할수록 CTA까지 자연스럽게 이어집니다.",
        "proof_source": "레퍼런스의 신뢰 구조는 실제 근거 장면이 있어야 광고처럼 보이지 않습니다.",
        "cta_goal": "레퍼런스의 마무리 구조는 행동 유도가 구체적이어야 닫힙니다.",
        "benchmark_transfer_intent": "레퍼런스 차용 방식이 선명해야 구조 적용이 복제처럼 보이지 않습니다.",
        "production_constraints": "레퍼런스 구조를 촬영가이드로 바꾸려면 실행 제약이 명확해야 합니다.",
        "core_subject": "상품 정보가 구체적이어야 레퍼런스 구조를 실제 장면과 카피로 변환할 수 있습니다.",
    }
    return insights.get(slot) or f"{slot_label(slot)}의 디테일이 기획안 품질을 좌우합니다."


def _safe_int(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
