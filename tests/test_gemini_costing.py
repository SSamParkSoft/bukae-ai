from types import SimpleNamespace

from src.agent.gemini_costing import estimate_gemini_usage_cost, format_gemini_cost_summary


def test_estimate_gemini_usage_cost_uses_billable_uncached_input_and_output_tokens():
    usage = SimpleNamespace(
        prompt_token_count=10_000,
        candidates_token_count=1_000,
        thoughts_token_count=250,
        cached_content_token_count=4_000,
        total_token_count=11_250,
    )

    cost = estimate_gemini_usage_cost("gemini-2.5-pro", usage)

    assert cost.billable_input_tokens == 6_000
    assert cost.billable_output_tokens == 1_250
    assert cost.cache_hit_ratio == 0.4
    assert cost.estimated_cost_usd == 0.02


def test_format_gemini_cost_summary_handles_unknown_model():
    usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=10)

    summary = format_gemini_cost_summary("gemini-unknown", usage)

    assert "prompt_tokens=100" in summary
    assert "output_tokens=10" in summary
    assert "estimated_cost_usd=unpriced_model" in summary


def test_format_gemini_cost_summary_handles_missing_usage():
    assert format_gemini_cost_summary("gemini-2.5-flash", None) == "usage_tokens=unavailable"
