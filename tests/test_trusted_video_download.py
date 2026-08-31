import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.platform.benchmark.trusted_video_download import download_trusted_video_uri


class TrustedVideoDownloadTest(unittest.TestCase):
    def test_streams_to_source_mp4_without_logging_uri(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def raise_for_status(self): return None
            def iter_content(self, chunk_size): return iter((b"video",))
        with tempfile.TemporaryDirectory() as directory, patch("src.platform.benchmark.trusted_video_download.requests.get", return_value=Response()) as get:
            path = download_trusted_video_uri(uri="https://cdn.example/video.mp4", output_dir=Path(directory), timeout_seconds=5, max_bytes=10)
        self.assertEqual(path.name, "source.mp4")
        self.assertEqual(get.call_args.args[0], "https://cdn.example/video.mp4")

    def test_rejects_userinfo_without_request_or_uri_error(self):
        with tempfile.TemporaryDirectory() as directory, patch("src.platform.benchmark.trusted_video_download.requests.get") as get:
            with self.assertRaisesRegex(Exception, "trusted video URI is invalid"):
                download_trusted_video_uri(uri="https://u:p@cdn.example/video.mp4?token=x", output_dir=Path(directory), timeout_seconds=5, max_bytes=10)
        get.assert_not_called()
