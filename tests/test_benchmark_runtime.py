import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

try:
    from src.platform.benchmark.benchmark_runtime import (
        BenchmarkAnalysisQualityError,
        _append_benchmark_stage_timing,
        _assert_required_deep_dive_quality,
        _assert_required_scene_summary_quality,
        _benchmark_stage_taxonomy,
        _build_analysis_quality_trace,
        build_benchmark_analysis_async,
        _build_benchmark_result_payload,
        _collect_framebank_enhancements,
        _emit_benchmark_progress_from_last_stage,
        _maybe_analyze_thumbnail_asset,
        _maybe_submit_framebank_enhancements,
        _maybe_run_clip_classification,
        _maybe_run_object_detection_from_frame_bank,
        _maybe_run_ocr_from_frame_bank,
        _resolve_platform_type,
    )
except ModuleNotFoundError:
    BenchmarkAnalysisQualityError = None
    _append_benchmark_stage_timing = None
    _assert_required_deep_dive_quality = None
    _assert_required_scene_summary_quality = None
    _build_analysis_quality_trace = None
    build_benchmark_analysis_async = None
    _build_benchmark_result_payload = None
    _collect_framebank_enhancements = None
    _emit_benchmark_progress_from_last_stage = None
    _benchmark_stage_taxonomy = None
    _maybe_analyze_thumbnail_asset = None
    _maybe_submit_framebank_enhancements = None
    _maybe_run_object_detection_from_frame_bank = None
    _maybe_run_ocr_from_frame_bank = None
    _maybe_run_clip_classification = None
    _resolve_platform_type = None


@unittest.skipIf(
    _build_benchmark_result_payload is None or _maybe_run_clip_classification is None or _benchmark_stage_taxonomy is None,
    "benchmark runtime dependencies are not installed in the local test environment",
)
class BenchmarkRuntimeTest(unittest.TestCase):
    def test_gemini_direct_engine_short_circuits_legacy_quant_pipeline(self):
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

        analyze_mock = AsyncMock()
        analyze_mock.return_value = FakeEngineResult()
        fake_engine = Mock()
        fake_engine.analyze = analyze_mock

        with patch("src.platform.benchmark.benchmark_runtime.is_fixture_benchmark_request", return_value=False), \
             patch("src.platform.benchmark.benchmark_runtime.resolve_benchmark_analysis_engine", return_value=fake_engine), \
             patch("src.platform.benchmark.benchmark_runtime.download_video_with_metadata") as download_mock:
            result = asyncio.run(build_benchmark_analysis_async({
                "projectId": "project-1",
                "benchmarkSubmissionId": "submission-1",
                "sourceUrl": "https://www.youtube.com/shorts/demo",
                "platformType": "YOUTUBE",
            }))

        analyze_mock.assert_awaited_once()
        download_mock.assert_not_called()
        self.assertEqual(result["analysisVersion"], "gemini_direct_frontend_analysis.v1")
        self.assertEqual(result["benchmarkProfile"]["profile_summary"], "Gemini direct profile")
        self.assertEqual(result["benchmarkDna"]["hook_model"], "visual_first")
        self.assertIn("evaluationTrace", result)

    def test_benchmark_stage_taxonomy_standardizes_comparison_axes(self):
        local_vlm = _benchmark_stage_taxonomy("local_vlm")
        ocr = _benchmark_stage_taxonomy("frame_bank_ocr_enhancement")

        self.assertEqual(local_vlm["comparison_axis"], "scene_summary")
        self.assertEqual(local_vlm["comparison_lane"], "llm")
        self.assertEqual(local_vlm["legacy_stage_name"], "local_vlm")
        self.assertTrue(local_vlm["required"])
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

    def test_maybe_submit_framebank_enhancements_submits_available_lanes(self):
        fake_pool = Mock()
        fake_pool.submit_object_detection_from_frame_bank.return_value = "object-ref"
        fake_pool.submit_ocr_from_frame_bank.return_value = "ocr-ref"
        fake_pool.submit_clip_classification_from_frame_bank.return_value = "clip-ref"

        with patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", return_value=fake_pool), \
             patch("src.platform.benchmark.benchmark_runtime.settings.framebank_enabled", True):
            refs = _maybe_submit_framebank_enhancements(
                benchmark_submission_id="job-1",
                local_video_path="/tmp/video.mp4",
                frame_bank={"enabled": True, "status": "ready", "frame_count": 1, "frames": [{"local_path": "/tmp/f.jpg"}]},
            )

        self.assertEqual(refs, {"objects": "object-ref", "ocr": "ocr-ref", "clip": "clip-ref"})
        fake_pool.submit_object_detection_from_frame_bank.assert_called_once()
        fake_pool.submit_ocr_from_frame_bank.assert_called_once()
        fake_pool.submit_clip_classification_from_frame_bank.assert_called_once()

    def test_maybe_submit_framebank_enhancements_skips_when_framebank_not_ready(self):
        with patch("src.platform.benchmark.benchmark_runtime.logger.info") as info_mock:
            refs = _maybe_submit_framebank_enhancements(
                benchmark_submission_id="job-1",
                local_video_path="/tmp/video.mp4",
                frame_bank={"enabled": True, "status": "building"},
            )

        self.assertEqual(refs, {})
        info_mock.assert_called_once()

    def test_maybe_submit_framebank_enhancements_raises_when_required_lane_unavailable(self):
        fake_pool = Mock()
        fake_pool.submit_object_detection_from_frame_bank.side_effect = RuntimeError("vision actor unavailable")

        with patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", return_value=fake_pool), \
             patch("src.platform.benchmark.benchmark_runtime.settings.framebank_enabled", True):
            with self.assertRaisesRegex(BenchmarkAnalysisQualityError, "enhancement submit failed"):
                _maybe_submit_framebank_enhancements(
                    benchmark_submission_id="job-1",
                    local_video_path="/tmp/video.mp4",
                    frame_bank={"enabled": True, "status": "ready", "frame_count": 1, "frames": [{"local_path": "/tmp/f.jpg"}]},
                )

    def test_collect_framebank_enhancements_validates_quality(self):
        with patch(
            "src.platform.benchmark.benchmark_runtime.ray.get",
            return_value=[
                {"sampled_count": 2, "object_timeline": []},
                {"sampled_count": 2, "text_events": []},
                {"clip_available": True, "clip_frame_count": 2, "clip_category": "상품홍보"},
            ],
        ) as ray_get_mock:
            result = _collect_framebank_enhancements(
                benchmark_submission_id="job-1",
                refs={"objects": "object-ref", "ocr": "ocr-ref", "clip": "clip-ref"},
            )

        ray_get_mock.assert_called_once_with(["object-ref", "ocr-ref", "clip-ref"])
        self.assertEqual(result["clip"]["clip_category"], "상품홍보")

    def test_collect_framebank_enhancements_rejects_empty_clip_evidence(self):
        with patch(
            "src.platform.benchmark.benchmark_runtime.ray.get",
            return_value=[{"clip_available": False, "clip_frame_count": 0}],
        ):
            with self.assertRaisesRegex(BenchmarkAnalysisQualityError, "clip has no usable frame evidence"):
                _collect_framebank_enhancements(
                    benchmark_submission_id="job-1",
                    refs={"clip": "clip-ref"},
                )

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
             patch("src.pipeline.analysis_vision_task.analyze_scenes_with_trace", return_value={"cuts": [{"index": 1}], "trace": {"attempt_count": 1}}), \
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
        self.assertEqual(timings[0]["attempt"], 1)
        self.assertFalse(timings[0]["required"])
        self.assertEqual(timings[0]["quality_gate"], "none")

    def test_emit_benchmark_progress_from_last_stage_calls_callback(self):
        callback = AsyncMock()
        timings = [
            {
                "name": "frame_bank",
                "status": "completed",
                "latency_ms": 123.4,
                "phase": "frame_bank",
                "capability": "frame_sampling",
                "comparison_axis": "frame_bank",
                "comparison_lane": "vision",
                "required": True,
                "quality_source": "deterministic",
                "quality_gate": "none",
            }
        ]

        __import__("asyncio").run(
            _emit_benchmark_progress_from_last_stage(
                timings,
                project_id="project-1",
                benchmark_submission_id="submission-1",
                progress_callback=callback,
            )
        )

        callback.assert_awaited_once()
        progress = callback.await_args.args[0]
        self.assertEqual(progress["projectId"], "project-1")
        self.assertEqual(progress["benchmarkSubmissionId"], "submission-1")
        self.assertEqual(progress["stage"], "frame_bank")
        self.assertEqual(progress["stageIndex"], 5)
        self.assertEqual(progress["percent"], 38)
        self.assertEqual(progress["status"], "COMPLETED")

    def test_emit_benchmark_progress_from_last_stage_suppresses_callback_failure(self):
        async def failing_callback(_progress):
            raise RuntimeError("heartbeat unavailable")

        timings = [{"name": "deep_dive", "status": "completed", "latency_ms": 1000}]

        with patch("src.platform.benchmark.benchmark_runtime.logger.warning") as warning_mock:
            __import__("asyncio").run(
                _emit_benchmark_progress_from_last_stage(
                    timings,
                    project_id="project-1",
                    benchmark_submission_id="submission-1",
                    progress_callback=failing_callback,
                )
            )

        warning_mock.assert_called_once()

    def test_scene_summary_quality_gate_allows_gemini_ready_payload(self):
        _assert_required_scene_summary_quality(
            {
                "status": "ready",
                "mode": "gemini_api",
                "summaryCount": 3,
                "backendMeta": {"heuristicOnly": False},
            }
        )

    def test_scene_summary_quality_gate_rejects_fallback_payload(self):
        with self.assertRaisesRegex(BenchmarkAnalysisQualityError, "scene_summary fallback"):
            _assert_required_scene_summary_quality(
                {
                    "status": "fallback_heuristic",
                    "mode": "heuristic_fallback",
                    "fallbackReason": "gemini_unavailable_and_local_vlm_disabled",
                    "backendMeta": {"heuristicOnly": True},
                }
            )

    def test_deep_dive_quality_gate_rejects_missing_final_summary(self):
        with self.assertRaisesRegex(BenchmarkAnalysisQualityError, "deep_dive missing final summary"):
            _assert_required_deep_dive_quality({"status": "COMPLETED", "final_deep_dive": {}})

    def test_deep_dive_quality_gate_rejects_failed_required_stage(self):
        with self.assertRaisesRegex(BenchmarkAnalysisQualityError, "deep_dive status=FAILED"):
            _assert_required_deep_dive_quality(
                {
                    "status": "FAILED",
                    "error_message": "grounded search unavailable",
                    "final_deep_dive": {"analysis_summary_long": "should not be accepted"},
                }
            )

    def test_build_analysis_quality_trace_summarizes_required_stages_and_inputs(self):
        trace = _build_analysis_quality_trace(
            benchmark_stage_timings=[
                {
                    "name": "local_vlm",
                    "display_name": "scene_summary",
                    "legacy_stage_name": "local_vlm",
                    "status": "completed",
                    "latency_ms": 123.4,
                    "required": True,
                    "quality_source": "gemini_scene_summary_or_local_vlm",
                    "quality_gate": "hard_fail_no_heuristic_fallback",
                }
            ],
            local_vlm_payload={
                "status": "ready",
                "mode": "gemini_api",
                "backendType": "gemini_api",
                "modelUsed": "gemini-3.1-flash-lite-preview",
                "summaryCount": 2,
                "inputMetrics": {"promptCharTotal": 800, "inputImageCount": 4},
            },
            deep_dive_analysis={
                "status": "COMPLETED",
                "model_name": "gemini-2.5-pro",
                "cache_status": "MISS",
                "query_hints": ["folding bike review"],
                "llm_input_metrics": {"prompt_length": 12000},
                "final_deep_dive": {"analysis_summary_long": "상세 분석"},
            },
        )

        self.assertEqual(trace["requiredStageCount"], 1)
        self.assertEqual(trace["requiredStages"][0]["name"], "scene_summary")
        self.assertEqual(trace["sceneSummary"]["inputMetrics"]["inputImageCount"], 4)
        self.assertEqual(trace["deepDive"]["inputMetrics"]["prompt_length"], 12000)
        self.assertEqual(trace["fallbackSources"], [])

    def test_build_analysis_quality_trace_reports_scene_fallback_source(self):
        trace = _build_analysis_quality_trace(
            benchmark_stage_timings=[],
            local_vlm_payload={
                "status": "ready",
                "mode": "heuristic_fallback",
                "fallbackReason": "gemini unavailable",
                "backendMeta": {"heuristicOnly": True},
            },
            deep_dive_analysis={
                "status": "COMPLETED",
                "final_deep_dive": {"analysis_summary_long": "상세 분석"},
            },
        )

        self.assertEqual(trace["fallbackSources"][0]["stage"], "scene_summary")
        self.assertEqual(trace["fallbackSources"][0]["reason"], "gemini unavailable")
        self.assertTrue(trace["fallbackSources"][0]["heuristicOnly"])

    def test_build_benchmark_analysis_fixture_happy_path_regression(self):
        result = __import__("asyncio").run(
            build_benchmark_analysis_async(
                {
                    "projectId": "project-1",
                    "benchmarkSubmissionId": "benchmark-1",
                    "sourceUrl": "fixture://product-hook-proof-fastcut",
                    "normalizedSourceUrl": "fixture://product-hook-proof-fastcut",
                    "platformType": "FIXTURE",
                }
            )
        )

        self.assertEqual(result["analysisRawPayload"]["fixture_metadata"]["fixture_id"], "product-hook-proof-fastcut")
        self.assertEqual(result["analysisRawPayload"]["generation_validation_context"]["total_cuts"], 4)
        self.assertEqual(result["analysisRawPayload"]["benchmark_breakdown"]["scenes"][0]["scene_role"], "hook")
        self.assertEqual(result["evaluationTrace"]["benchmarkSourceKind"], "fixture")


if __name__ == "__main__":
    unittest.main()
