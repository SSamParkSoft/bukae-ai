import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.platform.benchmark_deep_dive_engine import build_grounded_deep_dive_analysis


class BenchmarkDeepDiveEngineTest(unittest.TestCase):
    def test_returns_disabled_payload_when_feature_is_off(self):
        with patch("src.platform.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", False):
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-1",
                    source_url="https://www.youtube.com/shorts/abcd1234",
                    platform_type="YOUTUBE",
                    benchmark_profile={},
                    benchmark_breakdown={},
                    content_classification={},
                    analysis_evidence_summary={},
                    transcript_segments=[],
                    text_events=[],
                )
            )

        self.assertEqual(result["status"], "DISABLED")
        self.assertEqual(result["disabled_reason"], "llm_disabled")

    def test_builds_grounded_payload_with_prompt_metadata(self):
        mock_result = {
            "schema_version": "2026.04.deep-dive.v2",
            "intrinsic_analysis": {
                "analysis_summary_long": "긴 분석",
                "hook_breakdown": "훅 분석",
                "plot_breakdown": "플롯 분석",
                "editing_breakdown": "편집 분석",
                "target_audience_profile": "청소를 자주 하는 40~50대 주부",
                "viral_point_breakdown": "짧은 자막 강조와 전후 비교가 반응을 만듭니다.",
                "audience_and_viral_breakdown": "타겟 분석",
                "scene_narratives": [],
            },
            "trend_overlay": {
                "trend_summary": "트렌드 요약",
                "format_context": "포맷 맥락",
                "hook_trend_context": "훅 트렌드",
                "editing_trend_context": "편집 트렌드",
                "cta_trend_context": "CTA 트렌드",
                "audience_trend_context": "오디언스 트렌드",
            },
            "grounding": {
                "queries": ["query 1"],
                "sources": [
                    {
                        "title": "source",
                        "url": "https://example.com",
                        "publisher": "Example",
                        "published_at": "2026-04-01",
                        "reason_used": "trend validation",
                    }
                ],
                "grounded_claims": [
                    {
                        "claim": "latest trend",
                        "source_urls": ["https://example.com"],
                        "confidence_note": "high",
                    }
                ],
            },
            "final_deep_dive": {
                "analysis_summary_long": "최종 분석 요약",
                "benchmark_deep_dive_long": "최종 딥다이브",
                "applied_takeaways": ["takeaway 1"],
            },
        }

        with patch("src.platform.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", True), \
             patch("src.platform.benchmark_deep_dive_engine.settings.vertex_ai_enabled", False), \
             patch("src.platform.benchmark_deep_dive_engine.settings.gemini_api_key", "test-key"), \
             patch("src.platform.benchmark_deep_dive_engine.settings.benchmark_deep_dive_cache_enabled", False), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.resolve_prompt_version", return_value="2026.04.deep-dive.v2"), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.load_prompt", return_value={
                 "system_instruction": "system",
                 "prompt_template": "source={source_url}\nqueries={grounding_query_hints_dump}",
             }), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.generate_grounded_json_structured_async", new=AsyncMock(return_value=mock_result)) as mocked_call:
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-1",
                    source_url="https://www.youtube.com/shorts/abcd1234",
                    platform_type="YOUTUBE",
                    benchmark_profile={"hook_summary": "문제 제기형 훅"},
                    benchmark_breakdown={"overview": {"hook_strategy": "문제 제기형 훅"}, "scenes": []},
                    content_classification={"content_category": "상품홍보"},
                    analysis_evidence_summary={"retention_hint": "첫 3초 시선 정지"},
                    transcript_segments=[],
                    text_events=[],
                )
            )

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["prompt_version"], "2026.04.deep-dive.v2")
        self.assertTrue(result["query_hints"])
        self.assertEqual(result["cache_status"], "MISS")
        self.assertEqual(result["intrinsic_analysis"]["target_audience_profile"], "청소를 자주 하는 40~50대 주부")
        mocked_call.assert_awaited_once()

    def test_returns_failed_payload_with_intrinsic_fallback(self):
        with patch("src.platform.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", True), \
             patch("src.platform.benchmark_deep_dive_engine.settings.vertex_ai_enabled", False), \
             patch("src.platform.benchmark_deep_dive_engine.settings.gemini_api_key", "test-key"), \
             patch("src.platform.benchmark_deep_dive_engine.settings.benchmark_deep_dive_cache_enabled", False), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.resolve_prompt_version", return_value="2026.04.deep-dive.v2"), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.load_prompt", return_value={
                 "system_instruction": "system",
                 "prompt_template": "source={source_url}",
             }), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.generate_grounded_json_structured_async", new=AsyncMock(side_effect=RuntimeError("grounding failed"))):
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-2",
                    source_url="https://www.youtube.com/shorts/abcd1234",
                    platform_type="YOUTUBE",
                    benchmark_profile={"hook_summary": "문제 제기형 훅"},
                    benchmark_breakdown={
                        "overview": {
                            "core_summary": "핵심 요약",
                            "hook_strategy": "문제 제기형 훅",
                            "story_structure": "hook > proof > cta",
                        },
                        "scenes": [
                            {
                                "scene_number": 1,
                                "scene_role": "hook",
                                "time_range": "00.00s - 03.00s",
                                "visual_summary": "도입 훅 장면",
                                "why_it_works": "초반 시선 정지",
                                "transfer_note": "첫 컷 안에 문제를 넣기",
                                "subtitle_texts": ["문제 제기"],
                                "narration_excerpt": "이거 아직도 불편하세요?",
                            }
                        ],
                    },
                    content_classification={"content_category": "상품홍보"},
                    analysis_evidence_summary={"retention_hint": "첫 3초 시선 정지"},
                    transcript_segments=[],
                    text_events=[],
                )
            )

        self.assertEqual(result["status"], "FAILED")
        self.assertIn("핵심 요약", result["final_deep_dive"]["analysis_summary_long"])
        self.assertTrue(result["final_deep_dive"]["applied_takeaways"])
        self.assertEqual(result["intrinsic_analysis"]["target_audience_profile"], "")
        self.assertIn("반응 포인트", result["intrinsic_analysis"]["viral_point_breakdown"])

    def test_uses_cached_payload_when_available(self):
        cached_payload = {
            "schema_version": "2026.04.deep-dive.v2",
            "status": "COMPLETED",
            "intrinsic_analysis": {
                "analysis_summary_long": "cached summary",
                "hook_breakdown": "",
                "plot_breakdown": "",
                "editing_breakdown": "",
                "target_audience_profile": "구매 검토층",
                "viral_point_breakdown": "실사용 후기 자막이 반응을 만든다.",
                "audience_and_viral_breakdown": "",
                "scene_narratives": [],
            },
            "trend_overlay": {
                "trend_summary": "",
                "format_context": "",
                "hook_trend_context": "",
                "editing_trend_context": "",
                "cta_trend_context": "",
                "audience_trend_context": "",
            },
            "grounding": {"queries": [], "sources": [], "grounded_claims": []},
            "final_deep_dive": {
                "analysis_summary_long": "cached summary",
                "benchmark_deep_dive_long": "",
                "applied_takeaways": [],
            },
        }

        with patch("src.platform.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", True), \
             patch("src.platform.benchmark_deep_dive_engine.settings.vertex_ai_enabled", False), \
             patch("src.platform.benchmark_deep_dive_engine.settings.gemini_api_key", "test-key"), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.resolve_prompt_version", return_value="2026.04.deep-dive.v2"), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.load_prompt", return_value={
                 "system_instruction": "system",
                 "prompt_template": "source={source_url}",
             }), \
             patch("src.platform.benchmark_deep_dive_engine._load_cached_payload", return_value=dict(cached_payload)), \
             patch("src.platform.benchmark_deep_dive_engine.llm_client.generate_grounded_json_structured_async", new=AsyncMock()) as mocked_call:
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-3",
                    source_url="https://www.youtube.com/shorts/abcd1234",
                    platform_type="YOUTUBE",
                    benchmark_profile={},
                    benchmark_breakdown={},
                    content_classification={},
                    analysis_evidence_summary={},
                    transcript_segments=[],
                    text_events=[],
                )
            )

        self.assertEqual(result["cache_status"], "HIT")
        self.assertEqual(result["final_deep_dive"]["analysis_summary_long"], "cached summary")
        self.assertEqual(result["intrinsic_analysis"]["target_audience_profile"], "구매 검토층")
        mocked_call.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
