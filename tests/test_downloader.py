import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.pipeline import downloader


class DownloaderTest(unittest.TestCase):
    def test_platform_for_url_detects_supported_platforms(self):
        self.assertEqual(downloader._platform_for_url("https://www.instagram.com/reel/abc"), "Instagram")
        self.assertEqual(downloader._platform_for_url("https://www.tiktok.com/@demo/video/1"), "TikTok")
        self.assertEqual(downloader._platform_for_url("https://www.youtube.com/watch?v=abc"), "YouTube")

    def test_resolve_gallery_dl_cookies_prefers_existing_file(self):
        with tempfile.NamedTemporaryFile() as temp_file:
            with patch.object(downloader.settings, "instagram_cookies_file", temp_file.name):
                self.assertEqual(downloader._resolve_gallery_dl_cookies_file("Instagram"), temp_file.name)

    def test_resolve_youtube_cookies_prefers_existing_file(self):
        with tempfile.NamedTemporaryFile() as temp_file:
            with patch.object(downloader.settings, "youtube_cookies_file", temp_file.name):
                self.assertEqual(downloader._resolve_youtube_cookies_file(), temp_file.name)

    def test_discover_downloaded_gallery_file_from_stdout(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            video_path = Path(temp_dir) / "clip.mp4"
            video_path.write_bytes(b"video")
            discovered = downloader._discover_downloaded_gallery_file(temp_dir, "clip", f"{video_path}\n")
        self.assertEqual(discovered, str(video_path))

    def test_discover_downloaded_gallery_file_falls_back_to_directory_scan(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            nested_dir = Path(temp_dir) / "nested"
            nested_dir.mkdir()
            video_path = nested_dir / "clip.webm"
            video_path.write_bytes(b"video")
            discovered = downloader._discover_downloaded_gallery_file(temp_dir, "clip", "")
        self.assertEqual(discovered, str(video_path))

    def test_download_video_routes_instagram_to_gallery_dl(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = str(Path(temp_dir) / "video.mp4")
            with patch("src.pipeline.downloader._handle_gallery_dl") as gallery_mock, \
                 patch("src.pipeline.downloader._normalize_video_format", side_effect=lambda path: path):
                gallery_mock.side_effect = lambda url, path, platform: Path(path).write_bytes(b"video")
                result = downloader.download_video("https://www.instagram.com/reel/demo", output_path)

        gallery_mock.assert_called_once()
        self.assertEqual(result, output_path)

    def test_download_video_routes_youtube_to_ytdlp(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = str(Path(temp_dir) / "video.mp4")
            with patch("src.pipeline.downloader._download_with_ytdlp") as ytdlp_mock, \
                 patch("src.pipeline.downloader._normalize_video_format", side_effect=lambda path: path):
                ytdlp_mock.side_effect = lambda url, path: Path(path).write_bytes(b"video")
                result = downloader.download_video("https://www.youtube.com/watch?v=demo", output_path)

        ytdlp_mock.assert_called_once()
        self.assertEqual(result, output_path)

    def test_normalize_video_format_returns_original_when_ffmpeg_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "source.mp4"
            input_path.write_bytes(b"video")
            with patch("src.pipeline.downloader.subprocess.run", side_effect=downloader.subprocess.CalledProcessError(1, ["ffmpeg"])):
                normalized = downloader._normalize_video_format(str(input_path))
        self.assertEqual(normalized, str(input_path))

    def test_download_with_ytdlp_configures_expected_format(self):
        youtube_dl_instance = Mock()
        youtube_dl_instance.__enter__ = Mock(return_value=youtube_dl_instance)
        youtube_dl_instance.__exit__ = Mock(return_value=None)
        youtube_dl_cls = Mock(return_value=youtube_dl_instance)
        with patch("src.pipeline.downloader.yt_dlp.YoutubeDL", youtube_dl_cls):
            downloader._download_with_ytdlp("https://www.youtube.com/watch?v=demo", "/tmp/demo.mp4")

        youtube_dl_cls.assert_called_once()
        options = youtube_dl_cls.call_args.args[0]
        self.assertIn("bestvideo", options["format"])
        youtube_dl_instance.download.assert_called_once_with(["https://www.youtube.com/watch?v=demo"])

    def test_download_with_ytdlp_applies_cookiefile_when_available(self):
        youtube_dl_instance = Mock()
        youtube_dl_instance.__enter__ = Mock(return_value=youtube_dl_instance)
        youtube_dl_instance.__exit__ = Mock(return_value=None)
        youtube_dl_cls = Mock(return_value=youtube_dl_instance)
        with tempfile.NamedTemporaryFile() as temp_file:
            with patch("src.pipeline.downloader.yt_dlp.YoutubeDL", youtube_dl_cls), \
                 patch.object(downloader.settings, "youtube_cookies_file", temp_file.name):
                downloader._download_with_ytdlp("https://www.youtube.com/watch?v=demo", "/tmp/demo.mp4")

        options = youtube_dl_cls.call_args.args[0]
        self.assertEqual(options["cookiefile"], temp_file.name)

    def test_download_with_ytdlp_raises_authentication_required_error_for_youtube_bot_block(self):
        youtube_dl_instance = Mock()
        youtube_dl_instance.__enter__ = Mock(return_value=youtube_dl_instance)
        youtube_dl_instance.__exit__ = Mock(return_value=None)
        youtube_dl_instance.download.side_effect = Exception(
            "ERROR: [youtube] demo: Sign in to confirm you're not a bot. "
            "Use --cookies-from-browser or --cookies for the authentication."
        )
        youtube_dl_cls = Mock(return_value=youtube_dl_instance)

        with patch("src.pipeline.downloader.yt_dlp.YoutubeDL", youtube_dl_cls):
            with self.assertRaises(downloader.DownloadAuthenticationRequiredError):
                downloader._download_with_ytdlp("https://www.youtube.com/watch?v=demo", "/tmp/demo.mp4")


if __name__ == "__main__":
    unittest.main()
