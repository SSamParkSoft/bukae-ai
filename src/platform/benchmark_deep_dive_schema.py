from __future__ import annotations


def build_benchmark_deep_dive_schema() -> dict:
    source_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "url": {"type": "string"},
            "publisher": {"type": "string"},
            "published_at": {"type": "string"},
            "reason_used": {"type": "string"},
        },
        "required": ["title", "url", "publisher", "published_at", "reason_used"],
    }

    grounded_claim_schema = {
        "type": "object",
        "properties": {
            "claim": {"type": "string"},
            "source_urls": {"type": "array", "items": {"type": "string"}},
            "confidence_note": {"type": "string"},
        },
        "required": ["claim", "source_urls", "confidence_note"],
    }

    scene_narrative_schema = {
        "type": "object",
        "properties": {
            "scene_number": {"type": "integer"},
            "scene_role": {"type": "string"},
            "time_range": {"type": "string"},
            "scene_summary": {"type": "string"},
            "why_it_works": {"type": "string"},
            "transfer_note": {"type": "string"},
            "quoted_ocr": {"type": "array", "items": {"type": "string"}},
            "quoted_transcript": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "scene_number",
            "scene_role",
            "time_range",
            "scene_summary",
            "why_it_works",
            "transfer_note",
            "quoted_ocr",
            "quoted_transcript",
        ],
    }

    viral_point_card_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "mechanism": {"type": "string"},
            "summary": {"type": "string"},
            "evidence": {"type": "string"},
        },
        "required": ["title", "mechanism", "summary", "evidence"],
    }

    return {
        "type": "object",
        "properties": {
            "schema_version": {"type": "string"},
            "intrinsic_analysis": {
                "type": "object",
                "properties": {
                    "analysis_summary_long": {"type": "string"},
                    "hook_breakdown": {"type": "string"},
                    "plot_breakdown": {"type": "string"},
                    "editing_breakdown": {"type": "string"},
                    "target_audience_profile": {"type": "string"},
                    "target_audience_keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "viral_point_breakdown": {"type": "string"},
                    "viral_point_cards": {
                        "type": "array",
                        "items": viral_point_card_schema,
                    },
                    "audience_and_viral_breakdown": {"type": "string"},
                    "scene_narratives": {
                        "type": "array",
                        "items": scene_narrative_schema,
                    },
                },
                "required": [
                    "analysis_summary_long",
                    "hook_breakdown",
                    "plot_breakdown",
                    "editing_breakdown",
                    "target_audience_profile",
                    "target_audience_keywords",
                    "viral_point_breakdown",
                    "viral_point_cards",
                    "audience_and_viral_breakdown",
                    "scene_narratives",
                ],
            },
            "trend_overlay": {
                "type": "object",
                "properties": {
                    "trend_summary": {"type": "string"},
                    "format_context": {"type": "string"},
                    "hook_trend_context": {"type": "string"},
                    "editing_trend_context": {"type": "string"},
                    "cta_trend_context": {"type": "string"},
                    "audience_trend_context": {"type": "string"},
                },
                "required": [
                    "trend_summary",
                    "format_context",
                    "hook_trend_context",
                    "editing_trend_context",
                    "cta_trend_context",
                    "audience_trend_context",
                ],
            },
            "grounding": {
                "type": "object",
                "properties": {
                    "queries": {"type": "array", "items": {"type": "string"}},
                    "sources": {"type": "array", "items": source_schema},
                    "grounded_claims": {"type": "array", "items": grounded_claim_schema},
                },
                "required": ["queries", "sources", "grounded_claims"],
            },
            "final_deep_dive": {
                "type": "object",
                "properties": {
                    "analysis_summary_long": {"type": "string"},
                    "benchmark_deep_dive_long": {"type": "string"},
                    "applied_takeaways": {"type": "array", "items": {"type": "string"}},
                },
                "required": [
                    "analysis_summary_long",
                    "benchmark_deep_dive_long",
                    "applied_takeaways",
                ],
            },
        },
        "required": [
            "schema_version",
            "intrinsic_analysis",
            "trend_overlay",
            "grounding",
            "final_deep_dive",
        ],
    }
