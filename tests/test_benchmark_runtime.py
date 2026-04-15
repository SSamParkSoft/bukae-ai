import unittest
from unittest.mock import AsyncMock, Mock, patch

try:
    from src.platform.benchmark_runtime import (
        _build_benchmark_result_payload,
        _maybe_analyze_thumbnail_asset,
        _maybe_run_clip_classification,
        _resolve_platform_type,
    )
except ModuleNotFoundError:
    _build_benchmark_result_payload = None
    _maybe_analyze_thumbnail_asset = None
    _maybe_run_clip_classification = None
    _resolve_platform_type = None


@unittest.skipIf(
    _build_benchmark_result_payload is None or _maybe_run_clip_classification is None,
    "benchmark runtime dependencies are not installed in the local test environment",
)
class BenchmarkRuntimeTest(unittest.TestCase):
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

    def test_resolve_platform_type_uses_detected_platform_when_context_is_missing(self):
        self.assertEqual(_resolve_platform_type("", "Instagram"), "INSTAGRAM")
        self.assertEqual(_resolve_platform_type("OTHER", "TikTok"), "TIKTOK")
        self.assertEqual(_resolve_platform_type("YOUTUBE", "Instagram"), "YOUTUBE")

    def test_maybe_run_clip_classification_logs_warning_on_failure(self):
        fake_pool = Mock()
        fake_pool.run_clip_classification.side_effect = RuntimeError("clip lane unavailable")

        with patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", return_value=fake_pool):
            with patch("src.platform.benchmark_runtime.logger.warning") as warning_mock:
                result = _maybe_run_clip_classification("job-1", "/tmp/video.mp4")

        self.assertEqual(result, {})
        warning_mock.assert_called_once()

    def test_maybe_analyze_thumbnail_asset_uses_local_path_without_public_url(self):
        with patch("src.platform.benchmark_runtime.settings.enable_benchmark_thumbnail_analysis", True), \
             patch("src.platform.benchmark_runtime.analyze_thumbnail_image", new=AsyncMock(return_value={"status": "ready"})) as analyze_mock:
            result = __import__("asyncio").run(
                _maybe_analyze_thumbnail_asset(
                    benchmark_submission_id="job-1",
                    thumbnail_asset={"local_path": "/tmp/thumbnail.jpg", "public_url": ""},
                    source_metadata=Mock(),
                )
            )

        self.assertEqual(result["status"], "ready")
        analyze_mock.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
