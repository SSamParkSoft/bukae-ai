import unittest

from src.pipeline.benchmark_breakdown import build_benchmark_breakdown


class BenchmarkBreakdownTest(unittest.TestCase):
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
                "viral_elements": ["도발적 질문"],
            },
            benchmark_profile={"tempo_style": "fast_cut"},
            voice_style_metrics={"pace_label": "fast"},
            scene_captures=[
                {
                    "scene_number": 1,
                    "status": "published",
                    "public_url": "https://cdn.example/scene-1.jpg",
                }
            ],
        )

        self.assertEqual(len(breakdown["scenes"]), 2)
        self.assertEqual(len(breakdown["scene_evidence"]), 2)
        self.assertEqual(breakdown["scenes"][0]["scene_role"], "hook")
        self.assertEqual(breakdown["scenes"][0]["transition_type"], "hard_cut")
        self.assertIn("다시 출마할까요", breakdown["scenes"][0]["visual_summary"])
        self.assertIn("다시 출마할까요", breakdown["scenes"][0]["narration_excerpt"])
        self.assertIn("성과를 보여드리겠습니다", breakdown["scenes"][1]["subtitle_summary"])
        self.assertIn("viral_elements", breakdown["overview"])
        self.assertEqual(breakdown["overview"]["estimated_audience"], "40대 이상")
        self.assertEqual(breakdown["scenes"][0]["capture"]["public_url"], "https://cdn.example/scene-1.jpg")
        self.assertEqual(breakdown["scene_evidence"][0]["capture"]["public_url"], "https://cdn.example/scene-1.jpg")


if __name__ == "__main__":
    unittest.main()
