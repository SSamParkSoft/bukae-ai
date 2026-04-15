import os
import tempfile
import unittest
from unittest.mock import patch

from src.pipeline.scene_capture import capture_scene_images


class SceneCaptureTest(unittest.TestCase):
    def test_capture_scene_images_reuses_frame_bank_when_available(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            frame_path = os.path.join(temp_dir, "frame_000001.jpg")
            with open(frame_path, "wb") as handle:
                handle.write(b"fake-jpeg")

            with patch("src.pipeline.scene_capture.settings.temp_dir", temp_dir), \
                 patch("src.pipeline.scene_capture.upload_to_supabase", return_value="https://cdn.example/scene-1.jpg"), \
                 patch("src.pipeline.scene_capture._extract_frame") as extract_mock:
                captures = capture_scene_images(
                    job_id="job-1",
                    video_path="/tmp/video.mp4",
                    cuts=[{"start_time_sec": 0.0, "end_time_sec": 2.0, "duration_sec": 2.0}],
                    max_count=1,
                    frame_bank={
                        "frames": [
                            {
                                "frame_id": "frame_000001",
                                "timestamp_sec": 0.32,
                                "scene_number": 1,
                                "sampling_reasons": ["hook_dense", "cut_boundary"],
                                "local_path": frame_path,
                            }
                        ]
                    },
                )

            extract_mock.assert_not_called()
            self.assertEqual(captures[0]["status"], "published")
            self.assertEqual(captures[0]["capture_source"], "framebank")
            self.assertEqual(captures[0]["frame_id"], "frame_000001")

    def test_capture_scene_images_falls_back_to_video_capture(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            def fake_extract(_video_path, _capture_time_sec, output_path):
                with open(output_path, "wb") as handle:
                    handle.write(b"generated-jpeg")

            with patch("src.pipeline.scene_capture.settings.temp_dir", temp_dir), \
                 patch("src.pipeline.scene_capture.upload_to_supabase", return_value="https://cdn.example/scene-1.jpg"), \
                 patch("src.pipeline.scene_capture._extract_frame", side_effect=fake_extract) as extract_mock:
                captures = capture_scene_images(
                    job_id="job-2",
                    video_path="/tmp/video.mp4",
                    cuts=[{"start_time_sec": 0.0, "end_time_sec": 2.0, "duration_sec": 2.0}],
                    max_count=1,
                    frame_bank={"frames": []},
                )

            self.assertEqual(extract_mock.call_count, 1)
            self.assertEqual(captures[0]["status"], "published")
            self.assertEqual(captures[0]["capture_source"], "video_capture")
            self.assertEqual(captures[0]["frame_id"], "")


if __name__ == "__main__":
    unittest.main()
