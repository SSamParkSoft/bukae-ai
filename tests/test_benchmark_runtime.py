import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from src.platform.benchmark.benchmark_runtime import (
    _build_benchmark_result_payload,
    build_benchmark_analysis_async,
)


class BenchmarkRuntimeTest(unittest.TestCase):
    def test_gemini_direct_engine_is_the_only_runtime_path(self):
        class FakeEngineResult:
            def to_runtime_payload(self):
                return {
                    "analysisVersion": "gemini_direct_frontend_analysis.v1",
                    "videoTypeGuess": "레시피 숏폼",
                    "hookSummary": "완성샷 훅",
                    "editPace": "fast",
                    "subtitleStyleSummary": "중앙 자막",
                    "narrationStyleSummary": "voiceover",
                    "persuasionStructureSummary": "hook > demo > payoff",
                    "targetAudienceGuess": "간편 레시피 관심자",
                    "adaptableElements": ["완성샷 먼저"],
                    "doNotCopyElements": ["브랜드 로고"],
                    "benchmarkProfile": {"profile_summary": "Gemini direct profile"},
                    "benchmarkDna": {"hook_model": "visual_first"},
                    "riskReport": {"do_not_copy": ["verbatim"]},
                    "analysisRawPayload": {"normalized_analysis_tabs": {"structure": {"scenes": []}}},
                }

        analyze_mock = AsyncMock(return_value=FakeEngineResult())
        fake_engine = Mock()
        fake_engine.analyze = analyze_mock

        with patch("src.platform.benchmark.benchmark_runtime.is_fixture_benchmark_request", return_value=False), \
             patch("src.platform.benchmark.benchmark_runtime.resolve_benchmark_analysis_engine", return_value=fake_engine):
            result = asyncio.run(
                build_benchmark_analysis_async(
                    {
                        "projectId": "project-1",
                        "benchmarkSubmissionId": "submission-1",
                        "sourceUrl": "https://www.youtube.com/shorts/demo",
                        "platformType": "YOUTUBE",
                    }
                )
            )

        analyze_mock.assert_awaited_once()
        self.assertEqual(result["analysisVersion"], "gemini_direct_frontend_analysis.v1")
        self.assertEqual(result["benchmarkProfile"]["profile_summary"], "Gemini direct profile")
        self.assertEqual(result["benchmarkDna"]["hook_model"], "visual_first")
        self.assertEqual(result["analysisRawPayload"]["benchmark_stage_timings"][0]["name"], "gemini_direct_analysis")
        self.assertIn("evaluationTrace", result)

    def test_build_benchmark_analysis_emits_two_progress_events(self):
        class FakeEngineResult:
            def to_runtime_payload(self):
                return {
                    "analysisVersion": "gemini_direct_frontend_analysis.v1",
                    "videoTypeGuess": "상품홍보",
                    "hookSummary": "훅",
                    "editPace": "fast",
                    "subtitleStyleSummary": "자막",
                    "narrationStyleSummary": "내레이션",
                    "persuasionStructureSummary": "구조",
                    "targetAudienceGuess": "타겟",
                    "adaptableElements": [],
                    "doNotCopyElements": [],
                    "benchmarkProfile": {},
                    "benchmarkDna": {},
                    "riskReport": {},
                    "analysisRawPayload": {"normalized_analysis_tabs": {"structure": {"scenes": []}}},
                }

        events = []

        async def progress_callback(progress):
            events.append(progress)

        fake_engine = Mock()
        fake_engine.analyze = AsyncMock(return_value=FakeEngineResult())

        with patch("src.platform.benchmark.benchmark_runtime.is_fixture_benchmark_request", return_value=False), \
             patch("src.platform.benchmark.benchmark_runtime.resolve_benchmark_analysis_engine", return_value=fake_engine):
            asyncio.run(
                build_benchmark_analysis_async(
                    {
                        "projectId": "project-1",
                        "benchmarkSubmissionId": "submission-1",
                        "sourceUrl": "https://www.youtube.com/shorts/demo",
                    },
                    progress_callback=progress_callback,
                )
            )

        self.assertEqual([event["stage"] for event in events], ["gemini_direct_analysis", "completed"])
        self.assertEqual(events[-1]["percent"], 100)

    def test_build_benchmark_result_payload_preserves_claim_risk_level(self):
        result = _build_benchmark_result_payload(
            {
                "analysis_version": "2026.04",
                "video_type_guess": "PRODUCT_PROMOTION",
                "hook_summary": "문제 제기형 훅",
                "edit_pace": "fast",
                "subtitle_style_summary": "키워드 자막",
                "narration_style_summary": "voiceover",
                "persuasion_structure_summary": "problem-solution-proof",
                "target_audience_guess": "1인가구",
                "adaptable_elements": ["hook"],
                "do_not_copy_elements": ["verbatim copy"],
                "benchmark_profile": {"profile_summary": "빠른 템포"},
                "benchmark_dna": {"hook_model": "problem_first"},
                "risk_report": {"claim_risk_level": "high", "risk_items": ["과장 claim"]},
                "analysis_raw_payload": {"benchmark_breakdown": {"scenes": []}},
            }
        )

        self.assertEqual(result["riskReport"]["claim_risk_level"], "high")

    def test_fixture_source_still_works_for_evaluation_harness(self):
        result = asyncio.run(
            build_benchmark_analysis_async(
                {
                    "projectId": "fixture-project",
                    "benchmarkSubmissionId": "fixture-submission",
                    "sourceUrl": "fixture://product-hook-proof-fastcut",
                    "normalizedSourceUrl": "fixture://product-hook-proof-fastcut",
                    "platformType": "FIXTURE",
                }
            )
        )

        self.assertEqual(result["analysisRawPayload"]["fixture_metadata"]["fixture_id"], "product-hook-proof-fastcut")
        self.assertIn("evaluationTrace", result)


if __name__ == "__main__":
    unittest.main()
