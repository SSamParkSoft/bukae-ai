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
                {
                    "time_sec": 0.5,
                    "start_time_sec": 0.5,
                    "end_time_sec": 1.1,
                    "duration_sec": 0.6,
                    "text": "다시 출마할까요?",
                    "zone": "bottom",
                    "emphasis": "hook",
                    "area_ratio_max": 0.11,
                    "area_ratio_avg": 0.09,
                    "text_height_ratio_max": 0.08,
                    "large_text": True,
                    "has_number": False,
                    "number_tokens": [],
                },
                {
                    "time_sec": 2.2,
                    "start_time_sec": 2.2,
                    "end_time_sec": 2.9,
                    "duration_sec": 0.7,
                    "text": "성과를 보여드리겠습니다",
                    "zone": "bottom",
                    "emphasis": "body",
                    "area_ratio_max": 0.07,
                    "area_ratio_avg": 0.06,
                    "text_height_ratio_max": 0.05,
                    "large_text": False,
                    "has_number": True,
                    "number_tokens": ["2배"],
                },
            ],
            vision_metrics={
                "object_timeline": [
                    {
                        "timestamp_sec": 0.4,
                        "person_ratio": 0.32,
                        "product_ratio": 0.0,
                        "person_present": True,
                        "product_present": False,
                        "detected_labels": ["person"],
                        "track_ids": [11],
                    },
                    {
                        "timestamp_sec": 2.4,
                        "person_ratio": 0.12,
                        "product_ratio": 0.21,
                        "person_present": True,
                        "product_present": True,
                        "detected_labels": ["person", "product"],
                        "track_ids": [11, 12],
                    },
                ]
            },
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
            clip_classification={
                "clip_evidence_summary": {
                    "scene_label_summaries": [
                        {
                            "scene_number": 1,
                            "dominant_label": "상품홍보",
                            "summary_line": "1번 씬은 대표 프레임 2장 중 2장이 '상품홍보'로 읽힙니다.",
                        },
                        {
                            "scene_number": 2,
                            "dominant_label": "리뷰",
                            "summary_line": "2번 씬은 대표 프레임 2장 중 1장이 '리뷰'로 읽힙니다.",
                        },
                    ],
                    "visual_motif_clusters": [
                        {
                            "label": "상품홍보",
                            "scene_numbers": [1, 2],
                            "summary_line": "'상품홍보' 모티프가 3개 프레임에서 반복되며 2개 구간에 걸쳐 이어집니다.",
                        }
                    ],
                }
            },
            local_vlm_payload={
                "sceneVisualSummaries": [
                    {
                        "sceneNumber": 1,
                        "summary": "1번 씬은 '다시 출마할까요?' 문구를 전면에 두고 '상품홍보' 시각 문법으로 읽힙니다.",
                        "hookContribution": "첫 장면에서 문제 제기를 보여줘 훅 기여도가 높습니다.",
                        "visibleEvidenceFrameIds": ["frame_000001", "frame_000002"],
                    }
                ]
            },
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
        self.assertEqual(breakdown["scene_evidence"][0]["ocr_events"][0]["duration_sec"], 0.6)
        self.assertEqual(breakdown["scene_evidence"][0]["ocr_events"][0]["emphasis"], "hook")
        self.assertEqual(breakdown["scene_evidence"][0]["ocr_events"][0]["area_ratio_max"], 0.11)
        self.assertTrue(breakdown["scene_evidence"][1]["ocr_events"][0]["has_number"])
        self.assertEqual(breakdown["scene_evidence"][1]["ocr_events"][0]["number_tokens"], ["2배"])
        self.assertEqual(breakdown["scene_evidence"][0]["object_events"][0]["person_ratio"], 0.32)
        self.assertEqual(breakdown["scene_evidence"][0]["object_events"][0]["track_ids"], [11])
        self.assertIn("인물은 1개 프레임", breakdown["scene_evidence"][0]["object_summary"])
        self.assertIn("제품/핸드헬드 오브젝트", breakdown["scenes"][1]["object_summary"])
        self.assertEqual(breakdown["scenes"][0]["clip_scene_label"], "상품홍보")
        self.assertIn("대표 프레임 2장 중 2장", breakdown["scenes"][0]["clip_scene_summary"])
        self.assertIn("모티프가 3개 프레임", breakdown["scenes"][0]["clip_scene_motif"])
        self.assertIn("'다시 출마할까요?'", breakdown["scenes"][0]["local_vlm_summary"])
        self.assertIn("훅 기여도", breakdown["scenes"][0]["local_vlm_hook_contribution"])
        self.assertEqual(breakdown["scenes"][0]["local_vlm_visible_frame_ids"], ["frame_000001", "frame_000002"])


if __name__ == "__main__":
    unittest.main()
