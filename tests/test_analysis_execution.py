import unittest
from unittest.mock import Mock, PropertyMock, patch

from src.pipeline import analysis_execution
from src.pipeline.analysis_execution import run_analysis_tasks


class AnalysisExecutionTest(unittest.TestCase):
    def test_degraded_actor_pool_falls_back_to_parallel_ray_tasks(self):
        fake_pool = Mock()
        fake_pool.can_run_analysis.return_value = False
        fake_pool.status_snapshot.return_value = {
            "vision_actor_count": 0,
            "audio_actor_count": 1,
            "clip_actor_count": 1,
            "degraded_mode": True,
            "degraded_reasons": ["vision_lane_unavailable"],
        }

        run_vision_analysis = Mock()
        run_audio_ocr_analysis = Mock()
        run_vision_analysis.remote.return_value = "vision_future"
        run_audio_ocr_analysis.remote.return_value = "audio_future"

        with patch("src.pipeline.analysis_execution.settings.analysis_actor_pool_enabled", True), \
             patch("src.pipeline.analysis_execution.settings.analysis_parallel_enabled", True), \
             patch.object(
                 type(analysis_execution.settings),
                 "analysis_schedulable_gpu_count",
                 new_callable=PropertyMock,
                 return_value=2,
             ), \
             patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", return_value=fake_pool), \
             patch("src.pipeline.analysis_execution.ray.get", return_value=[{"cuts": []}, {"cps": 1.2}]) as ray_get_mock:
            result = run_analysis_tasks("job-1", "/tmp/video.mp4", run_vision_analysis, run_audio_ocr_analysis)

        self.assertEqual(result, [{"cuts": []}, {"cps": 1.2}])
        run_vision_analysis.remote.assert_called_once_with("job-1", "/tmp/video.mp4")
        run_audio_ocr_analysis.remote.assert_called_once_with("job-1", "/tmp/video.mp4")
        ray_get_mock.assert_called_once_with(["vision_future", "audio_future"])
        fake_pool.run_parallel_analysis.assert_not_called()

    def test_actor_pool_init_failure_falls_back_to_sequential_ray_tasks(self):
        run_vision_analysis = Mock()
        run_audio_ocr_analysis = Mock()
        run_vision_analysis.remote.return_value = "vision_future"
        run_audio_ocr_analysis.remote.return_value = "audio_future"

        with patch("src.pipeline.analysis_execution.settings.analysis_actor_pool_enabled", True), \
             patch("src.pipeline.analysis_execution.settings.analysis_parallel_enabled", False), \
             patch.object(
                 type(analysis_execution.settings),
                 "analysis_schedulable_gpu_count",
                 new_callable=PropertyMock,
                 return_value=1,
             ), \
             patch("src.pipeline.analysis_lane_pool.get_analysis_lane_pool", side_effect=RuntimeError("warmup failed")), \
             patch("src.pipeline.analysis_execution.ray.get", side_effect=[{"cuts": []}, {"cps": 1.2}]) as ray_get_mock:
            result = run_analysis_tasks("job-2", "/tmp/video.mp4", run_vision_analysis, run_audio_ocr_analysis)

        self.assertEqual(result, ({"cuts": []}, {"cps": 1.2}))
        run_vision_analysis.remote.assert_called_once_with("job-2", "/tmp/video.mp4")
        run_audio_ocr_analysis.remote.assert_called_once_with("job-2", "/tmp/video.mp4")
        self.assertEqual(ray_get_mock.call_count, 2)


if __name__ == "__main__":
    unittest.main()
