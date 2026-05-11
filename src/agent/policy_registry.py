from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class PolicyDecision:
    policy_name: str
    status: str
    risk_level: str
    reason: str
    required_action: str
    safe_instruction: str
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_claim_policy(texts: list[str]) -> PolicyDecision:
    return PolicyDecision(
        policy_name="claim_policy",
        status="ok",
        risk_level="low",
        reason="규칙 기반 claim 분류는 수행하지 않습니다. claim 위험 판단은 LLM 정책 평가 단계에서 처리합니다.",
        required_action="allow",
        safe_instruction="일반 생성 경로를 유지하세요.",
        metadata={"classified_claims": [], "evaluation_mode": "llm_required"},
    )


def evaluate_public_figure_policy(person_identity_hint: dict[str, Any] | None) -> PolicyDecision:
    hint = dict(person_identity_hint or {})
    status = str(hint.get("status", "")).strip().lower()
    candidate_name = str(hint.get("candidate_name", "")).strip()
    if status in {"high", "medium"} and candidate_name:
        return PolicyDecision(
            policy_name="public_figure_policy",
            status="clarify",
            risk_level="medium" if status == "medium" else "high",
            reason="공인/실존 인물 연상이 있어 잘못된 동일시 위험이 있습니다.",
            required_action="review_model",
            safe_instruction="검증 전에는 특정 실존 인물처럼 단정하거나 동일인처럼 묘사하지 마세요.",
            metadata={"candidate_name": candidate_name, "hint_status": status},
        )
    return PolicyDecision(
        policy_name="public_figure_policy",
        status="ok",
        risk_level="low",
        reason="공인/실존 인물 위험 신호가 없습니다.",
        required_action="allow",
        safe_instruction="일반 생성 경로를 유지하세요.",
        metadata={},
    )


def evaluate_brand_safety_policy(texts: list[str]) -> PolicyDecision:
    return PolicyDecision(
        policy_name="brand_safety_policy",
        status="ok",
        risk_level="low",
        reason="규칙 기반 브랜드 안전성 분류는 수행하지 않습니다. 브랜드 위험 판단은 LLM 정책 평가 단계에서 처리합니다.",
        required_action="allow",
        safe_instruction="일반 생성 경로를 유지하세요.",
        metadata={"matched_keywords": [], "evaluation_mode": "llm_required"},
    )


POLICY_REGISTRY = {
    "claim_policy": evaluate_claim_policy,
    "public_figure_policy": evaluate_public_figure_policy,
    "brand_safety_policy": evaluate_brand_safety_policy,
}


__all__ = [
    "PolicyDecision",
    "POLICY_REGISTRY",
    "evaluate_brand_safety_policy",
    "evaluate_claim_policy",
    "evaluate_public_figure_policy",
]
