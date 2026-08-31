import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.platform.benchmark.gemini_files_fallback import uploaded_gemini_video_file
from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate, GeminiVideoPartFactory


class GeminiFilesFallbackTest(unittest.TestCase):
    def test_path_upload_unlinks_and_deletes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.mp4"
            path.write_bytes(b"video")
            client = Mock()
            client.files.upload.return_value = SimpleNamespace(uri="https://files.example/x", name="files/x")
            with patch("src.platform.benchmark.gemini_files_fallback.Path.read_bytes") as read_bytes:
                with uploaded_gemini_video_file(client=client, local_path=path) as candidate:
                    self.assertEqual(candidate.method, "gemini_files_api")
                    self.assertFalse(path.exists())
            read_bytes.assert_not_called()
            client.files.delete.assert_called_once_with(name="files/x")

    def test_external_uri_uses_file_data(self):
        candidate = GeminiVideoInputCandidate(method="apify_external_uri", file_uri="https://cdn.example/v.mp4", mime_type="video/mp4")
        part = GeminiVideoPartFactory().build(video_input=candidate)
        self.assertEqual(part.file_data.mime_type, "video/mp4")
        self.assertIsNone(getattr(part, "inline_data", None))
