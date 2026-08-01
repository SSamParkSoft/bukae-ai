import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.platform.benchmark.source_materializer import PreparedBenchmarkSource
from src.platform.benchmark.thumbnail_assets import (
    BenchmarkThumbnailAsset,
    _extract_first_frame_async,
    attach_thumbnail_asset_to_analysis_raw_payload,
    create_benchmark_thumbnail_asset,
    create_benchmark_thumbnail_asset_opportunistic,
)
from src.utils.supabase_storage import (
    SupabaseUploadResult,
    upload_file_to_supabase_storage_async,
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

    def test_opportunistic_first_frame_persists_private_identity_and_cleans_local_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "source.mp4"
            video_path.write_bytes(b"video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(video_path),
                mime_type="video/mp4",
                local_path=video_path,
            )

            async def fake_extract(*, output_path, **kwargs):
                output_path.write_bytes(b"jpg")

            uploaded = SupabaseUploadResult(
                bucket="bukae-project-artifacts",
                storage_key=(
                    "users/user-1/projects/reference-analysis/benchmark/submissions/"
                    "reference-analysis/thumbnail.jpg"
                ),
                signed_url="",
                content_type="image/jpeg",
            )
            with patch(
                "src.platform.benchmark.thumbnail_assets.settings.temp_dir",
                tmp_dir,
            ), patch(
                "src.platform.benchmark.thumbnail_assets.is_supabase_storage_configured",
                return_value=True,
            ), patch(
                "src.platform.benchmark.thumbnail_assets._extract_first_frame_async",
                new=AsyncMock(side_effect=fake_extract),
            ) as extract, patch(
                "src.platform.benchmark.thumbnail_assets.upload_file_to_supabase_storage_async",
                new=AsyncMock(return_value=uploaded),
            ) as upload:
                asset = asyncio.run(
                    create_benchmark_thumbnail_asset_opportunistic(
                        prepared_source=prepared_source,
                        project_id="reference-analysis",
                        user_id="user-1",
                        benchmark_submission_id="reference-analysis",
                        source_url="https://www.instagram.com/reel/demo/",
                    )
                )

            self.assertEqual(asset.storage_key, uploaded.storage_key)
            self.assertEqual(asset.image_url, "")
            self.assertEqual(asset.source, "video_first_frame")
            extract.assert_awaited_once()
            upload.assert_awaited_once()
            self.assertFalse(
                (
                    Path(tmp_dir)
                    / "benchmark_thumbnails"
                    / "reference-analysis"
                    / "reference-analysis"
                ).exists()
            )

    def test_opportunistic_first_frame_timeout_returns_null_without_upload(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "source.mp4"
            video_path.write_bytes(b"video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(video_path),
                mime_type="video/mp4",
                local_path=video_path,
            )
            with patch(
                "src.platform.benchmark.thumbnail_assets.settings.temp_dir",
                tmp_dir,
            ), patch(
                "src.platform.benchmark.thumbnail_assets.is_supabase_storage_configured",
                return_value=True,
            ), patch(
                "src.platform.benchmark.thumbnail_assets._extract_first_frame_async",
                new=AsyncMock(side_effect=asyncio.TimeoutError),
            ), patch(
                "src.platform.benchmark.thumbnail_assets.upload_file_to_supabase_storage_async",
                new=AsyncMock(),
            ) as upload:
                asset = asyncio.run(
                    create_benchmark_thumbnail_asset_opportunistic(
                        prepared_source=prepared_source,
                        project_id="reference-analysis",
                        user_id="user-1",
                        benchmark_submission_id="reference-analysis",
                        source_url="https://www.youtube.com/shorts/demo",
                    )
                )

            self.assertIsNone(asset)
            upload.assert_not_awaited()

    def test_opportunistic_first_frame_cancellation_propagates_and_cleans_thumbnail_workdir(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "source.mp4"
            video_path.write_bytes(b"video")
            prepared_source = PreparedBenchmarkSource(
                mode="downloaded-video",
                file_uri=str(video_path),
                mime_type="video/mp4",
                local_path=video_path,
            )
            started = asyncio.Event()

            async def blocking_extract(**kwargs):
                started.set()
                await asyncio.Event().wait()

            async def run():
                with patch(
                    "src.platform.benchmark.thumbnail_assets.settings.temp_dir",
                    tmp_dir,
                ), patch(
                    "src.platform.benchmark.thumbnail_assets.is_supabase_storage_configured",
                    return_value=True,
                ), patch(
                    "src.platform.benchmark.thumbnail_assets._extract_first_frame_async",
                    new=AsyncMock(side_effect=blocking_extract),
                ):
                    task = asyncio.create_task(
                        create_benchmark_thumbnail_asset_opportunistic(
                            prepared_source=prepared_source,
                            project_id="reference-analysis",
                            user_id="user-1",
                            benchmark_submission_id="reference-analysis",
                            source_url="https://www.tiktok.com/@demo/video/1",
                        )
                    )
                    await started.wait()
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task

            asyncio.run(run())
            self.assertFalse(
                (
                    Path(tmp_dir)
                    / "benchmark_thumbnails"
                    / "reference-analysis"
                    / "reference-analysis"
                ).exists()
            )

    def test_opportunistic_ffmpeg_timeout_terminates_and_drains_process(self):
        class FakeProcess:
            def __init__(self):
                self.returncode = None
                self.terminated = False
                self.killed = False
                self.released = asyncio.Event()

            async def communicate(self):
                await self.released.wait()
                return b"", b""

            def terminate(self):
                self.terminated = True
                self.returncode = 0
                self.released.set()

            def kill(self):
                self.killed = True
                self.returncode = -9
                self.released.set()

            async def wait(self):
                return self.returncode

        async def run():
            process = FakeProcess()
            with patch(
                "src.platform.benchmark.thumbnail_assets.asyncio.create_subprocess_exec",
                new=AsyncMock(return_value=process),
            ):
                with self.assertRaises(asyncio.TimeoutError):
                    await _extract_first_frame_async(
                        video_path=Path("/tmp/source.mp4"),
                        output_path=Path("/tmp/thumbnail.jpg"),
                        timeout_seconds=0.001,
                    )
            self.assertTrue(process.terminated)
            self.assertFalse(process.killed)

        asyncio.run(run())

    def test_async_upload_cancellation_closes_and_awaits_socket(self):
        class BlockingWriter:
            def __init__(self):
                self.drain_started = asyncio.Event()
                self.closed = False
                self.wait_closed_called = False

            def write(self, value):
                return None

            async def drain(self):
                self.drain_started.set()
                await asyncio.Event().wait()

            def close(self):
                self.closed = True

            async def wait_closed(self):
                self.wait_closed_called = True

        async def run(tmp_dir):
            local_path = Path(tmp_dir) / "thumbnail.jpg"
            local_path.write_bytes(b"jpg")
            writer = BlockingWriter()
            with patch("src.utils.supabase_storage.settings.supabase_url", "http://storage.example"), patch(
                "src.utils.supabase_storage.settings.supabase_service_role_key",
                "service-key",
            ), patch(
                "src.utils.supabase_storage.settings.supabase_key",
                "",
            ), patch(
                "src.utils.supabase_storage.settings.supabase_bucket_name",
                "bukae-project-artifacts",
            ), patch(
                "src.utils.supabase_storage.asyncio.open_connection",
                new=AsyncMock(return_value=(object(), writer)),
            ):
                task = asyncio.create_task(
                    upload_file_to_supabase_storage_async(
                        local_path=local_path,
                        storage_key="users/user/thumbnail.jpg",
                        content_type="image/jpeg",
                        timeout_seconds=2,
                    )
                )
                await writer.drain_started.wait()
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertTrue(writer.closed)
            self.assertTrue(writer.wait_closed_called)

        with tempfile.TemporaryDirectory() as tmp_dir:
            asyncio.run(run(tmp_dir))

    def test_async_upload_returns_private_identity_without_signing_url(self):
        class Reader:
            def __init__(self):
                self.lines = iter(
                    [
                        b"HTTP/1.1 200 OK\r\n",
                        b"Content-Length: 2\r\n",
                        b"\r\n",
                    ]
                )

            async def readline(self):
                return next(self.lines)

            async def readexactly(self, size):
                if size != 2:
                    raise AssertionError(f"unexpected response body size: {size}")
                return b"{}"

        class Writer:
            def __init__(self):
                self.writes = []
                self.closed = False

            def write(self, value):
                self.writes.append(value)

            async def drain(self):
                return None

            def close(self):
                self.closed = True

            async def wait_closed(self):
                return None

        async def run(tmp_dir):
            local_path = Path(tmp_dir) / "thumbnail.jpg"
            local_path.write_bytes(b"jpg")
            reader = Reader()
            writer = Writer()
            with patch("src.utils.supabase_storage.settings.supabase_url", "http://storage.example"), patch(
                "src.utils.supabase_storage.settings.supabase_service_role_key",
                "service-key",
            ), patch(
                "src.utils.supabase_storage.settings.supabase_key",
                "",
            ), patch(
                "src.utils.supabase_storage.settings.supabase_bucket_name",
                "bukae-project-artifacts",
            ), patch(
                "src.utils.supabase_storage.asyncio.open_connection",
                new=AsyncMock(return_value=(reader, writer)),
            ):
                result = await upload_file_to_supabase_storage_async(
                    local_path=local_path,
                    storage_key="users/user/thumbnail.jpg",
                    content_type="image/jpeg",
                    timeout_seconds=2,
                )
            return result, writer

        with tempfile.TemporaryDirectory() as tmp_dir:
            result, writer = asyncio.run(run(tmp_dir))

        self.assertEqual(result.bucket, "bukae-project-artifacts")
        self.assertEqual(result.storage_key, "users/user/thumbnail.jpg")
        self.assertEqual(result.signed_url, "")
        self.assertTrue(writer.closed)


if __name__ == "__main__":
    unittest.main()
