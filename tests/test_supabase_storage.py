import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from src.utils.supabase_storage import upload_file_to_supabase_storage_async


class SupabaseStorageTest(unittest.TestCase):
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
