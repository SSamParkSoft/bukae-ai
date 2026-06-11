import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.platform.benchmark.source_video_assets import (
    BenchmarkSourceVideoAsset,
    BenchmarkSourceVideoAssetTooLargeError,
    attach_source_video_asset_to_analysis_raw_payload,
    create_benchmark_source_video_asset,
)


class BenchmarkSourceVideoAssetsTest(unittest.TestCase):
    def test_attach_source_video_asset_sets_frontend_and_runtime_fields(self):
        raw = {
            "normalized_analysis_tabs": {
                "source": {
                    "video": {"status": "active", "public_url": ""},
                    "metadata": {"source_url": "https://www.instagram.com/reel/demo/"},
                }
            }
        }
        asset = BenchmarkSourceVideoAsset(
            public_url="https://signed.example/source.webm",
            storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/source.webm",
            bucket="bukae-project-artifacts",
            content_type="video/webm",
            status="ready",
            muted_ocr_public_url="https://signed.example/muted_ocr.webm",
            muted_ocr_storage_key="users/user-1/projects/project-1/benchmark/submissions/submission-1/video/muted_ocr.webm",
            muted_ocr_content_type="video/webm",
        )

        result = attach_source_video_asset_to_analysis_raw_payload(raw, asset)
        video = result["normalized_analysis_tabs"]["source"]["video"]

        self.assertEqual(video["status"], "ready")
        self.assertEqual(video["public_url"], asset.public_url)
        self.assertEqual(video["storage_key"], asset.storage_key)
        self.assertEqual(video["content_type"], asset.content_type)
        self.assertEqual(result["source_asset"]["storage_key"], asset.storage_key)
        self.assertEqual(result["source_asset"]["public_url"], asset.public_url)
        self.assertEqual(result["source_asset"]["muted_ocr_storage_key"], asset.muted_ocr_storage_key)
        self.assertEqual(result["benchmark_assets"]["source_video"]["storage_key"], asset.storage_key)
        self.assertEqual(result["benchmark_assets"]["source_video"]["status"], "ready")
        self.assertEqual(result["benchmark_assets"]["muted_ocr_video"]["storage_key"], asset.muted_ocr_storage_key)
        self.assertEqual(result["benchmark_assets"]["muted_ocr_video"]["status"], "ready")

    def test_create_source_video_asset_uploads_local_video_to_project_prefix(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "source.mp4"
            video_path.write_bytes(b"video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(video_path),
                mime_type="video/mp4",
                local_path=video_path,
            )

            ffmpeg_commands = []

            def fake_ffmpeg_run(command, **_kwargs):
                ffmpeg_commands.append(command)
                output_path = Path(command[-1])
                output_path.write_bytes(b"webm")

            upload_calls = []

            def fake_upload(*, local_path, storage_key, content_type):
                upload_calls.append((local_path.name, storage_key, content_type))
                self.assertIn(local_path.name, {"source.webm", "muted_ocr.webm"})
                self.assertEqual(content_type, "video/webm")
                return SimpleNamespace(
                    bucket="bukae-project-artifacts",
                    storage_key=storage_key,
                    signed_url=f"https://signed.example/{local_path.name}",
                    content_type=content_type,
                )

            with patch(
                "src.platform.benchmark.source_video_assets.is_supabase_storage_configured",
                return_value=True,
            ), patch(
                "src.platform.benchmark.source_video_assets.subprocess.run",
                side_effect=fake_ffmpeg_run,
            ), patch(
                "src.platform.benchmark.source_video_assets.upload_file_to_supabase_storage",
                side_effect=fake_upload,
            ):
                asset = create_benchmark_source_video_asset(
                    prepared_source=prepared_source,
                    project_id="project-1",
                    user_id="user-1",
                    benchmark_submission_id="submission-1",
                )

        self.assertIsNotNone(asset)
        self.assertEqual(asset.public_url, "https://signed.example/source.webm")
        self.assertEqual(
            asset.storage_key,
            "users/user-1/projects/project-1/benchmark/submissions/submission-1/video/source.webm",
        )
        self.assertEqual(
            asset.muted_ocr_storage_key,
            "users/user-1/projects/project-1/benchmark/submissions/submission-1/video/muted_ocr.webm",
        )
        self.assertEqual(upload_calls[0][0], "source.webm")
        self.assertEqual(upload_calls[1][0], "muted_ocr.webm")
        self.assertEqual(len(ffmpeg_commands), 2)
        self.assertIn("libvpx", ffmpeg_commands[0])
        self.assertIn("realtime", ffmpeg_commands[0])
        self.assertNotIn("libvpx-vp9", ffmpeg_commands[0])
        self.assertIn("-c:v", ffmpeg_commands[1])
        self.assertIn("copy", ffmpeg_commands[1])
        self.assertIn("-an", ffmpeg_commands[1])
        self.assertEqual(asset.status, "ready")

    def test_create_source_video_asset_uses_proxy_when_local_video_is_too_large(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "source.webm"
            video_path.write_bytes(b"large-video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(video_path),
                mime_type="video/webm",
                local_path=video_path,
                cleanup_dir=Path(tmp_dir),
            )

            def fake_ffmpeg_run(command, **_kwargs):
                self.assertEqual(command[0], "ffmpeg")
                Path(command[-1]).write_bytes(b"proxy")

            def fake_upload(*, local_path, storage_key, content_type):
                self.assertIn(local_path.name, {"source.webm", "source_prepared.webm", "muted_ocr.webm"})
                self.assertEqual(content_type, "video/webm")
                self.assertTrue(storage_key.endswith("/video/source.webm") or storage_key.endswith("/video/muted_ocr.webm"))
                return SimpleNamespace(
                    bucket="bukae-project-artifacts",
                    storage_key=storage_key,
                    signed_url=f"https://signed.example/{local_path.name}",
                    content_type=content_type,
                )

            with patch(
                "src.platform.benchmark.source_video_assets.is_supabase_storage_configured",
                return_value=True,
            ), patch(
                "src.platform.benchmark.source_video_assets.settings.benchmark_source_video_asset_max_upload_bytes",
                5,
            ), patch(
                "src.platform.benchmark.source_video_assets.subprocess.run",
                side_effect=fake_ffmpeg_run,
            ), patch(
                "src.platform.benchmark.source_video_assets.upload_file_to_supabase_storage",
                side_effect=fake_upload,
            ):
                asset = create_benchmark_source_video_asset(
                    prepared_source=prepared_source,
                    project_id="project-1",
                    user_id="user-1",
                    benchmark_submission_id="submission-1",
                )

        self.assertIsNotNone(asset)
        self.assertEqual(asset.content_type, "video/webm")
        self.assertTrue(asset.storage_key.endswith("/video/source.webm"))
        self.assertTrue(asset.muted_ocr_storage_key.endswith("/video/muted_ocr.webm"))

    def test_create_source_video_asset_raises_when_proxy_is_still_too_large(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "source.webm"
            video_path.write_bytes(b"large-video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(video_path),
                mime_type="video/webm",
                local_path=video_path,
                cleanup_dir=Path(tmp_dir),
            )

            def fake_ffmpeg_run(command, **_kwargs):
                Path(command[-1]).write_bytes(b"still-too-large")

            with patch(
                "src.platform.benchmark.source_video_assets.is_supabase_storage_configured",
                return_value=True,
            ), patch(
                "src.platform.benchmark.source_video_assets.settings.benchmark_source_video_asset_max_upload_bytes",
                5,
            ), patch(
                "src.platform.benchmark.source_video_assets.subprocess.run",
                side_effect=fake_ffmpeg_run,
            ):
                with self.assertRaisesRegex(BenchmarkSourceVideoAssetTooLargeError, "benchmark_source_video_asset_too_large"):
                    create_benchmark_source_video_asset(
                        prepared_source=prepared_source,
                        project_id="project-1",
                        user_id="user-1",
                        benchmark_submission_id="submission-1",
                    )


if __name__ == "__main__":
    unittest.main()
