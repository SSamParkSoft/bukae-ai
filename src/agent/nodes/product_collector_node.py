import json
import re
from html import unescape
from urllib.parse import urlparse

import requests

from src.agent.graph_state import AgentState
from src.agent.interview_slots import (
    create_trace_entry,
    extract_product_name_from_info,
    extract_product_text_from_info,
    extract_reference_url_from_info,
)
from src.utils.status_logger import logger


def collect_product_facts_node(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    video_type = state.get("video_type", "미분류")
    if video_type != "상품홍보":
        return {"product_facts": {}}

    filled_slots = dict(state.get("filled_slots", {}) or {})
    product_info = dict(state.get("product_info", {}) or {})
    product_text = extract_product_text_from_info(product_info)

    product_name = _clean_text(filled_slots.get("product_name")) or extract_product_name_from_info(product_info)
    core_message = _clean_text(filled_slots.get("core_message"))
    product_problem = _clean_text(filled_slots.get("product_problem"))
    product_proof = _clean_text(filled_slots.get("product_proof"))
    cta_intent = _clean_text(filled_slots.get("cta_intent"))
    target_audience = _clean_text(filled_slots.get("target_audience"))
    product_url = _clean_text(filled_slots.get("product_url")) or extract_reference_url_from_info(product_info)
    client_request = _clean_text(product_info.get("client_request"))
    page_metadata = _fetch_reference_page_metadata(product_url)
    reference_domain = _extract_reference_domain(product_url)
    structured_data = dict(page_metadata.get("structured_data", {}) or {})
    page_text = _clean_text(page_metadata.get("page_text"))
    page_title = _clean_text(page_metadata.get("title"))
    page_description = _clean_text(page_metadata.get("description"))

    product_name = (
        product_name
        or _clean_text(structured_data.get("product_name"))
        or _extract_product_name_from_page(page_title, page_description)
    )
    extracted_benefits = _merge_points(
        _extract_benefits_from_text(product_text),
        list(structured_data.get("benefit_points", []) or []),
        _extract_benefits_from_text(page_description),
        _extract_benefits_from_text(page_text),
    )
    extracted_spec_points = _merge_points(
        _extract_spec_points_from_text(product_text),
        list(structured_data.get("spec_points", []) or []),
        _extract_spec_points_from_text(page_description),
        _extract_spec_points_from_text(page_text),
    )
    extracted_price_points = _merge_points(
        _extract_price_points_from_text(product_text),
        list(structured_data.get("price_points", []) or []),
        _extract_price_points_from_text(page_description),
        _extract_price_points_from_text(page_text),
    )
    extracted_review_signals = _merge_points(
        _extract_review_signals_from_text(product_text),
        list(structured_data.get("review_signals", []) or []),
        _extract_review_signals_from_text(page_description),
        _extract_review_signals_from_text(page_text),
    )
    extracted_proof_points = _merge_points(
        _extract_proof_points_from_text(product_text),
        list(structured_data.get("proof_points", []) or []),
        _extract_proof_points_from_text(page_description),
        _extract_proof_points_from_text(page_text),
        extracted_spec_points,
        extracted_price_points,
        extracted_review_signals,
    )
    core_message = core_message or (extracted_benefits[0] if extracted_benefits else "")

    if not any([product_name, core_message, product_problem, product_proof, cta_intent, target_audience, client_request, product_text, page_text]):
        logger.info(f"[{job_id}] 📦 [Product Collector] 수집할 상품 정보가 없어 생략합니다.")
        return {"product_facts": {}}

    proof_points = _merge_points(_split_compact_points(product_proof), extracted_proof_points)
    benefit_points = _merge_points(_split_compact_points(core_message), extracted_benefits)

    product_facts = {
        "product_name": product_name,
        "category_hint": _infer_category_hint(product_name, client_request, product_text, page_text),
        "summary": _first_non_empty(core_message, client_request, product_text, page_description, page_title),
        "primary_benefits": benefit_points,
        "spec_points": extracted_spec_points,
        "price_points": extracted_price_points,
        "review_signals": extracted_review_signals,
        "problem_statement": product_problem,
        "proof_points": proof_points,
        "cta_goal": cta_intent,
        "target_audience_hint": target_audience,
        "reference_url": product_url,
        "reference_domain": reference_domain,
        "raw_product_text": product_text,
        "reference_page_title": page_title,
        "reference_page_description": page_description,
        "source_fields": [
            key for key, value in {
                "product_name": product_name,
                "core_message": core_message,
                "product_problem": product_problem,
                "product_proof": product_proof,
                "cta_intent": cta_intent,
                "target_audience": target_audience,
                "product_url": product_url,
                "reference_domain": reference_domain,
                "product_text": product_text,
                "reference_page_title": page_title,
                "reference_page_description": page_description,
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
        f"benefits={len(benefit_points)} proof_points={len(proof_points)} "
        f"specs={len(extracted_spec_points)} prices={len(extracted_price_points)} reviews={len(extracted_review_signals)} "
        f"url_fetch={'yes' if page_text or page_title else 'no'}"
    )
    return {
        "product_facts": product_facts,
        "trace_log": [
            create_trace_entry(
                "PRODUCT_FACTS_COLLECTED",
                product_name=product_name,
                reference_domain=reference_domain,
                completeness_score=product_facts["completeness_score"],
                source_fields=product_facts["source_fields"],
            )
        ],
    }


def _infer_category_hint(product_name: str, client_request: str, product_text: str, page_text: str) -> str:
    haystack = f"{product_name} {client_request} {product_text} {page_text}".lower()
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


def _merge_points(*point_lists: list[str]) -> list[str]:
    merged: list[str] = []
    seen = set()
    for points in point_lists:
        for point in points:
            normalized = _clean_text(point)
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            merged.append(normalized)
    return merged[:5]


def _extract_benefits_from_text(text: str) -> list[str]:
    if not text:
        return []
    candidates = re.split(r"[\n;/]+", text)
    benefit_keywords = ("흡입", "자동", "충전", "배터리", "비움", "물걸레", "센서", "청소", "절약", "할인")
    points: list[str] = []
    for candidate in candidates:
        cleaned = _clean_text(candidate)
        if not cleaned:
            continue
        if any(keyword in cleaned for keyword in benefit_keywords):
            points.append(cleaned)
    return _merge_points(points)


def _extract_proof_points_from_text(text: str) -> list[str]:
    if not text:
        return []
    points: list[str] = []
    number_patterns = [
        r"\b\d+(?:\.\d+)?\s*Pa\b",
        r"\b\d+(?:\.\d+)?\s*%\b",
        r"\b\d+(?:\.\d+)?\s*(?:시간|분|일)\b",
        r"\b\d[\d,]*\s*(?:원|만원)\b",
        r"\b\d+(?:\.\d+)?\s*mAh\b",
    ]
    for pattern in number_patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            points.append(match.group(0).strip())

    proof_keywords = ("후기", "리뷰", "인증", "보증", "정품", "할인", "출시", "사은품", "평점")
    for candidate in re.split(r"[\n;/]+", text):
        cleaned = _clean_text(candidate)
        if cleaned and any(keyword in cleaned for keyword in proof_keywords):
            points.append(cleaned)
    return _merge_points(points)


def _extract_spec_points_from_text(text: str) -> list[str]:
    if not text:
        return []
    points: list[str] = []
    spec_patterns = [
        r"\b\d+(?:,\d{3})?\s*Pa\b",
        r"\b\d+(?:\.\d+)?\s*(?:분|시간|일)\s*(?:사용|연속 사용|지속|운전)?\b",
        r"\b\d+(?:\.\d+)?\s*mAh\b",
        r"\b\d+(?:\.\d+)?\s*W\b",
        r"\b\d+(?:\.\d+)?\s*dB\b",
        r"\b\d+(?:\.\d+)?\s*kg\b",
    ]
    for pattern in spec_patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            points.append(match.group(0).strip())

    spec_keywords = ("흡입력", "배터리", "자동 먼지 비움", "물걸레", "센서", "충전", "소음", "무게", "브러시")
    for candidate in re.split(r"[\n;/]+", text):
        cleaned = _clean_text(candidate)
        if cleaned and any(keyword in cleaned for keyword in spec_keywords):
            points.append(cleaned)
    return _merge_points(points)


def _extract_price_points_from_text(text: str) -> list[str]:
    if not text:
        return []
    points: list[str] = []
    price_patterns = [
        r"\b\d[\d,]*\s*원\b",
        r"\b\d+(?:\.\d+)?\s*만원대\b",
        r"\b\d+(?:\.\d+)?\s*만 원대\b",
        r"\b\d+(?:\.\d+)?\s*%\s*할인\b",
    ]
    for pattern in price_patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            points.append(match.group(0).strip())
    return _merge_points(points)


def _extract_review_signals_from_text(text: str) -> list[str]:
    if not text:
        return []
    points: list[str] = []
    review_patterns = [
        r"\b평점\s*\d+(?:\.\d+)?(?:/5)?\b",
        r"\b리뷰\s*\d[\d,]*\s*개\b",
        r"\b후기\s*\d[\d,]*\s*개\b",
        r"\b별점\s*\d+(?:\.\d+)?(?:/5)?\b",
    ]
    for pattern in review_patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            points.append(match.group(0).strip())
    review_keywords = ("후기", "리뷰", "평점", "별점", "만족도", "재구매")
    for candidate in re.split(r"[\n;/]+", text):
        cleaned = _clean_text(candidate)
        if cleaned and any(keyword in cleaned for keyword in review_keywords):
            points.append(cleaned)
    return _merge_points(points)


def _extract_product_name_from_page(title: str, description: str) -> str:
    candidate = _clean_text(title)
    if candidate:
        candidate = re.sub(r"\s*[|\-–:]\s*.+$", "", candidate).strip()
        if 2 <= len(candidate) <= 80:
            return candidate
    description_match = re.search(
        r"(?:상품명|제품명|모델명)\s*[:：]?\s*([A-Za-z0-9가-힣][A-Za-z0-9가-힣\s\-]{1,60})",
        description,
    )
    if description_match:
        return _clean_text(description_match.group(1))
    return ""


def _fetch_reference_page_metadata(url: str) -> dict[str, str]:
    if not url:
        return {}

    try:
        response = requests.get(
            url,
            timeout=4,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"
                )
            },
        )
        response.raise_for_status()
        html = response.text or ""
    except Exception:
        return {}

    title = _extract_html_title(html)
    og_title = _extract_meta_content(html, "og:title")
    description = (
        _extract_meta_content(html, "description")
        or _extract_meta_content(html, "og:description")
    )
    structured_data = _extract_structured_product_data(url, html)
    visible_text = _extract_visible_page_text(html)

    return {
        "title": og_title or title,
        "description": description,
        "page_text": visible_text,
        "structured_data": structured_data,
    }


def _extract_reference_domain(url: str) -> str:
    if not url:
        return ""
    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


def _extract_structured_product_data(url: str, html: str) -> dict[str, object]:
    domain = _extract_reference_domain(url)
    structured = {
        "product_name": "",
        "benefit_points": [],
        "spec_points": [],
        "price_points": [],
        "review_signals": [],
        "proof_points": [],
    }

    for payload in _extract_json_ld_payloads(html):
        for product in _walk_product_nodes(payload):
            structured["product_name"] = _first_non_empty(
                structured["product_name"],
                _clean_text(product.get("name")),
            )
            description = _clean_text(product.get("description"))
            structured["benefit_points"] = _merge_points(
                list(structured["benefit_points"]),
                _extract_benefits_from_text(description),
            )
            structured["spec_points"] = _merge_points(
                list(structured["spec_points"]),
                _extract_spec_points_from_text(description),
            )

            offers = product.get("offers") or {}
            if isinstance(offers, list):
                offers = offers[0] if offers else {}
            if isinstance(offers, dict):
                price_value = _clean_text(offers.get("price"))
                if price_value:
                    structured["price_points"] = _merge_points(
                        list(structured["price_points"]),
                        [_format_price_value(price_value)],
                    )
                availability = _clean_text(offers.get("availability"))
                if availability:
                    structured["proof_points"] = _merge_points(
                        list(structured["proof_points"]),
                        [availability.split("/")[-1]],
                    )

            aggregate_rating = product.get("aggregateRating") or {}
            if isinstance(aggregate_rating, dict):
                rating_value = _clean_text(aggregate_rating.get("ratingValue"))
                review_count = _clean_text(aggregate_rating.get("reviewCount"))
                rating_points = []
                if rating_value:
                    rating_points.append(f"평점 {rating_value}")
                if review_count:
                    rating_points.append(f"리뷰 {review_count}개")
                structured["review_signals"] = _merge_points(
                    list(structured["review_signals"]),
                    rating_points,
                )

            brand = product.get("brand") or {}
            brand_name = ""
            if isinstance(brand, dict):
                brand_name = _clean_text(brand.get("name"))
            else:
                brand_name = _clean_text(brand)
            if brand_name:
                structured["proof_points"] = _merge_points(
                    list(structured["proof_points"]),
                    [f"브랜드 {brand_name}"],
                )

    meta_price_points = _merge_points(
        _extract_meta_price_points(html),
        _extract_domain_price_points(domain, html),
    )
    meta_review_signals = _extract_domain_review_signals(domain, html)
    meta_spec_points = _extract_domain_spec_points(domain, html)

    structured["price_points"] = _merge_points(list(structured["price_points"]), meta_price_points)
    structured["review_signals"] = _merge_points(list(structured["review_signals"]), meta_review_signals)
    structured["spec_points"] = _merge_points(list(structured["spec_points"]), meta_spec_points)
    structured["proof_points"] = _merge_points(
        list(structured["proof_points"]),
        list(structured["price_points"]),
        list(structured["review_signals"]),
        list(structured["spec_points"]),
    )
    return structured


def _extract_json_ld_payloads(html: str) -> list[object]:
    payloads: list[object] = []
    matches = re.findall(
        r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
        html,
        re.IGNORECASE | re.DOTALL,
    )
    for raw in matches:
        cleaned = raw.strip()
        if not cleaned:
            continue
        try:
            payloads.append(json.loads(cleaned))
        except Exception:
            continue
    return payloads


def _walk_product_nodes(payload: object) -> list[dict]:
    nodes: list[dict] = []
    if isinstance(payload, list):
        for item in payload:
            nodes.extend(_walk_product_nodes(item))
        return nodes
    if not isinstance(payload, dict):
        return nodes

    node_type = payload.get("@type")
    if isinstance(node_type, list):
        node_types = {str(item).lower() for item in node_type}
    else:
        node_types = {str(node_type).lower()} if node_type else set()
    if "product" in node_types:
        nodes.append(payload)

    for key in ("@graph", "itemListElement", "mainEntity"):
        child = payload.get(key)
        if child:
            nodes.extend(_walk_product_nodes(child))
    return nodes


def _format_price_value(value: str) -> str:
    digits = re.sub(r"[^\d]", "", value)
    if not digits:
        return value
    try:
        return f"{int(digits):,}원"
    except ValueError:
        return value


def _extract_meta_price_points(html: str) -> list[str]:
    points: list[str] = []
    for key in ("product:price:amount", "og:price:amount", "price"):
        value = _extract_meta_content(html, key)
        if value:
            points.append(_format_price_value(value))
    sale_price = _extract_meta_content(html, "product:sale_price:amount")
    if sale_price:
        points.append(f"할인가 {_format_price_value(sale_price)}")
    return _merge_points(points)


def _extract_domain_price_points(domain: str, html: str) -> list[str]:
    if not domain:
        return []
    supported_domains = ("coupang", "smartstore", "11st", "gmarket", "auction", "ssg", "lotteon")
    if not any(marker in domain for marker in supported_domains):
        return []
    matches = []
    for label, price in re.findall(
        r"(판매가|정가|할인가|즉시할인|쿠폰가|혜택가)\s*[:：]?\s*([0-9][0-9,]*\s*원)",
        html,
        re.IGNORECASE,
    ):
        matches.append(f"{label} {price.strip()}")
    return _merge_points(matches)


def _extract_domain_review_signals(domain: str, html: str) -> list[str]:
    if not domain:
        return []
    matches = []
    for label, count in re.findall(
        r"(리뷰|상품평|후기)\s*[:：]?\s*([0-9][0-9,]*)\s*개?",
        html,
        re.IGNORECASE,
    ):
        matches.append(f"{label} {count}개")
    for label, score in re.findall(
        r"(평점|별점)\s*[:：]?\s*([0-9]+(?:\.[0-9]+)?)",
        html,
        re.IGNORECASE,
    ):
        matches.append(f"{label} {score}")
    return _merge_points(matches)


def _extract_domain_spec_points(domain: str, html: str) -> list[str]:
    if not domain:
        return []
    snippets = []
    for label, value in re.findall(
        r"(흡입력|배터리|충전 시간|사용 시간|자동 먼지 비움|물걸레|무게|소음)\s*[:：]?\s*([^<]{1,40})",
        html,
        re.IGNORECASE,
    ):
        snippets.append(f"{label} {value.strip()}")
    return _merge_points(snippets)


def _extract_html_title(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    return _clean_html_text(match.group(1)) if match else ""


def _extract_meta_content(html: str, name: str) -> str:
    patterns = [
        rf'<meta[^>]+property=["\']{re.escape(name)}["\'][^>]+content=["\'](.*?)["\']',
        rf'<meta[^>]+name=["\']{re.escape(name)}["\'][^>]+content=["\'](.*?)["\']',
        rf'<meta[^>]+content=["\'](.*?)["\'][^>]+property=["\']{re.escape(name)}["\']',
        rf'<meta[^>]+content=["\'](.*?)["\'][^>]+name=["\']{re.escape(name)}["\']',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
        if match:
            return _clean_html_text(match.group(1))
    return ""


def _extract_visible_page_text(html: str) -> str:
    body_match = re.search(r"<body[^>]*>(.*?)</body>", html, re.IGNORECASE | re.DOTALL)
    body = body_match.group(1) if body_match else html
    body = re.sub(r"<script\b[^>]*>.*?</script>", " ", body, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"<style\b[^>]*>.*?</style>", " ", body, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"<[^>]+>", " ", body)
    return _clean_html_text(body)[:1500]


def _clean_html_text(value: str) -> str:
    if not value:
        return ""
    text = unescape(value)
    text = re.sub(r"\s+", " ", text).strip()
    return text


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
