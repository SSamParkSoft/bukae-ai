import unittest

from src.pipeline.scene_capture import _capture_time_for_cut


class SceneCaptureTest(unittest.TestCase):
    def test_capture_time_prefers_early_representative_frame_inside_scene(self):
        capture_time = _capture_time_for_cut(
            {"start_time_sec": 10.0, "end_time_sec": 14.0, "duration_sec": 4.0}
        )

        self.assertEqual(capture_time, 11.4)

    def test_capture_time_handles_tiny_scene(self):
        capture_time = _capture_time_for_cut(
            {"start_time_sec": 1.0, "end_time_sec": 1.1, "duration_sec": 0.1}
        )

        self.assertEqual(capture_time, 1.0)


if __name__ == "__main__":
    unittest.main()
