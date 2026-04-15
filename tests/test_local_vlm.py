import unittest

from src.pipeline.local_vlm import build_scene_keyframe_packs, summarize_scenes_with_local_vlm
from src.utils.settings import settings


class LocalVlmTest(unittest.TestCase):
    def test_build_scene_keyframe_packs_groups_frames_by_scene(self):
        packs = build_scene_keyframe_packs(
            frame_bank={
                "frames": [
                    {
                        "frame_id": "frame_000001",
                        "scene_number": 1,
                        "timestamp_sec": 0.2,
                        "sampling_reasons": ["hook_dense"],
                        "quality_score": 0.88,
                        "quality_grade": "high",
                    },
                    {
                        "frame_id": "frame_000002",
                        "scene_number": 1,
                        "timestamp_sec": 1.0,
                        "sampling_reasons": ["cut_boundary"],
                        "quality_score": 0.72,
                        "quality_grade": "medium",
                    },
                    {
                        "frame_id": "frame_000003",
                        "scene_number": 2,
                        "timestamp_sec": 3.1,
                        "sampling_reasons": ["cta_candidate"],
                        "quality_score": 0.64,
                        "quality_grade": "medium",
                    },
                ]
            },
            cuts=[
                {"start_time_sec": 0.0, "end_time_sec": 1.5, "duration_sec": 1.5},
                {"start_time_sec": 1.5, "end_time_sec": 4.0, "duration_sec": 2.5},
            ],
            max_keyframes_per_scene=2,
        )

        self.assertEqual(packs["status"], "ready")
        self.assertEqual(len(packs["sceneKeyframePacks"]), 2)
        self.assertEqual(packs["sceneKeyframePacks"][0]["frameIds"], ["frame_000001", "frame_000002"])
        self.assertEqual(packs["sceneKeyframePacks"][1]["frameIds"], ["frame_000003"])

    def test_summarize_scenes_with_local_vlm_uses_heuristic_fallback(self):
        original_enabled = settings.local_vlm_enabled
        original_model_name = settings.local_vlm_model_name
        try:
            settings.local_vlm_enabled = True
            settings.local_vlm_model_name = "Qwen/Qwen2.5-VL-3B-Instruct"

            payload = summarize_scenes_with_local_vlm(
                scene_keyframe_packs={
                    "sceneKeyframePacks": [
                        {
                            "sceneNumber": 1,
                            "startSec": 0.0,
                            "endSec": 1.5,
                            "keyframes": [
                                {
                                    "frameId": "frame_000001",
                                    "timestampSec": 0.2,
                                    "qualityScore": 0.88,
                                    "qualityGrade": "high",
                                }
                            ],
                        }
                    ]
                },
                cuts=[{"start_time_sec": 0.0, "end_time_sec": 1.5, "duration_sec": 1.5}],
                text_events=[{"start_time_sec": 0.1, "end_time_sec": 1.0, "text": "문제부터 보여줍니다"}],
                object_timeline=[{"timestamp_sec": 0.4, "product_present": True, "person_present": False}],
                clip_classification={"clip_category": "상품홍보"},
            )

            self.assertIn(payload["status"], {"fallback_heuristic", "backend_ready_heuristic", "oom_fallback"})
            self.assertTrue(payload["sceneVisualSummaries"])
            self.assertIn("문제부터 보여줍니다", payload["sceneVisualSummaries"][0]["summary"])
            self.assertEqual(payload["sceneVisualSummaries"][0]["summarySource"], "heuristic_fallback")
        finally:
            settings.local_vlm_enabled = original_enabled
            settings.local_vlm_model_name = original_model_name


if __name__ == "__main__":
    unittest.main()
