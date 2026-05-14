import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.platform.benchmark.thumbnail_assets import (
    BenchmarkThumbnailAsset,
    attach_thumbnail_asset_to_analysis_raw_payload,
    create_benchmark_thumbnail_asset,
)


class BenchmarkThumbnailAssetsTest(unittest.TestCase):
    def test_attach_thumbnail_asset_sets_frontend_url_and_storage_key(self):
        raw = {
            "normalized_analysis_tabs": {
                "source": {"metadata": {"thumbnail_url": ""}},
                "thumbnail": {"imageUrl": "", "source": "video_frame"},
            }
        }
        asset = BenchmarkThumbnailAsset(
            image_url="https://signed.example/thumbnail.jpg",
            storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/thumbnail.jpg",
            bucket="bukae-project-artifacts",
            content_type="image/jpeg",
            source="video_first_frame",
        )

        result = attach_thumbnail_asset_to_analysis_raw_payload(raw, asset)
        tabs = result["normalized_analysis_tabs"]

        self.assertEqual(tabs["thumbnail"]["imageUrl"], "https://signed.example/thumbnail.jpg")
        self.assertEqual(tabs["thumbnail"]["storageKey"], asset.storage_key)
        self.assertEqual(tabs["source"]["metadata"]["thumbnail_url"], "https://signed.example/thumbnail.jpg")
        self.assertEqual(tabs["source"]["metadata"]["thumbnail_storage_key"], asset.storage_key)
        self.assertEqual(result["benchmark_assets"]["thumbnail"]["storage_key"], asset.storage_key)

    def test_create_thumbnail_asset_extracts_local_frame_and_uploads_to_project_prefix(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "source.mp4"
            video_path.write_bytes(b"video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(video_path),
                mime_type="video/mp4",
                local_path=video_path,
            )

            def fake_run(command, **kwargs):
                output_path = Path(command[-1])
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(b"jpg")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            def fake_upload(*, local_path, storage_key, content_type):
                self.assertTrue(local_path.name.endswith(".jpg"))
                self.assertEqual(content_type, "image/jpeg")
                self.assertEqual(
                    storage_key,
                    "users/user-1/projects/project-1/benchmark/submissions/submission-1/thumbnail.jpg",
                )
                return SimpleNamespace(
                    bucket="bukae-project-artifacts",
                    storage_key=storage_key,
                    signed_url="https://signed.example/thumbnail.jpg",
                    content_type=content_type,
                )

            with patch("src.platform.benchmark.thumbnail_assets.settings.temp_dir", tmp_dir), \
                 patch("src.platform.benchmark.thumbnail_assets.is_supabase_storage_configured", return_value=True), \
                 patch("src.platform.benchmark.thumbnail_assets.subprocess.run", side_effect=fake_run), \
                 patch("src.platform.benchmark.thumbnail_assets.upload_file_to_supabase_storage", side_effect=fake_upload):
                asset = create_benchmark_thumbnail_asset(
                    prepared_source=prepared_source,
                    project_id="project-1",
                    user_id="user-1",
                    benchmark_submission_id="submission-1",
                    source_url="https://www.instagram.com/reel/demo/",
                )

        self.assertIsNotNone(asset)
        self.assertEqual(asset.image_url, "https://signed.example/thumbnail.jpg")
        self.assertEqual(asset.source, "video_first_frame")


if __name__ == "__main__":
    unittest.main()
