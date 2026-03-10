from src.agent.graph_state import AgentState
from src.agent.interview_slots import create_trace_entry
from src.utils.status_logger import logger


def collect_product_facts_node(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    video_type = state.get("video_type", "미분류")
    if video_type != "상품홍보":
        return {"product_facts": {}}

    filled_slots = dict(state.get("filled_slots", {}) or {})
    product_info = dict(state.get("product_info", {}) or {})

    product_name = _clean_text(filled_slots.get("product_name")) or _clean_text(product_info.get("product_name"))
    core_message = _clean_text(filled_slots.get("core_message")) or _clean_text(product_info.get("product_info_text"))
    product_problem = _clean_text(filled_slots.get("product_problem"))
    product_proof = _clean_text(filled_slots.get("product_proof"))
    cta_intent = _clean_text(filled_slots.get("cta_intent"))
    target_audience = _clean_text(filled_slots.get("target_audience"))
    product_url = _clean_text(filled_slots.get("product_url")) or _clean_text(product_info.get("product_info_url")) or _clean_text(product_info.get("reference_url"))
    client_request = _clean_text(product_info.get("client_request"))

    if not any([product_name, core_message, product_problem, product_proof, cta_intent, target_audience, client_request]):
        logger.info(f"[{job_id}] 📦 [Product Collector] 수집할 상품 정보가 없어 생략합니다.")
        return {"product_facts": {}}

    proof_points = _split_compact_points(product_proof)
    benefit_points = _split_compact_points(core_message)

    product_facts = {
        "product_name": product_name,
        "category_hint": _infer_category_hint(product_name, client_request),
        "summary": _first_non_empty(core_message, client_request),
        "primary_benefits": benefit_points,
        "problem_statement": product_problem,
        "proof_points": proof_points,
        "cta_goal": cta_intent,
        "target_audience_hint": target_audience,
        "reference_url": product_url,
        "source_fields": [
            key for key, value in {
                "product_name": product_name,
                "core_message": core_message,
                "product_problem": product_problem,
                "product_proof": product_proof,
                "cta_intent": cta_intent,
                "target_audience": target_audience,
                "product_url": product_url,
            }.items() if value
        ],
        "completeness_score": _calculate_completeness_score(
            product_name=product_name,
            core_message=core_message,
            product_problem=product_problem,
            product_proof=product_proof,
            cta_intent=cta_intent,
        ),
    }
    logger.info(
        f"[{job_id}] 📦 [Product Collector] product_name={product_name or '-'} "
        f"benefits={len(benefit_points)} proof_points={len(proof_points)}"
    )
    return {
        "product_facts": product_facts,
        "trace_log": [
            create_trace_entry(
                "PRODUCT_FACTS_COLLECTED",
                product_name=product_name,
                completeness_score=product_facts["completeness_score"],
                source_fields=product_facts["source_fields"],
            )
        ],
    }


def _infer_category_hint(product_name: str, client_request: str) -> str:
    haystack = f"{product_name} {client_request}".lower()
    if "청소기" in haystack:
        return "가전/청소"
    if "화장품" in haystack or "크림" in haystack or "세럼" in haystack:
        return "뷰티"
    if "강의" in haystack or "클래스" in haystack:
        return "교육"
    if "앱" in haystack or "서비스" in haystack:
        return "디지털 서비스"
    return ""


def _split_compact_points(value: str) -> list[str]:
    if not value:
        return []
    separators = [" / ", " · ", ",", "\n"]
    parts = [value]
    for separator in separators:
        new_parts: list[str] = []
        for part in parts:
            new_parts.extend(part.split(separator))
        parts = new_parts
    cleaned = []
    seen = set()
    for part in parts:
        normalized = _clean_text(part)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        cleaned.append(normalized)
    return cleaned[:4]


def _calculate_completeness_score(
    *,
    product_name: str,
    core_message: str,
    product_problem: str,
    product_proof: str,
    cta_intent: str,
) -> float:
    present = [product_name, core_message, product_problem, product_proof, cta_intent]
    return round(sum(1 for item in present if item) / len(present), 2)


def _first_non_empty(*values: str) -> str:
    for value in values:
        if value:
            return value
    return ""


def _clean_text(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if "아직 상품/서비스에 대한 구체적인 정보가 제공되지 않았습니다" in text:
        return ""
    return " ".join(text.split())
