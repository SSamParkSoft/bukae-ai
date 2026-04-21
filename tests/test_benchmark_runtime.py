import unittest
from unittest.mock import AsyncMock, Mock, patch

try:
    from src.platform.benchmark.benchmark_runtime import (
        _append_benchmark_stage_timing,
        _benchmark_stage_taxonomy,
        _build_benchmark_result_payload,
        _maybe_analyze_thumbnail_asset,
        _maybe_run_clip_classification,
        _maybe_run_object_detection_from_frame_bank,
        _maybe_run_ocr_from_frame_bank,
        _resolve_platform_type,
    )
except ModuleNotFoundError:
    _append_benchmark_stage_timing = None
    _build_benchmark_result_payload = None
    _benchmark_stage_taxonomy = None
    _maybe_analyze_thumbnail_asset = None
    _maybe_run_object_detection_from_frame_bank = None
    _maybe_run_ocr_from_frame_bank = None
    _maybe_run_clip_classification = None
    _resolve_platform_type = None


@unittest.skipIf(
    _build_benchmark_result_payload is None or _maybe_run_clip_classification is None or _benchmark_stage_taxonomy is None,
    "benchmark runtime dependencies are not installed in the local test environment",
)
class BenchmarkRuntimeTest(unittest.TestCase):
    def test_benchmark_stage_taxonomy_standardizes_comparison_axes(self):
        local_vlm = _benchmark_stage_taxonomy("local_vlm")
        ocr = _benchmark_stage_taxonomy("frame_bank_ocr_enhancement")

        self.assertEqual(local_vlm["comparison_axis"], "local_vlm")
        self.assertEqual(local_vlm["comparison_lane"], "local_vlm")
        self.assertEqual(ocr["comparison_axis"], "ocr")
        self.assertEqual(ocr["capability"], "ocr")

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
            with patch("src.platform.benchmark.benchmark_runtime.logger.warning") as warning_mock:
                result = _maybe_run_clip_classification("job-1", "/tmp/video.mp4")

        self.assertEqual(result, {})
        warning_mock.assert_called_once()

    def test_maybe_run_clip_classification_prefers_frame_bank_when_enabled(self):
        fake_pool = Mock()
        fake_pool.run_clip_classification_from_frame_bank.return_value = {"clip_category": "상품홍보"}

        with patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", return_value=fake_pool), \
             patch("src.platform.benchmark.benchmark_runtime.settings.framebank_enabled", True):
            result = _maybe_run_clip_classification(
                "job-1",
                "/tmp/video.mp4",
                frame_bank={"enabled": True, "status": "ready", "frames": [{"local_path": "/tmp/f.jpg"}]},
            )

        self.assertEqual(result["clip_category"], "상품홍보")
        fake_pool.run_clip_classification_from_frame_bank.assert_called_once()

    def test_maybe_run_clip_classification_falls_back_to_video_when_frame_bank_disabled(self):
        fake_pool = Mock()
        fake_pool.run_clip_classification.return_value = {"clip_category": "여행·일상"}

        with patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", return_value=fake_pool), \
             patch("src.platform.benchmark.benchmark_runtime.settings.framebank_enabled", False):
            result = _maybe_run_clip_classification("job-1", "/tmp/video.mp4", frame_bank={"enabled": True, "status": "ready"})

        self.assertEqual(result["clip_category"], "여행·일상")
        fake_pool.run_clip_classification.assert_called_once()

    def test_maybe_analyze_thumbnail_asset_uses_local_path_without_public_url(self):
        with patch("src.platform.benchmark.benchmark_runtime.settings.enable_benchmark_thumbnail_analysis", True), \
             patch("src.platform.benchmark.benchmark_runtime.analyze_thumbnail_image", new=AsyncMock(return_value={"status": "ready"})) as analyze_mock:
            result = __import__("asyncio").run(
                _maybe_analyze_thumbnail_asset(
                    benchmark_submission_id="job-1",
                    thumbnail_asset={"local_path": "/tmp/thumbnail.jpg", "public_url": ""},
                    source_metadata=Mock(),
                )
            )

        self.assertEqual(result["status"], "ready")
        analyze_mock.assert_awaited_once()

    def test_maybe_build_frame_bank_degrades_on_failure(self):
        from src.platform.benchmark.benchmark_runtime import _maybe_build_frame_bank

        with patch("src.platform.benchmark.benchmark_runtime.build_frame_bank", side_effect=RuntimeError("boom")):
            result = _maybe_build_frame_bank(
                benchmark_submission_id="job-1",
                local_video_path="/tmp/video.mp4",
                cuts=[],
            )

        self.assertEqual(result, {})

    def test_maybe_run_object_detection_from_frame_bank_uses_lane_pool(self):
        fake_pool = Mock()
        fake_pool.run_object_detection_from_frame_bank.return_value = {"person_ratio": 0.42}

        with patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", return_value=fake_pool):
            result = _maybe_run_object_detection_from_frame_bank(
                benchmark_submission_id="job-1",
                frame_bank={"enabled": True, "status": "ready", "frames": [{"local_path": "/tmp/f.jpg"}]},
            )

        self.assertEqual(result["person_ratio"], 0.42)

    def test_maybe_run_object_detection_from_frame_bank_skips_when_frame_bank_not_ready(self):
        result = _maybe_run_object_detection_from_frame_bank(
            benchmark_submission_id="job-1",
            frame_bank={"enabled": False, "status": "disabled"},
        )
        self.assertEqual(result, {})

    def test_maybe_run_ocr_from_frame_bank_uses_lane_pool(self):
        fake_pool = Mock()
        fake_pool.run_ocr_from_frame_bank.return_value = {"detected_texts": ["한정 특가"]}

        with patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", return_value=fake_pool):
            result = _maybe_run_ocr_from_frame_bank(
                benchmark_submission_id="job-1",
                frame_bank={"enabled": True, "status": "ready", "frames": [{"local_path": "/tmp/f.jpg"}]},
            )

        self.assertEqual(result["detected_texts"], ["한정 특가"])

    def test_maybe_run_ocr_from_frame_bank_skips_when_frame_bank_not_ready(self):
        result = _maybe_run_ocr_from_frame_bank(
            benchmark_submission_id="job-1",
            frame_bank={"enabled": False, "status": "disabled"},
        )
        self.assertEqual(result, {})

    def test_execute_vision_analysis_skips_video_sampling_yolo_when_framebank_enabled(self):
        try:
            from src.pipeline.analysis_vision_task import execute_vision_analysis
        except ModuleNotFoundError:
            self.skipTest("vision task dependencies are not installed in the local test environment")

        with patch("src.pipeline.analysis_vision_task.os.path.exists", return_value=True), \
             patch("src.pipeline.analysis_vision_task.analyze_scenes", return_value=[{"index": 1}]), \
             patch("src.pipeline.analysis_vision_task.analyze_objects") as analyze_objects_mock, \
             patch("src.pipeline.analysis_vision_task.settings.framebank_enabled", True):
            result = execute_vision_analysis("job-1", "/tmp/video.mp4")

        analyze_objects_mock.assert_not_called()
        self.assertEqual(result["total_cuts"], 1)
        self.assertEqual(result["person_ratio"], 0.0)

    def test_execute_audio_ocr_analysis_skips_low_fps_ocr_when_framebank_enabled(self):
        try:
            from src.pipeline.analysis_audio_ocr_task import execute_audio_ocr_analysis
        except ModuleNotFoundError:
            self.skipTest("audio/ocr task dependencies are not installed in the local test environment")

        fake_audio = Mock()
        fake_audio.write_audiofile = Mock()
        fake_video = Mock()
        fake_video.audio = fake_audio
        fake_video.__enter__ = Mock(return_value=fake_video)
        fake_video.__exit__ = Mock(return_value=False)

        with patch("src.pipeline.analysis_audio_ocr_task.os.path.exists", return_value=True), \
             patch("src.pipeline.analysis_audio_ocr_task.VideoFileClip", return_value=fake_video), \
             patch("src.pipeline.analysis_audio_ocr_task.analyze_speech", return_value={"cps": 3.2, "segments": [], "language_probability": 0.9}), \
             patch("src.pipeline.analysis_audio_ocr_task.analyze_silence", return_value={"silence_ratio": 0.2, "speech_intervals": []}), \
             patch("src.pipeline.analysis_audio_ocr_task.classify_voice_type", return_value={"voice_type": "dense_voiceover", "confidence": 0.8, "reason": "ok"}), \
             patch("src.pipeline.analysis_audio_ocr_task.analyze_text_layout") as analyze_text_layout_mock, \
             patch("src.pipeline.analysis_audio_ocr_task.settings.framebank_enabled", True):
            result = execute_audio_ocr_analysis("job-1", "/tmp/video.mp4")

        analyze_text_layout_mock.assert_not_called()
        self.assertEqual(result["text_top_ratio"], 0.0)
        self.assertEqual(result["cps"], 3.2)

    def test_append_benchmark_stage_timing_attaches_taxonomy_fields(self):
        timings = []

        with patch("src.platform.benchmark.benchmark_runtime.perf_counter", side_effect=[10.0, 10.25]):
            _append_benchmark_stage_timing(
                timings,
                "clip_classification",
                10.0,
                clip_category="상품홍보",
            )

        self.assertEqual(len(timings), 1)
        self.assertEqual(timings[0]["comparison_axis"], "clip")
        self.assertEqual(timings[0]["comparison_lane"], "clip")
        self.assertEqual(timings[0]["phase"], "classification")
        self.assertEqual(timings[0]["clip_category"], "상품홍보")


if __name__ == "__main__":
    unittest.main()
