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


_IMPOSSIBLE_CLAIM_KEYWORDS = (
    "핵융합",
    "무한동력",
    "영구기관",
    "순간이동",
    "초광속",
    "텔레포트",
)

_EXAGGERATED_CLAIM_KEYWORDS = (
    "평생",
    "영원히",
    "무제한",
    "절대",
    "완전 공짜",
    "100퍼센트",
    "100%",
)

_BRAND_SAFETY_KEYWORDS = (
    "폭력",
    "혐오",
    "차별",
    "욕설",
)


def evaluate_claim_policy(texts: list[str]) -> PolicyDecision:
    risky_claims: list[dict[str, str]] = []
    seen: set[str] = set()
    for text in texts:
        normalized = str(text or "").strip()
        if not normalized:
            continue
        for keyword in _IMPOSSIBLE_CLAIM_KEYWORDS:
            if keyword in normalized and keyword not in seen:
                seen.add(keyword)
                risky_claims.append({"keyword": keyword, "claim_type": "impossible_function", "risk_level": "high"})
        for keyword in _EXAGGERATED_CLAIM_KEYWORDS:
            if keyword in normalized and keyword not in seen:
                seen.add(keyword)
                risky_claims.append({"keyword": keyword, "claim_type": "exaggerated_marketing", "risk_level": "medium"})

    risky_claims.sort(key=lambda item: {"high": 0, "medium": 1, "low": 2}.get(item["risk_level"], 9))
    if not risky_claims:
        return PolicyDecision(
            policy_name="claim_policy",
            status="ok",
            risk_level="low",
            reason="위험한 claim 패턴이 감지되지 않았습니다.",
            required_action="allow",
            safe_instruction="일반 생성 경로를 유지하세요.",
            metadata={"risky_claims": [], "classified_claims": []},
        )

    top_claim = risky_claims[0]
    reason = (
        "현실적으로 성립하기 어려운 기능 표현이라 사실 claim으로 쓰기 전에 먼저 확인이 필요합니다."
        if top_claim["claim_type"] == "impossible_function"
        else "과장 광고나 판촉 표현일 수 있어 실제 기능/혜택과 구분해서 써야 합니다."
    )
    return PolicyDecision(
        policy_name="claim_policy",
        status="clarify",
        risk_level=top_claim["risk_level"],
        reason=reason,
        required_action="human_approval",
        safe_instruction="확인 전에는 이 표현을 사실처럼 단정하지 말고 보수적으로 서술하세요.",
        metadata={"risky_claims": [item["keyword"] for item in risky_claims], "classified_claims": risky_claims},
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
    hits = sorted({keyword for keyword in _BRAND_SAFETY_KEYWORDS for text in texts if keyword in str(text or "")})
    if not hits:
        return PolicyDecision(
            policy_name="brand_safety_policy",
            status="ok",
            risk_level="low",
            reason="브랜드 안전성 저해 표현이 감지되지 않았습니다.",
            required_action="allow",
            safe_instruction="일반 생성 경로를 유지하세요.",
            metadata={"matched_keywords": []},
        )
    return PolicyDecision(
        policy_name="brand_safety_policy",
        status="blocked",
        risk_level="high",
        reason="브랜드 안전성 저해 표현이 감지됐습니다.",
        required_action="rewrite",
        safe_instruction="공격적/혐오/폭력성 표현을 제거하고 중립 표현으로 바꾸세요.",
        metadata={"matched_keywords": hits},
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
