import unittest
from unittest.mock import Mock, patch

from src.pipeline.analysis_lane_pool import build_analysis_lane_affinity_plan, build_analysis_lane_plan
from src.pipeline.analysis_lane_pool import AnalysisLanePool
from src.utils.settings import Settings


class AnalysisLanePoolPlanTest(unittest.TestCase):
    def test_balanced_profile_scales_on_seven_schedulable_gpus(self):
        plan = build_analysis_lane_plan(schedulable_gpu_count=7, topology_profile="balanced")

        self.assertEqual(
            plan,
            {
                "vision_actor_count": 2,
                "audio_actor_count": 2,
                "clip_actor_count": 2,
            },
        )

    def test_analysis_first_profile_biases_vision_and_audio(self):
        plan = build_analysis_lane_plan(schedulable_gpu_count=7, topology_profile="analysis-first")

        self.assertEqual(
            plan,
            {
                "vision_actor_count": 2,
                "audio_actor_count": 2,
                "clip_actor_count": 1,
            },
        )

    def test_clip_heavy_profile_biases_clip_lane(self):
        plan = build_analysis_lane_plan(schedulable_gpu_count=5, topology_profile="clip-heavy")

        self.assertEqual(
            plan,
            {
                "vision_actor_count": 1,
                "audio_actor_count": 1,
                "clip_actor_count": 2,
            },
        )

    def test_production_reserve_reduces_schedulable_gpu_count(self):
        settings = Settings(
            analysis_worker_mode="production",
            analysis_gpu_reserve_count=1,
            ai_gpu_ids="0,1,2,3,4,5,6,7",
            ai_experiment_gpu_ids="",
        )

        self.assertEqual(settings.effective_analysis_gpu_reserve_count, 1)
        self.assertEqual(settings.analysis_schedulable_gpu_count, 7)
        self.assertEqual(settings.analysis_schedulable_gpu_ids, [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(settings.analysis_reserved_gpu_ids, [7])

    def test_experiment_mode_ignores_reserve(self):
        settings = Settings(
            analysis_worker_mode="experiment",
            analysis_gpu_reserve_count=2,
            ai_gpu_ids="0,1,2,3",
            ai_experiment_gpu_ids="4,5",
        )

        self.assertEqual(settings.worker_visible_gpu_ids, [4, 5])
        self.assertEqual(settings.effective_analysis_gpu_reserve_count, 0)
        self.assertEqual(settings.analysis_schedulable_gpu_count, 2)

    def test_actor_count_override_clamps_to_schedulable_gpu_count(self):
        plan = build_analysis_lane_plan(
            schedulable_gpu_count=3,
            topology_profile="balanced",
            vision_actor_count_override=5,
            audio_actor_count_override=2,
            clip_actor_count_override=1,
        )

        self.assertEqual(
            plan,
            {
                "vision_actor_count": 3,
                "audio_actor_count": 2,
                "clip_actor_count": 1,
            },
        )

    def test_lane_affinity_plan_round_robins_schedulable_gpu_ids(self):
        affinity = build_analysis_lane_affinity_plan(
            schedulable_gpu_ids=[0, 1, 2, 3],
            lane_plan={
                "vision_actor_count": 2,
                "audio_actor_count": 1,
                "clip_actor_count": 2,
            },
        )

        self.assertEqual(affinity["vision_preferred_gpu_ids"], [0, 1])
        self.assertEqual(affinity["audio_preferred_gpu_ids"], [2])
        self.assertEqual(affinity["clip_preferred_gpu_ids"], [3, 0])

    def test_status_snapshot_reflects_degraded_pool_state(self):
        pool = AnalysisLanePool()
        pool._vision_actors = []
        pool._audio_actors = [object()]
        pool._clip_actors = [object()]
        pool._degraded_mode = True
        pool._degraded_reasons = ["vision_lane_unavailable"]
        pool._lane_plan = {"vision_actor_count": 1, "audio_actor_count": 1, "clip_actor_count": 1}
        pool._lane_affinity = {
            "vision_preferred_gpu_ids": [0],
            "audio_preferred_gpu_ids": [1],
            "clip_preferred_gpu_ids": [2],
        }

        self.assertFalse(pool.can_run_analysis())
        snapshot = pool.status_snapshot()
        self.assertEqual(snapshot["vision_actor_count"], 0)
        self.assertEqual(snapshot["audio_actor_count"], 1)
        self.assertEqual(snapshot["clip_actor_count"], 1)
        self.assertTrue(snapshot["degraded_mode"])
        self.assertEqual(snapshot["degraded_reasons"], ["vision_lane_unavailable"])
        self.assertEqual(snapshot["lane_plan"], {"vision_actor_count": 1, "audio_actor_count": 1, "clip_actor_count": 1})
        self.assertEqual(snapshot["lane_affinity"]["vision_preferred_gpu_ids"], [0])
        self.assertIn("schedulable_gpu_ids", snapshot)
        self.assertIn("vision_actor_metadata", snapshot)

    def test_submit_framebank_methods_return_refs_without_waiting(self):
        pool = AnalysisLanePool()
        vision_actor = Mock()
        audio_actor = Mock()
        clip_actor = Mock()
        vision_actor.analyze_objects_from_frame_bank.remote.return_value = "object-ref"
        audio_actor.analyze_ocr_from_frame_bank.remote.return_value = "ocr-ref"
        clip_actor.classify_from_frame_bank.remote.return_value = "clip-ref"
        pool._vision_actors = [vision_actor]
        pool._audio_actors = [audio_actor]
        pool._clip_actors = [clip_actor]

        self.assertEqual(pool.submit_object_detection_from_frame_bank("job-1", {"frames": []}), "object-ref")
        self.assertEqual(pool.submit_ocr_from_frame_bank("job-1", {"frames": []}), "ocr-ref")
        self.assertEqual(pool.submit_clip_classification_from_frame_bank("job-1", {"frames": []}, 8), "clip-ref")

        vision_actor.analyze_objects_from_frame_bank.remote.assert_called_once_with("job-1", {"frames": []})
        audio_actor.analyze_ocr_from_frame_bank.remote.assert_called_once_with("job-1", {"frames": []})
        clip_actor.classify_from_frame_bank.remote.assert_called_once_with("job-1", {"frames": []}, 8)

    def test_collect_framebank_enhancements_gets_refs_together(self):
        pool = AnalysisLanePool()

        with patch("src.pipeline.analysis_lane_pool.ray.get", return_value=[{"a": 1}, {"b": 2}]) as ray_get_mock:
            result = pool.collect_framebank_enhancements({"objects": "object-ref", "ocr": "ocr-ref"})

        ray_get_mock.assert_called_once_with(["object-ref", "ocr-ref"])
        self.assertEqual(result, {"objects": {"a": 1}, "ocr": {"b": 2}})


if __name__ == "__main__":
    unittest.main()
