from __future__ import annotations

from typing import Any

from src.agent.graph_state import AgentState
from src.agent.interview_slots import create_trace_entry
from src.utils.status_logger import logger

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

_CONCEPT_PATTERNS = (
    "콘셉트",
    "컨셉",
    "비유",
    "유머",
    "농담",
    "과장",
    "드립",
)

_REAL_CLAIM_PATTERNS = (
    "실제 기능",
    "실제로",
    "진짜",
    "진짜로",
    "실기능",
    "정말",
)


def assess_claim_safety_node(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    current_report = dict(state.get("claim_safety_report", {}) or {})
    risky_claims = _extract_risky_claims(state)

    if not risky_claims:
        return {
            "claim_safety_report": {
                "status": "ok",
                "risky_claims": [],
                "reason": "",
                "question": "",
                "safe_usage_instruction": "",
                "resolution": "",
            }
        }

    previous_risky_claims = list(current_report.get("risky_claims", []))
    previous_status = current_report.get("status")
    if previous_status in {"resolved", "blocked"} and previous_risky_claims == risky_claims:
        return {"claim_safety_report": current_report}

    representative_claim = risky_claims[0]
    report = {
        "status": "clarify",
        "risky_claims": risky_claims,
        "reason": "현실적인 기능인지 콘셉트 표현인지 먼저 확인이 필요합니다.",
        "question": (
            f"지금 설명에 '{representative_claim}' 같은 표현이 있어요. "
            "실제 기능인지, 콘셉트나 과장 표현인지 먼저 알려주세요."
        ),
        "safe_usage_instruction": (
            "확인 전에는 이 표현을 사실처럼 단정하지 말고, 콘셉트 또는 과장 가능성을 염두에 두고 보수적으로 서술하세요."
        ),
        "resolution": "",
    }
    logger.info(f"[{job_id}] 🛡️ [Claim Safety] 의심 claim 감지: {', '.join(risky_claims)}")
    return {
        "claim_safety_report": report,
        "trace_log": [
            create_trace_entry(
                "CLAIM_SAFETY_FLAGGED",
                risky_claims=risky_claims,
                status="clarify",
            )
        ],
    }


def resolve_claim_safety_answer(current_report: dict[str, Any] | None, answer: str) -> dict[str, Any]:
    report = dict(current_report or {})
    normalized = " ".join(str(answer).strip().split()).lower()

    if not report.get("risky_claims"):
        return {
            "status": "ok",
            "risky_claims": [],
            "reason": "",
            "question": "",
            "safe_usage_instruction": "",
            "resolution": "",
        }

    if any(pattern in normalized for pattern in _CONCEPT_PATTERNS):
        report["status"] = "resolved"
        report["resolution"] = "concept_only"
        report["safe_usage_instruction"] = (
            "이 표현은 실제 기능이 아니라 콘셉트/과장 표현으로만 다루세요. "
            "guide와 script에는 사실 claim처럼 쓰지 말고 분위기나 후킹 장치로만 약하게 반영하세요."
        )
        return report

    if any(pattern in normalized for pattern in _REAL_CLAIM_PATTERNS):
        report["status"] = "blocked"
        report["resolution"] = "unsupported_real_claim"
        report["safe_usage_instruction"] = (
            "사실 검증 전까지 이 claim을 직접적인 기능이나 성능으로 기재하지 마세요. "
            "검증 가능한 숫자와 기능 위주로 다시 표현해야 합니다."
        )
        report["question"] = ""
        return report

    report["status"] = "clarify"
    report["resolution"] = ""
    report["question"] = (
        "이 표현이 실제 기능인지, 콘셉트/유머인지 아직 구분이 안 돼요. "
        "둘 중 하나로만 짧게 알려주세요."
    )
    return report


def _extract_risky_claims(state: AgentState) -> list[str]:
    texts = [
        str((state.get("filled_slots", {}) or {}).get("core_message", "")).strip(),
        str((state.get("filled_slots", {}) or {}).get("product_proof", "")).strip(),
        str((state.get("filled_slots", {}) or {}).get("product_problem", "")).strip(),
        str((state.get("product_info", {}) or {}).get("client_request", "")).strip(),
        str((state.get("product_info", {}) or {}).get("product_name", "")).strip(),
    ]
    for chat in state.get("chat_history", []) or []:
        if str(chat.get("role")) == "user":
            texts.append(str(chat.get("content", "")).strip())

    risky_claims: list[str] = []
    for text in texts:
        if not text:
            continue
        for keyword in _IMPOSSIBLE_CLAIM_KEYWORDS + _EXAGGERATED_CLAIM_KEYWORDS:
            if keyword in text and keyword not in risky_claims:
                risky_claims.append(keyword)
    return risky_claims[:3]
