from __future__ import annotations

from typing import Any


def first_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            text = first_list_text(value)
        else:
            text = string_value(value, "")
        if text:
            return text
    return ""


def first_display_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, list):
            candidates = [display_slot_text(item) for item in value]
            text = next((item for item in candidates if item), "")
        else:
            text = display_slot_text(value)
        if text:
            return text
    return ""


def first_product_name_text(*values: Any) -> str:
    for value in values:
        text = display_product_name_text(value)
        if text:
            return text
    return ""


def display_product_name_text(value: Any) -> str:
    text = display_slot_text(value)
    if not text:
        return ""
    label_markers = (
        "상품명 / 모델명:",
        "상품명/모델명:",
        "상품명:",
        "모델명:",
        "product_name:",
        "productName:",
    )
    for marker in label_markers:
        if marker in text:
            text = text.split(marker, 1)[1].strip()
            break
    for delimiter in (" / ", "\n", "|", ", 핵심", " 핵심 기능", " 차별점", " target_customer:"):
        if delimiter in text:
            text = text.split(delimiter, 1)[0].strip()
    return text.strip(" /")


def display_slot_text(value: Any) -> str:
    text = string_value(value, "")
    if not text:
        return ""
    if "사용자 답변:" in text:
        text = text.split("사용자 답변:", 1)[1]
    for marker in (" / 질문 의도:", " / 대상 슬롯:", " / 질문 맥락:"):
        if marker in text:
            text = text.split(marker, 1)[0]
    for marker in ("질문 의도:", "대상 슬롯:", "질문 맥락:"):
        if marker in text:
            text = text.split(marker, 1)[0]
    return text.strip(" /")


def budget_display_text(value: Any, budget: int) -> str:
    text = display_slot_text(value)
    if not text or budget <= 0 or len(text) <= budget:
        return text
    for separator in (" / ", ". ", " - ", " 그리고 ", " 하지만 "):
        if separator in text:
            candidate = text.split(separator, 1)[0].strip()
            if candidate and len(candidate) <= budget:
                return candidate
    if budget <= 1:
        return text[:budget]
    return text[: budget - 1].rstrip() + "…"


def first_list_text(values: Any) -> str:
    if not isinstance(values, list):
        return ""
    for value in values:
        text = string_value(value, "")
        if text:
            return text
    return ""


def string_value(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def clamp_quality_score(value: Any) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        score = 0.0
    return round(max(0.0, min(1.0, score)), 3)


def normalize_score_unit_interval(value: Any) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0.0
    if score > 1.0:
        score = score / 10.0 if score <= 10.0 else score / 100.0
    return round(max(0.0, min(1.0, score)), 3)


def normalize_score_map(score_map: Any) -> dict[str, float]:
    if not isinstance(score_map, dict):
        return {}
    return {
        str(key): normalize_score_unit_interval(value)
        for key, value in score_map.items()
        if str(key).strip()
    }


def normalize_angle_judge_scores(angle_judge: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(angle_judge or {})
    winning_angle = dict(normalized.get("winning_angle") or {})
    if winning_angle:
        winning_angle["overall"] = normalize_score_unit_interval(winning_angle.get("overall"))
        winning_angle["score_breakdown"] = normalize_score_map(winning_angle.get("score_breakdown"))
        normalized["winning_angle"] = winning_angle

    normalized_scorecard: list[dict[str, Any]] = []
    for item in normalized.get("angle_scorecard", []) or []:
        if not isinstance(item, dict):
            continue
        scorecard_item = dict(item)
        scorecard_item["scores"] = normalize_score_map(scorecard_item.get("scores"))
        scorecard_item["overall"] = normalize_score_unit_interval(scorecard_item.get("overall"))
        normalized_scorecard.append(scorecard_item)
    normalized["angle_scorecard"] = normalized_scorecard
    return normalized


def dedupe(values: list[str]) -> list[str]:
    ordered: list[str] = []
    for value in values:
        normalized = str(value).strip()
        if normalized and normalized not in ordered:
            ordered.append(normalized)
    return ordered


def dedupe_candidate_angles(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, candidate in enumerate(candidates, start=1):
        title = " ".join(str(candidate.get("title") or "").split()).lower()
        summary = " ".join(str(candidate.get("summary") or "").split()).lower()
        signature = f"{title}|{summary}"
        if not title and not summary:
            continue
        if signature in seen:
            continue
        seen.add(signature)
        normalized = dict(candidate)
        normalized.setdefault("angle_id", f"angle_llm_{index}")
        normalized.setdefault("recommended", False)
        deduped.append(normalized)
    return deduped


def state_filled_slots(state: dict[str, Any]) -> dict[str, Any]:
    canonical_slot_state = dict(state.get("canonical_slot_state") or {})
    return {
        **dict(canonical_slot_state.get("filled_slots") or {}),
        **dict(state.get("filled_slots") or {}),
    }


def llm_context(state: dict[str, Any]) -> dict[str, Any]:
    return dict(state.get("planning_llm_context") or {})


def first_non_empty_payload(primary: Any, fallback: Any) -> Any:
    if isinstance(primary, dict) and primary:
        return primary
    if isinstance(primary, list) and primary:
        return primary
    if primary not in (None, "", [], {}):
        return primary
    return fallback
