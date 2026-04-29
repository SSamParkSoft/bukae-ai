from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GeminiUsageCost:
    prompt_tokens: int | None
    output_tokens: int | None
    thoughts_tokens: int | None
    cached_tokens: int | None
    total_tokens: int | None
    billable_input_tokens: int | None
    billable_output_tokens: int | None
    estimated_cost_usd: float | None
    cache_hit_ratio: float | None


_MODEL_PRICE_USD_PER_1M: dict[str, dict[str, float]] = {
    "gemini-3.1-flash-lite-preview": {"input": 0.25, "output": 1.50},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gemini-3.1-pro-preview": {"input": 2.00, "output": 12.00},
}


def estimate_gemini_usage_cost(model_name: str, usage_metadata: Any) -> GeminiUsageCost:
    prompt_tokens = _int_attr(usage_metadata, "prompt_token_count")
    output_tokens = _int_attr(usage_metadata, "candidates_token_count")
    thoughts_tokens = _int_attr(usage_metadata, "thoughts_token_count")
    cached_tokens = _int_attr(usage_metadata, "cached_content_token_count")
    total_tokens = _int_attr(usage_metadata, "total_token_count")
    billable_input_tokens = None
    billable_output_tokens = None
    estimated_cost_usd = None
    cache_hit_ratio = None

    if prompt_tokens is not None:
        billable_input_tokens = max(0, prompt_tokens - (cached_tokens or 0))
        if cached_tokens is not None and prompt_tokens > 0:
            cache_hit_ratio = round(cached_tokens / prompt_tokens, 4)

    if output_tokens is not None or thoughts_tokens is not None:
        billable_output_tokens = (output_tokens or 0) + (thoughts_tokens or 0)

    price = _price_for_model(model_name)
    if price and billable_input_tokens is not None and billable_output_tokens is not None:
        estimated_cost_usd = round(
            (billable_input_tokens / 1_000_000) * price["input"]
            + (billable_output_tokens / 1_000_000) * price["output"],
            8,
        )

    return GeminiUsageCost(
        prompt_tokens=prompt_tokens,
        output_tokens=output_tokens,
        thoughts_tokens=thoughts_tokens,
        cached_tokens=cached_tokens,
        total_tokens=total_tokens,
        billable_input_tokens=billable_input_tokens,
        billable_output_tokens=billable_output_tokens,
        estimated_cost_usd=estimated_cost_usd,
        cache_hit_ratio=cache_hit_ratio,
    )


def format_gemini_cost_summary(model_name: str, usage_metadata: Any) -> str:
    cost = estimate_gemini_usage_cost(model_name, usage_metadata)
    parts = []
    for label, value in (
        ("prompt_tokens", cost.prompt_tokens),
        ("output_tokens", cost.output_tokens),
        ("thoughts_tokens", cost.thoughts_tokens),
        ("cached_tokens", cost.cached_tokens),
        ("billable_input_tokens", cost.billable_input_tokens),
        ("billable_output_tokens", cost.billable_output_tokens),
        ("total_tokens", cost.total_tokens),
    ):
        if value is not None:
            parts.append(f"{label}={value}")
    if cost.cache_hit_ratio is not None:
        parts.append(f"cache_hit_ratio={cost.cache_hit_ratio}")
    if cost.estimated_cost_usd is not None:
        parts.append(f"estimated_cost_usd={cost.estimated_cost_usd:.8f}")
    elif usage_metadata is not None:
        parts.append("estimated_cost_usd=unpriced_model")
    else:
        parts.append("usage_tokens=unavailable")
    return " ".join(parts)


def _price_for_model(model_name: str) -> dict[str, float] | None:
    normalized = str(model_name or "").strip()
    if normalized in _MODEL_PRICE_USD_PER_1M:
        return _MODEL_PRICE_USD_PER_1M[normalized]
    for known_name, price in _MODEL_PRICE_USD_PER_1M.items():
        if normalized.startswith(known_name):
            return price
    return None


def _int_attr(value: Any, attr: str) -> int | None:
    if value is None:
        return None
    raw = getattr(value, attr, None)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


__all__ = ["estimate_gemini_usage_cost", "format_gemini_cost_summary", "GeminiUsageCost"]
