import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.pipeline.analysis_orchestrator import build_benchmark_breakdown, orchestrate_analysis


class AnalysisOrchestratorTest(unittest.TestCase):
    def test_build_benchmark_breakdown_maps_scene_evidence(self):
        breakdown = build_benchmark_breakdown(
            cuts=[
                {"start_time_sec": 0.0, "end_time_sec": 1.5, "duration_sec": 1.5},
                {"start_time_sec": 1.5, "end_time_sec": 4.0, "duration_sec": 2.5},
            ],
            transcript_segments=[
                {"start": 0.1, "end": 1.0, "text": "다시 출마할까요"},
                {"start": 2.0, "end": 3.0, "text": "지금 성과를 보시죠"},
            ],
            text_events=[
                {"time_sec": 0.5, "text": "다시 출마할까요?", "zone": "bottom"},
                {"time_sec": 2.2, "text": "성과를 보여드리겠습니다", "zone": "bottom"},
            ],
            gemini_vision_result={
                "core_summary": "연설 장면을 활용한 정치형 훅 영상",
                "hook_strategy": "도발적 질문으로 시선 정지",
                "story_structure": "질문 -> 근거 -> 결론",
                "editing_points": "짧은 컷과 강한 자막",
                "visual_style": "연설 장면 중심",
                "estimated_audience": "40대 이상",
                "audio_style_guess": "human_voice",
            },
            benchmark_profile={"tempo_style": "fast_cut"},
            voice_style_metrics={"pace_label": "fast"},
        )

        self.assertEqual(len(breakdown["scenes"]), 2)
        self.assertEqual(len(breakdown["scene_evidence"]), 2)
        self.assertEqual(breakdown["scenes"][0]["scene_role"], "hook")
        self.assertEqual(breakdown["scenes"][0]["transition_type"], "hard_cut")
        self.assertIn("다시 출마할까요", breakdown["scenes"][0]["narration_excerpt"])
        self.assertIn("성과를 보여드리겠습니다", breakdown["scenes"][1]["subtitle_summary"])
        self.assertIn("viral_elements", breakdown["overview"])
        self.assertEqual(breakdown["overview"]["estimated_audience"], "40대 이상")

    @patch("src.pipeline.analysis_orchestrator.get_runtime_status_context", return_value={"state_version": 7, "command_version": 11, "workflow_version": "v3"})
    @patch("src.agent.workflow.start_agent_workflow")
    @patch("src.pipeline.analysis_orchestrator.upload_to_supabase", return_value="https://cdn.example.com/skeleton.json")
    @patch("src.pipeline.analysis_orchestrator.run_analysis_tasks")
    @patch("src.pipeline.analysis_orchestrator.status_logger")
    def test_orchestrate_analysis_passes_runtime_versions_to_workflow(
        self,
        status_logger_mock,
        run_analysis_tasks_mock,
        upload_to_supabase_mock,
        start_agent_workflow_mock,
        _runtime_context_mock,
    ):
        run_analysis_tasks_mock.return_value = (
            {
                "total_cuts": 3,
                "person_ratio": 0.0,
                "product_ratio": 0.5,
                "person_detected_frame_ratio": 0.0,
                "max_person_ratio": 0.0,
                "cuts": [],
            },
            {
                "cps": 5.0,
                "silence_ratio": 0.2,
                "speech_intervals": [],
                "transcript_segments": [{"start": 0.0, "end": 1.0, "text": "테스트"}],
                "detected_language": "ko",
                "language_probability": 0.99,
                "avg_segment_duration_sec": 1.2,
                "transcript_preview": "테스트",
                "text_top_ratio": 0.1,
                "text_mid_ratio": 0.2,
                "text_bottom_ratio": 0.7,
                "detected_texts": [],
                "text_events": [{"time_sec": 0.2, "text": "테스트", "zone": "bottom"}],
                "unique_detected_text_count": 0,
                "voice_type": "human_voice",
                "voice_type_confidence": 0.9,
                "voice_type_reason": "speech segments",
            },
        )

        module_overrides = {
            "src.pipeline.analysis_vision_task": SimpleNamespace(run_vision_analysis=Mock()),
            "src.pipeline.analysis_audio_ocr_task": SimpleNamespace(run_audio_ocr_analysis=Mock()),
            "src.pipeline.clip_classification_task": SimpleNamespace(run_clip_classification=Mock()),
            "src.engine.vision.content_classifier": SimpleNamespace(
                classify_content_category=Mock(
                    return_value={
                        "content_category": "정보튜토리얼",
                        "category_confidence": 0.9,
                        "detected_keywords": [],
                        "matched_transcript_keywords": [],
                        "matched_ocr_keywords": [],
                        "signal_sources": [],
                        "clip_boost": 0.0,
                    }
                )
            ),
            "src.engine.vision.gemini_vision_analyzer": SimpleNamespace(
                analyze_video_with_gemini_vision=Mock(
                    return_value={
                        "clip_category": "정보튜토리얼",
                        "clip_confidence": 0.8,
                    }
                )
            ),
        }

        with patch.dict(sys.modules, module_overrides):
            with tempfile.TemporaryDirectory() as temp_dir:
                video_path = os.path.join(temp_dir, "source.mp4")
                with open(video_path, "wb") as video_file:
                    video_file.write(b"video")

                orchestrate_analysis(
                    "550e8400-e29b-41d4-a716-446655440000",
                    video_path,
                    "상품 설명",
                    "https://example.com/product",
                )

        start_agent_workflow_mock.assert_called_once()
        args = start_agent_workflow_mock.call_args.args
        self.assertEqual(args[0], "550e8400-e29b-41d4-a716-446655440000")
        self.assertIn("benchmark_breakdown", args[1])
        self.assertIn("benchmark_analysis", args[1])
        self.assertIn("risk_report", args[1])
        self.assertIn("scenes", args[1]["benchmark_breakdown"])
        self.assertEqual(args[1]["benchmark_analysis"]["status"], "COMPLETED")
        self.assertIn("video_type_guess", args[1]["benchmark_analysis"])
        self.assertEqual(args[3], 7)
        self.assertEqual(args[4], 11)
        self.assertEqual(args[5], "v3")
        self.assertEqual(args[2]["client_request"], "상품 설명")
        self.assertEqual(args[2]["reference_url"], "https://example.com/product")
        self.assertGreaterEqual(status_logger_mock.push_log.call_count, 2)
        upload_to_supabase_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
