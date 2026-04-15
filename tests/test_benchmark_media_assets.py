import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.pipeline.benchmark_media_assets import publish_thumbnail_asset


class BenchmarkMediaAssetsTest(unittest.TestCase):
    def test_publish_thumbnail_asset_retries_candidates_before_first_frame_fallback(self):
        calls = []

        def fake_download(url, output_path):
            calls.append(url)
            if "bad" in url:
                raise RuntimeError("expired")
            Path(output_path).write_bytes(b"thumbnail")

        with tempfile.TemporaryDirectory() as temp_dir:
            source_video = Path(temp_dir) / "source.mp4"
            source_video.write_bytes(b"video")

            with patch("src.pipeline.benchmark_media_assets.settings.temp_dir", temp_dir), \
                 patch("src.pipeline.benchmark_media_assets._download_thumbnail", side_effect=fake_download), \
                 patch("src.pipeline.benchmark_media_assets._extract_first_frame") as first_frame_mock, \
                 patch("src.pipeline.benchmark_media_assets._extract_dominant_colors", return_value=["#111111"]), \
                 patch("src.pipeline.benchmark_media_assets.upload_to_supabase", return_value="https://cdn.example/thumbnail.jpg"):
                result = publish_thumbnail_asset(
                    job_id="job-1",
                    local_video_path=str(source_video),
                    thumbnail_url="",
                    thumbnail_candidates=[
                        {"source": "ytdlp_thumbnail", "url": "https://cdn.example/bad.jpg", "priority": 10},
                        {"source": "opengraph_image", "url": "https://cdn.example/good.jpg", "priority": 60},
                    ],
                )

        self.assertEqual(calls, ["https://cdn.example/bad.jpg", "https://cdn.example/good.jpg"])
        first_frame_mock.assert_not_called()
        self.assertEqual(result["source"], "opengraph_image")
        self.assertFalse(result["fallback_used"])
        self.assertEqual(result["attempted_sources"], ["ytdlp_thumbnail", "opengraph_image"])

    def test_publish_thumbnail_asset_uses_first_frame_after_all_candidates_fail(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_video = Path(temp_dir) / "source.mp4"
            source_video.write_bytes(b"video")

            def fake_first_frame(_, output_path):
                Path(output_path).write_bytes(b"frame")

            with patch("src.pipeline.benchmark_media_assets.settings.temp_dir", temp_dir), \
                 patch("src.pipeline.benchmark_media_assets._download_thumbnail", side_effect=RuntimeError("blocked")), \
                 patch("src.pipeline.benchmark_media_assets._extract_first_frame", side_effect=fake_first_frame), \
                 patch("src.pipeline.benchmark_media_assets._extract_dominant_colors", return_value=["#222222"]), \
                 patch("src.pipeline.benchmark_media_assets.upload_to_supabase", return_value="https://cdn.example/thumbnail.jpg"):
                result = publish_thumbnail_asset(
                    job_id="job-2",
                    local_video_path=str(source_video),
                    thumbnail_url="",
                    thumbnail_candidates=[
                        {"source": "ytdlp_thumbnail", "url": "https://cdn.example/bad.jpg", "priority": 10},
                    ],
                )

        self.assertEqual(result["source"], "first_frame_fallback")
        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["attempted_sources"], ["ytdlp_thumbnail", "first_frame_fallback"])


if __name__ == "__main__":
    unittest.main()
