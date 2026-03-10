from src.agent.graph_state import AgentState


def infer_brand_persona_node(state: AgentState) -> AgentState:
    product_facts = dict(state.get("product_facts", {}) or {})
    long_term_memory = dict(state.get("long_term_memory", {}) or {})
    product_info = dict(state.get("product_info", {}) or {})
    video_type = str(state.get("video_type", "미분류") or "미분류")

    brand_name = (
        str(long_term_memory.get("brand_name", "")).strip()
        or str(product_info.get("brand_name", "")).strip()
        or str(product_facts.get("product_name", "")).strip()
    )
    category_hint = str(product_facts.get("category_hint", "")).strip()
    preferred_cta = str(long_term_memory.get("preferred_cta", "")).strip()
    preferred_tone = str(long_term_memory.get("preferred_tone", "")).strip()
    banned_expressions = list(long_term_memory.get("banned_expressions", []) or [])

    tone_profile = preferred_tone or _infer_tone_profile(video_type, category_hint)
    trust_style = _infer_trust_style(category_hint, product_facts)
    persona = {
        "brand_name": brand_name,
        "tone_profile": tone_profile,
        "trust_style": trust_style,
        "cta_style": preferred_cta or _infer_cta_style(video_type, category_hint),
        "preferred_keywords": _build_preferred_keywords(product_facts),
        "banned_expressions": _merge_banned_expressions(banned_expressions),
        "persona_summary": _build_persona_summary(
            brand_name=brand_name,
            tone_profile=tone_profile,
            trust_style=trust_style,
        ),
    }
    return {"brand_persona": persona}


def _infer_tone_profile(video_type: str, category_hint: str) -> str:
    if video_type == "상품홍보" and category_hint == "가전/청소":
        return "실용적이고 신뢰감 있게. 짧고 단정한 문장."
    if category_hint == "뷰티":
        return "부드럽지만 자신감 있게. 효능 표현은 과장 없이."
    if category_hint == "디지털 서비스":
        return "간결하고 효율적으로. 기능 이해가 빠르게 되게."
    if video_type == "개인브랜딩":
        return "친근하지만 가볍지 않게. 전문성이 느껴지게."
    return "짧고 쉬운 문장. 과장 없이 분명하게."


def _infer_trust_style(category_hint: str, product_facts: dict) -> str:
    proof_points = list(product_facts.get("proof_points", []) or [])
    spec_points = list(product_facts.get("spec_points", []) or [])
    review_signals = list(product_facts.get("review_signals", []) or [])
    if category_hint == "가전/청소":
        return "체감 문제를 먼저 보여주고, 숫자 스펙과 사용 장면으로 믿게 만들기"
    if spec_points:
        return "숫자 스펙과 핵심 기능을 먼저 보여주기"
    if review_signals or proof_points:
        return "후기와 근거를 짧게 붙여 신뢰를 만들기"
    return "문제-해결-근거 순서로 이해시키기"


def _infer_cta_style(video_type: str, category_hint: str) -> str:
    if video_type == "상품홍보":
        if category_hint == "가전/청소":
            return "장점 직후 바로 구매/상세 확인을 유도"
        return "핵심 장점 뒤에 행동 유도를 한 번만 선명하게"
    if video_type == "개인브랜딩":
        return "팔로우나 다음 콘텐츠 기대를 자연스럽게 유도"
    return "과하지 않게 한 번만 유도"


def _build_preferred_keywords(product_facts: dict) -> list[str]:
    keywords: list[str] = []
    for source in (
        product_facts.get("primary_benefits", []),
        product_facts.get("spec_points", []),
        product_facts.get("price_points", []),
        product_facts.get("review_signals", []),
    ):
        for value in source or []:
            token = str(value).strip()
            if token and token not in keywords:
                keywords.append(token)
    return keywords[:5]


def _merge_banned_expressions(existing: list[str]) -> list[str]:
    defaults = ["무조건", "완벽", "압도적 1위", "절대 고장 안 남"]
    merged: list[str] = []
    for value in list(existing or []) + defaults:
        token = str(value).strip()
        if token and token not in merged:
            merged.append(token)
    return merged[:8]


def _build_persona_summary(*, brand_name: str, tone_profile: str, trust_style: str) -> str:
    if brand_name:
        return f"{brand_name}는 {tone_profile} 톤으로 말하고, {trust_style} 방식으로 믿게 만드는 브랜드로 본다."
    return f"이 브랜드는 {tone_profile} 톤으로 말하고, {trust_style} 방식으로 믿게 만들어야 한다."
